"""Write the API's OpenAPI schema for frontend type generation, without opening the database."""

import json
import sys
from pathlib import Path

from tendergraph.main import create_app

out = Path(sys.argv[1] if len(sys.argv) > 1 else "../frontend/openapi.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(create_app().openapi(), indent=2))
print(f"Wrote {out}")
