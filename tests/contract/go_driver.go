package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	kiyt "github.com/kiyt-labs/kiyt-sdk/go"
)

func main() {
	timeout, _ := strconv.ParseFloat(os.Args[2], 64)
	retries, _ := strconv.Atoi(os.Args[3])
	client, err := kiyt.New(kiyt.Options{
		APIKey:                os.Getenv("KIYT_TEST_EXPLICIT_KEY"),
		BaseURL:               os.Getenv("KIYT_TEST_URL"),
		Timeout:               time.Duration(timeout * float64(time.Second)),
		MaxRetries:            &retries,
		AllowInsecureLoopback: os.Getenv("KIYT_TEST_LOOPBACK") == "1",
	})
	if err == nil {
		if os.Args[1] == "auth" {
			var value kiyt.AuthCheck
			value, err = client.Auth.Check(context.Background())
			if err == nil {
				fmt.Println("OK", value.KeyID, value.WorkspaceID, value.Kind, fallback(strings.Join(value.Scopes, ",")))
			}
		} else {
			var value kiyt.Usage
			value, err = client.Usage.Get(context.Background())
			if err == nil {
				fmt.Println("OK", value.KeyID, value.Requests, value.AsOf)
			}
		}
	}
	if err == nil {
		return
	}
	var apiError *kiyt.APIError
	var clientError *kiyt.ClientError
	if errors.As(err, &apiError) {
		retry := "-"
		if apiError.RetryAfter > 0 {
			retry = strconv.Itoa(apiError.RetryAfter)
		}
		fmt.Println("HTTP", apiError.StatusCode, fallback(apiError.Code), fallback(apiError.RequestID), retry)
	} else if errors.As(err, &clientError) {
		fmt.Println("CLIENT", clientError.Code)
	} else {
		os.Exit(1)
	}
	fmt.Fprintln(os.Stderr, err)
}

func fallback(value string) string {
	if value == "" {
		return "-"
	}
	return value
}
