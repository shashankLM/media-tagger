"""A stand-in for GitHub on localhost: one repository's API and archives, as the updater uses them."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import zipfile
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

OWNER, NAME = "someone", "media-tagger"
API = f"/api/v3/repos/{OWNER}/{NAME}"


class Seen(NamedTuple):
    """A request as the stand-in saw it."""

    path: str
    accept: str
    agent: str


class FakeGitHub:
    """Serves ``/api/v3`` as GitHub Enterprise does, and archives that redirect elsewhere."""

    def __init__(self) -> None:
        self.history: list[tuple[str, str, Mapping[str, str | bytes]]] = []
        self.requests: list[Seen] = []
        #: Paths answered with this status and body instead, to act out a refusal.
        self.refusals: dict[str, tuple[int, bytes]] = {}
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.web = f"http://127.0.0.1:{self._server.server_port}/{OWNER}/{NAME}"
        self.repo = f"{self.web}.git"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def publish(self, message: str, files: Mapping[str, str | bytes]) -> str:
        """Make a commit of ``files`` on main, and return its id."""
        commit = hashlib.sha1(f"{len(self.history)} {message}".encode()).hexdigest()
        self.history.append((commit, message, files))
        return commit

    def archive(self, commit: str, top: str | None = None) -> bytes:
        """The zip GitHub makes of ``commit``: one folder, and the commit as its comment."""
        files = next(files for sha, _, files in self.history if sha == commit)
        folder = top or f"{NAME}-{commit}"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.comment = commit.encode()
            for name, text in files.items():
                info = zipfile.ZipInfo(f"{folder}/{name}")
                executable = name.endswith(".sh")
                info.external_attr = (0o100755 if executable else 0o100644) << 16
                archive.writestr(info, text)
        return buffer.getvalue()

    def save_archive(self, commit: str, path: Path) -> Path:
        path.write_bytes(self.archive(commit))
        return path

    def _answer(self, path: str) -> tuple[int, dict[str, str], bytes]:
        if path in self.refusals:
            status, body = self.refusals[path]
            return status, {}, body
        api = API
        shas = [sha for sha, _, _ in self.history]
        if path == f"{api}/commits/main" and shas:
            return 200, {}, shas[-1].encode()
        if path.startswith(f"{api}/commits/") and path.rsplit("/", 1)[1] in shas:
            return 200, {}, json.dumps(self._entry(shas.index(path.rsplit("/", 1)[1]))).encode()
        if path.startswith(f"{api}/compare/"):
            base, _, head = path.rsplit("/", 1)[1].partition("...")
            if base in shas and head in shas:
                listed = [self._entry(i) for i in range(shas.index(base) + 1, shas.index(head) + 1)]
                return 200, {}, json.dumps({"status": "ahead", "commits": listed}).encode()
        archive_prefix = f"/{OWNER}/{NAME}/archive/"
        if path.startswith(archive_prefix) and path.endswith(".zip"):
            # GitHub sends archives on to codeload.github.com.
            return 302, {"Location": f"/codeload/{path.removeprefix(archive_prefix)}"}, b""
        if path.startswith("/codeload/") and path.endswith(".zip"):
            ref = path.removeprefix("/codeload/").removesuffix(".zip")
            if ref == "refs/heads/main" and shas:
                return 200, {}, self.archive(shas[-1], top=f"{NAME}-main")
            if ref in shas:
                return 200, {}, self.archive(ref)
        return 404, {}, json.dumps({"message": "Not Found"}).encode()

    def _entry(self, index: int) -> dict[str, object]:
        sha, message, _ = self.history[index]
        return {"sha": sha, "commit": {"message": f"{message}\n\nMore about it."}}

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        github = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                accept, agent = self.headers.get("Accept", ""), self.headers.get("User-Agent", "")
                github.requests.append(Seen(self.path, accept, agent))
                status, headers, body = github._answer(self.path)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                """Keep the test output quiet."""

        return Handler
