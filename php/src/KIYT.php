<?php

declare(strict_types=1);

namespace KIYT;

final class ClientError extends \RuntimeException
{
    public function __construct(public readonly string $errorCode)
    {
        parent::__construct($errorCode);
    }
}

final class APIError extends \RuntimeException
{
    public function __construct(
        public readonly int $statusCode,
        public readonly ?string $errorCode,
        public readonly ?string $requestId,
        public readonly ?int $retryAfter,
    ) {
        parent::__construct('KIYT API returned HTTP ' . $statusCode);
    }
}

final readonly class AuthCheck
{
    /** @param list<string> $scopes */
    public function __construct(
        public string $keyId,
        public string $workspaceId,
        public string $kind,
        public array $scopes,
    ) {}
}

final readonly class Usage
{
    public function __construct(public string $keyId, public int $requests, public string $asOf) {}
}

final readonly class AuthResource
{
    /** @internal */
    public function __construct(private \Closure $get) {}

    public function check(): AuthCheck
    {
        $data = ($this->get)('/auth/check');
        $key = $data->keyId ?? null;
        $workspace = $data->workspaceId ?? null;
        $kind = $data->kind ?? null;
        $scopes = $data->scopes ?? null;
        if (!Client::isUuid($key) || !Client::isUuid($workspace)
            || !in_array($kind, ['integration', 'member'], true) || !is_array($scopes)) {
            throw new ClientError('invalid_response');
        }
        foreach ($scopes as $scope) {
            if ($scope !== 'usage:read') {
                throw new ClientError('invalid_response');
            }
        }
        return new AuthCheck($key, $workspace, $kind, $scopes);
    }
}

final readonly class UsageResource
{
    /** @internal */
    public function __construct(private \Closure $get) {}

    public function get(): Usage
    {
        $data = ($this->get)('/usage');
        $key = $data->keyId ?? null;
        $requests = $data->requests ?? null;
        $asOf = $data->as_of ?? null;
        if (!Client::isUuid($key) || !is_int($requests) || $requests < 0 || !is_string($asOf)
            || !preg_match('/T.+(?:Z|[+-][0-9]{2}:[0-9]{2})\z/', $asOf)) {
            throw new ClientError('invalid_response');
        }
        try {
            new \DateTimeImmutable($asOf);
        } catch (\Exception) {
            throw new ClientError('invalid_response');
        }
        if (\DateTimeImmutable::getLastErrors() !== false) {
            throw new ClientError('invalid_response');
        }
        return new Usage($key, $requests, $asOf);
    }
}

final class Client
{
    private const VERSION = '2026-11-29';
    private const MAX_BODY = 1024 * 1024;

    public readonly AuthResource $auth;
    public readonly UsageResource $usage;
    private readonly string $key;
    private readonly string $baseUrl;

    public function __construct(
        #[\SensitiveParameter] ?string $apiKey = null,
        #[\SensitiveParameter] string $baseUrl = 'https://brain-api.kiyt.io',
        private readonly float $timeout = 15,
        private readonly int $maxRetries = 1,
        bool $allowInsecureLoopback = false,
    ) {
        $key = $apiKey ?? getenv('KIYT_API_KEY');
        if ($key === false || $key === '') {
            throw new ClientError('missing_api_key');
        }

        $url = parse_url($baseUrl);
        $scheme = $url['scheme'] ?? '';
        $host = $url['host'] ?? '';
        $port = $url['port'] ?? 443;
        $loopback = $allowInsecureLoopback && $scheme === 'http' && $host === '127.0.0.1';
        if (!preg_match('~\A[A-Za-z0-9_.\~+/-]+=*\z~', $key)
            || !preg_match('/\A[!-~]+\z/', $baseUrl) || strpbrk($baseUrl, "\\?#@%") !== false
            || ($scheme !== 'https' && !$loopback) || $host === '' || $port === 0
            || !in_array($url['path'] ?? '', ['', '/'], true)
            || !is_finite($timeout) || $timeout <= 0 || $timeout > 300
            || $maxRetries < 0 || $maxRetries > 3 || PHP_INT_SIZE !== 8) {
            throw new ClientError('invalid_configuration');
        }
        $this->key = $key;
        $this->baseUrl = rtrim($baseUrl, '/');
        $get = $this->get(...);
        $this->auth = new AuthResource($get);
        $this->usage = new UsageResource($get);
    }

    public function __debugInfo(): array
    {
        return [];
    }

    public function __serialize(): array
    {
        throw new ClientError('invalid_configuration');
    }

    /** @internal */
    public static function isUuid(mixed $value): bool
    {
        return is_string($value) && preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/i', $value) === 1;
    }

    private function get(string $path): \stdClass
    {
        $deadline = self::now() + $this->timeout;
        for ($attempt = 0; ; $attempt++) {
            [$status, $headers, $body] = $this->exchange($path, $deadline - self::now());
            $contentType = strtolower(trim(explode(';', $headers['content-type'] ?? '', 2)[0]));
            if ($status === 200) {
                if ($contentType !== 'application/json') {
                    throw new ClientError('invalid_response');
                }
                return self::jsonObject($body);
            }
            $error = $this->apiError($status, $headers, $body, $contentType);
            if ($status === 429 && $attempt < $this->maxRetries && $error->retryAfter !== null) {
                $delay = max($error->retryAfter, min(1, 0.25 * 2 ** $attempt)) + mt_rand(0, 99) / 1000;
                if (self::now() + $delay < $deadline) {
                    usleep((int) ceil($delay * 1_000_000));
                    continue;
                }
            }
            throw $error;
        }
    }

    private function exchange(string $path, float $remaining): array
    {
        if ($remaining <= 0) {
            throw new ClientError('timeout');
        }
        $curl = curl_init($this->baseUrl . $path);
        if ($curl === false) {
            throw new ClientError('connection_error');
        }
        $headers = [];
        $body = '';
        $oversized = false;
        try {
            curl_setopt_array($curl, [
                CURLOPT_HTTPGET => true,
                CURLOPT_FOLLOWLOCATION => false,
                CURLOPT_PROTOCOLS => CURLPROTO_HTTP | CURLPROTO_HTTPS,
                CURLOPT_PROXY => '',
                CURLOPT_SSL_VERIFYPEER => true,
                CURLOPT_SSL_VERIFYHOST => 2,
                CURLOPT_TIMEOUT_MS => max(1, (int) ceil($remaining * 1000)),
                CURLOPT_HTTPHEADER => [
                    'Authorization: Bearer ' . $this->key, 'API-Version: ' . self::VERSION,
                    'Accept: application/json',
                ],
                CURLOPT_HEADERFUNCTION => static function ($handle, string $line) use (&$headers): int {
                    $parts = explode(':', $line, 2);
                    if (count($parts) === 2) {
                        $headers[strtolower($parts[0])] = trim($parts[1]);
                    }
                    return strlen($line);
                },
                CURLOPT_WRITEFUNCTION => static function ($handle, string $chunk) use (&$body, &$oversized): int {
                    if (strlen($body) + strlen($chunk) > self::MAX_BODY) {
                        $oversized = true;
                        return 0;
                    }
                    $body .= $chunk;
                    return strlen($chunk);
                },
            ]);
            if (curl_exec($curl) === false) {
                if ($oversized) {
                    throw new ClientError('invalid_response');
                }
                throw new ClientError(curl_errno($curl) === CURLE_OPERATION_TIMEDOUT ? 'timeout' : 'connection_error');
            }
            return [curl_getinfo($curl, CURLINFO_RESPONSE_CODE), $headers, $body];
        } finally {
            curl_close($curl);
        }
    }

    private static function jsonObject(string $body): \stdClass
    {
        try {
            $value = json_decode($body, false, 128, JSON_THROW_ON_ERROR | JSON_BIGINT_AS_STRING);
        } catch (\JsonException) {
            throw new ClientError('invalid_response');
        }
        if (!$value instanceof \stdClass) {
            throw new ClientError('invalid_response');
        }
        return $value;
    }

    private function apiError(int $status, array $headers, string $body, string $type): APIError
    {
        $problem = null;
        if ($type === 'application/problem+json') {
            try {
                $problem = self::jsonObject($body);
            } catch (ClientError) {
                // Preserve the HTTP status when an upstream sends invalid JSON.
            }
        }
        $code = $problem->error ?? null;
        if (!is_string($code) || !preg_match('/\A[a-z0-9_]{1,80}\z/', $code) || str_contains($code, $this->key)) {
            $code = null;
        }
        $id = $headers['x-request-id'] ?? null;
        if (!self::isUuid($id)) {
            $id = $problem->requestId ?? null;
        }
        if (!self::isUuid($id) || str_contains($id, $this->key)) {
            $id = null;
        }
        $retry = $headers['retry-after'] ?? '';
        $seconds = preg_match('/\A[0-9]{1,2}\z/', $retry) ? (int) $retry : 0;
        return new APIError($status, $code, $id, $seconds >= 1 && $seconds <= 60 ? $seconds : null);
    }

    private static function now(): float
    {
        return hrtime(true) / 1_000_000_000;
    }
}
