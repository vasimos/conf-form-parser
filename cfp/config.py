"""Local configuration. Everything can be overridden with environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Everything private (database, photos, OAuth token) lives in DATA_DIR, which is git-ignored.
DATA_DIR = Path(os.environ.get("CFP_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "submissions.db"
PHOTO_DIR = DATA_DIR / "photos"
TOKEN_PATH = DATA_DIR / "token.json"

# OAuth client file downloaded from Google Cloud (see README). Git-ignored.
CREDENTIALS_PATH = Path(os.environ.get("CFP_CREDENTIALS", ROOT / "credentials.json"))

# Only emails whose subject equals this (case-insensitive, no Re:/Fwd: prefix) are imported.
SUBJECT = os.environ.get("CFP_SUBJECT", "New Tally Form Submission for Call for speakers 2027")

HOST = os.environ.get("CFP_HOST", "127.0.0.1")
PORT = int(os.environ.get("CFP_PORT", "5050"))

STATUSES = ["new", "shortlisted", "accepted", "waitlist", "rejected"]
CRITERIA = [
    ("relevance", "Relevance"),
    ("quality", "Content quality"),
    ("speaker", "Speaker"),
]
SCORE_MIN, SCORE_MAX = 1, 5
