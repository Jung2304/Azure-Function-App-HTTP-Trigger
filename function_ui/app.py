import json
import os
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_ROOT = Path(__file__).resolve().parent / "static"


@dataclass(frozen=True)
class AppConfig:
    get_url: str
    post_url: str
    post_key: str
    timeout_seconds: int


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#") or "=" not in entry:
            continue

        key, value = entry.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def load_config() -> AppConfig:
    load_dotenv(PROJECT_ROOT / ".env")

    required = (
        "AZURE_FUNCTION_URL_GET",
        "AZURE_FUNCTION_URL_POST",
        "AZURE_FUNCTION_KEY_POST",
    )
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise RuntimeError(
            "Missing required .env settings: " + ", ".join(missing)
        )

    get_url = os.environ["AZURE_FUNCTION_URL_GET"]
    post_url = os.environ["AZURE_FUNCTION_URL_POST"]
    for key, value in (
        ("AZURE_FUNCTION_URL_GET", get_url),
        ("AZURE_FUNCTION_URL_POST", post_url),
    ):
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise RuntimeError(f"{key} must be an absolute HTTP or HTTPS URL")

    try:
        timeout_seconds = int(os.environ.get("AZURE_FUNCTION_TIMEOUT_SECONDS", "30"))
    except ValueError as exc:
        raise RuntimeError("AZURE_FUNCTION_TIMEOUT_SECONDS must be an integer") from exc
    if timeout_seconds <= 0:
        raise RuntimeError("AZURE_FUNCTION_TIMEOUT_SECONDS must be greater than zero")

    return AppConfig(
        get_url=get_url,
        post_url=post_url,
        post_key=os.environ["AZURE_FUNCTION_KEY_POST"],
        timeout_seconds=timeout_seconds,
    )


def call_function(
    config: AppConfig, method: str, name: str, age: Optional[int] = None
) -> dict:
    if method == "GET":
        parts = urlsplit(config.get_url)
        query = parse_qsl(parts.query, keep_blank_values=True)
        query.append(("name", name))
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )
        request = Request(url, method="GET")
    elif method == "POST":
        if age is None:
            raise ValueError("An age is required for POST requests")
        body = json.dumps({"name": name, "age": age}).encode("utf-8")
        request = Request(
            config.post_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-functions-key": config.post_key,
            },
            method="POST",
        )
    else:
        raise ValueError("Method must be GET or POST")

    started_at = time.perf_counter()
    try:
        with urlopen(request, timeout=config.timeout_seconds) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read()
    except HTTPError as response:
        status = response.code
        content_type = response.headers.get("Content-Type", "")
        body = response.read()
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "status": 502,
            "content_type": "text/plain; charset=utf-8",
            "body": f"Could not reach the Azure Function: {exc}",
            "duration_ms": round((time.perf_counter() - started_at) * 1000),
        }

    return {
        "status": status,
        "content_type": content_type,
        "body": body.decode("utf-8", errors="replace"),
        "duration_ms": round((time.perf_counter() - started_at) * 1000),
    }


class FunctionUiHandler(BaseHTTPRequestHandler):
    config: AppConfig

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
            "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
        }
        asset = assets.get(path)
        if asset is None:
            self.send_error(404)
            return

        filename, content_type = asset
        content = (STATIC_ROOT / filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/call":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0 or content_length > 16 * 1024:
                raise ValueError("Request body must be between 1 byte and 16 KB")
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
            method = payload.get("method")
            name = payload.get("name")
            age = payload.get("age")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Enter a name")
            if method == "POST" and (
                not isinstance(age, int) or isinstance(age, bool) or age < 0
            ):
                raise ValueError("Enter a valid age (whole number, zero or greater)")
            if method not in ("GET", "POST"):
                raise ValueError("Choose GET or POST")
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, ValueError) as exc:
            self._send_json(400, {"error": str(exc) or "Invalid request"})
            return

        result = call_function(self.config, method, name.strip(), age)
        self._send_json(200, result)

    def _send_json(self, status: int, payload: dict) -> None:
        content = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )


def main() -> None:
    try:
        config = load_config()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc

    handler = type("ConfiguredFunctionUiHandler", (FunctionUiHandler,), {"config": config})
    server = ThreadingHTTPServer(("127.0.0.1", 5000), handler)
    print("Azure Function demo UI running at http://127.0.0.1:5000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping demo UI.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
