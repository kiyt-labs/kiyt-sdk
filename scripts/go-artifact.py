"""Create a Go module proxy artifact for local package verification."""

import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile


repo, proxy = (Path(value) for value in sys.argv[1:3])
module, version = sys.argv[3:5]
output = proxy / module / "@v"
output.mkdir(parents=True, exist_ok=True)
files = ("go.mod", "client.go", "README.md", "LICENSE")

(output / f"{version}.mod").write_bytes((repo / "go" / "go.mod").read_bytes())
(output / f"{version}.info").write_text(
    json.dumps({"Version": version, "Time": "2026-11-29T00:00:00Z"}), encoding="utf-8"
)
(output / "list").write_text(version + "\n", encoding="utf-8")
with ZipFile(output / f"{version}.zip", "w", compression=ZIP_DEFLATED) as archive:
    for name in files:
        source = repo / name if name == "LICENSE" else repo / "go" / name
        archive.write(source, f"{module}@{version}/{name}")
