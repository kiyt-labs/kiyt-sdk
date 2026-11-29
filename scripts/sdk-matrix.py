"""Select affected SDKs from changed paths or a versioned release tag."""

import argparse
import json
import re
import sys

LANGUAGES = ("python", "typescript", "go", "java", "ruby", "php", "dotnet")
README_LANGUAGES = {"typescript", "ruby", "php", "dotnet"}
DRIVERS = {
    "JavaDriver.java": "java",
    "java-consumer.xml": "java",
    "dotnet-consumer.xml": "dotnet",
    "dotnet-driver.cs": "dotnet",
    "NuGet.Config": "dotnet",
    **{f"{name}_driver.{extension}": name for name, extension in (
        ("python", "py"), ("typescript", "mjs"), ("go", "go"),
        ("ruby", "rb"), ("php", "php"))},
    "python_security.py": "python",
}


def changed_languages(paths):
    selected = set()
    for path in paths:
        path = path.replace("\\", "/")
        if path == "README.md":
            selected.update(README_LANGUAGES)
        elif path == "composer.json":
            selected.add("php")
        elif path in {"scripts/go-artifact.py"}:
            selected.add("go")
        elif (path in {".gitignore", "LICENSE"} or
              path.startswith((".github/", "openapi/", "scripts/"))):
            return LANGUAGES
        elif path.startswith("tests/contract/"):
            driver = DRIVERS.get(path.removeprefix("tests/contract/"))
            if driver is None:
                return LANGUAGES
            selected.add(driver)
        else:
            directory = path.split("/", 1)[0]
            if directory in LANGUAGES:
                selected.add(directory)
    return [name for name in LANGUAGES if name in selected]


def release_language(tag):
    prefix, separator, version = tag.partition("/")
    language = prefix if separator else "php"
    version = version if separator else prefix
    if language not in LANGUAGES or separator and language == "php":
        raise SystemExit("Invalid SDK release tag")
    # Package verification currently targets the staged 1.0.0 release.
    if version != "v1.0.0":
        raise SystemExit("Release tag does not match the staged package version")
    return [language]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--all", action="store_true")
    modes.add_argument("--stdin", action="store_true", help="Read NUL-separated paths")
    modes.add_argument("--tag")
    options = parser.parse_args()
    if options.tag is not None:
        matrix = release_language(options.tag)
    elif options.stdin:
        matrix = changed_languages(sys.stdin.buffer.read().decode().split("\0"))
    else:
        matrix = LANGUAGES
    print(json.dumps(matrix, separators=(",", ":")))
