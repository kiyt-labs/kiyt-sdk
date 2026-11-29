# KIYT SDK for Ruby

## Requirements

Ruby 3.2+ and RubyGems (`gem`).

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `auth_check.rb` and run `ruby auth_check.rb`. A successful call prints the workspace ID.

```ruby
require "kiyt"

client = KIYT::Client.new
puts client.auth.check.workspace_id
```

## Read usage

Use a key with `usage:read`. Save this example as `usage.rb` and run
`ruby usage.rb`. A successful call prints the committed request count.

```ruby
require "kiyt"

client = KIYT::Client.new
puts client.usage.get.requests
```

## Handle errors

```ruby
require "kiyt"

begin
  puts KIYT::Client.new.auth.check.workspace_id
rescue KIYT::APIError => error
  if error.status_code == 429 && error.retry_after
    warn "Retry in #{error.retry_after} seconds"
  else
    warn "KIYT HTTP #{error.status_code} (#{error.code})"
  end
rescue KIYT::ClientError => error
  warn "KIYT client error: #{error.code}"
end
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
