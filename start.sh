#!/bin/sh
set -e
python - <<'PY'
import base64, os
b64 = os.environ.get("COOKIES_B64", "").strip()
if b64:
    with open("/tmp/cookies.txt", "wb") as f:
        f.write(base64.b64decode(b64))
PY
exec uvicorn app:app --host 0.0.0.0 --port "${PORT:-8000}"
