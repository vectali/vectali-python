# Vectali Python client

Python 3.10+, standard library only at runtime. OpenAPI-derived routes and limits plus a tested Vectali multipart/binary adapter. This is a Vectali template target; Forge does not currently ship a Python generator.

Clone this repository, run `python -m pip install .` and `python -m unittest discover -s tests`. Package-registry publication is separate.

```python
from pathlib import Path
from vectali import Vectali
client = Vectali(api_key)  # read api_key from your environment
result = client.convert_image(Path("logo.png"))
Path("logo.pdf").write_bytes(client.get_vector(result["conversion_id"], vector_format="pdf"))
```

convert_image accepts bytes, pathlib.Path (inferring filename/type), or a borrowed binary stream. TypedDict Conversion and BillingSummary keep runtime results as plain dictionaries. The package ships py.typed for mypy/Pyright. get_vector accepts vector_format and the legacy format keyword. Limits: 10 MiB, 4 million pixels, 4096 per side. A successful conversion uses one existing API credit; downloads do not. Idempotency keys are optional and default to UUID v4. Supply and reuse the same key AND bytes after uncertain failures. Vectali().health() works without a token and sends no Authorization header. No automatic retries; HTTP failures raise VectaliError with status, details, request_id and retry_after. Default timeout is 260 seconds. Redirects are refused to protect credentials. Keep keys in environment variables, never source control or browser code. [Generation source](https://github.com/vectali/api-tooling).
