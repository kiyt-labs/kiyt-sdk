<?php

declare(strict_types=1);

require __DIR__ . '/vendor/autoload.php';

try {
    $client = new KIYT\Client(
        apiKey: getenv('KIYT_TEST_EXPLICIT_KEY') ?: null,
        baseUrl: getenv('KIYT_TEST_URL'),
        timeout: (float) $argv[2],
        maxRetries: (int) $argv[3],
        allowInsecureLoopback: getenv('KIYT_TEST_LOOPBACK') === '1',
    );
    if ($argv[1] === 'auth') {
        $value = $client->auth->check();
        printf("OK %s %s %s %s\n", $value->keyId, $value->workspaceId, $value->kind,
            $value->scopes ? implode(',', $value->scopes) : '-');
    } else {
        $value = $client->usage->get();
        printf("OK %s %d %s\n", $value->keyId, $value->requests, $value->asOf);
    }
} catch (KIYT\APIError $error) {
    printf("HTTP %d %s %s %s\n", $error->statusCode, $error->errorCode ?? '-', $error->requestId ?? '-',
        $error->retryAfter ?? '-');
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
} catch (KIYT\ClientError $error) {
    printf("CLIENT %s\n", $error->errorCode);
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
}
