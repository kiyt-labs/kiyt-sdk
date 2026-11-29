#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
artifacts=${KIYT_TEST_ARTIFACT_DIR:-"$work/dist"}
mkdir -p "$artifacts"
artifacts=$(cd "$artifacts" && pwd)
fixtures="$repo/tests/contract"

case "${1:-}" in
  python)
    mkdir "$work/source"
    cp -R "$repo/python/src" "$repo/python/pyproject.toml" "$work/source/"
    cp "$repo/LICENSE" "$work/source/"
    python3 -m venv "$work/build"
    "$work/build/bin/pip" --disable-pip-version-check wheel --no-deps -w "$artifacts" "$work/source"
    python3 -m venv "$work/client"
    "$work/client/bin/pip" --disable-pip-version-check install --no-index "$artifacts/kiyt-1.0.0-py3-none-any.whl"
    "$work/client/bin/python" "$fixtures/python_security.py"
    driver=("$work/client/bin/python" "$fixtures/python_driver.py")
    ;;
  typescript)
    export npm_config_cache="$work/npm-cache"
    mkdir "$work/source"
    cp -R "$repo/typescript/src" "$repo/typescript/package.json" "$repo/typescript/package-lock.json" "$repo/typescript/tsconfig.json" "$work/source/"
    cp "$repo/LICENSE" "$repo/README.md" "$work/source/"
    (
      cd "$work/source"
      npm ci --ignore-scripts --no-fund --no-audit
      npm run build
      npm pack --ignore-scripts --pack-destination "$artifacts"
    )
    mkdir "$work/client"
    cp "$fixtures/typescript_driver.mjs" "$work/client/driver.mjs"
    (cd "$work/client"; npm install --ignore-scripts --no-fund --no-audit "$artifacts/kiyt-sdk-1.0.0.tgz")
    driver=(node "$work/client/driver.mjs")
    ;;
  go)
    export GOCACHE="$work/go-build" GOTOOLCHAIN=local GOFLAGS="-p=2 -modcacherw"
    module=github.com/kiyt-labs/kiyt-sdk/go
    version=v1.0.0
    gofmt -d "$repo/go/client.go" "$fixtures/go_driver.go" > "$work/gofmt"
    test ! -s "$work/gofmt" || { cat "$work/gofmt"; exit 1; }
    (cd "$repo/go"; go vet ./...)
    proxy="$artifacts/go-proxy"
    python3 "$repo/scripts/go-artifact.py" "$repo" "$proxy" "$module" "$version"
    mkdir "$work/client"
    cp "$fixtures/go_driver.go" "$work/client/main.go"
    (
      cd "$work/client"
      export GOTOOLCHAIN=local GOMODCACHE="$work/mod" GOPROXY="file://$proxy" GOSUMDB=off
      go mod init kiyt-contract
      go mod edit -require="$module@$version"
      go mod download "$module"
      go build -trimpath -o driver .
    )
    driver=("$work/client/driver")
    ;;
  java)
    mkdir "$work/source"
    cp -R "$repo/java/src" "$repo/java/pom.xml" "$work/source/"
    mkdir -p "$work/source/src/main/resources/META-INF" "$work/client/src/main/java"
    cp "$repo/LICENSE" "$work/source/src/main/resources/META-INF/"
    mvn -B -ntp "-Dmaven.repo.local=$work/m2" -f "$work/source/pom.xml" install
    cp "$work/source/target/kiyt-java-1.0.0.jar" "$artifacts/"
    cp "$fixtures/java-consumer.xml" "$work/client/pom.xml"
    cp "$fixtures/JavaDriver.java" "$work/client/src/main/java/"
    mvn -B -ntp "-Dmaven.repo.local=$work/m2" -f "$work/client/pom.xml" compile dependency:build-classpath -Dmdep.outputFile="$work/classpath"
    driver=(java -cp "$work/client/target/classes:$(cat "$work/classpath")" JavaDriver)
    ;;
  ruby)
    mkdir "$work/source"
    cp -R "$repo/ruby/lib" "$repo/ruby/kiyt.gemspec" "$work/source/"
    cp "$repo/LICENSE" "$repo/README.md" "$work/source/"
    (cd "$work/source"; gem build kiyt.gemspec --output "$artifacts/kiyt-1.0.0.gem")
    gem install --local --install-dir "$work/client" --no-document "$artifacts/kiyt-1.0.0.gem"
    driver=(env "GEM_HOME=$work/client" "GEM_PATH=$work/client" ruby "$fixtures/ruby_driver.rb")
    ;;
  php)
    php_bin=${KIYT_PHP_BIN:-php}
    composer_bin=${KIYT_COMPOSER_BIN:-composer}
    "$php_bin" -l "$repo/php/src/KIYT.php"
    mkdir "$work/source" "$work/client"
    cp -R "$repo/php" "$work/source/"
    cp "$repo/LICENSE" "$repo/README.md" "$repo/composer.json" "$work/source/"
    export COMPOSER_HOME="$work/composer" COMPOSER_NO_INTERACTION=1
    (
      cd "$work/source"
      "$composer_bin" --no-plugins --no-scripts validate --strict
      python3 -c 'import json,pathlib; p=pathlib.Path("composer.json"); d=json.loads(p.read_text()); d["version"]="1.0.0"; p.write_text(json.dumps(d))'
      "$composer_bin" --no-plugins --no-scripts archive --format=zip --dir="$artifacts" --file=kiyt-sdk-1.0.0
    )
    cp "$fixtures/php_driver.php" "$work/client/driver.php"
    (
      cd "$work/client"
      python3 -c 'import json,sys; print(json.dumps({"repositories":[{"type":"artifact","url":sys.argv[1]},{"packagist.org":False}],"require":{"kiyt/sdk":"1.0.0"}}))' "$artifacts" > composer.json
      "$composer_bin" --no-plugins --no-scripts install --no-progress
    )
    driver=("$php_bin" "$work/client/driver.php")
    ;;
  dotnet)
    export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_HOME="$work/dotnet"
    export NUGET_PACKAGES="$work/nuget"
    mkdir "$work/source"
    cp "$repo/dotnet/KIYT.csproj" "$repo/dotnet/Client.cs" "$work/source/"
    cp "$repo/README.md" "$work/"
    mkdir -p "$work/client/packages"
    dotnet pack "$work/source/KIYT.csproj" -c Release "-p:PackageOutputPath=$artifacts"
    cp "$artifacts/KIYT.1.0.0.nupkg" "$work/client/packages/"
    cp "$fixtures/NuGet.Config" "$work/client/"
    cp "$fixtures/dotnet-consumer.xml" "$work/client/Driver.csproj"
    cp "$fixtures/dotnet-driver.cs" "$work/client/Program.cs"
    dotnet restore "$work/client/Driver.csproj"
    dotnet build "$work/client/Driver.csproj" -c Release --no-restore
    driver=(dotnet "$work/client/bin/Release/net10.0/Driver.dll")
    ;;
  *)
    echo "Usage: $0 {python|typescript|go|java|ruby|php|dotnet}" >&2
    exit 2
    ;;
esac

python3 "$fixtures/run.py" "${driver[@]}"
if [[ -n "${KIYT_REAL_DEV_URL:-}" ]]; then
  python3 "$fixtures/smoke.py" "$1" "${driver[@]}"
fi
python3 -B "$fixtures/docs.py" "$1" "$work" "${driver[@]}"
