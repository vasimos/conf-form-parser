import http.server
import threading

import pytest

from cfp import config, photos

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/octet"):      # generic content type, like many private storages
            self._send(200, "application/octet-stream", PNG)
        elif self.path.startswith("/redirect"):
            self.send_response(302); self.send_header("Location", "/octet.png"); self.end_headers()
        elif self.path.startswith("/html"):
            self._send(200, "text/html", b"<html>login</html>")
        else:
            self._send(403, "text/plain", b"no")

    def _send(self, code, ctype, body):
        self.send_response(code); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PHOTO_DIR", tmp_path)
    monkeypatch.setattr(photos, "_is_public_http_url", lambda u: True)  # test server is on localhost
    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_generic_content_type_is_accepted_by_content(server):
    name, err = photos.download_photo(server + "/octet.png?token=1")
    assert err is None and name.endswith(".png") and (config.PHOTO_DIR / name).read_bytes() == PNG


def test_redirect_followed(server):
    assert photos.download_photo(server + "/redirect")[1] is None


def test_failures_explain_why(server):
    assert "HTTP 403" in photos.download_photo(server + "/denied")[1]
    assert "text/html" in photos.download_photo(server + "/html")[1]
    assert "no http(s) link" in photos.download_photo("Ada.png")[1]
