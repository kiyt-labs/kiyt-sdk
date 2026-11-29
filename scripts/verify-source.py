"""Validate the contract and check SDK source for private material."""

from pathlib import Path
import re
import subprocess

from openapi_spec_validator import validate
from openapi_spec_validator.readers import read_from_filename


repo = Path(__file__).resolve().parents[1]
spec, _ = read_from_filename(str(repo / "openapi" / "kiyt.openapi.yaml"))
validate(spec)
assert set(spec["paths"]) == {"/auth/check", "/usage"}
assert all(set(path) == {"get"} for path in spec["paths"].values())
assert spec["servers"] == [{"url": "https://brain-api.kiyt.io"}]
assert set(spec["components"]["securitySchemes"]) == {"apiKey"}
assert spec["components"]["schemas"]["Usage"]["properties"]["requests"]["maximum"] == 2**63 - 1

private_material = re.compile(
    rb"kiyt_v1_[0-9a-f]{32}_[A-Za-z0-9_-]{43}"
    rb"|(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{24,}"
    rb"|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"
    rb"|/api/" rb"console/|KIYT_API_KEY_" rb"HMAC_FILE"
)
files = subprocess.check_output(
    ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=repo
).split(b"\x00")
for name in filter(None, files):
    path = repo / name.decode()
    if path.is_symlink() or not path.is_file() or private_material.search(path.read_bytes()):
        raise SystemExit(f"Review private material or unsafe source at {path.relative_to(repo)}")
print(f"Public OpenAPI contract and {sum(bool(name) for name in files)} SDK source files checked")
