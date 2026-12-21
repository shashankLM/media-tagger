"""A stand-in for GitHub on localhost: one repository's releases, API and archives, as the
install script and the updater use them."""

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
        #: The releases published, oldest first: the version, and the commit tagged.
        self.releases: list[tuple[str, str]] = []
        self.requests: list[Seen] = []
        #: Paths answered with this status and body instead, to act out a refusal.
        self.refusals: dict[str, tuple[int, bytes]] = {}
        #: A name the repository had before, which GitHub sends on to the one it has now.
        self.old_name = ""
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

    def release(self, version: str, files: Mapping[str, str | bytes]) -> str:
        """Make a commit of ``files`` on main, publish it as release v``version``, the newest,
        and return the commit."""
        commit = self.publish(f"Release {version}", files)
        self.releases.append((version, commit))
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
        moved = f"/{OWNER}/{self.old_name}/"
        if self.old_name and path.startswith(moved):
            return 301, {"Location": f"{self.web}/{path.removeprefix(moved)}"}, b""
        site = f"/{OWNER}/{NAME}"
        tags = {f"v{version}": commit for version, commit in self.releases}
        newest = f"v{self.releases[-1][0]}" if self.releases else ""
        last = path.rsplit("/", 1)[1]
        if path == f"{site}/releases/latest":
            # The newest release's page, or the list of releases when there is none.
            page = f"{self.web}/releases/tag/{newest}" if newest else f"{self.web}/releases"
            return 302, {"Location": page}, b""
        if path.startswith(f"{site}/releases/tag/") and last in tags:
            return 200, {}, b"<html>A release</html>"
        if path == f"{API}/releases/latest" and newest:
            return 200, {}, self._release_json(newest)
        if path.startswith(f"{API}/releases/tags/") and last in tags:
            return 200, {}, self._release_json(last)
        archive_prefix = f"{site}/archive/"
        if path.startswith(archive_prefix) and path.endswith(".zip"):
            # GitHub sends archives on to codeload.github.com.
            return 302, {"Location": f"/codeload/{path.removeprefix(archive_prefix)}"}, b""
        tag = path.removeprefix("/codeload/refs/tags/").removesuffix(".zip")
        if path.startswith("/codeload/refs/tags/") and tag in tags:
            # GitHub names the folder after the tag, without its "v".
            return 200, {}, self.archive(tags[tag], top=f"{NAME}-{tag.removeprefix('v')}")
        return 404, {}, json.dumps({"message": "Not Found"}).encode()

    def _release_json(self, tag: str) -> bytes:
        release = {"tag_name": tag, "name": f"Media Tagger {tag.removeprefix('v')}"}
        return json.dumps({**release, "draft": False, "prerelease": False}).encode()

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
