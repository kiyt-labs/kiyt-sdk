"""Run the guide's consumer examples against the shared contract fixture."""

import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread

from run import FIXTURE, Handler, KEY, Response, ThreadingHTTPServer, VERSION, problem


# Replace only the default constructor to send the documented calls to loopback.
CONSTRUCTORS = {
    "python": ("KIYT()", 'KIYT(base_url=__import__("os").environ["KIYT_DOC_URL"], allow_insecure_loopback=True)'),
    "typescript": ("new KIYT()", 'new KIYT({baseUrl: process.env.KIYT_DOC_URL, allowInsecureLoopback: true})'),
    "go": ("kiyt.Options{}", 'kiyt.Options{BaseURL: os.Getenv("KIYT_DOC_URL"), AllowInsecureLoopback: true}'),
    "java": ("new Kiyt()", 'new Kiyt(null, System.getenv("KIYT_DOC_URL"), 5, 0, true)'),
    "ruby": ("KIYT::Client.new", 'KIYT::Client.new(base_url: ENV.fetch("KIYT_DOC_URL"), allow_insecure_loopback: true)'),
    "php": ("new KIYT\\Client()", "new KIYT\\Client(baseUrl: getenv('KIYT_DOC_URL'), allowInsecureLoopback: true)"),
    "dotnet": ("new Client()", 'new Client(baseUrl: Environment.GetEnvironmentVariable("KIYT_DOC_URL")!, allowInsecureLoopback: true)'),
}


def prepare(language, work, source, driver):
    client = work / "client"
    env = os.environ.copy()
    if language == "go":
        source = source.replace('\n\t"log"\n', '\n\t"log"\n\t"os"\n')
        (client / "main.go").write_text(source)
        env.update(GOMODCACHE=str(work / "mod"), GOPROXY="off", GOSUMDB="off")
        build = ["go", "build", "-o", "doc-example", "."]
        return client, build, [str(client / "doc-example")], env
    if language == "java":
        (client / "Main.java").write_text(source)
        classpath = f'{client / "target" / "classes"}{os.pathsep}{(work / "classpath").read_text().strip()}'
        build = ["javac", "-cp", classpath, "Main.java"]
        return client, build, ["java", "-cp", f".{os.pathsep}{classpath}", "Main"], env
    if language == "dotnet":
        (client / "Program.cs").write_text(source)
        build = ["dotnet", "build", "Driver.csproj", "-c", "Release", "--no-restore"]
        return client, build, driver, env
    filename = {
        "python": "guide.py", "typescript": "guide.mjs", "ruby": "guide.rb", "php": "guide.php",
    }[language]
    script = client / filename
    script.write_text(source)
    return client, [], [*driver[:-1], str(script)], env


def run_cases(server, directory, command, env, cases):
    for path, response, expected in cases:
        server.responses = [response]
        server.calls = []
        result = subprocess.run(command, cwd=directory, env=env, capture_output=True,
                                text=True, timeout=20)
        output = result.stdout + result.stderr
        if result.returncode or expected not in output or KEY in output:
            raise AssertionError(f"{path}: expected {expected!r}, got exit {result.returncode}: {output.replace(KEY, '[redacted]')}")
        calls = [(route, auth, version) for route, auth, version, _ in server.calls]
        if not calls or any(call != (path, ["Bearer " + KEY], [VERSION]) for call in calls):
            raise AssertionError(f"{path}: the example sent an unexpected request")


def main():
    language, work, *driver = sys.argv[1:]
    work = Path(work)
    repo = Path(__file__).resolve().parents[2]
    doc = (repo / language / "README.md").read_text()
    examples = re.findall(r"^```(?:python|javascript|go|java|ruby|php|csharp)\n(.*?)^```$", doc, re.M | re.S)
    auth_path = "/auth/check"
    cases = (
        [(auth_path, Response(), FIXTURE["auth"]["workspaceId"])],
        [("/usage", Response(), str(FIXTURE["usage"]["requests"]))],
        [(auth_path, problem(status, code), f"KIYT HTTP {status} ({code})")
         for status, code in [(401, "unauthorized"), (403, "forbidden"),
                              (400, "unsupported_api_version"), (429, "rate_limited")]]
        + [(auth_path, Response(abort=True), "KIYT client error:")],
    )
    if len(examples) != len(cases):
        raise ValueError(f"{language}: expected three guide examples")
    before, after = CONSTRUCTORS[language]
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for example, expected in zip(examples, cases):
                if example.count(before) != 1:
                    raise ValueError(f"{language}: update the fixture constructor mapping")
                directory, build, command, env = prepare(language, work, example.replace(before, after), driver)
                env.update(KIYT_API_KEY=KEY, KIYT_DOC_URL=f"http://127.0.0.1:{server.server_port}")
                if build:
                    subprocess.run(build, cwd=directory, env=env, check=True, timeout=120)
                run_cases(server, directory, command, env, expected)
        finally:
            server.shutdown()
    print(f"{language} guide examples passed (2 requests and 5 error cases)")


if __name__ == "__main__":
    main()
