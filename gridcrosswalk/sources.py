import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCES = Path(__file__).with_name("sources.json")
MAX_BYTES = 32 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(stream.name, path)
            sync_directory(path.parent)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def check_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.query or parts.fragment:
        raise ValueError("expected a pinned HTTPS source URL")
    prefixes = {
        "raw.githubusercontent.com": "/catalyst-cooperative/pudl/",
        "s3.us-west-2.amazonaws.com": "/pudl.catalyst.coop/",
    }
    if parts.netloc not in prefixes or not parts.path.startswith(prefixes[parts.netloc]):
        raise ValueError("source outside the PUDL allowlist")
    if ".." in parts.path.split("/") or "%" in parts.path:
        raise ValueError("invalid source path")


class SourceRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_bounded(stream, limit, deadline=None):
    data = bytearray()
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("source download deadline exceeded")
        chunk = stream.read1(min(65536, limit + 1 - len(data))) if deadline else stream.read(
            min(65536, limit + 1 - len(data))
        )
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if len(data) > limit:
            raise ValueError("source exceeds pinned byte count")


def load_sources(path=SOURCES):
    sources = json.loads(path.read_text())
    if not isinstance(sources, dict) or set(sources) != {"mapping", "taxonomy"}:
        raise ValueError("source lock must contain mapping and taxonomy")
    for name, source in sources.items():
        if not isinstance(source, dict) or set(source) != {
            "provider", "format", "revision", "url", "sha256", "bytes", "terms"
        }:
            raise ValueError("invalid source lock fields")
        size = source["bytes"]
        if type(size) is not int or not 0 < size <= MAX_BYTES:
            raise ValueError("invalid pinned byte count")
        if any(not isinstance(value, str) or not value for key, value in source.items() if key != "bytes"):
            raise ValueError("invalid source metadata")
        if not re.fullmatch(r"[a-f0-9]{64}", source["sha256"]):
            raise ValueError("invalid pinned checksum")
        if source["format"] != {"mapping": "csv", "taxonomy": "json"}[name]:
            raise ValueError(f"unexpected format for {name}")
        check_url(source["url"])
    return sources


def verified(data, source):
    if len(data) != source["bytes"] or digest(data) != source["sha256"]:
        raise ValueError(f"source size or SHA-256 mismatch for {source['url']}")
    return data


def download(source):
    opener = build_opener(SourceRedirect())
    request = Request(source["url"], headers={"User-Agent": "GridCrosswalk/0.1", "Accept-Encoding": "identity"})
    for attempt in range(3):
        try:
            with opener.open(request, timeout=10) as response:
                check_url(response.url)
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise ValueError("expected uncompressed source bytes")
                return read_bounded(response, source["bytes"], time.monotonic() + 30), response.url
        except HTTPError as error:
            if error.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                raise
            if error.headers.get("Retry-After"):
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def cache_source(root, source, local=None):
    path = root / "raw" / source["sha256"]
    if local is None and path.exists():
        with path.open("rb") as stream:
            verified(read_bounded(stream, source["bytes"]), source)
        receipt = path.with_suffix(".json")
        if receipt.exists():
            return json.loads(receipt.read_text())
        raise ValueError("cache receipt missing; import a verified local copy or clear the cache entry")
    if local is None:
        data, resolved = download(source)
    else:
        with local.open("rb") as stream:
            data = read_bounded(stream, source["bytes"])
        resolved = None
    verified(data, source)
    receipt = {
        "sha256": source["sha256"],
        "acquired_at": datetime.now(timezone.utc).isoformat(),
        "resolved_url": resolved,
        "method": "download" if local is None else "local import",
    }
    atomic_write(path.with_suffix(".json"), json_bytes(receipt))
    atomic_write(path, data)
    return receipt
