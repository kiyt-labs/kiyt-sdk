require "json"
require "date"
require "net/http"
require "openssl"
require "time"
require "timeout"
require "uri"

module KIYT
  class ClientError < StandardError
    attr_reader :code

    def initialize(code)
      @code = code
      super(code)
    end
  end

  class APIError < StandardError
    attr_reader :status_code, :code, :request_id, :retry_after

    def initialize(status_code, code, request_id, retry_after)
      @status_code, @code, @request_id, @retry_after = status_code, code, request_id, retry_after
      super("KIYT API returned HTTP #{status_code}")
    end
  end

  AuthCheck = Data.define(:key_id, :workspace_id, :kind, :scopes)
  Usage = Data.define(:key_id, :requests, :as_of)

  class Client
    VERSION = "2026-11-29"
    MAX_BODY = 1024 * 1024
    UUID = /\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/i

    attr_reader :auth, :usage

    def initialize(api_key: ENV["KIYT_API_KEY"], base_url: "https://brain-api.kiyt.io",
                   timeout: 15, max_retries: 1, allow_insecure_loopback: false)
      raise ClientError, "missing_api_key" if api_key.nil? || api_key == ""

      @uri = URI.parse(base_url)
      loopback = allow_insecure_loopback && @uri.scheme == "http" && @uri.host == "127.0.0.1"
      unless api_key.is_a?(String) && api_key.match?(/\A[A-Za-z0-9_.~+\/-]+=*\z/) &&
             base_url.match?(/\A[!-~]+\z/) && !base_url.match?(/[\\?#@%]/) &&
             (@uri.scheme == "https" || loopback) && @uri.host && !@uri.host.empty? &&
             ["", "/"].include?(@uri.path) && @uri.port.between?(1, 65_535) &&
             timeout.is_a?(Numeric) && timeout.finite? && timeout.positive? && timeout <= 300 &&
             max_retries.is_a?(Integer) && max_retries.between?(0, 3)
        raise ClientError, "invalid_configuration"
      end

      @key = api_key.dup.freeze
      @timeout = timeout
      @max_retries = max_retries
      @auth = AuthResource.new(self)
      @usage = UsageResource.new(self)
    rescue URI::InvalidURIError, TypeError
      raise ClientError, "invalid_configuration", cause: nil
    end

    def inspect
      "#<KIYT::Client>"
    end

    def marshal_dump
      raise ClientError, "invalid_configuration"
    end

    class AuthResource
      def initialize(client)
        @client = client
      end

      def check
        data = @client.__send__(:get, "/auth/check")
        key, workspace, kind, scopes = data.values_at("keyId", "workspaceId", "kind", "scopes")
        unless UUID.match?(key) && UUID.match?(workspace) && %w[integration member].include?(kind) &&
               scopes.is_a?(Array) && scopes.all? { |scope| scope == "usage:read" }
          raise ClientError, "invalid_response"
        end
        AuthCheck.new(key, workspace, kind, scopes.freeze)
      rescue TypeError
        raise ClientError, "invalid_response", cause: nil
      end
    end

    class UsageResource
      def initialize(client)
        @client = client
      end

      def get
        data = @client.__send__(:get, "/usage")
        key, requests, as_of = data.values_at("keyId", "requests", "as_of")
        unless UUID.match?(key) && requests.is_a?(Integer) && requests.between?(0, (2**63) - 1) &&
               as_of.is_a?(String) && as_of.match?(/T.+(?:Z|[+-][0-9]{2}:[0-9]{2})\z/)
          raise ClientError, "invalid_response"
        end
        Date.iso8601(as_of[0, 10])
        Time.iso8601(as_of)
        Usage.new(key, requests, as_of)
      rescue ArgumentError, TypeError
        raise ClientError, "invalid_response", cause: nil
      end
    end

    private

    def get(path)
      deadline = now + @timeout
      0.upto(@max_retries) do |attempt|
        response, body = exchange(path, deadline - now)
        status = Integer(response.code)
        content_type = response["content-type"].to_s.split(";", 2).first.to_s.strip.downcase
        if status == 200
          raise ClientError, "invalid_response" unless content_type == "application/json"

          return json_object(body)
        end
        error = api_error(response, status, body, content_type)
        if status == 429 && attempt < @max_retries && error.retry_after
          delay = [error.retry_after, [1.0, 0.25 * (2**attempt)].min].max + rand * 0.1
          if now + delay < deadline
            sleep(delay)
            next
          end
        end
        raise error
      end
    end

    def exchange(path, remaining)
      raise ClientError, "timeout" unless remaining.positive?

      Timeout.timeout(remaining) do
        http = Net::HTTP.new(@uri.hostname, @uri.port, nil)
        http.use_ssl = @uri.scheme == "https"
        http.verify_mode = OpenSSL::SSL::VERIFY_PEER if http.use_ssl?
        http.max_retries = 0
        http.open_timeout = http.read_timeout = http.write_timeout = remaining
        request = Net::HTTP::Get.new(path, {
          "Authorization" => "Bearer #{@key}", "API-Version" => VERSION,
          "Accept" => "application/json", "Accept-Encoding" => "identity"
        })
        body = +"".b
        response = http.start do |connection|
          connection.request(request) do |result|
            result.read_body do |chunk|
              raise ClientError, "invalid_response" if body.bytesize + chunk.bytesize > MAX_BODY

              body << chunk
            end
          end
        end
        [response, body]
      end
    rescue Timeout::Error
      raise ClientError, "timeout", cause: nil
    rescue SystemCallError, IOError, SocketError, OpenSSL::SSL::SSLError, Net::HTTPBadResponse
      raise ClientError, "connection_error", cause: nil
    end

    def json_object(body)
      text = body.force_encoding(Encoding::UTF_8)
      raise ClientError, "invalid_response" unless text.valid_encoding?
      value = JSON.parse(text)
      raise ClientError, "invalid_response" unless value.is_a?(Hash)

      value
    rescue JSON::ParserError, EncodingError
      raise ClientError, "invalid_response", cause: nil
    end

    def api_error(response, status, body, content_type)
      problem = if content_type == "application/problem+json"
                  begin
                    json_object(body)
                  rescue ClientError
                    {}
                  end
                else
                  {}
                end
      code = problem["error"]
      code = nil unless code.is_a?(String) && code.match?(/\A[a-z0-9_]{1,80}\z/) && !code.include?(@key)
      id = response["x-request-id"]
      id = problem["requestId"] unless id.is_a?(String) && UUID.match?(id)
      id = nil unless id.is_a?(String) && UUID.match?(id) && !id.include?(@key)
      retry_value = response["retry-after"].to_s.strip
      retry_after = retry_value.to_i if retry_value.match?(/\A[0-9]{1,2}\z/) && retry_value.to_i.between?(1, 60)
      APIError.new(status, code, id, retry_after)
    end

    def now
      Process.clock_gettime(Process::CLOCK_MONOTONIC)
    end
  end
end
