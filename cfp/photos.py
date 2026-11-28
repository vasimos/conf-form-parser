"""Download speaker photos from the links in the emails and keep them locally."""
import hashlib
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import requests

from . import config

try:  # Trust the operating system's certificate store (needed behind corporate HTTPS inspection).
    import truststore

    truststore.inject_into_ssl()
except Exception:  # package missing or unsupported: fall back to the bundled certificates
    pass

MAX_BYTES = 30 * 1024 * 1024


def _sniff_extension(data: bytes) -> str | None:
    """Identify the image type from its first bytes (servers often send a generic Content-Type)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _is_public_http_url(url: str) -> bool:
    """Only fetch http(s) URLs that resolve to public addresses (links in emails are untrusted)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def download_photo(url: str) -> tuple[str | None, str | None]:
    """Return (file name inside PHOTO_DIR, None) on success or (None, reason) on failure."""
    config.PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    if urlparse(url).scheme not in ("http", "https"):
        return None, "the email contains no http(s) link for the photo (only a file name?)"
    current = url
    try:
        for _ in range(4):  # follow a few redirects, re-checking each hop
            if not _is_public_http_url(current):
                return None, f"host {urlparse(current).hostname} did not resolve or is not a public address"
            resp = requests.get(current, stream=True, timeout=20, allow_redirects=False,
                                headers={"User-Agent": "cfp-rating-app/1.0"})
            if resp.is_redirect:
                current = urljoin(current, resp.headers.get("Location", ""))
                continue
            break
        else:
            return None, "too many redirects"
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code} from {urlparse(current).hostname}"
        chunks, size = [], 0
        for chunk in resp.iter_content(65536):
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                return None, f"file larger than {MAX_BYTES // (1024 * 1024)} MB"
        data = b"".join(chunks)
    except requests.RequestException as e:
        # Keep the reason but never the URL (it contains a private access token).
        detail = re.sub(r"https?://\S+", "<url>", str(e))[:200]
        hint = ""
        if isinstance(e, requests.exceptions.SSLError):
            hint = " - certificate not trusted; if you are behind a corporate proxy see the README (Troubleshooting)"
        return None, f"network error: {type(e).__name__}: {detail}{hint}"
    ext = _sniff_extension(data)
    if not ext:
        ctype = resp.headers.get("Content-Type", "unknown").split(";")[0]
        return None, f"not a supported image (PNG/JPEG/GIF/WebP); server sent {ctype}, {len(data)} bytes"
    name = hashlib.sha256(url.encode()).hexdigest()[:20] + ext
    (config.PHOTO_DIR / name).write_bytes(data)
    return name, None


def fetch_pending(conn) -> tuple[int, int]:
    """Download photos for speakers that have a link but no local file. Returns (ok, failed)."""
    ok = failed = 0
    rows = conn.execute("SELECT id, photo_url FROM speakers WHERE photo_url IS NOT NULL AND photo_path IS NULL").fetchall()
    for r in rows:
        name, error = download_photo(r["photo_url"])
        conn.execute("UPDATE speakers SET photo_path=?, photo_error=? WHERE id=?", (name, error, r["id"]))
        if name:
            ok += 1
        else:
            failed += 1
    conn.commit()
    return ok, failed
