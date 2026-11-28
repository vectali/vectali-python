import io
import json
import unittest
from urllib.error import HTTPError
from vectali import Vectali, VectaliError

class Reply(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *args): self.close()

class FakeOpener:
    def __init__(self, callback): self.callback = callback
    def open(self, req, timeout): return self.callback(req, timeout)

class ClientTests(unittest.TestCase):
    def test_multipart_and_binary(self):
        calls = []
        def send(req, timeout):
            calls.append(req)
            self.assertEqual(req.get_header("Authorization"), "Bearer test-only")
            self.assertEqual(timeout, 260)
            if req.full_url.endswith("/vectorize"):
                self.assertEqual(req.get_header("Idempotency-key"), "request-123")
                self.assertIn(b'\x00\x7f\xff', req.data)
                self.assertIn(b'filename="sticker.png"', req.data)
                return Reply(json.dumps({"conversion_id":"123e4567-e89b-42d3-a456-426614174000", "allowance_used_this_call":1}).encode())
            return Reply(b'%PDF\x00\x80\xff')
        client = Vectali("test-only")
        client._opener = FakeOpener(send)
        result = client.convert_image(b'\x00\x7f\xff', idempotency_key="request-123", filename="sticker.png")
        self.assertEqual(result["allowance_used_this_call"], 1)
        self.assertEqual(client.get_vector(result["conversion_id"], "pdf"), b'%PDF\x00\x80\xff')
        self.assertEqual(len(calls), 2)
    def test_errors_do_not_retry_and_keep_diagnostics(self):
        count = 0
        def send(req, timeout):
            nonlocal count
            count += 1
            raise HTTPError(req.full_url, 429, "limited", {"Retry-After":"20", "X-Vectali-Request-Id":"req-test"}, io.BytesIO(b'{"error":"Wait", "code":"rate_limited"}'))
        client = Vectali("test-only")
        client._opener = FakeOpener(send)
        with self.assertRaises(VectaliError) as raised: client.get_allowance()
        self.assertEqual((raised.exception.status, raised.exception.retry_after, raised.exception.request_id), (429,"20","req-test"))
        self.assertEqual(count,1)
    def test_validation(self):
        with self.assertRaises(ValueError): Vectali("x", "http://unsafe.example")
        with self.assertRaises(ValueError): Vectali("x").get_vector("../billing")
        with self.assertRaises(ValueError): Vectali("x").convert_image(b'x', idempotency_key="short")

if __name__ == '__main__': unittest.main()
