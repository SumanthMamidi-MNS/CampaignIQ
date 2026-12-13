"""Read-only CampaignIQ dashboard server (standard library only).

    python code/dashboard/server.py [--port 8765] [--host 127.0.0.1] [--open] [--output PATH]

Serves code/dashboard/static/ at / and /static/*, and a JSON API under /api/ (see API.md).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard.data import DashboardData  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}


def resolve_static(static_dir: Path, rel: str) -> Path | None:
    """File under static_dir for a URL-relative path, or None (outside the directory, missing, not a file)."""
    if "\x00" in rel:
        return None
    root = static_dir.resolve()
    try:
        target = (root / rel.lstrip("/\\")).resolve()
    except (OSError, ValueError):
        return None
    if not target.is_relative_to(root) or not target.is_file():
        return None
    return target


def make_handler(data: DashboardData, static_dir: Path = STATIC_DIR):
    class Handler(BaseHTTPRequestHandler):
        server_version = "CampaignIQDashboard/1"

        def log_message(self, fmt, *args):  # quiet by default
            pass

        def _send(self, status: int, body: bytes, ctype: str, cache: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, payload, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8", "no-store")

        def _api(self, path: str) -> None:
            if path == "/api/health":
                return self._json(data.health())
            if path == "/api/summary":
                return self._json(data.summary())
            if path == "/api/cases":
                return self._json(data.cases())
            if path == "/api/samples":
                return self._json(data.samples())
            if path.startswith("/api/cases/"):
                case = data.case(path[len("/api/cases/") :])
                if case is None:
                    return self._json({"error": "unknown case_id"}, 404)
                return self._json(case)
            self._json({"error": "not found"}, 404)

        def _static(self, path: str) -> None:
            rel = "index.html" if path == "/" else path[len("/static/") :] if path.startswith("/static/") else None
            target = resolve_static(static_dir, rel) if rel is not None else None
            if target is None:
                return self._send(404, b"Not found", "text/plain; charset=utf-8", "no-store")
            ctype = CONTENT_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send(200, target.read_bytes(), ctype, "no-cache")

        def _dispatch(self) -> None:
            path = unquote(urlsplit(self.path).path)
            if path.startswith("/api/"):
                self._api(path)
            else:
                self._static(path)

        def do_GET(self):  # noqa: N802
            try:
                self._dispatch()
            except Exception as exc:  # noqa: BLE001 - never crash the server on one bad request
                self._json({"error": f"internal error: {type(exc).__name__}"}, 500)

        do_HEAD = do_GET  # noqa: N815

        def _method_not_allowed(self):
            self.send_response(405)
            self.send_header("Allow", "GET, HEAD")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_PUT = do_DELETE = do_PATCH = _method_not_allowed  # noqa: N815

    return Handler


def make_server(data: DashboardData, host: str = "127.0.0.1", port: int = 8765, static_dir: Path = STATIC_DIR) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(data, static_dir))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CampaignIQ read-only dashboard")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--open", action="store_true", help="open the default browser")
    ap.add_argument("--output", default=None, help="output.csv to show (default: repo root output.csv)")
    args = ap.parse_args(argv)

    data = DashboardData(output_path=args.output)
    for src, why in data.missing.items():
        print(f"warning: {src} missing - {why}")
    srv = make_server(data, args.host, args.port)
    url = f"http://{args.host}:{srv.server_address[1]}/"
    print(f"CampaignIQ dashboard: {url}  ({len(data.rows)} cases; Ctrl+C to stop)")
    if args.open:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
