import KIYT, { APIError, ClientError } from "@kiyt/sdk";

try {
  const client = new KIYT({
    apiKey: process.env.KIYT_TEST_EXPLICIT_KEY || undefined,
    baseUrl: process.env.KIYT_TEST_URL,
    allowInsecureLoopback: process.env.KIYT_TEST_LOOPBACK === "1",
    timeout: Number(process.argv[3]),
    maxRetries: Number(process.argv[4]),
  });
  if (process.argv[2] === "auth") {
    const value = await client.auth.check();
    console.log("OK", value.keyId, value.workspaceId, value.kind, value.scopes.join(",") || "-");
  } else {
    const value = await client.usage.get();
    console.log("OK", value.keyId, value.requests.toString(), value.as_of);
  }
} catch (error) {
  if (error instanceof APIError) {
    console.log("HTTP", error.statusCode, error.code ?? "-", error.requestId ?? "-", error.retryAfter ?? "-");
  } else if (error instanceof ClientError) {
    console.log("CLIENT", error.code);
  } else {
    throw error;
  }
  console.error(error.toString());
}
