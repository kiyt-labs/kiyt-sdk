# KIYT SDK for TypeScript

## Requirements

Node.js 22.13.0+ and npm. The examples use an `.mjs` file and run directly in Node.js.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `auth-check.mjs` and run `node auth-check.mjs`. A successful call prints the workspace ID.

```javascript
import KIYT from "@kiyt/sdk";

const client = new KIYT();
console.log((await client.auth.check()).workspaceId);
```

## Read usage

Use a key with `usage:read`. Save this example as `usage.mjs` and run
`node usage.mjs`. A successful call prints the committed request count.

```javascript
import KIYT from "@kiyt/sdk";

const client = new KIYT();
console.log((await client.usage.get()).requests.toString());
```

## Handle errors

```javascript
import KIYT, { APIError, ClientError } from "@kiyt/sdk";

try {
  console.log((await new KIYT().auth.check()).workspaceId);
} catch (error) {
  if (error instanceof APIError) {
    if (error.statusCode === 429 && error.retryAfter !== undefined) {
      console.error(`Retry in ${error.retryAfter} seconds`);
    } else {
      console.error(`KIYT HTTP ${error.statusCode} (${error.code ?? "unknown"})`);
    }
  } else if (error instanceof ClientError) {
    console.error(`KIYT client error: ${error.code}`);
  } else {
    throw error;
  }
}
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
