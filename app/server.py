import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def response(path, variant, source):
    routes = {
        "/live": (200, {"live": True}),
        "/ready": (200 if variant == "good" else 503, {"ready": variant == "good"}),
        "/checkout": (200, {"accepted": True, "order": "synthetic-order"}),
    }
    status, payload = routes.get(path, (404, {"error": "unknown route"}))
    return status, {**payload, "variant": variant, "source": source}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, payload = response(self.path, self.server.variant, self.server.source)
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        # The synthetic lab needs status evidence, not request or client logs.
        pass


def main():
    variant = os.environ.get("RELEASE_VARIANT", "good")
    if variant not in {"good", "faulty"}:
        raise SystemExit("Invalid release variant")
    with ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
        server.variant = variant
        server.source = os.environ.get("RELEASE_SOURCE", "local")
        server.serve_forever()


if __name__ == "__main__":
    main()
