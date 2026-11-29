using System.Diagnostics;
using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Text.Unicode;

namespace KIYT;

public sealed record AuthCheck(string KeyId, string WorkspaceId, string Kind, IReadOnlyList<string> Scopes);
public sealed record Usage(string KeyId, long Requests, string AsOf);

public sealed class ClientError(string code) : Exception(code)
{
    public string Code { get; } = code;
}

public sealed class ApiError(int statusCode, string? code, string? requestId, int? retryAfter)
    : Exception($"KIYT API returned HTTP {statusCode}")
{
    public int StatusCode { get; } = statusCode;
    public string? Code { get; } = code;
    public string? RequestId { get; } = requestId;
    public int? RetryAfter { get; } = retryAfter;
}

public sealed class Client : IDisposable
{
    private const string Version = "2026-11-29";
    private const int MaxBody = 1024 * 1024;

    private readonly string key;
    private readonly Uri baseUri;
    private readonly TimeSpan timeout;
    private readonly int maxRetries;
    private readonly CancellationTokenSource lifetime = new();
    private int disposed;

    public AuthResource Auth { get; }
    public UsageResource Usage { get; }

    public Client(string? apiKey = null, string baseUrl = "https://brain-api.kiyt.io",
                  double timeoutSeconds = 15, int maxRetries = 1, bool allowInsecureLoopback = false)
    {
        var resolvedKey = apiKey ?? Environment.GetEnvironmentVariable("KIYT_API_KEY");
        if (string.IsNullOrEmpty(resolvedKey))
            throw new ClientError("missing_api_key");

        if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri) ||
            !Regex.IsMatch(baseUrl, @"\A[!-~]+\z") || baseUrl.IndexOfAny(['\\', '?', '#', '@', '%']) >= 0 ||
            !Regex.IsMatch(baseUrl, @"\Ahttps?://[^/]+/?\z", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant) ||
            !Regex.IsMatch(resolvedKey, @"\A[A-Za-z0-9_.~+/-]+=*\z") ||
            string.IsNullOrEmpty(uri.Host) || uri.Port == 0)
        {
            throw new ClientError("invalid_configuration");
        }
        var loopback = allowInsecureLoopback && uri.Scheme == "http"
            && Regex.IsMatch(baseUrl, @"\Ahttp://127\.0\.0\.1(?::[0-9]+)?/?\z");
        if ((uri.Scheme != "https" && !loopback) || !double.IsFinite(timeoutSeconds) ||
            timeoutSeconds <= 0 || timeoutSeconds > 300 || maxRetries is < 0 or > 3)
        {
            throw new ClientError("invalid_configuration");
        }

        key = resolvedKey;
        baseUri = uri;
        timeout = TimeSpan.FromSeconds(timeoutSeconds);
        this.maxRetries = maxRetries;
        Auth = new AuthResource(this);
        Usage = new UsageResource(this);
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed, 1) != 0)
            return;
        lifetime.Cancel();
        lifetime.Dispose();
    }

    public sealed class AuthResource
    {
        private readonly Client client;
        internal AuthResource(Client client) => this.client = client;

        public async Task<AuthCheck> CheckAsync(CancellationToken cancellationToken = default)
        {
            using var data = await client.GetAsync("/auth/check", cancellationToken).ConfigureAwait(false);
            var value = data.RootElement;
            var keyId = String(value, "keyId");
            var workspaceId = String(value, "workspaceId");
            var kind = String(value, "kind");
            if (!IsUuid(keyId) || !IsUuid(workspaceId) || kind is not ("integration" or "member") ||
                !value.TryGetProperty("scopes", out var scopes) || scopes.ValueKind != JsonValueKind.Array)
            {
                throw new ClientError("invalid_response");
            }
            List<string> parsed = [];
            foreach (var scope in scopes.EnumerateArray())
            {
                if (String(scope) != "usage:read")
                    throw new ClientError("invalid_response");
                parsed.Add("usage:read");
            }
            return new AuthCheck(keyId!, workspaceId!, kind, parsed.AsReadOnly());
        }
    }

    public sealed class UsageResource
    {
        private readonly Client client;
        internal UsageResource(Client client) => this.client = client;

        public async Task<Usage> GetAsync(CancellationToken cancellationToken = default)
        {
            using var data = await client.GetAsync("/usage", cancellationToken).ConfigureAwait(false);
            var value = data.RootElement;
            var keyId = String(value, "keyId");
            var asOf = String(value, "as_of");
            if (!IsUuid(keyId) || asOf is null || !value.TryGetProperty("as_of", out var time) ||
                !time.TryGetDateTimeOffset(out _) || !Regex.IsMatch(asOf, @"T.+(?:Z|[+-][0-9]{2}:[0-9]{2})\z") ||
                !value.TryGetProperty("requests", out var count) || count.ValueKind != JsonValueKind.Number ||
                !count.TryGetInt64(out long requests) || requests < 0)
            {
                throw new ClientError("invalid_response");
            }
            return new Usage(keyId!, requests, asOf);
        }
    }

    private async Task<JsonDocument> GetAsync(string path, CancellationToken cancellationToken)
    {
        var started = Stopwatch.GetTimestamp();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken, lifetime.Token);
        deadline.CancelAfter(timeout);
        try
        {
            for (var attempt = 0; ; attempt++)
            {
                try
                {
                    return await ExchangeAsync(path, deadline.Token).ConfigureAwait(false);
                }
                catch (ApiError error) when (error.StatusCode == 429 && error.RetryAfter.HasValue && attempt < maxRetries)
                {
                    var delay = TimeSpan.FromMilliseconds(
                        Math.Max(error.RetryAfter.Value * 1000, Math.Min(1000, 250 << attempt)) + Random.Shared.Next(100));
                    if (Stopwatch.GetElapsedTime(started) + delay >= timeout)
                        throw;
                    await Task.Delay(delay, deadline.Token).ConfigureAwait(false);
                }
            }
        }
        catch (OperationCanceledException)
        {
            throw new ClientError(cancellationToken.IsCancellationRequested || lifetime.IsCancellationRequested ? "cancelled" : "timeout");
        }
        catch (HttpRequestException)
        {
            throw new ClientError("connection_error");
        }
        catch (IOException)
        {
            throw new ClientError("connection_error");
        }
    }

    private async Task<JsonDocument> ExchangeAsync(string path, CancellationToken cancellation)
    {
        using var http = OpenTransport();
        using var request = new HttpRequestMessage(HttpMethod.Get, new Uri(baseUri, path))
        {
            Version = HttpVersion.Version11,
            VersionPolicy = HttpVersionPolicy.RequestVersionExact,
        };
        request.Headers.ConnectionClose = true;
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", key);
        request.Headers.Add("API-Version", Version);
        request.Headers.Accept.ParseAdd("application/json");
        using var response = await http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellation)
            .ConfigureAwait(false);
        using var stream = await response.Content.ReadAsStreamAsync(cancellation).ConfigureAwait(false);
        using var body = new MemoryStream();
        var buffer = new byte[8192];
        int read;
        while ((read = await stream.ReadAsync(buffer, cancellation).ConfigureAwait(false)) != 0)
        {
            if (body.Length + read > MaxBody)
                throw new ClientError("invalid_response");
            body.Write(buffer, 0, read);
        }
        var contentType = response.Content.Headers.ContentType?.MediaType;
        var bytes = body.GetBuffer().AsMemory(0, (int)body.Length);
        if (response.StatusCode == HttpStatusCode.OK)
        {
            if (!string.Equals(contentType, "application/json", StringComparison.OrdinalIgnoreCase))
                throw new ClientError("invalid_response");
            return Parse(bytes);
        }
        throw Error(response, contentType, bytes);
    }

    private static HttpClient OpenTransport()
    {
        var attempted = 0;
        var handler = new SocketsHttpHandler
        {
            AllowAutoRedirect = false,
            UseProxy = false,
            UseCookies = false,
            // The runtime can retry an HTTP/1.1 request after EOF. One handler per
            // attempt prevents a replay while leaving TLS and HTTP to HttpClient.
            ConnectCallback = (context, cancellation) =>
                Interlocked.Exchange(ref attempted, 1) == 0
                    ? ConnectAsync(context.DnsEndPoint, cancellation)
                    : ValueTask.FromException<Stream>(new HttpRequestException("Connection attempt already used")),
        };
        return new HttpClient(handler) { Timeout = Timeout.InfiniteTimeSpan };
    }

    private static async ValueTask<Stream> ConnectAsync(DnsEndPoint endpoint, CancellationToken cancellation)
    {
        var socket = new Socket(SocketType.Stream, ProtocolType.Tcp) { NoDelay = true };
        try
        {
            await socket.ConnectAsync(endpoint, cancellation).ConfigureAwait(false);
            return new NetworkStream(socket, ownsSocket: true);
        }
        catch
        {
            socket.Dispose();
            throw;
        }
    }

    private ApiError Error(HttpResponseMessage response, string? contentType, ReadOnlyMemory<byte> body)
    {
        string? code = null;
        var requestId = Header(response, "X-Request-ID");
        if (string.Equals(contentType, "application/problem+json", StringComparison.OrdinalIgnoreCase))
        {
            try
            {
                using var problem = Parse(body);
                code = String(problem.RootElement, "error");
                if (!IsUuid(requestId))
                    requestId = String(problem.RootElement, "requestId");
            }
            catch (ClientError)
            {
                // Keep the HTTP status when the response is not valid JSON.
            }
        }
        if (code is null || !Regex.IsMatch(code, @"\A[a-z0-9_]{1,80}\z") || code.Contains(key, StringComparison.Ordinal))
            code = null;
        if (!IsUuid(requestId) || requestId!.Contains(key, StringComparison.Ordinal))
            requestId = null;
        var retry = Header(response, "Retry-After")?.Trim();
        var seconds = retry is not null && Regex.IsMatch(retry, @"\A[0-9]{1,2}\z")
            ? int.Parse(retry, CultureInfo.InvariantCulture) : 0;
        return new ApiError((int)response.StatusCode, code, requestId, seconds is >= 1 and <= 60 ? seconds : null);
    }

    private static JsonDocument Parse(ReadOnlyMemory<byte> body)
    {
        if (!Utf8.IsValid(body.Span))
            throw new ClientError("invalid_response");
        try
        {
            var data = JsonDocument.Parse(body);
            if (data.RootElement.ValueKind == JsonValueKind.Object)
                return data;
            data.Dispose();
        }
        catch (JsonException)
        {
            // The parser exception may reveal response contents.
        }
        throw new ClientError("invalid_response");
    }

    private static string? String(JsonElement data, string property) =>
        data.TryGetProperty(property, out var value) ? String(value) : null;

    private static string? String(JsonElement value)
    {
        try
        {
            return value.ValueKind == JsonValueKind.String ? value.GetString() : null;
        }
        catch (InvalidOperationException)
        {
            throw new ClientError("invalid_response");
        }
    }

    private static bool IsUuid(string? value) => value is not null &&
        Regex.IsMatch(value, @"\A[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\z");

    private static string? Header(HttpResponseMessage response, string name) =>
        response.Headers.TryGetValues(name, out var values) ? values.FirstOrDefault() : null;
}
