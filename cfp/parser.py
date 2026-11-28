"""Parse a submission email body into structured fields. Purely local, no AI, no network.

The email is a sequence of "label" lines, each followed by the answer. Optional questions that
were left empty are missing from the email entirely, so absent labels simply become None.
Second-speaker questions use the same labels with a "(second)" suffix.
"""
import re
from html.parser import HTMLParser

SPEAKER_LABELS = {
    "first name": "first_name",
    "last name": "last_name",
    "email address": "email",
    "phone number": "phone",
    "role or job title": "role",
    "organisation": "organisation",
    "organization": "organisation",
    "linkedin profile": "linkedin",
    "bio": "bio",
    "photo": "photo_url",
}
SUBMISSION_LABELS = {
    "recording of a previous talk": "recording_url",
    "add a second speaker?": "has_second",
    "talk title": "title",
    "talk abstract": "abstract",
    "target audience": "audience",
    "target audience expertise": "expertise",
    "topic tags": "tags",
    "preferred slot length": "slot_length",
    "i am available as a backup speaker": "backup",
}
# Answers that legitimately span several lines; every other answer is its first paragraph.
MULTILINE = {"bio", "abstract"}
BOOLEAN = {"has_second", "backup"}
URL_FIELDS = {"photo_url", "recording_url", "linkedin"}
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
SECOND_RE = re.compile(r"\s*\((?:second|2nd)\)\s*$", re.IGNORECASE)
BLOCK_TAGS = {"p", "div", "br", "tr", "td", "th", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._skip = [], 0
        self._href, self._anchor_start = None, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a":
            self._href, self._anchor_start = dict(attrs).get("href"), len(self.parts)
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a":
            # A link whose visible text is a file name (e.g. "photo.png"): keep the real URL too.
            if self._href and self._href.startswith(("http://", "https://")):
                if self._href not in "".join(self.parts[self._anchor_start:]):
                    self.parts.append(" " + self._href)
            self._href = None
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


class _LinkExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self._href, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = " ".join("".join(self._text).split())
            if text and self._href.startswith(("http://", "https://")):
                self.links.append([text, self._href])
            self._href = None


def extract_links(html: str) -> list:
    """[[visible text, href], ...] for every http(s) link in an HTML email body."""
    p = _LinkExtractor()
    p.feed(html)
    return p.links


def html_to_text(html: str) -> str:
    p = _TextExtractor()
    p.feed(html)
    return "".join(p.parts)


def _normalise_label(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip().rstrip(":")).lower()


def _classify(line: str):
    """Return (kind, key, is_second) if the line is a known label, else None."""
    norm = _normalise_label(line)
    is_second = bool(SECOND_RE.search(norm))
    base = SECOND_RE.sub("", norm).strip()
    if base in SPEAKER_LABELS:
        return "speaker", SPEAKER_LABELS[base], is_second
    if not is_second and base in SUBMISSION_LABELS:
        return "submission", SUBMISSION_LABELS[base], False
    return None


def _first_url(lines: list, link_by_text: dict) -> str | None:
    """First URL in an answer. Handles several links (one per line or comma-separated), links shown
    as their visible text (file name, resolved through the HTML links), and "text (url)" forms."""
    for line in (l.strip() for l in lines if l.strip()):
        m = URL_RE.search(line)
        if m:
            return m.group(0)
        if line in link_by_text:
            return link_by_text[line]
        for part in (p.strip() for p in line.split(",")):
            if part in link_by_text:
                return link_by_text[part]
    return None


def _to_bool(value):
    v = (value or "").strip().lower()
    if v in ("yes", "y", "true"):
        return True
    if v in ("no", "n", "false"):
        return False
    return None


def _clean_answer(key: str, lines: list) -> str | None:
    text = "\n".join(l.rstrip() for l in lines).strip()
    if not text:
        return None
    if key in MULTILINE:
        return re.sub(r"\n{3,}", "\n\n", text)
    first_paragraph = re.split(r"\n\s*\n", text)[0]
    return " ".join(l.strip() for l in first_paragraph.splitlines() if l.strip()) or None


def parse_email(body: str, is_html: bool = False, links: list | None = None) -> dict:
    """Return {"submission": {...}, "speakers": [{...}, ...], "warnings": [...]}.

    `links` ([[text, href], ...] from the HTML version of the email) is used when the plain-text
    version only shows a link's visible text, such as a photo's file name.
    """
    link_by_text = {t: h for t, h in (links or [])}
    text = html_to_text(body) if is_html else body
    text = text.replace("\r\n", "\n").replace("\xa0", " ")

    # Split into (kind, key, is_second, answer_lines) sections.
    sections, current = [], None
    for line in text.split("\n"):
        hit = _classify(line) if line.strip() else None
        if hit:
            current = [*hit, []]
            sections.append(current)
        elif current is not None:
            current[3].append(line)

    submission, speakers = {}, {False: {}, True: {}}
    for kind, key, is_second, lines in sections:
        value = _clean_answer(key, lines)
        if value and key in URL_FIELDS:  # several links or file names -> the first real URL
            first_line = next((l.strip() for l in lines if l.strip()), value)
            value = _first_url(lines, link_by_text) or first_line
        if kind == "submission":
            submission.setdefault(key, value)
        else:
            speakers[is_second].setdefault(key, value)

    # Fields whose label is absent from the email (e.g. an optional question left empty) become None.
    submission = {**{k: None for k in SUBMISSION_LABELS.values()}, **submission}
    for key in BOOLEAN:
        submission[key] = _to_bool(submission.get(key))
    tags = submission.get("tags") or ""
    submission["tags"] = list(dict.fromkeys(t.strip() for t in tags.split(",") if t.strip()))

    warnings = []
    if not submission.get("title"):
        warnings.append("Missing talk title")
    first = speakers[False]
    for key, label in (("first_name", "first name"), ("last_name", "last name"), ("email", "email address")):
        if not first.get(key):
            warnings.append(f"Missing speaker {label}")
    blank = {k: None for k in SPEAKER_LABELS.values()}
    speaker_list = [{**blank, **first, "position": 1}]
    if speakers[True]:
        speaker_list.append({**blank, **speakers[True], "position": 2})
    if submission.get("has_second") and not speakers[True]:
        warnings.append("Second speaker announced but no second-speaker fields found")
    if not sections:
        warnings.append("No known fields found in email")
    return {"submission": submission, "speakers": speaker_list, "warnings": warnings}
