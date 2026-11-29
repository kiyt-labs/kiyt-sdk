require "kiyt"

begin
  explicit = ENV["KIYT_TEST_EXPLICIT_KEY"]
  client = KIYT::Client.new(
    api_key: explicit.nil? || explicit.empty? ? ENV["KIYT_API_KEY"] : explicit,
    base_url: ENV.fetch("KIYT_TEST_URL"), timeout: Float(ARGV[1]), max_retries: Integer(ARGV[2]),
    allow_insecure_loopback: ENV["KIYT_TEST_LOOPBACK"] == "1"
  )
  if ARGV[0] == "auth"
    value = client.auth.check
    puts ["OK", value.key_id, value.workspace_id, value.kind, value.scopes.empty? ? "-" : value.scopes.join(",")].join(" ")
  else
    value = client.usage.get
    puts ["OK", value.key_id, value.requests, value.as_of].join(" ")
  end
rescue KIYT::APIError => error
  puts ["HTTP", error.status_code, error.code || "-", error.request_id || "-", error.retry_after || "-"].join(" ")
  warn error.inspect
rescue KIYT::ClientError => error
  puts "CLIENT #{error.code}"
  warn error.inspect
end
