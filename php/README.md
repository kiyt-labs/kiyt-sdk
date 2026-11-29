# KIYT SDK for PHP

## Requirements

64-bit PHP 8.3+ with the cURL extension and Composer 2.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `auth-check.php` and run `php auth-check.php`. A successful call prints the workspace ID.

```php
<?php
require __DIR__ . '/vendor/autoload.php';

$client = new KIYT\Client();
echo $client->auth->check()->workspaceId, PHP_EOL;
```

## Read usage

Use a key with `usage:read`. Save this example as `usage.php` and run
`php usage.php`. A successful call prints the committed request count.

```php
<?php
require __DIR__ . '/vendor/autoload.php';

$client = new KIYT\Client();
echo $client->usage->get()->requests, PHP_EOL;
```

## Handle errors

```php
<?php
require __DIR__ . '/vendor/autoload.php';

try {
    echo (new KIYT\Client())->auth->check()->workspaceId, PHP_EOL;
} catch (KIYT\APIError $error) {
    $message = $error->statusCode === 429 && $error->retryAfter !== null
        ? "Retry in {$error->retryAfter} seconds"
        : "KIYT HTTP {$error->statusCode} ({$error->errorCode})";
    fwrite(STDERR, $message . PHP_EOL);
} catch (KIYT\ClientError $error) {
    fwrite(STDERR, "KIYT client error: {$error->errorCode}" . PHP_EOL);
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
