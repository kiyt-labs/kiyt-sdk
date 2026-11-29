# KIYT SDK for Go

## Requirements

Go 1.23.0+ with the standard `go` command and a Go module.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `main.go` and run `go run .`. A successful call prints the workspace ID.

```go
package main

import (
	"context"
	"fmt"
	"log"

	kiyt "github.com/kiyt-labs/kiyt-sdk/go"
)

func main() {
	client, err := kiyt.New(kiyt.Options{})
	if err != nil {
		log.Fatal(err)
	}
	value, err := client.Auth.Check(context.Background())
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(value.WorkspaceID)
}
```

## Read usage

Use a key with `usage:read`. Save this example as `main.go` and run
`go run .`. A successful call prints the committed request count.

```go
package main

import (
	"context"
	"fmt"
	"log"

	kiyt "github.com/kiyt-labs/kiyt-sdk/go"
)

func main() {
	client, err := kiyt.New(kiyt.Options{})
	if err != nil {
		log.Fatal(err)
	}
	value, err := client.Usage.Get(context.Background())
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(value.Requests)
}
```

## Handle errors

```go
package main

import (
	"context"
	"errors"
	"log"

	kiyt "github.com/kiyt-labs/kiyt-sdk/go"
)

func main() {
	client, err := kiyt.New(kiyt.Options{})
	if err != nil {
		log.Fatal(err)
	}
	_, err = client.Auth.Check(context.Background())
	if err == nil {
		return
	}
	var api *kiyt.APIError
	var transport *kiyt.ClientError
	switch {
	case errors.As(err, &api):
		if api.StatusCode == 429 && api.RetryAfter > 0 {
			log.Printf("Retry in %d seconds", api.RetryAfter)
		} else {
			log.Printf("KIYT HTTP %d (%s)", api.StatusCode, api.Code)
		}
	case errors.As(err, &transport):
		log.Printf("KIYT client error: %s", transport.Code)
	default:
		log.Fatal(err)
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
