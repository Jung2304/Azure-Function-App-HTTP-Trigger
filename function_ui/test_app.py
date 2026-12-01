import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from function_ui.app import AppConfig, call_function


class UpstreamHandler(BaseHTTPRequestHandler):
    received = {}

    def do_GET(self):
        type(self).received = {"method": "GET", "path": self.path}
        self._reply("Hello, Tester!")

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        type(self).received = {
            "method": "POST",
            "key": self.headers.get("x-functions-key"),
            "body": json.loads(self.rfile.read(length)),
        }
        self._reply("Hello, Tester! You are 21 years old!")

    def _reply(self, body):
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        pass


class CallFunctionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), UpstreamHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        base_url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.config = AppConfig(
            get_url=f"{base_url}/httpget?existing=value",
            post_url=f"{base_url}/httppost",
            post_key="test-key",
            timeout_seconds=2,
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_get_adds_name_to_configured_url(self):
        result = call_function(self.config, "GET", "Jung Nguyen")

        self.assertEqual(result["status"], 200)
        self.assertEqual(UpstreamHandler.received["method"], "GET")
        self.assertEqual(
            UpstreamHandler.received["path"],
            "/httpget?existing=value&name=Jung Nguyen",
        )

    def test_post_sends_json_and_key_in_header(self):
        result = call_function(self.config, "POST", "Jung Nguyen", 21)

        self.assertEqual(result["status"], 200)
        self.assertEqual(UpstreamHandler.received["method"], "POST")
        self.assertEqual(UpstreamHandler.received["key"], "test-key")
        self.assertEqual(
            UpstreamHandler.received["body"],
            {"name": "Jung Nguyen", "age": 21},
        )


if __name__ == "__main__":
    unittest.main()
