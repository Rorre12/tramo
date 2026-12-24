"""Answers that are the same for everybody: written and compressed once, and not on each visit.

On the day of a closure many people ask for the same thing at the same time, and the phone of who is on the
road should not download again what it already has.
"""
import gzip
import hashlib
import json
import mimetypes
import threading
from pathlib import Path

from fastapi import Request, Response
from fastapi.staticfiles import StaticFiles

TEXTS = {".webmanifest", ".js", ".mjs", ".css", ".html", ".svg", ".json", ".txt"}


def written(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


class Ready:
    """The last answer of each name. `version` is everything that the answer depends on: while it does not
    change nobody computes it again, and whoever already has it receives a 304 without content."""

    def __init__(self, most=500):
        """most: how many answers are kept. The trips between any two places are thousands, and almost nobody asks for most of them."""
        self.most, self._kept, self._lock = most, {}, threading.Lock()

    def answer(self, request, name, version, write, kind="application/json", **headers):
        kept = self._kept.get(name)
        if not kept or kept[0] != version:
            with self._lock:  # if many ask at the same time, only one of them writes it
                kept = self._kept.get(name)
                if not kept or kept[0] != version:
                    body = write()
                    body = body if isinstance(body, bytes) else written(body)
                    self._kept.pop(name, None)
                    kept = self._kept[name] = version, f'W/"{hashlib.sha256(body).hexdigest()[:24]}"', gzip.compress(body, 6)
                    while len(self._kept) > self.most:
                        self._kept.pop(next(iter(self._kept)))
        _, tag, packed = kept
        headers = {"ETag": tag, "Cache-Control": "no-cache", "Vary": "Accept-Encoding", **headers}
        if tag in request.headers.get("if-none-match", ""):
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(packed, media_type=kind, headers={**headers, "Content-Encoding": "gzip"})
        return Response(gzip.decompress(packed), media_type=kind, headers=headers)


class Files(StaticFiles):
    """The files of the page. The libraries stay one day in the browser; the rest is asked for each time, so that
    after an update nobody mixes old pieces with new ones."""

    def __init__(self, ready, **options):
        super().__init__(**options)
        self.ready = ready

    def file_response(self, full_path, stat_result, scope, status_code=200):
        path = Path(full_path)
        if status_code != 200 or path.suffix not in TEXTS:
            return super().file_response(full_path, stat_result, scope, status_code)
        lasts = {"Cache-Control": "max-age=86400"} if "vendor" in path.parts else {}
        return self.ready.answer(Request(scope), f"file {path}", (stat_result.st_mtime, stat_result.st_size), path.read_bytes,
                                 mimetypes.guess_type(path)[0] or "text/plain", **lasts)
