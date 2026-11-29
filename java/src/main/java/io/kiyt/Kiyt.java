package io.kiyt;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.Strictness;
import okhttp3.OkHttpClient;
import okhttp3.Protocol;
import okhttp3.Request;
import okhttp3.Response;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.net.Proxy;
import java.net.URI;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

public final class Kiyt implements AutoCloseable {
    private static final String VERSION = "2026-11-29";
    private static final int MAX_BODY = 1024 * 1024;
    private static final Pattern UUID = Pattern.compile("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", Pattern.CASE_INSENSITIVE);
    private static final Gson JSON = new GsonBuilder().setStrictness(Strictness.STRICT).create();

    public record AuthCheck(String keyId, String workspaceId, String kind, List<String> scopes) {}
    public record Usage(String keyId, long requests, String asOf) {}

    public static final class ClientError extends RuntimeException {
        private final String code;

        private ClientError(String code) {
            super(code);
            this.code = code;
        }

        public String code() { return code; }
    }

    public static final class APIError extends RuntimeException {
        private final int statusCode;
        private final String code;
        private final String requestId;
        private final Integer retryAfter;

        private APIError(int statusCode, String code, String requestId, Integer retryAfter) {
            super("KIYT API returned HTTP " + statusCode);
            this.statusCode = statusCode;
            this.code = code;
            this.requestId = requestId;
            this.retryAfter = retryAfter;
        }

        public int statusCode() { return statusCode; }
        public String code() { return code; }
        public String requestId() { return requestId; }
        public Integer retryAfter() { return retryAfter; }
    }

    private final String key;
    private final URI base;
    private final long timeoutNanos;
    private final int maxRetries;
    private final OkHttpClient http;
    private final AuthResource auth = new AuthResource();
    private final UsageResource usage = new UsageResource();

    public Kiyt() {
        this(null, "https://brain-api.kiyt.io", 15, 1, false);
    }

    public Kiyt(String apiKey, String baseUrl, double timeoutSeconds, int maxRetries, boolean allowInsecureLoopback) {
        key = apiKey == null ? System.getenv("KIYT_API_KEY") : apiKey;
        if (key == null || key.isEmpty()) {
            throw new ClientError("missing_api_key");
        }
        try {
            base = URI.create(baseUrl);
        } catch (IllegalArgumentException | NullPointerException error) {
            throw new ClientError("invalid_configuration");
        }
        boolean loopback = allowInsecureLoopback && "http".equalsIgnoreCase(base.getScheme())
            && "127.0.0.1".equals(base.getHost());
        if (!key.matches("[A-Za-z0-9_.~+/-]+=*") || !baseUrl.matches("[!-~]+")
            || baseUrl.matches(".*[\\\\?#@%].*") || (!"https".equalsIgnoreCase(base.getScheme()) && !loopback)
            || base.getHost() == null || base.getPort() == 0 || base.getPort() > 65535
            || (!base.getPath().isEmpty() && !base.getPath().equals("/"))
            || !Double.isFinite(timeoutSeconds) || timeoutSeconds <= 0 || timeoutSeconds > 300
            || maxRetries < 0 || maxRetries > 3) {
            throw new ClientError("invalid_configuration");
        }
        this.timeoutNanos = (long) (timeoutSeconds * 1_000_000_000);
        this.maxRetries = maxRetries;
        http = new OkHttpClient.Builder()
            .proxy(Proxy.NO_PROXY)
            .protocols(List.of(Protocol.HTTP_1_1))
            .followRedirects(false)
            .followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .addNetworkInterceptor(chain -> {
                Response response = chain.proceed(chain.request());
                String retry = response.header("Retry-After", "");
                // OkHttp otherwise replays a 503 with a zero delay, even with retries disabled.
                if (response.code() == 503 && !retry.matches("0?[1-9]|[1-5][0-9]|60")) {
                    return response.newBuilder().removeHeader("Retry-After").build();
                }
                return response;
            })
            .connectTimeout(0, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.SECONDS)
            .build();
    }

    public AuthResource auth() { return auth; }
    public UsageResource usage() { return usage; }

    @Override
    public void close() {
        http.dispatcher().cancelAll();
        http.connectionPool().evictAll();
        http.dispatcher().executorService().shutdown();
    }

    public final class AuthResource {
        private AuthResource() {}

        public AuthCheck check() {
            JsonObject data = get("/auth/check");
            String keyId = string(data, "keyId");
            String workspaceId = string(data, "workspaceId");
            String kind = string(data, "kind");
            JsonElement scopes = data.get("scopes");
            if (!uuid(keyId) || !uuid(workspaceId) || !("integration".equals(kind) || "member".equals(kind))
                || scopes == null || !scopes.isJsonArray()) {
                throw new ClientError("invalid_response");
            }
            List<String> values = new ArrayList<>();
            for (JsonElement scope : scopes.getAsJsonArray()) {
                if (!scope.isJsonPrimitive() || !scope.getAsJsonPrimitive().isString()
                    || !"usage:read".equals(scope.getAsString())) {
                    throw new ClientError("invalid_response");
                }
                values.add("usage:read");
            }
            return new AuthCheck(keyId, workspaceId, kind, List.copyOf(values));
        }
    }

    public final class UsageResource {
        private UsageResource() {}

        public Usage get() {
            JsonObject data = Kiyt.this.get("/usage");
            String keyId = string(data, "keyId");
            String asOf = string(data, "as_of");
            JsonElement count = data.get("requests");
            if (!uuid(keyId) || asOf == null || count == null || !count.isJsonPrimitive()
                || !count.getAsJsonPrimitive().isNumber() || !count.getAsString().matches("-?[0-9]{1,19}")) {
                throw new ClientError("invalid_response");
            }
            try {
                long requests = Long.parseLong(count.getAsString());
                OffsetDateTime.parse(asOf);
                if (requests < 0) {
                    throw new ClientError("invalid_response");
                }
                return new Usage(keyId, requests, asOf);
            } catch (NumberFormatException | DateTimeParseException error) {
                throw new ClientError("invalid_response");
            }
        }
    }

    private JsonObject get(String path) {
        long deadline = System.nanoTime() + timeoutNanos;
        for (int attempt = 0; ; attempt++) {
            try {
                return exchange(path, deadline - System.nanoTime());
            } catch (APIError error) {
                if (error.statusCode() != 429 || error.retryAfter() == null || attempt >= maxRetries) {
                    throw error;
                }
                long delay = Math.max(error.retryAfter() * 1000L, Math.min(1000, 250L << attempt))
                    + ThreadLocalRandom.current().nextLong(100);
                if (TimeUnit.MILLISECONDS.toNanos(delay) >= deadline - System.nanoTime()) {
                    throw error;
                }
                try {
                    Thread.sleep(delay);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw new ClientError("cancelled");
                }
            }
        }
    }

    private JsonObject exchange(String path, long remaining) {
        if (remaining <= 0) {
            throw new ClientError("timeout");
        }
        Request request;
        try {
            request = new Request.Builder().url(base.resolve(path).toString())
                .header("Authorization", "Bearer " + key)
                .header("API-Version", VERSION)
                .header("Accept", "application/json")
                .header("Connection", "close")
                .build();
        } catch (IllegalArgumentException error) {
            throw new ClientError("invalid_configuration");
        }
        var call = http.newCall(request);
        call.timeout().timeout(remaining, TimeUnit.NANOSECONDS);
        try (Response response = call.execute()) {
            byte[] body = response.body().byteStream().readNBytes(MAX_BODY + 1);
            if (body.length > MAX_BODY) {
                throw new ClientError("invalid_response");
            }
            String contentType = response.header("Content-Type", "").split(";", 2)[0].trim().toLowerCase(Locale.ROOT);
            if (response.code() == 200) {
                if (!"application/json".equals(contentType)) {
                    throw new ClientError("invalid_response");
                }
                return parse(body);
            }
            throw apiError(response, body, contentType);
        } catch (InterruptedIOException error) {
            throw new ClientError(Thread.currentThread().isInterrupted() ? "cancelled" : "timeout");
        } catch (IOException error) {
            throw new ClientError("connection_error");
        }
    }

    private APIError apiError(Response response, byte[] body, String contentType) {
        JsonObject problem = new JsonObject();
        if ("application/problem+json".equals(contentType)) {
            try {
                problem = parse(body);
            } catch (ClientError ignored) {
                // Keep the HTTP status when an upstream sends invalid JSON.
            }
        }
        String code = string(problem, "error");
        if (code == null || !code.matches("[a-z0-9_]{1,80}") || code.contains(key)) {
            code = null;
        }
        String id = response.header("X-Request-ID");
        if (!uuid(id)) {
            id = string(problem, "requestId");
        }
        if (!uuid(id) || id.contains(key)) {
            id = null;
        }
        String retry = response.header("Retry-After", "").trim();
        int seconds = retry.matches("[0-9]{1,2}") ? Integer.parseInt(retry) : 0;
        return new APIError(response.code(), code, id, seconds >= 1 && seconds <= 60 ? seconds : null);
    }

    private static JsonObject parse(byte[] body) {
        try {
            String text = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(body)).toString();
            JsonElement value = JSON.fromJson(text, JsonElement.class);
            if (value != null && value.isJsonObject()) {
                return value.getAsJsonObject();
            }
        } catch (JsonParseException | CharacterCodingException ignored) {
            // Parsing errors can contain part of the response.
        }
        throw new ClientError("invalid_response");
    }

    private static String string(JsonObject object, String name) {
        JsonElement value = object.get(name);
        return value != null && value.isJsonPrimitive() && value.getAsJsonPrimitive().isString()
            ? value.getAsString() : null;
    }

    private static boolean uuid(String value) { return value != null && UUID.matcher(value).matches(); }
}
