import errno
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def local_url(base_url):
    url = urlsplit(base_url)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1"}
            or url.username is not None or url.query or url.fragment or url.path.rstrip("/") != "/v1"):
        raise ValueError("Expected a literal HTTP loopback URL ending in /v1")
    return url


def _listening(host, port):
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError as exc:
        if exc.errno == errno.ECONNREFUSED:
            return False
        raise


def _start(host, port):
    binary = shutil.which("omlx") or Path.home() / ".omlx/bin/omlx"
    try:
        return subprocess.Popen(
            [binary, "serve", "--host", host, "--port", str(port), "--headless",
             "--log-level", "warning"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise RuntimeError("oMLX CLI not found; install oMLX or start it manually") from None


def _stop(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextmanager
def local_server(base_url, model, api_key, *, timeout=60):
    url = local_url(base_url)
    if not model.strip():
        raise ValueError("Set CHRONICLE_MODEL to a local oMLX model ID")
    port = url.port if url.port is not None else 80
    process = None
    try:
        if not _listening(url.hostname, port):
            process = _start(url.hostname, port)
        deadline = time.monotonic() + timeout
        with httpx.Client(
            timeout=2, trust_env=False, follow_redirects=False,
            headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
        ) as client:
            while True:
                if process is not None and process.poll() is not None:
                    raise RuntimeError("The oMLX process exited before becoming ready")
                try:
                    response = client.get(base_url.rstrip("/") + "/models")
                except (httpx.ConnectError, httpx.TimeoutException):
                    response = None
                if response is not None and response.status_code == 200:
                    if model not in {entry["id"] for entry in response.json()["data"]}:
                        raise RuntimeError("CHRONICLE_MODEL is not listed by the local server")
                    break
                if response is not None and response.status_code not in {502, 503, 504}:
                    raise RuntimeError(f"Local oMLX /models returned HTTP {response.status_code}")
                if time.monotonic() >= deadline:
                    raise RuntimeError("Local oMLX did not become ready")
                time.sleep(0.25)
        yield
    finally:
        if process is not None:
            _stop(process)
