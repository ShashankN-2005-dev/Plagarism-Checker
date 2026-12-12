# Frontend: Semantic Plagiarism Checker web page

Plain HTML, CSS and JavaScript (no build step, no libraries, no npm). It needs the **backend** API running.

## Run

```bash
cd frontend
python serve.py          # http://127.0.0.1:3000   (options: --port 8080, --no-browser)
```
`serve.py` uses only Python's standard library. Any static server works too, for example the VS Code
**Live Server** extension (right-click `index.html` > Open with Live Server, port 5500).
Start the backend first (see `../backend/README.md`), otherwise the page shows a "Could not reach the backend" message.

## Files

```
index.html     page structure, strict Content-Security-Policy
css/style.css  purple & white theme (colours are CSS variables at the top) and all animations
js/config.js   API_BASE: where the backend lives (default http://127.0.0.1:5000)
js/app.js      logic: file selection, calling the API, rendering results, tabs, final result
serve.py       optional tiny static server
```

## Pointing the page at a different backend

1. Edit `API_BASE` in `js/config.js`.
2. Add that address to `connect-src` in the `<meta http-equiv="Content-Security-Policy">` tag in `index.html`
   (it currently allows `http://127.0.0.1:*` and `http://localhost:*`).
3. Allow this page's own address on the backend: `python server.py --origin http://your-page-address`.

## Notes

- Text from the user's documents is inserted with DOM methods (`textContent`), never `innerHTML`, so a document
  cannot inject HTML or scripts.
- Animations (gradient hero, floating blobs, scroll reveal, count-up numbers, growing type-breakdown bar, sliding tab
  underline, ring chart, pop-in verdict badge, scroll progress bar, hero particles, 3D tilt, button ripples, confetti) are CSS plus a little JavaScript, and switch off for visitors who
  set "reduce motion" in their operating system.
- The page opens on the landing banner only. "Start checking" swaps it for the upload card, and the results replace the upload card (use "New comparison" to go back), so nothing needs scrolling to find.
- Tabs support arrow-key navigation, and drop zones work with keyboard (Enter or Space).

## Vercel deployment

Deploy this directory as the Vercel project root (Framework Preset: Other; no build command). The frontend requires the Flask API to be deployed separately. After deploying the API, update `js/config.js` and the `connect-src` directive in `index.html` as described in the repository root README.
