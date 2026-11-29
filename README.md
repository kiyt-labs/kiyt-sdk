# KIYT SDKs

Official server-side clients for the KIYT Brain public API.

## SDKs

| Language | Source | Runtime |
| --- | --- | --- |
| Python | [python](python/) | Python 3.10+ |
| TypeScript | [typescript](typescript/) | Node.js 22.13+ |
| Go | [go](go/) | Go 1.23+ |
| Java | [java](java/) | Java 21+ |
| Ruby | [ruby](ruby/) | Ruby 3.2+ |
| PHP | [php](php/) | 64-bit PHP 8.3+ with cURL |
| C# | [dotnet](dotnet/) | .NET 10 |

## Build from source

```bash
git clone https://github.com/kiyt-labs/kiyt-sdk.git
cd kiyt-sdk
bash scripts/test-package.sh python
```

The script builds and installs the SDK in a temporary project, then runs its
contract tests locally. See [CONTRIBUTING.md](CONTRIBUTING.md) for all seven languages.

## Quick start

From the checkout, run the native cURL example with `KIYT_API_KEY` set in your
environment. Use a key with `usage:read` to call `/usage`.

```bash
bash examples/curl/request.sh auth-check
bash examples/curl/request.sh usage
```

## API reference

| Request | Result |
| --- | --- |
| `GET /auth/check` | Key identity, workspace, and scopes |
| `GET /usage` | Latest committed key usage. Requires `usage:read`. |

The cURL example calls `https://brain-api.kiyt.io` with `API-Version: 1`.
The SDKs require a Gateway that accepts `API-Version: 2026-11-29`.
See [OpenAPI](openapi/kiyt.openapi.yaml) for schemas and errors.

## Security and license

Keep API keys on the server in environment variables or a secret store.
See [SECURITY.md](SECURITY.md) for vulnerability reporting.

[Apache License 2.0](LICENSE)
