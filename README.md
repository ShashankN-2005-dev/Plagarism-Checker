<div align="center">

# 🔍 Semantic Plagiarism Checker

**Compare the *meaning* of two documents, not just their words.**

Upload an original and a suspected document and get a clear report with a plagiarism percentage,
sentence-level matches and similar passages, powered by Sentence-BERT and cosine similarity.

![Python](https://img.shields.io/badge/Python-3.9--3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-API-000000?logo=flask&logoColor=white)
![Sentence-BERT](https://img.shields.io/badge/Sentence--BERT-all--MiniLM--L6--v2-8B5CF6)
![Frontend](https://img.shields.io/badge/Frontend-HTML%20%7C%20CSS%20%7C%20JS-F7DF1E?logo=javascript&logoColor=black)

![Landing page](docs/screenshots/01-landing.png)

</div>

---

## Why this exists

Classic plagiarism checkers match exact strings, so a copied paragraph with a few words swapped slips through.
This tool embeds every sentence with **Sentence-BERT** and measures **cosine similarity**, so it can flag text that
*says the same thing in different words* as well as text copied word for word.

> ⚠️ **Similarity is not proof of plagiarism.** Quotations, shared sources, definitions and common phrases all raise
> scores, and the thresholds are heuristics. A person must review every flagged sentence.

## Features

- **Semantic comparison** using `all-MiniLM-L6-v2` sentence embeddings and cosine similarity
- **Four-way sentence classification**: Exact match, Paraphrased, Semantically similar, Not flagged
- **Similar-passage detection** across windows of consecutive sentences
- **Plain-language verdict**: *Plagiarized*, *Possibly plagiarized* or *Not plagiarized*, with the percentage
- **Downloadable reports**: PDF, full CSV and sentence-matches CSV
- **9 file types**: `.docx` `.pdf` `.txt` `.md` `.rtf` `.html` `.htm` `.odt` `.pptx` (up to 50 MB in total)
- **Adjustable thresholds** under *Advanced settings* in the UI
- **Privacy-minded**: files are processed in memory and never written to disk
- **Safe rendering**: document text is inserted with `textContent`, never `innerHTML`, under a strict Content-Security-Policy
- **Polished, animated UI** that respects the operating system's "reduce motion" setting
- **Test suite** that runs without downloading the model

## Screenshots

| Upload | Analysing |
|---|---|
| ![Upload](docs/screenshots/02-upload.png) | ![Analysing](docs/screenshots/03-analysing.png) |

![Comparison results](docs/screenshots/04-results.png)

## How it works

```
 Original ─┐                                                    ┌─► Exact match
           ├─► extract text ─► split sentences ─► Sentence-BERT ┼─► Paraphrased
 Suspected ┘                                      embeddings    ├─► Semantically similar
                                                  + cosine      └─► Not flagged
                                                  similarity
```

Each sentence in the suspected document is compared with its best match in the original:

| Class | Rule |
|---|---|
| **Exact match** | Same text after ignoring capitals, punctuation and spacing |
| **Paraphrased** | Not exact, cosine similarity ≥ 0.80 |
| **Semantically similar** | Cosine similarity 0.60 to 0.80 |
| **Not flagged** | Below 0.60 |

**Plagiarism percentage** = (exact + paraphrased sentences) ÷ all sentences in the suspected document.
Semantically similar sentences are reported separately and are not counted.

| Verdict | Plagiarism % |
|---|---|
| 🔴 Plagiarized | 40% or more |
| 🟠 Possibly plagiarized | 15% to under 40% |
| 🟢 Not plagiarized | Below 15% |

All thresholds are configurable and have **not** been calibrated on your documents.

## Project structure

```
.
├── backend/                 Flask JSON API
│   ├── server.py            routes, CORS, validation (exports `app` for gunicorn)
│   ├── render.yaml          Render Blueprint for the backend
│   ├── plagiarism/
│   │   ├── config.py        model name, labels, default thresholds
│   │   ├── document_loader.py   text extraction for every file type
│   │   ├── preprocessing.py     cleaning and sentence splitting
│   │   ├── embeddings.py        Sentence-BERT wrapper
│   │   ├── similarity.py        cosine similarity, sentence and passage matching
│   │   ├── pipeline.py          compare_documents(), summary, verdict
│   │   ├── report.py            tables, CSV, plain-language text
│   │   └── pdf_report.py        PDF report (reportlab)
│   ├── samples/             sample generator + two sample .docx files
│   ├── tests/               unit and API tests
│   └── requirements.txt
├── frontend/                static site, no build step
│   ├── index.html
│   ├── css/style.css
│   ├── js/app.js
│   ├── js/config.js         API_BASE: where the backend lives
│   ├── serve.py             optional tiny static server
│   └── vercel.json
├── docs/screenshots/        images used in this README
├── .gitignore
└── README.md
```

## Getting started

**Requirements:** Python 3.9 to 3.12 and an internet connection on the first comparison (the model is about 90 MB).

### 1. Clone

```bash
git clone https://github.com/ShashankN-2005-dev/Plagarism-Checker.git
cd Plagarism-Checker
```

### 2. Start the backend (terminal 1)

```bash
cd backend
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS / Linux:        source .venv/bin/activate
pip install -r requirements.txt     # PyTorch is large, this takes a few minutes
python server.py                    # http://127.0.0.1:5000
```

Options: `--port 8000`, `--origin https://my-site.example` (repeatable), or the `ALLOWED_ORIGINS` environment variable.

### 3. Start the frontend (terminal 2)

```bash
cd frontend
python serve.py                     # http://127.0.0.1:3000
```

Open **http://127.0.0.1:3000**, click **Start checking**, upload two documents and press **Compare documents**.
The first run downloads the AI model, so allow a minute.

> You can also serve `frontend/index.html` with the VS Code **Live Server** extension (port 5500 is already allowed by the backend).

## API reference

| Method and path | Purpose |
|---|---|
| `GET /` | Service status (JSON) |
| `GET /api/config` | Supported extensions, upload limit, default settings, disclaimer |
| `POST /api/compare` | `multipart/form-data` with files `original` and `suspect`, plus optional `settings` (JSON text). Returns the analysis and a report `id` |
| `GET /api/report/<id>/report.pdf` | PDF report |
| `GET /api/report/<id>/report.csv` | Full CSV report |
| `GET /api/report/<id>/sentences.csv` | Sentence matches only |

Try it without the frontend:

```bash
cd backend
python samples/create_samples.py
curl -F original=@samples/original_sample.docx \
     -F suspect=@samples/suspect_sample.docx \
     http://127.0.0.1:5000/api/compare
```

**Tunable settings** (all validated): `paraphrase_threshold` (0.80), `similar_threshold` (0.60),
`passage_threshold` (0.70), `min_words` (4), `window_size` (3), `plagiarized_pct` (40), `review_pct` (15).

Errors are returned as `{"error": "..."}` with status `400` (bad file or settings), `413` (too large) or `500` (model problem).

## Configuration

| What | Where |
|---|---|
| Backend address used by the page | `API_BASE` in `frontend/js/config.js` |
| Allowed browser origins (CORS) | `--origin` flag or `ALLOWED_ORIGINS` env var |
| Backend hosts the page may call | `connect-src` in the CSP `<meta>` tag of `frontend/index.html` |
| Model and default thresholds | `backend/plagiarism/config.py` |

If you move the backend, update the first three rows.

## Tests

```bash
cd backend
python -m unittest discover -s tests -t . -v
```

Tests use hand-built vectors with known cosine values and a stand-in embedder, so nothing is downloaded. They cover
classification, thresholds, percentage and verdict, every file loader, PDF and CSV output, CORS and API validation.
They do **not** measure Sentence-BERT's accuracy.

## Deployment

This repository holds two separately deployed parts. The frontend is static and goes on **Vercel**; the backend needs
Python, PyTorch and a model download, so it runs as a **Python web service** (a Render Blueprint is included).
Do not deploy the repository root as a single app.

### 1. Backend on Render

1. Create a **Web Service** on [Render](https://render.com) from this GitHub repository (or use `backend/render.yaml` as a Blueprint).
2. Set **Root Directory** to `backend`.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn server:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 180`
5. Set the environment variable `ALLOWED_ORIGINS` to your exact Vercel frontend origin, for example
   `https://your-project.vercel.app` (no trailing slash). Add custom domains as extra comma-separated origins.
6. Open the service URL: `/` shows a small JSON status and `/api/config` shows the settings.

### 2. Frontend on Vercel

1. Import the repository in Vercel and set **Root Directory** to `frontend`.
2. Framework Preset: **Other**. No build command is needed.
3. Edit `frontend/js/config.js` and set your backend URL (no trailing slash):
   ```javascript
   window.APP_CONFIG = {
     API_BASE: "https://YOUR-BACKEND-HOST",
   };
   ```
4. In `frontend/index.html`, add the same origin to `connect-src` in the Content-Security-Policy, keeping the other directives:
   ```html
   connect-src 'self' https://YOUR-BACKEND-HOST;
   ```
5. Commit and push. Vercel redeploys automatically.

> **Heads-up:** choose a backend plan with enough RAM and disk for PyTorch and the model; a small free instance may not
> be enough, and the first comparison is slower while the model downloads. Report IDs are held in process memory, so
> report download links are temporary and can disappear when the service restarts or scales to another instance.

## Limitations

- Compares **only the two uploaded files**. It does not search the web.
- The model reads at most 256 word pieces, so very long sentences or passages are partly embedded.
- Not supported: legacy `.doc`, scanned or image-only PDFs (no OCR), password-protected files.
- PDFs: headings without punctuation can merge with the next sentence, and multi-column layouts may extract out of order.
- The PDF report may not render scripts such as Devanagari or Kannada (the CSV keeps the original text).
- `python server.py` is the Flask development server, for local use only. In production use gunicorn (as in the deployment steps).
- Only the last 20 results are kept in memory for report downloads.

## Tech stack

Python · Flask · Sentence-Transformers (`all-MiniLM-L6-v2`) · PyTorch · NumPy · pandas · NLTK · python-docx · pypdf ·
python-pptx · striprtf · ReportLab · matplotlib · vanilla HTML/CSS/JavaScript

## Contributing

Issues and pull requests are welcome. Please run the test suite before submitting a change.

## License

Add a `LICENSE` file (for example MIT) and state it here.
