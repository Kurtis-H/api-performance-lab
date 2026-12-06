"""Write the API's OpenAPI spec as JSON, without starting the server.

    python scripts/export_openapi.py openapi.json

CI writes it for a pull request and for its base, and oasdiff fails the build
on a breaking change: a removed endpoint, field or enum value, a field made
required, a type changed. Clients already on phones can't be updated with the
API, so the spec has to stay compatible (docs/compatibility.md).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else "openapi.json"
    spec = create_app(Settings.from_env()).openapi()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"wrote {out}: {len(spec.get('paths', {}))} paths")
    return 0


if __name__ == "__main__":
    sys.exit(main())
