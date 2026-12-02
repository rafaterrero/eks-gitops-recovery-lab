from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import subprocess
from urllib.parse import urlsplit


class GitHandler(BaseHTTPRequestHandler):
    def handle_git(self):
        target = urlsplit(self.path)
        allowed = {("GET", "/demo.git/info/refs"), ("POST", "/demo.git/git-upload-pack")}
        if (self.command, target.path) not in allowed:
            self.send_error(404)
            return
        if self.command == "GET" and target.query != "service=git-upload-pack":
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= size <= 1_000_000:
            self.send_error(413)
            return
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": self.server.repo_root,
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": target.path,
            "QUERY_STRING": target.query,
            "REQUEST_METHOD": self.command,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(size),
            "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
        }
        backend = subprocess.run(
            ["git", "http-backend"], input=self.rfile.read(size), capture_output=True,
            env=env, timeout=15, check=False,
        )
        headers, sep, body = backend.stdout.partition(b"\r\n\r\n")
        if backend.returncode or not sep:
            self.send_error(502, "Git backend returned an invalid response")
            return
        fields = [line.decode().split(": ", 1) for line in headers.splitlines()]
        status = next((int(v.split()[0]) for k, v in fields if k.lower() == "status"), 200)
        self.send_response(status)
        for key, value in fields:
            if key.lower() not in {"status", "content-length"}:
                self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = handle_git
    do_POST = handle_git


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), GitHandler) as server:
        server.repo_root = "/git"
        server.serve_forever()
