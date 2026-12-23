"""Export OpenAPI specification from the live FastAPI application."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import create_app


def main() -> None:
    app = create_app()
    spec = app.openapi()
    output_path = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print(f"Exported OpenAPI spec to {output_path} ({len(spec.get('paths', {}))} paths).")


if __name__ == "__main__":
    main()
