"""Vectali facade around the standard-library Forge client."""

from contextlib import contextmanager
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Any, BinaryIO, Mapping, Sequence, cast
from urllib.parse import urlparse

from ._contract import LIMITS, FORMATS, IDEMPOTENCY_PATTERN
from ._generated import Client, MissingCredentialsError, ResponseError, Upload
from ._generated._types import UNSET
from ._generated.models import (
    BillingSummary,
    ClientConvertImageBody,
    ClientGetVectorFormatParam as VectorFormat,
    ClientHealthResponse as Health,
    Conversion,
)
from ._version import __version__


class VectaliError(Exception):
    def __init__(self, status: int, details: Any, headers: Mapping[str, str]) -> None:
        self.status = status
        self.details = details
        self.headers = headers
        diagnostics = {key.lower(): value for key, value in headers.items()}
        self.request_id = diagnostics.get("x-vectali-request-id")
        self.retry_after = diagnostics.get("retry-after")
        super().__init__(
            details.get("error", f"Vectali request failed ({status})")
            if isinstance(details, dict)
            else f"Vectali request failed ({status})"
        )


@contextmanager
def _response_errors():
    try:
        yield
    except MissingCredentialsError:
        raise ValueError("A Vectali API token is required") from None
    except ResponseError as error:
        try:
            details = error.json()
        except (ValueError, UnicodeDecodeError):
            details = None
        raise VectaliError(error.status_code, details, dict(error.headers.items())) from error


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
        self._client = Client(
            token=token,
            base_url=base_url,
            timeout=timeout,
            headers={"User-Agent": "vectali-python/" + __version__},
        )

    def health(self) -> Health:
        with _response_errors():
            return self._client.health()

    def get_allowance(self) -> BillingSummary:
        with _response_errors():
            return self._client.get_allowance()

    def convert_image(
        self,
        image: bytes | Path | BinaryIO,
        *,
        filename: str | None = None,
        content_type: str | None = None,
        idempotency_key: str | None = None,
        remove_background: str | None = None,
        remove_checkerboard: bool | None = None,
        enhance: str | None = None,
        palette: str | Sequence[str] | None = None,
        geometric_snap: str | None = None,
        geometry_snap: str | None = None,
        store: bool | None = None,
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
        with _response_errors():
            return self._client.convert_image(
                idempotency_key=idempotency_key,
                body=ClientConvertImageBody(
                    image=Upload(image, safe_name, content_type),
                    remove_background=remove_background if remove_background is not None else UNSET,
                    remove_checkerboard=UNSET if remove_checkerboard is None else str(remove_checkerboard).lower(),
                    enhance=enhance if enhance is not None else UNSET,
                    palette=UNSET if palette is None else palette if isinstance(palette, str) else ",".join(palette),
                    geometric_snap=geometric_snap if geometric_snap is not None else UNSET,
                    geometry_snap=geometry_snap if geometry_snap is not None else UNSET,
                    store=UNSET if store is None else str(store).lower(),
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
        with _response_errors():
            return self._client.get_vector(
                conversion_id=conversion_id, format=vector_format
            ).data
