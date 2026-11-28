from cfp.parser import parse_email
from tests import sample_emails as S


def test_single_speaker_all_fields():
    p = parse_email(S.SINGLE)
    s, sp = p["submission"], p["speakers"]
    assert p["warnings"] == []
    assert s["title"] == "Awesome talk"
    assert s["abstract"] == "Awesome talk abstract\nover two lines."
    assert s["tags"] == ["AI agents", "Business and strategy"]
    assert s["slot_length"] == "25 minutes"
    assert s["backup"] is False and s["has_second"] is False
    assert s["recording_url"] == "https://youtube.com/watch?v=example"
    assert len(sp) == 1
    assert sp[0]["first_name"] == "John" and sp[0]["email"] == "john.doe@gmail.com"
    assert sp[0]["bio"] == "Great biography.\n\nSecond paragraph of the bio."
    assert sp[0]["photo_url"] == "https://example.com/image.jpg"


def test_missing_optional_recording_is_none_not_error():
    p = parse_email(S.NO_RECORDING)
    assert p["submission"]["recording_url"] is None
    assert p["warnings"] == []


def test_second_speaker():
    p = parse_email(S.TWO_SPEAKERS)
    assert p["submission"]["has_second"] is True
    assert [s["position"] for s in p["speakers"]] == [1, 2]
    assert p["speakers"][1]["first_name"] == "Jane"
    assert p["speakers"][1]["organisation"] == "Other Corp"
    assert p["speakers"][0]["first_name"] == "John"
    assert p["warnings"] == []


def test_second_speaker_announced_but_missing_warns():
    p = parse_email(S.SINGLE.replace("Add a second speaker?\nNo", "Add a second speaker?\nYes"))
    assert any("Second speaker" in w for w in p["warnings"])


def test_html_body():
    p = parse_email(S.HTML, is_html=True)
    assert p["submission"]["title"] == "Engines & analysis"
    assert p["speakers"][0]["last_name"] == "Lovelace"
    assert p["submission"]["tags"] == ["History", "AI agents"]


def test_garbage_does_not_raise():
    p = parse_email("hello, nothing to see here")
    assert p["warnings"]
    assert p["speakers"][0]["position"] == 1


def test_html_link_text_is_filename_url_comes_from_href():
    html = ("<p>First name</p><p>Ada</p><p>Photo</p>"
            '<p><a href="https://storage.example/private/Ada.png?id=1&amp;sig=2">Ada.png</a></p>'
            "<p>Talk title</p><p>T</p>")
    p = parse_email(html, is_html=True)
    assert p["speakers"][0]["photo_url"] == "https://storage.example/private/Ada.png?id=1&sig=2"


def test_markdown_style_link_gives_url():
    text = "Photo\n[Ada.png](https://storage.example/x.png?a=1&b=2)\n\nTalk title\nT\n"
    assert parse_email(text)["speakers"][0]["photo_url"] == "https://storage.example/x.png?a=1&b=2"


def test_plain_text_shows_filename_only_url_comes_from_html_links():
    from cfp.parser import extract_links
    html = '<p>Photo</p><p><a href="https://storage.example/private/Ada.png?id=1&amp;sig=2">Ada.png</a></p>'
    links = extract_links(html)
    assert links == [["Ada.png", "https://storage.example/private/Ada.png?id=1&sig=2"]]
    plain = "First name\nAda\n\nPhoto\nAda.png\n\nTalk title\nT\n"
    assert parse_email(plain, links=links)["speakers"][0]["photo_url"] == links[0][1]
    # without the links it stays a file name (so the UI can explain why no photo was downloaded)
    assert parse_email(plain)["speakers"][0]["photo_url"] == "Ada.png"


def test_multiple_photos_first_one_is_used():
    links = [["a.png", "https://s.example/a.png?t=1"], ["b.png", "https://s.example/b.png?t=2"]]
    # one per line, shown as file names (plain text) -> first resolved through the HTML links
    plain = "First name\nAda\n\nPhoto\na.png\nb.png\n\nTalk title\nT\n"
    assert parse_email(plain, links=links)["speakers"][0]["photo_url"] == links[0][1]
    # comma separated on one line
    plain = "First name\nAda\n\nPhoto\na.png, b.png\n\nTalk title\nT\n"
    assert parse_email(plain, links=links)["speakers"][0]["photo_url"] == links[0][1]
    # HTML body, two anchors
    html = ("<p>First name</p><p>Ada</p><p>Photo</p>"
            '<p><a href="https://s.example/a.png?t=1">a.png</a></p><p><a href="https://s.example/b.png?t=2">b.png</a></p>'
            "<p>Talk title</p><p>T</p>")
    assert parse_email(html, is_html=True)["speakers"][0]["photo_url"] == "https://s.example/a.png?t=1"
    # no link information at all: first file name, not "a.png b.png"
    assert parse_email("Photo\na.png\nb.png\n")["speakers"][0]["photo_url"] == "a.png"
