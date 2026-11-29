import io.kiyt.Kiyt;

public class JavaDriver {
    public static void main(String[] args) {
        String explicit = System.getenv("KIYT_TEST_EXPLICIT_KEY");
        try (Kiyt client = new Kiyt(explicit == null || explicit.isEmpty() ? null : explicit,
                System.getenv("KIYT_TEST_URL"), Double.parseDouble(args[1]), Integer.parseInt(args[2]),
                "1".equals(System.getenv("KIYT_TEST_LOOPBACK")))) {
            if ("auth".equals(args[0])) {
                var value = client.auth().check();
                System.out.printf("OK %s %s %s %s%n", value.keyId(), value.workspaceId(),
                    value.kind(), value.scopes().isEmpty() ? "-" : String.join(",", value.scopes()));
            } else {
                var value = client.usage().get();
                System.out.printf("OK %s %d %s%n", value.keyId(), value.requests(), value.asOf());
            }
        } catch (Kiyt.APIError error) {
            System.out.printf("HTTP %d %s %s %s%n", error.statusCode(), fallback(error.code()),
                fallback(error.requestId()), fallback(error.retryAfter()));
            System.err.println(error);
        } catch (Kiyt.ClientError error) {
            System.out.println("CLIENT " + error.code());
            System.err.println(error);
        }
    }

    private static Object fallback(Object value) { return value == null ? "-" : value; }
}
