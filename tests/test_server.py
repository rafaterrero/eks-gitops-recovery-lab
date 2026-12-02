import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

from app.server import Handler, response


class DemoTests(unittest.TestCase):
    def test_fault_changes_readiness_only(self):
        self.assertEqual(response("/ready", "good", "test")[0], 200)
        self.assertEqual(response("/ready", "faulty", "test"), (
            503, {"ready": False, "variant": "faulty", "source": "test"}
        ))
        for path in ("/live", "/checkout"):
            self.assertEqual(response(path, "faulty", "test")[0], 200)

    def test_http_status_and_content(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.variant = "faulty"
            server.source = "test"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                with urlopen(base + "/checkout", timeout=3) as reply:
                    self.assertEqual(reply.status, 200)
                    self.assertIn(b"synthetic-order", reply.read())
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + "/ready", timeout=3)
                with error.exception as reply:
                    self.assertEqual(reply.code, 503)
            finally:
                server.shutdown()
                thread.join()

    def test_unknown_route(self):
        self.assertEqual(response("/missing", "good", "test")[0], 404)
