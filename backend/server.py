"""Backend: a small Flask JSON API. It does NOT serve the web page; the separate `frontend`
folder does that and talks to this API over HTTP (see CORS below).

Run with:   python server.py        (API at http://127.0.0.1:5000)

Endpoints
  GET  /                              service info (JSON)
  GET  /api/config                    supported file types and default settings
  POST /api/compare                   upload two documents, returns the analysis as JSON
  GET  /api/report/<id>/report.pdf    PDF report for a finished comparison
  GET  /api/report/<id>/report.csv    full CSV report
  GET  /api/report/<id>/sentences.csv sentence matches only (CSV)

Uploaded files are processed in memory and never written to disk. The latest 20 results are
kept in memory (so the download buttons work) and are lost when the server stops.
"""
import argparse
import io
import json
import os
import secrets
import threading
from collections import OrderedDict

from flask import Flask, abort, jsonify, request, send_file

from plagiarism.config import DISCLAIMER, MODEL_NAME, VERDICT_COLORS, Settings
from plagiarism.document_loader import SUPPORTED_EXTENSIONS, DocumentLoadError, load_document
from plagiarism.pdf_report import build_pdf_report
from plagiarism.pipeline import compare_documents
from plagiarism.report import (GLOSSARY, full_report_csv, next_steps, plain_language_summary,
                               sentence_csv, verdict_explanation)

MAX_UPLOAD_MB = 50
MAX_STORED_REPORTS = 20

# CORS: the front end runs on a different address (another port), so the browser only lets it call this
# API if we say so. Only these origins are allowed. Add more with the ALLOWED_ORIGINS environment variable
# (comma separated) or the --origin option, e.g. ALLOWED_ORIGINS=https://my-site.example
DEFAULT_ORIGINS = ("http://127.0.0.1:3000", "http://localhost:3000",
                   "http://127.0.0.1:5500", "http://localhost:5500")   # 5500 = VS Code Live Server

# Allowed range for every setting the browser may send: name -> (type, minimum, maximum).
# The server never trusts the browser, so every value is checked here.
SETTING_LIMITS = {
    "paraphrase_threshold": (float, 0.0, 1.0),
    "similar_threshold": (float, 0.0, 1.0),
    "passage_threshold": (float, 0.0, 1.0),
    "min_words": (int, 1, 50),
    "window_size": (int, 0, 10),
    "plagiarized_pct": (float, 0.0, 100.0),
    "review_pct": (float, 0.0, 100.0),
}


def parse_settings(raw):
    """Turn the JSON text sent by the browser into a validated Settings object."""
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise ValueError("The settings are not valid JSON.")
    if not isinstance(data, dict):
        raise ValueError("The settings must be a JSON object.")
    settings = Settings()                       # start from the defaults
    for name, (kind, low, high) in SETTING_LIMITS.items():
        if name not in data:
            continue
        try:
            value = kind(data[name])
        except (TypeError, ValueError):
            raise ValueError(f"Setting '{name}' must be a number.")
        if not (low <= value <= high):          # also rejects NaN
            raise ValueError(f"Setting '{name}' must be between {low:g} and {high:g}.")
        setattr(settings, name, value)
    settings.validate()                         # cross-checks, e.g. similar <= paraphrase
    return settings


def _default_embedder_getter():
    """Return a function that loads the Sentence-BERT model once, on first use."""
    state = {"embedder": None}
    lock = threading.Lock()

    def get():
        with lock:
            if state["embedder"] is None:
                from plagiarism.embeddings import SBERTEmbedder   # imported lazily (heavy)
                state["embedder"] = SBERTEmbedder(MODEL_NAME)
            return state["embedder"]
    return get


def create_app(embedder_getter=None, allowed_origins=None):
    """Build the Flask app. Tests pass a fake `embedder_getter` so no model is needed."""
    app = Flask(__name__, static_folder=None)           # API only: no static files here
    origins = set(allowed_origins if allowed_origins is not None else
                  [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()] + list(DEFAULT_ORIGINS))
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    get_embedder = embedder_getter or _default_embedder_getter()
    compute_lock = threading.Lock()             # one comparison at a time keeps memory use predictable
    reports = OrderedDict()                     # report id -> (result, original name, suspect name)
    reports_lock = threading.Lock()

    def error(message, status=400):
        return jsonify({"error": message}), status

    @app.after_request
    def security_headers(response):
        # Basic hardening for an API: no content sniffing, no framing, nothing executable.
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # CORS: echo the caller's origin back only if it is on the allow-list.
        origin = request.headers.get("Origin")
        if origin in origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
            response.headers["Vary"] = "Origin"
        return response

    @app.errorhandler(413)
    def too_large(_):
        return error(f"The files are too large (limit {MAX_UPLOAD_MB} MB in total).", 413)

    @app.get("/")
    def root():
        return jsonify({"service": "Semantic Plagiarism Checker API", "status": "ok",
                        "endpoints": ["/api/config", "/api/compare", "/api/report/<id>/report.pdf"]})

    @app.get("/api/config")
    def config():
        d = Settings()
        return jsonify({
            "extensions": list(SUPPORTED_EXTENSIONS),
            "max_upload_mb": MAX_UPLOAD_MB,
            "disclaimer": DISCLAIMER.replace("**", ""),
            "defaults": {name: getattr(d, name) for name in SETTING_LIMITS},
        })

    @app.post("/api/compare")
    def compare():
        # 1) Both files must be present.
        uploads = {}
        for key in ("original", "suspect"):
            f = request.files.get(key)
            if f is None or not f.filename:
                return error(f"Please choose the {key} document.")
            uploads[key] = f
        try:
            # 2) Validate settings, read the text of each file, then run the pipeline.
            settings = parse_settings(request.form.get("settings"))
            texts = {k: load_document(io.BytesIO(f.read()), f.filename) for k, f in uploads.items()}
            embedder = get_embedder()
            with compute_lock:
                result = compare_documents(texts["original"], texts["suspect"], embedder, settings)
        except (DocumentLoadError, ValueError) as exc:
            return error(str(exc))
        except Exception as exc:                # model download problems, out of memory, ...
            app.logger.exception("Comparison failed")
            return error(f"Could not run the comparison: {exc}. On the first run the model must be "
                         "downloaded, so check your internet connection.", 500)

        names = {k: os.path.basename(f.filename)[:120] for k, f in uploads.items()}
        rid = secrets.token_urlsafe(12)         # unguessable id used by the download links
        with reports_lock:
            reports[rid] = (result, names["original"], names["suspect"])
            while len(reports) > MAX_STORED_REPORTS:
                reports.popitem(last=False)     # forget the oldest result

        summary = result.summary
        fg, bg = VERDICT_COLORS[summary["Verdict"]]
        return jsonify({
            "id": rid,
            "names": names,
            "summary": summary,
            "verdict": {"label": summary["Verdict"], "fg": fg, "bg": bg,
                        "explanation": verdict_explanation(result),
                        "next_steps": next_steps(summary["Verdict"])},
            "plain_summary": plain_language_summary(result, names["original"], names["suspect"]),
            "glossary": GLOSSARY,
            "disclaimer": DISCLAIMER.replace("**", ""),
            "window_size": result.settings.window_size,
            "sentences": [{
                "suspect_number": m.suspect_number, "suspect_text": m.suspect_text,
                "original_number": m.original_number, "original_text": m.original_text,
                "cosine": round(m.cosine, 4), "overlap": round(m.lexical_overlap, 4),
                "label": m.label} for m in result.sentence_matches],
            "passages": [{
                "suspect_range": f"{p.suspect_start}-{p.suspect_end}",
                "original_range": f"{p.original_start}-{p.original_end}",
                "suspect_text": p.suspect_text, "original_text": p.original_text,
                "cosine": round(p.cosine, 4)} for p in result.passage_matches],
        })

    @app.get("/api/report/<rid>/<filename>")
    def download(rid, filename):
        with reports_lock:
            entry = reports.get(rid)
        if entry is None:
            abort(404)
        result, original_name, suspect_name = entry
        if filename == "report.pdf":
            data, mime = build_pdf_report(result, original_name, suspect_name), "application/pdf"
        elif filename == "report.csv":
            data, mime = full_report_csv(result), "text/csv"
        elif filename == "sentences.csv":
            data, mime = sentence_csv(result), "text/csv"
        else:
            abort(404)
        download_name = "plagiarism_" + filename
        return send_file(io.BytesIO(data), mimetype=mime, as_attachment=True, download_name=download_name)

    return app


# Vercel Flask entry point: the platform imports this module and looks for `app`.
# Model loading remains lazy; the Sentence-BERT model is loaded only on the first comparison.
app = create_app()


def main():
    parser = argparse.ArgumentParser(description="Semantic Plagiarism Checker web app")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--origin", action="append", default=[],
                        help="extra front-end origin allowed to call this API (repeatable)")
    args = parser.parse_args()
    extra = [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()] + args.origin
    print(f"Plagiarism checker API running at http://127.0.0.1:{args.port}  (press Ctrl+C to stop)")
    print("Start the front end separately (see frontend/README.md).")
    # 127.0.0.1 = reachable only from this computer. Do not expose this dev server to a network.
    create_app(allowed_origins=list(DEFAULT_ORIGINS) + extra).run(
        host="127.0.0.1", port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
