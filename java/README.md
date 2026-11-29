# KIYT SDK for Java

## Requirements

JDK 21+ and Maven 3.9+.

## Authentication

Create a key in KIYT Console and set `KIYT_API_KEY` in your server environment
or inject it from a secret manager. Keep it out of source files and logs.

## Check authentication

Save as `src/main/java/Main.java` and run `mvn compile exec:java -Dexec.mainClass=Main`. A successful call prints the workspace ID.

```java
import io.kiyt.Kiyt;

public class Main {
    public static void main(String[] args) {
        try (var client = new Kiyt()) {
            System.out.println(client.auth().check().workspaceId());
        }
    }
}
```

## Read usage

Use a key with `usage:read`. Save this example as `src/main/java/Main.java` and run
`mvn compile exec:java -Dexec.mainClass=Main`. A successful call prints the committed request count.

```java
import io.kiyt.Kiyt;

public class Main {
    public static void main(String[] args) {
        try (var client = new Kiyt()) {
            System.out.println(client.usage().get().requests());
        }
    }
}
```

## Handle errors

```java
import io.kiyt.Kiyt;

public class Main {
    public static void main(String[] args) {
        try (var client = new Kiyt()) {
            System.out.println(client.auth().check().workspaceId());
        } catch (Kiyt.APIError error) {
            if (error.statusCode() == 429 && error.retryAfter() != null) {
                System.err.printf("Retry in %d seconds%n", error.retryAfter());
            } else {
                System.err.printf("KIYT HTTP %d (%s)%n", error.statusCode(), error.code());
            }
        } catch (Kiyt.ClientError error) {
            System.err.printf("KIYT client error: %s%n", error.code());
        }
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
