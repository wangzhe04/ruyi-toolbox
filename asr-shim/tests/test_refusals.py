"""回绝的时候，对方一定要收得到为什么。

请求体没读完就断开，Windows 会重置连接：对方看到的是「连接被中止」。修前 30 MB 的录音有一半的次数是这样，两个字节的也偶尔会。
"""
import http.client
import socket
import time
import unittest

from .test_server import ServerFixture


class Refusals(unittest.TestCase):
    JSON = {"Content-Type": "application/json"}

    def ask(self, s, path, body, headers):
        c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=20)
        try:
            c.request("POST", path, body, headers)
            r = c.getresponse()
            r.read()
            return r.status, r.getheader("Connection")
        finally:
            c.close()

    def test_every_refusal_arrives(self):
        big = {"Content-Type": "multipart/form-data; boundary=x"}
        with ServerFixture() as s:
            for path, body, headers, status, times in (("/v1/chat/completions", b"{}", self.JSON, 404, 60), ("/health", bytes(300_000), self.JSON, 405, 20),
                                                       ("/v1/audio/transcriptions", bytes(200_000), {**self.JSON, "Origin": "http://x"}, 403, 20), ("/v1/audio/transcriptions", bytes(30 << 20), big, 413, 8),
                                                       ("/v1/audio/transcriptions", bytes(200_000), self.JSON, 400, 20), ("/v1/unload", bytes(100_000), self.JSON, 413, 20)):
                self.assertEqual({self.ask(s, path, body, headers) for _ in range(times)}, {(status, "close")}, path)

    def test_a_body_that_never_comes_does_not_delay_the_answer(self):
        with ServerFixture() as s, socket.create_connection(("127.0.0.1", s.port), 10) as c:
            began = time.monotonic()
            c.sendall(b"POST /v1/nowhere HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: 500000\r\n\r\n{" % s.port)
            self.assertIn(b" 404 ", c.recv(200))
            self.assertLess(time.monotonic() - began, .4)
            while c.recv(4096):   # 等一小会儿没有动静，就断开
                pass
            self.assertLess(time.monotonic() - began, 3)

    def test_the_connection_stays_open_after_a_body_that_was_read(self):
        with ServerFixture() as s:
            c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
            for _ in range(2):
                c.request("POST", "/v1/unload", b"{}", self.JSON)
                r = c.getresponse()
                r.read()
                self.assertEqual((r.status, r.getheader("Connection")), (200, None))
            c.close()


if __name__ == "__main__":
    unittest.main()
