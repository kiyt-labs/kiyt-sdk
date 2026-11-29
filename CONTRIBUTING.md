# Contributing

Run a language package and its shared contract tests from the checkout.

```bash
bash scripts/test-package.sh python
bash scripts/test-package.sh typescript
bash scripts/test-package.sh go
bash scripts/test-package.sh java
bash scripts/test-package.sh ruby
bash scripts/test-package.sh php
bash scripts/test-package.sh dotnet
```

The scripts build an artifact, install it into a disposable consumer, and run the same HTTP fixtures through the public client. They use fake credentials and loopback. Set `KIYT_TEST_ARTIFACT_DIR` to keep the artifacts. For PHP, use PHP 8.3+ with cURL and Composer 2 with the ZIP extension. To use isolated toolchains, set `PATH` and optionally `KIYT_PHP_BIN` and `KIYT_COMPOSER_BIN`.

The public OpenAPI document and the shared fixture assertions must agree. Each package owns its SemVer independently of the HTTP API version. Go submodule releases use tags such as `go/v1.0.0`. The Composer manifest lives at the repository root so Packagist can discover `kiyt/sdk`, and PHP uses a root tag such as `v1.0.0`. Other components use language-prefixed tags. Tags and publication require release approval.
