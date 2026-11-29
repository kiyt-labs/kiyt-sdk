import { request as httpRequest, type IncomingHttpHeaders } from "node:http";
import { request as httpsRequest } from "node:https";
import { performance } from "node:perf_hooks";
import { setTimeout as sleep } from "node:timers/promises";

const VERSION = "2026-11-29";
const MAX_BODY = 1024 * 1024;
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export interface Options {
  apiKey?: string;
  baseUrl?: string;
  timeout?: number;
  maxRetries?: number;
  allowInsecureLoopback?: boolean;
}

export interface AuthCheck {
  keyId: string;
  workspaceId: string;
  kind: "integration" | "member";
  scopes: readonly "usage:read"[];
}

export interface Usage {
  keyId: string;
  requests: bigint;
  as_of: string;
}

export class ClientError extends Error {
  constructor(readonly code: string) {
    super(code);
    this.name = "KIYTClientError";
  }
}

export class APIError extends Error {
  constructor(readonly statusCode: number, readonly code?: string,
              readonly requestId?: string, readonly retryAfter?: number) {
    super("KIYT API returned HTTP " + statusCode);
    this.name = "KIYTAPIError";
  }
}

type Wire = { status: number; headers: IncomingHttpHeaders; body: Buffer };

function uuid(value: unknown): value is string {
  return typeof value === "string" && UUID.test(value);
}

function timestamp(value: unknown): value is string {
  if (typeof value !== "string" ||
      !/^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})$/.test(value) ||
      !Number.isFinite(Date.parse(value))) {
    return false;
  }
  const day = value.slice(0, 10);
  const midnight = new Date(day + "T00:00:00Z");
  return midnight.toISOString().slice(0, 10) === day;
}

function parse(body: Buffer): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(body),
      (key: string, value: unknown, context?: { source: string }): unknown => {
        if (key === "requests" && typeof value === "number" && context &&
            /^-?[0-9]{1,19}$/.test(context.source)) {
          return BigInt(context.source);
        }
        return value;
      },
    );
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      return value as Record<string, unknown>;
    }
  } catch {
    // Transport and parser details can carry sensitive input.
  }
  throw new ClientError("invalid_response");
}

export default class KIYT {
  readonly #key: string;
  readonly #url: URL;
  readonly #timeout: number;
  readonly #maxRetries: number;
  readonly auth = { check: (): Promise<AuthCheck> => this.#check() };
  readonly usage = { get: (): Promise<Usage> => this.#usage() };

  constructor(options: Options = {}) {
    const key = options.apiKey ?? process.env.KIYT_API_KEY;
    if (!key) throw new ClientError("missing_api_key");
    const input = options.baseUrl ?? "https://brain-api.kiyt.io";
    const timeout = options.timeout ?? 15;
    const maxRetries = options.maxRetries ?? 1;
    let url: URL;
    try { url = new URL(input); }
    catch { throw new ClientError("invalid_configuration"); }
    const loopback = options.allowInsecureLoopback && /^http:\/\/127\.0\.0\.1(?::[0-9]+)?\/?$/.test(input);
    if (!/^[A-Za-z0-9_.~+/-]+=*$/.test(key) || /[^!-~]/.test(key + input) ||
        /[\\?#@%]/.test(input) || !/^https?:\/\/[^/]+\/?$/i.test(input) ||
        (url.protocol !== "https:" && !loopback) || !url.hostname || url.port === "0" ||
        !Number.isFinite(timeout) || timeout <= 0 || timeout > 300 ||
        !Number.isInteger(maxRetries) || maxRetries < 0 || maxRetries > 3) {
      throw new ClientError("invalid_configuration");
    }
    this.#key = key;
    this.#url = url;
    this.#timeout = timeout;
    this.#maxRetries = maxRetries;
  }

  async #check(): Promise<AuthCheck> {
    const { keyId, workspaceId, kind, scopes } = await this.#get("/auth/check");
    if (!uuid(keyId) || !uuid(workspaceId) || (kind !== "integration" && kind !== "member") ||
        !Array.isArray(scopes) || !scopes.every(scope => scope === "usage:read")) {
      throw new ClientError("invalid_response");
    }
    return { keyId, workspaceId, kind, scopes };
  }

  async #usage(): Promise<Usage> {
    const { keyId, requests, as_of } = await this.#get("/usage");
    if (!uuid(keyId) || typeof requests !== "bigint" || requests < 0n || requests > 9223372036854775807n ||
        !timestamp(as_of)) {
      throw new ClientError("invalid_response");
    }
    return { keyId, requests, as_of };
  }

  async #get(path: string): Promise<Record<string, unknown>> {
    const deadline = performance.now() + this.#timeout * 1000;
    for (let attempt = 0; ; attempt++) {
      const wire = await this.#exchange(path, deadline - performance.now());
      const contentType = (wire.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
      if (wire.status === 200) {
        if (contentType !== "application/json") throw new ClientError("invalid_response");
        return parse(wire.body);
      }
      const error = this.#error(wire, contentType);
      if (wire.status === 429 && attempt < this.#maxRetries && error.retryAfter !== undefined) {
        const delay = Math.max(error.retryAfter * 1000, Math.min(1000, 250 * 2 ** attempt)) + Math.random() * 100;
        if (performance.now() + delay < deadline) {
          await sleep(Math.ceil(delay));
          continue;
        }
      }
      throw error;
    }
  }

  #error(wire: Wire, contentType: string): APIError {
    let problem: Record<string, unknown> = {};
    if (contentType === "application/problem+json") {
      try { problem = parse(wire.body); } catch { /* preserve the HTTP status */ }
    }
    const rawCode = problem.error;
    const code = typeof rawCode === "string" && /^[a-z0-9_]{1,80}$/.test(rawCode)
      && !rawCode.includes(this.#key) ? rawCode : undefined;
    const header = wire.headers["x-request-id"];
    const id = uuid(header) ? header : problem.requestId;
    const retry = wire.headers["retry-after"]?.trim() ?? "";
    const seconds = /^[0-9]{1,2}$/.test(retry) ? Number(retry) : 0;
    return new APIError(wire.status, code, uuid(id) && !id.includes(this.#key) ? id : undefined,
                        seconds >= 1 && seconds <= 60 ? seconds : undefined);
  }

  #exchange(path: string, remaining: number): Promise<Wire> {
    if (remaining <= 0) return Promise.reject(new ClientError("timeout"));
    return new Promise((resolve, reject) => {
      const send = this.#url.protocol === "https:" ? httpsRequest : httpRequest;
      const options = {
        method: "GET", agent: false,
        rejectUnauthorized: true,
        headers: { Authorization: "Bearer " + this.#key, "API-Version": VERSION, Accept: "application/json" },
      } as const;
      const request = send(new URL(path, this.#url), options, response => {
        const chunks: Buffer[] = [];
        let size = 0;
        response.on("data", (chunk: Buffer) => {
          size += chunk.length;
          if (size > MAX_BODY) {
            clearTimeout(timer);
            reject(new ClientError("invalid_response"));
            response.destroy();
          } else {
            chunks.push(chunk);
          }
        });
        response.on("error", fail);
        response.on("end", () => {
          clearTimeout(timer);
          resolve({ status: response.statusCode ?? 0, headers: response.headers, body: Buffer.concat(chunks) });
        });
      });
      const timer = setTimeout(() => {
        reject(new ClientError("timeout"));
        request.destroy();
      }, Math.ceil(remaining));
      function fail(): void {
        clearTimeout(timer);
        reject(new ClientError("connection_error"));
      }
      request.on("error", fail);
      request.end();
    });
  }
}
