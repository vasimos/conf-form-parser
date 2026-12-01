"""Fetch submission emails from Gmail (read-only) into the local database."""
import base64
import json
import os
from datetime import datetime, timezone

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from . import config, db, photos
from .parser import extract_links, parse_email

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class SetupError(Exception):
    pass


def get_service():
    creds = None
    if config.TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(config.TOKEN_PATH), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                creds = None
        if not creds or not creds.valid:
            if not config.CREDENTIALS_PATH.exists():
                raise SetupError(
                    f"Missing {config.CREDENTIALS_PATH}. Follow the Gmail setup steps in the README.")
            flow = InstalledAppFlow.from_client_secrets_file(str(config.CREDENTIALS_PATH), SCOPES)
            creds = flow.run_local_server(port=0)
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        config.TOKEN_PATH.write_text(creds.to_json())
        os.chmod(config.TOKEN_PATH, 0o600)
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _collect_parts(payload: dict, out: dict) -> None:
    mime = payload.get("mimeType", "")
    data = payload.get("body", {}).get("data")
    if data and mime in ("text/plain", "text/html"):
        out.setdefault(mime, _decode(data))
    for part in payload.get("parts", []) or []:
        _collect_parts(part, out)


def extract_body(message: dict) -> tuple[str, bool, list]:
    """Return (body, is_html, links). Prefers text/plain when it contains the form answers.

    `links` always comes from the HTML part: the plain-text part often shows a link only as its
    visible text (e.g. a photo's file name) while the real URL exists only in the HTML.
    """
    parts: dict = {}
    _collect_parts(message["payload"], parts)
    plain, html = parts.get("text/plain"), parts.get("text/html")
    links = extract_links(html) if html else []
    if plain and "talk title" in plain.lower():
        return plain, False, links
    if html:
        return html, True, links
    return plain or "", False, links


def _header(message: dict, name: str) -> str:
    for h in message["payload"].get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _list_ids(service, query: str):
    token = None
    while True:
        resp = service.users().messages().list(userId="me", q=query, pageToken=token, maxResults=500).execute()
        for m in resp.get("messages", []):
            yield m["id"]
        token = resp.get("nextPageToken")
        if not token:
            return


def sync(log=print) -> dict:
    """Import new submission emails. Safe to run repeatedly."""
    service = get_service()
    conn = db.connect()
    known = {r[0] for r in conn.execute("SELECT gmail_message_id FROM submissions")}
    known |= {r[0] for r in conn.execute("SELECT gmail_message_id FROM ignored_messages")}
    wanted = config.SUBJECT.strip().lower()
    stats = {"new": 0, "ignored": 0, "warnings": 0}

    # Gmail lists newest first, but submission numbers are the database ids. Fetch every new message,
    # then insert oldest first so the numbers follow the order the emails were received.
    fetched = []
    for msg_id in _list_ids(service, f'subject:"{config.SUBJECT}"'):
        if msg_id in known:
            continue
        msg = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        subject = _header(msg, "Subject")
        if subject.strip().lower() != wanted:  # skips "Re: ..." and "Fwd: ..." and lookalikes
            conn.execute("INSERT OR IGNORE INTO ignored_messages VALUES (?)", (msg_id,))
            stats["ignored"] += 1
            continue
        fetched.append((int(msg["internalDate"]), msg_id, subject, msg))
    fetched.sort(key=lambda t: (t[0], t[1]))

    for internal_ms, msg_id, subject, msg in fetched:
        body, is_html, links = extract_body(msg)
        parsed = parse_email(body, is_html, links)
        received = datetime.fromtimestamp(internal_ms / 1000, tz=timezone.utc).isoformat(timespec="seconds")
        db.insert_submission(conn, message_id=msg_id, thread_id=msg.get("threadId"), received_at=received,
                             subject=subject, body=body, is_html=is_html, parsed=parsed, links=links)
        conn.commit()
        stats["new"] += 1
        stats["warnings"] += bool(parsed["warnings"])
        log(f"Imported: {parsed['submission'].get('title') or '(no title)'}")

    conn.commit()
    stats["photos_ok"], stats["photos_failed"] = photos.fetch_pending(conn)
    conn.close()
    return stats


def reparse(log=print) -> int:
    """Re-run the parser on stored emails (after a parser change). Keeps ratings, status and notes."""
    conn = db.connect()
    rows = conn.execute("SELECT id, raw_body, raw_is_html, raw_links FROM submissions").fetchall()
    for r in rows:
        links = json.loads(r["raw_links"]) if r["raw_links"] else []
        db.apply_parsed(conn, r["id"], parse_email(r["raw_body"] or "", bool(r["raw_is_html"]), links))
    conn.commit()
    ok, failed = photos.fetch_pending(conn)
    log(f"Re-parsed {len(rows)} submissions; photos downloaded: {ok}, failed: {failed}")
    conn.close()
    return len(rows)


def refetch(log=print) -> int:
    """Download the stored emails from Gmail again (e.g. to pick up link addresses an older version
    did not keep), then re-parse them. Ratings, statuses and notes are kept."""
    from googleapiclient.errors import HttpError

    service = get_service()
    conn = db.connect()
    ids = conn.execute("SELECT id, gmail_message_id FROM submissions").fetchall()
    done = 0
    for r in ids:
        try:
            msg = service.users().messages().get(userId="me", id=r["gmail_message_id"], format="full").execute()
        except HttpError as e:
            log(f"Skipped #{r['id']}: Gmail returned {e.resp.status} (message deleted or no access?)")
            continue
        body, is_html, links = extract_body(msg)
        conn.execute("UPDATE submissions SET raw_body=?, raw_is_html=?, raw_links=? WHERE id=?",
                     (body, int(is_html), json.dumps(links), r["id"]))
        done += 1
    conn.commit()
    conn.close()
    log(f"Refreshed {done} of {len(ids)} stored emails from Gmail")
    return reparse(log)
