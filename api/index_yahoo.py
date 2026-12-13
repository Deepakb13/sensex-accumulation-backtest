"""Vercel serverless entry point for the accumulation strategy backtest.

GET /              -> the single page app
GET /api/run?index=sensex&years=20 -> JSON result

The handler decides by query string rather than by path, so it behaves the same
whether Vercel rewrites /api/run to this function or calls it directly.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import backtest  # noqa: E402  (local module next to this file)

INDEX_HTML = (HERE / "index.html").read_text(encoding="utf-8")


class handler(BaseHTTPRequestHandler):
    def _send(self, status, body, content_type):
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if "years" in query or "index" in query:
            self._run(query)
        else:
            self._send(200, INDEX_HTML, "text/html; charset=utf-8")

    def _run(self, query):
        index = (query.get("index", ["sensex"])[0] or "sensex").lower()
        try:
            years = int(query.get("years", ["20"])[0])
        except ValueError:
            years = 20
        if index not in backtest.INDICES:
            self._send(400, json.dumps({"error": "unknown index"}), "application/json")
            return
        if years not in backtest.WINDOWS:
            self._send(400, json.dumps({"error": "unknown window"}), "application/json")
            return
        try:
            result = backtest.run(index, years)
        except Exception as exc:  # keep the UI informative rather than blank
            self._send(500, json.dumps({"error": str(exc)}), "application/json")
            return
        self._send(200, json.dumps(result), "application/json")

    def do_POST(self):
        # Vercel probes and prefetches may issue POSTs; answer them harmlessly.
        self.do_GET()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = 8000
    print("Serving on http://localhost:%d" % port)
    HTTPServer(("127.0.0.1", port), handler).serve_forever()

