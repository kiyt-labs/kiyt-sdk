import os
import sys

from kiyt import APIError, ClientError, KIYT


try:
    client = KIYT(
        api_key=os.getenv("KIYT_TEST_EXPLICIT_KEY") or None,
        base_url=os.environ["KIYT_TEST_URL"],
        allow_insecure_loopback=os.getenv("KIYT_TEST_LOOPBACK") == "1",
        timeout=float(sys.argv[2]),
        max_retries=int(sys.argv[3]),
    )
    if sys.argv[1] == "auth":
        result = client.auth.check()
        print("OK", result.key_id, result.workspace_id, result.kind, ",".join(result.scopes) or "-")
    else:
        result = client.usage.get()
        print("OK", result.key_id, result.requests, result.as_of)
except APIError as error:
    print("HTTP", error.status_code, error.code or "-", error.request_id or "-", error.retry_after or "-")
    print(repr(error), file=sys.stderr)
except ClientError as error:
    print("CLIENT", error.code)
    print(repr(error), file=sys.stderr)
