"""Vectali's stdlib-only client. Generated route/limit constants accompany this adapter."""

import json
import re
import uuid
import mimetypes
from pathlib import Path
from typing import Any, BinaryIO, Literal, Mapping, TypedDict, cast
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from ._contract import ROUTES, LIMITS, FORMATS, IDEMPOTENCY_PATTERN, PUBLIC_ROUTES
from ._version import __version__


VectorFormat = Literal["svg", "pdf", "eps", "dxf"]


class _ConversionRequired(TypedDict):
    conversion_id: str
    svg: str
    format: Literal["svg"]
    paths: int
    processing_ms: int
    optimized_bytes: int


class Conversion(_ConversionRequired, total=False):
    allowance_used_this_call: Literal[0, 1]
    reused_result: bool


class Credits(TypedDict):
    available: int


class ApiCredits(Credits, total=False):
    granted: int


class FreeExports(TypedDict):
    limit: Literal[3]
    used: int
    remaining: int


class WebPro(TypedDict):
    active: bool
    status: str | None
    currentPeriodEnd: str | None
    cancelAtPeriodEnd: bool


class _ApiStarterRequired(WebPro):
    limit: int
    used: int
    remaining: int
    currentPeriodStart: str | None


class ApiStarter(_ApiStarterRequired, total=False):
    plan: str | None


class _BillingRequired(TypedDict):
    mode: Literal["test", "live"]
    apiCredits: ApiCredits
    apiStarter: ApiStarter
    webCredits: Credits
    webPro: WebPro
    freeExports: FreeExports
    freeApiConversions: FreeExports
    customerPortalAvailable: bool


class BillingSummary(_BillingRequired, total=False):
    availablePlans: list[str]


class Health(TypedDict):
    ok: Literal[True]


class VectaliError(Exception):
    def __init__(self, status: int, details: Any, headers: Mapping[str, str]) -> None:
        self.status = status
        self.details = details
        diagnostics = {key.lower(): value for key, value in headers.items()}
        self.request_id = diagnostics.get("x-vectali-request-id")
        self.retry_after = diagnostics.get("retry-after")
        super().__init__(
            details.get("error", f"Vectali request failed ({status})")
            if isinstance(details, dict)
            else f"Vectali request failed ({status})"
        )


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


class Vectali:
    """Keep token in VECTALI_API_KEY; never use a server API key in browser code."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str = "https://api.vectali.com",
        timeout: float = 260,
    ) -> None:
        if token is not None and (
            not isinstance(token, str) or "\n" in token or "\r" in token
        ):
            raise ValueError("A Vectali API token is required")
        url = urlparse(base_url)
        local = url.scheme == "http" and url.hostname in (
            "localhost",
            "127.0.0.1",
            "::1",
        )
        if (
            (url.scheme != "https" and not local)
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in ("", "/")
        ):
            raise ValueError(
                "base_url must be an HTTPS origin (HTTP allowed on localhost)"
            )
        self._token = token
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._opener = build_opener(_NoRedirect())

    def _request(
        self,
        path: str,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        binary: bool = False,
    ) -> Any:
        request_headers = {
            k: v
            for k, v in (headers or {}).items()
            if k.lower() not in ("authorization", "user-agent")
        }
        request_headers["User-Agent"] = "vectali-python/" + __version__
        if path not in PUBLIC_ROUTES:
            if not self._token:
                raise ValueError("A Vectali API token is required")
            request_headers["Authorization"] = "Bearer " + self._token
        req = Request(self._base + path, data=data, headers=request_headers)
        try:
            with self._opener.open(req, timeout=self._timeout) as response:
                body = response.read()
                return body if binary else json.loads(body)
        except HTTPError as error:
            try:
                body = error.read()
            finally:
                error.close()
            try:
                details = json.loads(body)
            except (ValueError, UnicodeDecodeError):
                details = None
            raise VectaliError(
                error.code, details, dict(error.headers.items())
            ) from None

    def health(self) -> Health:
        return cast(Health, self._request(ROUTES["health"]))

    def get_allowance(self) -> BillingSummary:
        return cast(BillingSummary, self._request(ROUTES["getAllowance"]))

    def convert_image(
        self,
        image: bytes | Path | BinaryIO,
        *,
        filename: str | None = None,
        content_type: str | None = None,
        idempotency_key: str | None = None,
    ) -> Conversion:
        """Convert bytes, a Path, or a borrowed binary stream. Never auto-retries."""
        if isinstance(image, Path):
            filename = filename or image.name
            with image.open("rb") as stream:
                image = stream.read(LIMITS["bytes"] + 1)
        elif not isinstance(image, bytes):
            filename = filename or Path(str(getattr(image, "name", "image.png"))).name
            image = image.read(LIMITS["bytes"] + 1)
        filename = filename or "image.png"
        content_type = (
            content_type
            or mimetypes.guess_type(filename)[0]
            or "application/octet-stream"
        )
        if not isinstance(image, bytes) or not 0 < len(image) <= LIMITS["bytes"]:
            raise ValueError("Supply nonempty image bytes within the upload limit")
        if idempotency_key is None:
            idempotency_key = str(uuid.uuid4())
        if not isinstance(idempotency_key, str) or not re.fullmatch(
            IDEMPOTENCY_PATTERN, idempotency_key
        ):
            raise ValueError("Supply an 8–128 character Idempotency-Key")
        if not isinstance(content_type, str) or any(c in content_type for c in '\r\n"'):
            raise ValueError("Invalid image content type")
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", str(filename))[:255] or "image.png"
        boundary = "vectali-" + uuid.uuid4().hex
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{safe_name}"\r\nContent-Type: {content_type}\r\n\r\n'.encode()
            + image
            + f"\r\n--{boundary}--\r\n".encode()
        )
        return cast(
            Conversion,
            self._request(
                ROUTES["convertImage"],
                data=body,
                headers={
                    "Content-Type": "multipart/form-data; boundary=" + boundary,
                    "Idempotency-Key": idempotency_key,
                },
            ),
        )

    def get_vector(
        self, conversion_id: str, vector_format: VectorFormat = "svg", **legacy: str
    ) -> bytes:
        """Download exact bytes; PDF/EPS/DXF must not be decoded as UTF-8."""
        if set(legacy) - {"format"}:
            raise TypeError("Unexpected keyword argument")
        if "format" in legacy:
            vector_format = cast(VectorFormat, legacy["format"])
        if (
            not isinstance(conversion_id, str)
            or not re.fullmatch(
                r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
                conversion_id,
            )
            or vector_format not in FORMATS
        ):
            raise ValueError("Supply a conversion UUID and svg, pdf, eps or dxf")
        return cast(
            bytes,
            self._request(
                ROUTES["getVector"]
                .replace("{conversion_id}", conversion_id)
                .replace("{format}", vector_format),
                binary=True,
            ),
        )
