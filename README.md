# KIYT Official SDKs

Server-side clients for the KIYT Brain public API.

## Supported languages

| SDK | Minimum runtime |
| --- | --- |
| [Python](python/README.md) | Python 3.10 |
| [TypeScript](typescript/README.md) | Node.js 22.13.0 |
| [Go](go/README.md) | Go 1.23.0 |
| [Java](java/README.md) | Java 21 |
| [Ruby](ruby/README.md) | Ruby 3.2 |
| [PHP](php/README.md) | 64-bit PHP 8.3 with cURL |
| [.NET](dotnet/README.md) | .NET 10 |

## Quick example

With the Python SDK installed, set `KIYT_API_KEY` in your server environment
and run this example against a Gateway that supports `API-Version: 2026-11-29`.
The SDK sends that header automatically.

```python
from kiyt import KIYT

client = KIYT()
print(client.auth.check().workspace_id)
```

The [cURL example](examples/curl/request.sh) uses API version `1`.

## API reference

| Request | Result |
| --- | --- |
| `GET /auth/check` | Key identity, workspace, and scopes |
| `GET /usage` | Latest committed key usage. Requires `usage:read`. |

The default base URL is `https://brain-api.kiyt.io`. See
[OpenAPI](openapi/kiyt.openapi.yaml) for schemas and error responses.

## Security

Create keys in KIYT Console. Store them in a server-side environment variable or
secret manager. See [SECURITY.md](SECURITY.md) for vulnerability reporting.

## License

[Apache License 2.0](LICENSE)
