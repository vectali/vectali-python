import io
import json
import tempfile
import threading
import unittest
import uuid
from dataclasses import FrozenInstanceError
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from vectali import BillingSummary, Conversion, Health, Vectali, VectaliError, __version__


ID = "123e4567-e89b-42d3-a456-426614174000"
IMAGE = b"\x00\x80\xff"
CONVERSION = {
    "conversion_id": ID,
    "svg": "<svg/>",
    "format": "svg",
    "paths": 1,
    "processing_ms": 2,
    "optimized_bytes": 6,
    "allowance_used_this_call": 1,
    "future_field": {"value": True},
}
FREE_CONVERSIONS = {"limit": 4, "used": 2, "remaining": 2, "future_field": True}
WEB_PRO = {"active": False, "cancelAtPeriodEnd": False, "currentPeriodEnd": None, "status": None}
BILLING = {
    "apiCredits": {"available": 2},
    "apiStarter": {**WEB_PRO, "currentPeriodStart": None, "limit": 0, "used": 0, "remaining": 0},
    "availablePlans": ["api_starter", "future_plan"],
    "customerPortalAvailable": False,
    "freeApiConversions": FREE_CONVERSIONS,
    "freeExports": FREE_CONVERSIONS,
    "mode": "future_mode",
    "webCredits": {"available": 0},
    "webPro": WEB_PRO,
}


class Reply(io.BytesIO):
    def __init__(self, value, content_type="application/json"):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def getcode(self):
        return 200


class ClientTests(unittest.TestCase):
    def test_paths_bytes_streams_and_binary_download(self):
        def send(req, timeout):
            self.assertEqual(req.get_header("User-agent"), "vectali-python/" + __version__)
            self.assertEqual(req.get_header("Authorization"), "Bearer test-only")
            self.assertEqual(timeout, 260)
            if req.full_url.endswith("/vectorize"):
                self.assertEqual(req.get_header("Idempotency-key"), "request-123")
                self.assertIn(b'filename="sticker.webp"', req.data)
                self.assertIn(b"Content-Type: image/webp", req.data)
                self.assertIn(IMAGE, req.data)
                return Reply(CONVERSION)
            self.assertTrue(req.full_url.endswith(f"/files/{ID}/pdf"))
            return Reply(b"%PDF" + IMAGE, "application/pdf")

        client = Vectali("test-only")
        with patch("urllib.request.OpenerDirector.open", side_effect=send) as opener:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "sticker.webp"
                path.write_bytes(IMAGE)
                stream = io.BytesIO(IMAGE)
                for image in (path, IMAGE, stream):
                    kwargs = {} if isinstance(image, Path) else {"filename": "sticker.webp"}
                    result = client.convert_image(image, idempotency_key="request-123", **kwargs)
                    self.assertIs(type(result), Conversion)
                    self.assertEqual(
                        (result.svg, result.conversion_id, result.paths, result.optimized_bytes),
                        ("<svg/>", ID, 1, 6),
                    )
                    self.assertEqual(result.allowance_used_this_call, 1)
                    self.assertFalse(hasattr(result, "future_field"))
                self.assertFalse(stream.closed)
            with self.assertRaises(FrozenInstanceError):
                result.svg = ""
            for options in ({"vector_format": "pdf"}, {"format": "pdf"}):
                self.assertEqual(client.get_vector(result.conversion_id, **options), b"%PDF" + IMAGE)
            self.assertEqual(opener.call_count, 5)

    def test_billing_preserves_future_enum_values(self):
        with patch("urllib.request.OpenerDirector.open", return_value=Reply(BILLING)):
            allowance = Vectali("test-only").get_allowance()
        self.assertIs(type(allowance), BillingSummary)
        self.assertEqual(allowance.free_api_conversions.remaining, 2)
        self.assertEqual(allowance.free_api_conversions.limit, 4)
        self.assertEqual(allowance.mode, "future_mode")
        self.assertEqual(allowance.available_plans, ["api_starter", "future_plan"])

    def test_public_health_and_authenticated_operations(self):
        def send(req, timeout):
            self.assertIsNone(req.get_header("Authorization"))
            self.assertEqual(req.get_header("User-agent"), "vectali-python/" + __version__)
            return Reply({"ok": True})

        with patch("urllib.request.OpenerDirector.open", side_effect=send) as opener:
            for client in (Vectali(), Vectali("test-only")):
                health = client.health()
                self.assertIs(type(health), Health)
                self.assertTrue(health.ok)
            client = Vectali()
            for operation, args in (
                (client.get_allowance, ()),
                (client.convert_image, (b"x",)),
                (client.get_vector, (ID,)),
            ):
                with self.assertRaises(ValueError):
                    operation(*args)
            self.assertEqual(opener.call_count, 2)

    def test_optional_keys_generate_uuid4_and_explicit_keys_are_reused(self):
        keys = []

        def send(req, timeout):
            keys.append(req.get_header("Idempotency-key"))
            return Reply({**CONVERSION, "format": "future_format"})

        client = Vectali("test-only")
        with patch("urllib.request.OpenerDirector.open", side_effect=send):
            self.assertEqual(client.convert_image(b"x").format, "future_format")
            client.convert_image(b"x")
            client.convert_image(b"x", idempotency_key=keys[0])
        self.assertEqual([uuid.UUID(key).version for key in keys], [4, 4, 4])
        self.assertNotEqual(keys[0], keys[1])
        self.assertEqual(keys[0], keys[2])

    def test_errors_do_not_retry_and_keep_diagnostics(self):
        headers = Message()
        headers["Retry-After"] = "20"
        headers["X-Vectali-Request-Id"] = "req-test"
        error = HTTPError(
            "https://api.vectali.com/api/v1/billing", 429, "limited", headers,
            io.BytesIO(b'{"error":"Wait", "code":"rate_limited"}'),
        )
        with patch("urllib.request.OpenerDirector.open", side_effect=error) as opener:
            with self.assertRaises(VectaliError) as raised:
                Vectali("test-only").get_allowance()
        failure = raised.exception
        self.assertEqual((failure.status, failure.retry_after, failure.request_id), (429, "20", "req-test"))
        self.assertEqual(failure.details["code"], "rate_limited")
        self.assertEqual(opener.call_count, 1)

    def test_redirect_is_blocked_by_real_transport(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                calls.append((self.path, self.headers.get("Authorization")))
                self.send_response(302)
                self.send_header("Location", "/trap")
                self.end_headers()

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                client = Vectali("test-only", f"http://127.0.0.1:{server.server_port}")
                with self.assertRaises(VectaliError) as raised:
                    client.get_allowance()
                self.assertEqual(raised.exception.status, 302)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(calls, [("/api/v1/billing", "Bearer test-only")])

    def test_conversion_options_and_response_fields(self):
        from email.parser import BytesParser
        from email.policy import default
        expected = [
            {},
            {"remove_background": "graphic", "enhance": "clean2x", "palette": "#1A2B3C,#FF5500", "geometric_snap": "cad", "store": "false"},
            {"remove_checkerboard": "false", "geometry_snap": "standard", "store": "true", "palette": "#1A2B3C,#FF5500"},
        ]
        def send(req, timeout):
            message = BytesParser(policy=default).parsebytes(
                ("Content-Type: " + req.get_header("Content-type") + "\r\n\r\n").encode() + req.data
            )
            fields = {part.get_param("name", header="content-disposition"): part.get_content().strip()
                      for part in message.iter_parts() if part.get_param("name", header="content-disposition") != "image"}
            self.assertEqual(fields, expected.pop(0))
            return Reply({**CONVERSION, "background_path": "deterministic_solid", "enhance_path": "clean2x", "checkerboard_detected": False, "stored": False})
        with patch("urllib.request.OpenerDirector.open", side_effect=send):
            client = Vectali("test-only")
            result = client.convert_image(b"x")
            self.assertEqual(result.background_path, "deterministic_solid")
            self.assertEqual(result.enhance_path, "clean2x")
            self.assertIs(result.checkerboard_detected, False)
            self.assertIs(result.stored, False)
            client.convert_image(b"x", remove_background="graphic", enhance="clean2x", palette=["#1A2B3C", "#FF5500"], geometric_snap="cad", store=False)
            client.convert_image(b"x", remove_checkerboard=False, geometry_snap="standard", store=True, palette="#1A2B3C,#FF5500")
        self.assertEqual(expected, [])

    def test_validation(self):
        with self.assertRaises(ValueError):
            Vectali("x", "http://unsafe.example")
        with self.assertRaises(ValueError):
            Vectali("x").get_vector("../billing")
        with self.assertRaises(ValueError):
            Vectali("x").convert_image(b"x", idempotency_key="short")


if __name__ == "__main__":
    unittest.main()
