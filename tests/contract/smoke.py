"""Verify both operations from the installed SDK against an isolated DEV Gateway."""

import os
import re
import subprocess
import sys
from urllib.parse import urlsplit


language, *driver = sys.argv[1:]
target = os.environ["KIYT_REAL_DEV_URL"]
url = urlsplit(target)
if url.scheme != "http" or url.hostname != "127.0.0.1" or url.port is None:
    sys.exit("The DEV smoke runner requires an isolated loopback Gateway")
key = os.environ.get("KIYT_DEV_TEST_KEY")
if not key:
    sys.exit("KIYT_DEV_TEST_KEY is required")
env = {
    name: value for name, value in os.environ.items()
    if name not in ("KIYT_DEV_TEST_KEY", "KIYT_API_KEY")
}
env.update(KIYT_API_KEY=key, KIYT_TEST_EXPLICIT_KEY="", KIYT_TEST_LOOPBACK="1", KIYT_TEST_URL=target)
uuid = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
for operation, route, fields in (
    ("auth", "/auth/check", f"{uuid} {uuid} (integration|member) usage:read"),
    ("usage", "/usage", f"{uuid} [0-9]+ [0-9TZ:.-]+"),
):
    result = subprocess.run([*driver, operation, "8", "0"], env=env,
                            capture_output=True, text=True, timeout=12)
    if (result.returncode != 0 or key in result.stdout + result.stderr
            or not re.fullmatch("OK " + fields, result.stdout.strip())):
        sys.exit(f"{language} {route} DEV smoke failed")
    print(f"{language} GET {route} HTTP 200 typed_response=valid")
