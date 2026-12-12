"""Tiny static file server for the front end (Python standard library only).

Run:  python serve.py            -> http://127.0.0.1:3000
      python serve.py --port 8080

You can also use any other static server, e.g. the VS Code "Live Server" extension (port 5500).
The backend must be running separately (see ../backend). Press Ctrl+C to stop.
"""
import argparse
import functools
import http.server
import threading
import webbrowser
from pathlib import Path


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")      # always load the latest files while developing
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description="Serve the plagiarism checker front end")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    handler = functools.partial(NoCacheHandler, directory=str(Path(__file__).resolve().parent))
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"Front end running at {url}  (press Ctrl+C to stop)")
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
