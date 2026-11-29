# KIYT SDK for .NET

## Requirements

.NET 10 SDK with the `dotnet` CLI and a .NET 10 console project.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `Program.cs` and run `dotnet run`. A successful call prints the workspace ID.

```csharp
using KIYT;

using var client = new Client();
Console.WriteLine((await client.Auth.CheckAsync()).WorkspaceId);
```

## Read usage

Use a key with `usage:read`. Save this example as `Program.cs` and run
`dotnet run`. A successful call prints the committed request count.

```csharp
using KIYT;

using var client = new Client();
Console.WriteLine((await client.Usage.GetAsync()).Requests);
```

## Handle errors

```csharp
using KIYT;

try
{
    using var client = new Client();
    Console.WriteLine((await client.Auth.CheckAsync()).WorkspaceId);
}
catch (ApiError error)
{
    if (error.StatusCode == 429 && error.RetryAfter is int delay)
        Console.Error.WriteLine($"Retry in {delay} seconds");
    else
        Console.Error.WriteLine($"KIYT HTTP {error.StatusCode} ({error.Code})");
}
catch (ClientError error)
{
    Console.Error.WriteLine($"KIYT client error: {error.Code}");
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
