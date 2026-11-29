# KIYT SDK for Python

## Requirements

Python 3.10+ and pip.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `auth_check.py` and run `python auth_check.py`. A successful call prints the workspace ID.

```python
from kiyt import KIYT

client = KIYT()
print(client.auth.check().workspace_id)
```

## Read usage

Use a key with `usage:read`. Save this example as `usage.py` and run
`python usage.py`. A successful call prints the committed request count.

```python
from kiyt import KIYT

client = KIYT()
print(client.usage.get().requests)
```

## Handle errors

```python
from kiyt import APIError, ClientError, KIYT

try:
    print(KIYT().auth.check().workspace_id)
except APIError as error:
    if error.status_code == 429 and error.retry_after is not None:
        print(f"Retry in {error.retry_after} seconds")
    else:
        print(f"KIYT HTTP {error.status_code} ({error.code})")
except ClientError as error:
    print(f"KIYT client error: {error.code}")
```

- `401` — Verify the key and check whether it has expired or been revoked.
- `403` — Verify the key has the scope required by the endpoint.
- `400 unsupported_api_version` — Check that the Gateway supports this SDK's API version.
- `429` — Respect the retry delay when provided.
- Client error — Check the key environment setting, HTTPS connectivity, or request timeout.

## Compatibility

SDK package version `1.0.0` sends `API-Version: 2026-11-29` automatically.
It targets `https://brain-api.kiyt.io` by default and uses unprefixed routes
such as `/auth/check`. Use a Gateway with this API version enabled.
