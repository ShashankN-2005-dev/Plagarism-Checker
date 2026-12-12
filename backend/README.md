# Backend: Semantic Plagiarism Checker API

A Flask JSON API. It reads two uploaded documents, splits them into sentences, embeds them with
**Sentence-BERT (`all-MiniLM-L6-v2`)**, compares them with **cosine similarity**, and returns the analysis plus PDF
and CSV reports. It serves no web page; use the `frontend` folder for that.

## Run

Requirements: Python 3.9-3.12; internet on the first comparison (model download, about 90 MB).

```bash
cd backend
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1     macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt      # PyTorch is large; this takes a few minutes
python server.py                     # API at http://127.0.0.1:5000
```
Options: `--port 8000`, `--origin https://my-site.example` (repeatable) or the `ALLOWED_ORIGINS` environment variable.
Check it is up by opening http://127.0.0.1:5000 (shows a small JSON status).

Uploaded files are processed in memory and never saved to disk. The last 20 results stay in memory so the report
download links work; they are lost when the server stops. The server listens on `127.0.0.1` only.

## Supported file types

`.docx` `.pdf` `.txt` `.md` `.rtf` `.html` `.htm` `.odt` `.pptx`. Not supported: legacy `.doc`, scanned or
image-only PDFs (no OCR), password-protected files.

## API

| Method and path | Purpose |
|---|---|
| `GET /` | Service status (JSON) |
| `GET /api/config` | Supported extensions, upload limit, default settings, disclaimer |
| `POST /api/compare` | `multipart/form-data` with files `original` and `suspect`, and optional `settings` (JSON text). Returns the analysis as JSON (summary, verdict, sentences, passages) and a report `id` |
| `GET /api/report/<id>/report.pdf` | PDF report |
| `GET /api/report/<id>/report.csv` | Full CSV report |
| `GET /api/report/<id>/sentences.csv` | Sentence matches only |

Errors are JSON `{"error": "..."}` with status 400 (bad file or settings), 413 (too large) or 500 (model problem).
Settings keys (all validated): `paraphrase_threshold`, `similar_threshold`, `passage_threshold`, `min_words`,
`window_size`, `plagiarized_pct`, `review_pct`.

Quick test without the front end:
```bash
curl -F original=@samples/original_sample.docx -F suspect=@samples/suspect_sample.docx http://127.0.0.1:5000/api/compare
```
(Create the samples first with `python samples/create_samples.py`.)

## How the numbers are defined

Each suspected sentence is compared with its best match in the original:

| Type | Rule |
|---|---|
| Exact match | Same text after ignoring capitals, punctuation and spacing |
| Paraphrased | Not exact, cosine similarity >= 0.80 |
| Semantically similar | Cosine similarity 0.60 to 0.80 |
| Not flagged | Below 0.60 |

**Plagiarism percentage** = (exact + paraphrased sentences) / all sentences in the suspected document. Semantically
similar sentences are reported separately and not counted. **Verdict:** *Plagiarized* at 40% or more, *Possibly
plagiarized* from 15% up to 40%, *Not plagiarized* below 15%. These cut-offs, and the cosine thresholds, are adjustable
heuristics that have not been calibrated on your documents.

## Structure

```
server.py              Flask API, CORS, validation
plagiarism/
  config.py            settings, labels, verdict colours, disclaimer
  document_loader.py   text extraction for all file types
  preprocessing.py     cleaning and sentence splitting
  embeddings.py        Sentence-BERT wrapper
  similarity.py        cosine similarity, sentence and passage matching
  pipeline.py          compare_documents(), summary, verdict
  report.py            tables, CSV, plain-language text
  pdf_report.py        PDF report (reportlab)
samples/               sample generator and two sample .docx files
tests/                 unit and API tests
```

## Tests

```bash
cd backend
python -m unittest discover -s tests -t . -v
```
The tests use hand-built vectors with known cosine values and a simple stand-in embedder, so nothing is downloaded.
They cover classification, thresholds, percentage and verdict, every file loader, PDF and CSV output, CORS and the
API's validation. They do not measure Sentence-BERT's accuracy.

## Limitations

- Compares these two files only; it does not search the web.
- The model reads at most 256 word pieces, so very long sentences or passages are only partly embedded.
- PDFs: headings without punctuation can merge with the next sentence; multi-column layouts may extract out of order.
- The PDF uses a Unicode font when one is found (DejaVu via matplotlib, or Arial); scripts such as Devanagari or
  Kannada may not display in the PDF (the CSV keeps the original text).
- The Flask development server is for local use. Do not expose it to a network as it is.
