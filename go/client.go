// Package kiyt provides a typed client for the KIYT Brain public API.
package kiyt

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/rand/v2"
	"net"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

const version = "2026-11-29"
const maxBody = 1024 * 1024

var (
	uuidPattern  = regexp.MustCompile("(?i)^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
	keyPattern   = regexp.MustCompile("^[A-Za-z0-9_.~+/-]+=*$")
	codePattern  = regexp.MustCompile("^[a-z0-9_]{1,80}$")
	retryPattern = regexp.MustCompile("^[0-9]{1,2}$")
	asciiURL     = regexp.MustCompile("^[!-~]+$")
)

type Options struct {
	APIKey                string
	BaseURL               string
	Timeout               time.Duration
	MaxRetries            *int // nil uses one retry; zero disables retrying.
	AllowInsecureLoopback bool
}

type ClientError struct{ Code string }

func (e *ClientError) Error() string { return e.Code }

type APIError struct {
	StatusCode int
	Code       string
	RequestID  string
	RetryAfter int // seconds; zero means absent
}

func (e *APIError) Error() string { return fmt.Sprintf("KIYT API returned HTTP %d", e.StatusCode) }

type AuthCheck struct {
	KeyID       string
	WorkspaceID string
	Kind        string
	Scopes      []string
}

type Usage struct {
	KeyID    string
	Requests int64
	AsOf     string
}

type Client struct {
	Auth       AuthResource
	Usage      UsageResource
	key        string
	url        string
	timeout    time.Duration
	maxRetries int
	http       *http.Client
}

// String and GoString keep the key out of formatted diagnostics.
func (Client) String() string   { return "KIYT client" }
func (Client) GoString() string { return "kiyt.Client{…}" }

type AuthResource struct{ client *Client }
type UsageResource struct{ client *Client }

func decodeFields(body []byte, fields map[string]any) bool {
	var properties map[string]json.RawMessage
	if !utf8.Valid(body) || json.Unmarshal(body, &properties) != nil {
		return false
	}
	for name, value := range fields {
		raw, exists := properties[name]
		if !exists || json.Unmarshal(raw, value) != nil {
			return false
		}
	}
	return true
}

func New(opts Options) (*Client, error) {
	key := opts.APIKey
	if key == "" {
		key = os.Getenv("KIYT_API_KEY")
	}
	if key == "" {
		return nil, &ClientError{"missing_api_key"}
	}
	base := opts.BaseURL
	if base == "" {
		base = "https://brain-api.kiyt.io"
	}
	timeout := opts.Timeout
	if timeout == 0 {
		timeout = 15 * time.Second
	}
	retries := 1
	if opts.MaxRetries != nil {
		retries = *opts.MaxRetries
	}
	u, err := url.Parse(base)
	if err != nil || !asciiURL.MatchString(base) || strings.ContainsAny(base, "?#\\@%") {
		return nil, &ClientError{"invalid_configuration"}
	}
	loopback := opts.AllowInsecureLoopback && u.Scheme == "http" && u.Hostname() == "127.0.0.1"
	port := 443
	if u.Port() != "" {
		port, err = strconv.Atoi(u.Port())
	}
	if (u.Scheme != "https" && !loopback) || u.Hostname() == "" || u.User != nil ||
		(u.Path != "" && u.Path != "/") || err != nil || port < 1 || port > 65535 ||
		!keyPattern.MatchString(key) || timeout <= 0 || timeout > 300*time.Second || retries < 0 || retries > 3 {
		return nil, &ClientError{"invalid_configuration"}
	}
	c := &Client{
		key: key, url: strings.TrimSuffix(u.String(), "/"), timeout: timeout, maxRetries: retries,
		http: &http.Client{
			Transport: &http.Transport{
				DialContext:            (&net.Dialer{}).DialContext,
				DisableKeepAlives:      true,
				MaxResponseHeaderBytes: 64 * 1024,
			},
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
	}
	c.Auth = AuthResource{c}
	c.Usage = UsageResource{c}
	return c, nil
}

func (r AuthResource) Check(ctx context.Context) (AuthCheck, error) {
	body, err := r.client.get(ctx, "/auth/check")
	if err != nil {
		return AuthCheck{}, err
	}
	var data AuthCheck
	if !decodeFields(body, map[string]any{"keyId": &data.KeyID, "workspaceId": &data.WorkspaceID,
		"kind": &data.Kind, "scopes": &data.Scopes}) || !uuidPattern.MatchString(data.KeyID) ||
		!uuidPattern.MatchString(data.WorkspaceID) ||
		(data.Kind != "integration" && data.Kind != "member") || data.Scopes == nil {
		return AuthCheck{}, &ClientError{"invalid_response"}
	}
	for _, scope := range data.Scopes {
		if scope != "usage:read" {
			return AuthCheck{}, &ClientError{"invalid_response"}
		}
	}
	return AuthCheck{data.KeyID, data.WorkspaceID, data.Kind, data.Scopes}, nil
}

func (r UsageResource) Get(ctx context.Context) (Usage, error) {
	body, err := r.client.get(ctx, "/usage")
	if err != nil {
		return Usage{}, err
	}
	var data Usage
	var count *int64
	if !decodeFields(body, map[string]any{"keyId": &data.KeyID, "requests": &count, "as_of": &data.AsOf}) ||
		!uuidPattern.MatchString(data.KeyID) || count == nil || *count < 0 {
		return Usage{}, &ClientError{"invalid_response"}
	}
	if _, err := time.Parse(time.RFC3339Nano, data.AsOf); err != nil {
		return Usage{}, &ClientError{"invalid_response"}
	}
	return Usage{data.KeyID, *count, data.AsOf}, nil
}

func (c *Client) get(ctx context.Context, path string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, c.timeout)
	defer cancel()
	deadline, _ := ctx.Deadline()
	for attempt := 0; ; attempt++ {
		body, err := c.exchange(ctx, path)
		var apiErr *APIError
		if !errors.As(err, &apiErr) || apiErr.StatusCode != 429 ||
			apiErr.RetryAfter == 0 || attempt >= c.maxRetries {
			return body, err
		}
		backoff := min(time.Second, (250*time.Millisecond)<<attempt)
		delay := max(time.Duration(apiErr.RetryAfter)*time.Second, backoff) +
			time.Duration(rand.IntN(100))*time.Millisecond
		if !time.Now().Add(delay).Before(deadline) {
			return nil, err
		}
		timer := time.NewTimer(delay)
		select {
		case <-timer.C:
		case <-ctx.Done():
			timer.Stop()
			return nil, transportError(ctx)
		}
	}
}

func transportError(ctx context.Context) error {
	switch ctx.Err() {
	case context.DeadlineExceeded:
		return &ClientError{"timeout"}
	case context.Canceled:
		return &ClientError{"cancelled"}
	default:
		return &ClientError{"connection_error"}
	}
}

func (c *Client) exchange(ctx context.Context, path string) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.url+path, nil)
	if err != nil {
		return nil, &ClientError{"invalid_configuration"}
	}
	req.Header.Set("Authorization", "Bearer "+c.key)
	req.Header.Set("API-Version", version)
	req.Header.Set("Accept", "application/json")
	res, err := c.http.Do(req)
	if err != nil {
		return nil, transportError(ctx)
	}
	defer res.Body.Close()
	body, err := io.ReadAll(io.LimitReader(res.Body, maxBody+1))
	if err != nil {
		return nil, transportError(ctx)
	}
	if len(body) > maxBody {
		return nil, &ClientError{"invalid_response"}
	}
	contentType, _, _ := strings.Cut(res.Header.Get("Content-Type"), ";")
	contentType = strings.ToLower(strings.TrimSpace(contentType))
	if res.StatusCode == 200 {
		if contentType != "application/json" {
			return nil, &ClientError{"invalid_response"}
		}
		return body, nil
	}

	var problem struct{ Error, RequestID string }
	if contentType == "application/problem+json" {
		if json.Unmarshal(body, &problem) != nil {
			problem.Error, problem.RequestID = "", ""
		}
	}
	id := res.Header.Get("X-Request-ID")
	if !uuidPattern.MatchString(id) {
		id = problem.RequestID
	}
	if !uuidPattern.MatchString(id) || strings.Contains(id, c.key) {
		id = ""
	}
	code := problem.Error
	if !codePattern.MatchString(code) || strings.Contains(code, c.key) {
		code = ""
	}
	retry := strings.TrimSpace(res.Header.Get("Retry-After"))
	seconds, _ := strconv.Atoi(retry)
	if !retryPattern.MatchString(retry) || seconds < 1 || seconds > 60 {
		seconds = 0
	}
	return nil, &APIError{res.StatusCode, code, id, seconds}
}
