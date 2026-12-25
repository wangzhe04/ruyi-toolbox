"""回绝的时候，对方一定要收得到为什么。

请求体没读完就断开，Windows 会重置连接：对方看到的是「连接被中止」，不是我们的回答。
"""
import http.client
import socket
import time
import unittest

from ruyi_asr_stream.engine import SessionManager

from .helpers import FakeBackend, start_server


class Refusals(unittest.TestCase):
    def setUp(self):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.httpd, _thread = start_server(SessionManager(FakeBackend()), self.port)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, path, body, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            c.request("POST", path, body, {"Content-Type": "application/json", **headers})
            r = c.getresponse()
            r.read()
            return r.status, r.getheader("Connection")
        finally:
            c.close()

    def test_every_refusal_arrives(self):
        for path, body, headers, status, times in (("/v1/nowhere", b"{}", {}, 404, 60), ("/health", bytes(300_000), {}, 405, 20), ("/v1/stream/sessions", bytes(200_000), {"Origin": "http://x"}, 403, 20),
                                                   ("/v1/stream/sessions", bytes(9 << 20), {}, 413, 10), ("/v1/audio/transcriptions", bytes(30 << 20), {}, 409, 8)):
            self.assertEqual({self.ask(path, body, **headers) for _ in range(times)}, {(status, "close")}, path)

    def test_a_body_that_never_comes_does_not_delay_the_answer(self):
        with socket.create_connection(("127.0.0.1", self.port), 10) as c:
            began = time.monotonic()
            c.sendall(b"POST /v1/nowhere HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: 500000\r\n\r\n{" % self.port)
            self.assertIn(b" 404 ", c.recv(200))
            self.assertLess(time.monotonic() - began, .4)
            while c.recv(4096):
                pass
            self.assertLess(time.monotonic() - began, 3)


if __name__ == "__main__":
    unittest.main()
