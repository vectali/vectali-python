<a href="https://vectali.com">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vectali/.github/main/assets/vectali-logo-dark.svg#gh-dark-mode-only">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/vectali/.github/main/assets/vectali-logo-light.svg#gh-light-mode-only">
    <img alt="Vectali" width="240" src="https://raw.githubusercontent.com/vectali/.github/main/assets/vectali-logo-light.svg">
  </picture>
</a>

# Vectali Python SDK

Official zero-dependency Python client for converting raster artwork to clean SVG, PDF, EPS, and DXF vectors. Requires Python 3.10+ (standard library only, ships `py.typed` for mypy and Pyright).

[Documentation](https://vectali.com/docs/) · [Code Examples](https://vectali.com/docs/code-examples/) · [API Keys](https://app.vectali.com/api) · [Pricing](https://vectali.com/pricing/#api)

## Install

```bash
pip install vectali
```

## Quickstart

```python
import os
from pathlib import Path
from vectali import Vectali

client = Vectali(os.environ["VECTALI_API_KEY"])
result = client.convert_image(Path("logo.png"))
allowance = client.get_allowance()

Path("logo.svg").write_text(result.svg, encoding="utf-8")
Path("logo.pdf").write_bytes(client.get_vector(result.conversion_id, "pdf"))
print(allowance.free_api_conversions.remaining)
```

## Key Methods

| Method | Description |
| --- | --- |
| `client.convert_image(image, ...)` | Accepts `pathlib.Path` (infers filename and MIME type), `bytes`, or a borrowed binary stream. Returns a frozen `Conversion` dataclass. |
| `client.get_vector(conversion_id, vector_format="pdf")` | Downloads `"svg"`, `"pdf"`, `"eps"`, or `"dxf"` as raw `bytes`. Free after conversion. |
| `client.get_allowance()` | Returns a frozen `BillingSummary` dataclass with monthly allowance, granted credits, and `free_api_conversions`. |
| `Vectali().health()` | Public health check; works without an API key and sends no `Authorization` header. |

- `VectaliError` exposes `status`, `details`, `request_id`, and `retry_after`.
- Borrowed binary streams passed to `convert_image` are never closed by the SDK.

## Pricing

Every verified account includes **3 free lifetime hosted trial conversions**. No credit card required.

[Monthly API plans](https://vectali.com/pricing/#api) range from **$19/month for 500 conversions** (about $0.038 per image) to **$1,199/month for 100,000 conversions** (about $0.012 per image). These rates assume you use the full monthly allowance. The REST API, SDKs, CLI, and MCP share one allowance.

One credit covers one successful new conversion. Failed conversions use no credits. Stored conversions include **SVG, PDF, EPS, and DXF** downloads. With `store=false`, you get the SVG immediately and cannot download any format later.

## Image limits

The hosted API and remote MCP accept PNG, JPG, GIF, BMP, and WebP files up to **10 MiB**, **36 MP**, and **8,192 px per side**. If an image exceeds **4 MP** or **4,096 px per side**, the service automatically resizes it to fit both limits before tracing.

## Requests and retries

- **Idempotent retries:** Every conversion accepts an `Idempotency-Key` (auto-generated UUID v4 if omitted). For stored conversions, retry with the same key, image bytes, and cleanup options to recover the result without using another credit.
- **No automatic retries:** Failed requests raise a structured error with HTTP status, `X-Vectali-Request-Id`, and `Retry-After`.
- **Server-side only:** Keep `VECTALI_API_KEY` in server environment variables, never in browser code, prompts, or Git.
- **Safe transport defaults:** 260-second timeout, redirects disabled, and cookies ignored.

---

Apache-2.0 · Source & tests in [vectali/api-tooling](https://github.com/vectali/api-tooling) (`v0.5.0`).
