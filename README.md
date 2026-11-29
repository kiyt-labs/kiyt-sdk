# KIYT SDKs

Official server-side SDKs for the KIYT Brain public API. Each client reads
`KIYT_API_KEY` when no key is supplied and sends `API-Version: 2026-11-29`.

## Packages

The registry releases below are pending. Use the local build and installation
checks in [CONTRIBUTING.md](CONTRIBUTING.md) to evaluate the source now.

| SDK | Install after registry release | Runtime |
| --- | --- | --- |
| Python | `pip install kiyt==1.0.0` | Python 3.10+ |
| TypeScript | `npm install @kiyt/sdk@1.0.0` | Node.js 22.13+ |
| Go | `go get github.com/kiyt-labs/kiyt-sdk/go@v1.0.0` | Go 1.23+ |
| Java | Add `io.kiyt:kiyt-java:1.0.0` to your Maven dependencies | Java 21+ |
| Ruby | `gem install kiyt -v 1.0.0` | Ruby 3.2+ |
| PHP | `composer require kiyt/sdk:1.0.0` | 64-bit PHP 8.3+ with cURL |
| C# | `dotnet add package KIYT --version 1.0.0` | .NET 10 |

For Java, add this dependency to `pom.xml`.

```xml
<dependency>
  <groupId>io.kiyt</groupId>
  <artifactId>kiyt-java</artifactId>
  <version>1.0.0</version>
</dependency>
```

## Usage

Set `KIYT_API_KEY` in your server environment. Use a Gateway that supports
`API-Version: 2026-11-29`.

```python
from kiyt import KIYT

client = KIYT()
identity = client.auth.check()
usage = client.usage.get()
print(identity.workspace_id, usage.requests)
```

The [native cURL example](examples/curl/request.sh) works without an SDK.

```bash
bash examples/curl/request.sh auth-check
bash examples/curl/request.sh usage
```

## API reference

| Operation | HTTP request | Result |
| --- | --- | --- |
| Auth check | `GET /auth/check` | API key identity, workspace, and scopes |
| Usage | `GET /usage` | Latest committed per-key usage rollup, requiring `usage:read` |

See the [public OpenAPI specification](openapi/kiyt.openapi.yaml) for schemas
and errors. TypeScript exposes the usage count as a `bigint`.

## Security

Keep API keys in server-side environment variables or a secret store.
The SDKs verify TLS certificates, block redirects, and retry only HTTP 429
responses with a valid `Retry-After` within the client deadline.
See [SECURITY.md](SECURITY.md) for vulnerability reporting.

## License

These SDKs are licensed under the [Apache License, Version 2.0](LICENSE).
