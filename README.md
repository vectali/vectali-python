# Vectali Python client

Python 3.10+, standard library only at runtime. OpenAPI-derived routes and limits plus a tested Vectali multipart/binary adapter. This is a Vectali template target; Forge does not currently ship a Python generator.

Clone this repository, run `python -m pip install .` and `python -m unittest discover -s tests`. Package-registry publication is separate.

```python
import os
from pathlib import Path
from vectali import Vectali
client = Vectali(os.environ["VECTALI_API_KEY"])
print(client.get_allowance())
result = client.convert_image(Path("logo.png").read_bytes(),
    idempotency_key="your-unique-request-uuid", filename="logo.png", content_type="image/png")
Path("logo.svg").write_text(result["svg"], encoding="utf-8")
Path("logo.pdf").write_bytes(client.get_vector(result["conversion_id"], "pdf"))
```

Limits: 10 MiB, 4 million pixels, 4096 per side. A successful conversion uses one existing API credit; downloads do not. Reuse the same key AND bytes after uncertain failures. No automatic retries; HTTP failures raise VectaliError with status, details, request_id and retry_after. Default timeout is 260 seconds. Redirects are refused to protect credentials. Keep keys in environment variables, never source control or browser code. [Generation source](https://github.com/vectali/api-tooling).
