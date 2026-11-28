import pytest

from cfp import config, db
from cfp.parser import parse_email
from cfp.web import create_app
from tests import sample_emails as S


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "PHOTO_DIR", tmp_path / "photos")
    conn = db.connect()
    for i, body in enumerate([S.SINGLE, S.NO_RECORDING, S.TWO_SPEAKERS]):
        db.insert_submission(conn, message_id=f"m{i}", thread_id="t", received_at=f"2026-11-0{i+1}T10:00:00+00:00",
                             subject=config.SUBJECT, body=body, is_html=False, parsed=parse_email(body))
    conn.commit()
    conn.close()
    return create_app().test_client()


def test_list_and_filters(client):
    r = client.get("/")
    assert r.status_code == 200 and b"Awesome talk" in r.data
    assert b"possible duplicate" in r.data  # same speaker email in all three
    assert client.get("/?tag=Nope").data.count(b"Awesome talk") == 0
    assert client.get("/?q=Roe").data.count(b"Awesome talk") == 1


def test_detail_and_review(client):
    assert b"Jane" in client.get("/s/3").data
    r = client.post("/s/1/review", data={"relevance": "5", "quality": "4", "speaker": "3",
                                         "status": "shortlisted", "comment": "good", "notes": "n"},
                    follow_redirects=True)
    assert b"Saved" in r.data and b"4.0" in r.data
    assert b"shortlisted" in client.get("/").data


def test_invalid_review_rejected(client):
    assert client.post("/s/1/review", data={"relevance": "9", "status": "new"}).status_code == 400
    assert client.post("/s/1/review", data={"status": "bogus"}).status_code == 400
    assert client.get("/s/999").status_code == 404


def test_cross_site_post_blocked(client):
    r = client.post("/s/1/review", data={"status": "new"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_reparse_keeps_ratings(client):
    from cfp import gmail_sync
    client.post("/s/1/review", data={"relevance": "5", "status": "accepted"})
    gmail_sync.reparse(log=lambda *_: None)
    assert b"accepted" in client.get("/").data


def test_export(client):
    r = client.get("/export.csv")
    assert r.status_code == 200 and b"Awesome talk" in r.data


def test_extract_body_keeps_html_links_when_plain_is_used():
    import base64
    from cfp.gmail_sync import extract_body
    enc = lambda t: base64.urlsafe_b64encode(t.encode()).decode()
    msg = {"payload": {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": enc("Talk title\nT\n\nPhoto\nAda.png\n")}},
        {"mimeType": "text/html", "body": {"data": enc('<a href="https://x.example/Ada.png?s=1">Ada.png</a>')}}]}}
    body, is_html, links = extract_body(msg)
    assert not is_html and links == [["Ada.png", "https://x.example/Ada.png?s=1"]]


def test_submission_number_shown_and_searchable(client):
    assert b"#3" in client.get("/s/3").data
    page = client.get("/?q=%232").data  # "#2"
    assert page.count(b"/s/2") >= 1 and b"/s/1\"" not in page
