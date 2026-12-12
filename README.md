# Semantic Plagiarism Checker

This repository contains a static HTML/CSS/JavaScript frontend and a Flask API that performs semantic comparison using Sentence-BERT.

## Important deployment architecture

- **Frontend:** deploy the `frontend/` directory to Vercel.
- **Backend:** deploy the `backend/` directory as a Python web service (the included `backend/render.yaml` is a Render Blueprint example).

The application is not a single static Vercel site: the comparison API needs Python, PyTorch/Sentence-Transformers, model download/storage, and document-processing dependencies. Vercel can host the static frontend, but this package does not claim that the heavy ML backend will fit Vercel Functions' runtime/resource limits. Deploying the backend separately is the supported setup here.

## Run locally (Windows PowerShell)

Terminal 1 — backend:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python server.py
```

Backend: `http://127.0.0.1:5000`

Terminal 2 — frontend:

```powershell
cd frontend
python serve.py
```

Frontend: `http://127.0.0.1:3000`

## Deploy frontend to Vercel

1. Push this repository to GitHub.
2. In Vercel, import the repository.
3. Set **Root Directory** to `frontend`.
4. Framework Preset: **Other**. No build command is required; serve the static files from this directory.
5. Deploy. The included `frontend/vercel.json` is for static hosting.

## Deploy backend separately

1. Create a Python Web Service on Render from this same GitHub repository.
2. Set Root Directory to `backend`.
3. Build command: `pip install -r requirements.txt`.
4. Start command: `gunicorn server:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 180`.
5. Set environment variable `ALLOWED_ORIGINS` to your exact Vercel frontend origin, for example `https://your-project.vercel.app` (no trailing slash). Add any custom domain as another comma-separated origin.

The first comparison may take longer because Sentence-BERT downloads/loads the model. Choose a backend plan with enough RAM and disk for PyTorch and the model; a small free instance may not be sufficient.

## Connect the frontend to the deployed API

After the backend is deployed, edit `frontend/js/config.js` and replace the local API address with the backend URL:

```javascript
window.APP_CONFIG = {
  API_BASE: "https://YOUR-BACKEND-HOST",
};
```

Then commit and push the change. Vercel will redeploy the frontend. Do not include a trailing slash in `API_BASE`.

Also update the Content Security Policy in `frontend/index.html`: add the backend origin to `connect-src`. For example:

```html
connect-src 'self' https://YOUR-BACKEND-HOST;
```

Keep any other required directives already present in that policy.

## GitHub push (existing remote)

Create `.gitignore` is already included. From the repository root:

```powershell
git init
git add .
git status
git commit -m "Prepare plagiarism checker for deployment"
git branch -M main
git remote set-url origin https://github.com/ShashankN-2005-dev/Plagarism-Checker.git
git push -u origin main
```

If `origin` does not exist, use `git remote add origin https://github.com/ShashankN-2005-dev/Plagarism-Checker.git` instead of `git remote set-url`.

## Notes

- Virtual environments, caches, editor folders, and `.env` files are excluded by `.gitignore`.
- Keep `requirements.txt`; it is needed to recreate dependencies on the host.
- Do not commit credentials, API keys, or private documents.
- The Flask API keeps report results in process memory, so generated report links are temporary and may be lost when the service restarts or scales to another instance.
