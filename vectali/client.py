"""Vectali's stdlib-only client. Generated route/limit constants accompany this adapter."""
import json
import re
import uuid
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from ._contract import ROUTES, LIMITS, FORMATS, IDEMPOTENCY_PATTERN

class VectaliError(Exception):
    def __init__(self, status, details, headers):
        self.status = status
        self.details = details
        self.request_id = headers.get("X-Vectali-Request-Id")
        self.retry_after = headers.get("Retry-After")
        super().__init__(details.get("error", f"Vectali request failed ({status})") if isinstance(details, dict) else f"Vectali request failed ({status})")

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Vectali:
    """Keep token in VECTALI_API_KEY; never use a server API key in browser code."""
    def __init__(self, token, base_url="https://api.vectali.com", timeout=260):
        if not isinstance(token, str) or not token or "\n" in token or "\r" in token:
            raise ValueError("A Vectali API token is required")
        url = urlparse(base_url)
        local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
        if (url.scheme != "https" and not local) or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
            raise ValueError("base_url must be an HTTPS origin (HTTP allowed on localhost)")
        self._token = token
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._opener = build_opener(_NoRedirect())

    def _request(self, path, data=None, headers=None, binary=False):
        req = Request(self._base + path, data=data, headers={**(headers or {}), "Authorization": "Bearer " + self._token})
        try:
            with self._opener.open(req, timeout=self._timeout) as response:
                body = response.read()
                return body if binary else json.loads(body)
        except HTTPError as error:
            body = error.read()
            try:
                details = json.loads(body)
            except (ValueError, UnicodeDecodeError):
                details = None
            raise VectaliError(error.code, details, error.headers) from None

    def health(self):
        return self._request(ROUTES["health"])

    def get_allowance(self):
        return self._request(ROUTES["getAllowance"])

    def convert_image(self, image, *, idempotency_key, filename="image.png", content_type="application/octet-stream"):
        """Convert bytes. Reuse the same key AND bytes after uncertain network failures. Never auto-retries."""
        if not isinstance(image, bytes) or not 0 < len(image) <= LIMITS["bytes"]:
            raise ValueError("Supply nonempty image bytes within the upload limit")
        if not isinstance(idempotency_key, str) or not re.fullmatch(IDEMPOTENCY_PATTERN, idempotency_key):
            raise ValueError("Supply an 8–128 character Idempotency-Key")
        if not isinstance(content_type, str) or any(c in content_type for c in '\r\n"'):
            raise ValueError("Invalid image content type")
        safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', str(filename))[:255] or "image.png"
        boundary = "vectali-" + uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{safe_name}"\r\nContent-Type: {content_type}\r\n\r\n'.encode() + image + f'\r\n--{boundary}--\r\n'.encode())
        return self._request(ROUTES["convertImage"], data=body, headers={"Content-Type": "multipart/form-data; boundary=" + boundary, "Idempotency-Key": idempotency_key})

    def get_vector(self, conversion_id, format="svg"):
        """Download exact bytes; PDF/EPS/DXF must not be decoded as UTF-8."""
        if not isinstance(conversion_id, str) or not re.fullmatch(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', conversion_id) or format not in FORMATS:
            raise ValueError("Supply a conversion UUID and svg, pdf, eps or dxf")
        return self._request(ROUTES["getVector"].replace("{conversion_id}", conversion_id).replace("{format}", format), binary=True)
