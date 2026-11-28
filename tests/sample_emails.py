"""Fake sample submissions (no real data)."""

SINGLE = """First name
John

Last name
Doe

Email address
john.doe@gmail.com

Phone number
+4622222222

Role or job title
Chief AI Officer

Organisation
AI Super Brand

LinkedIn profile
https://linkedin.com/in/hahaha

Bio
Great biography.

Second paragraph of the bio.

Photo
https://example.com/image.jpg

Recording of a previous talk
https://youtube.com/watch?v=example

Add a second speaker?
No

Talk title
Awesome talk

Talk abstract
Awesome talk abstract
over two lines.

Target audience
Data scientists, CEOs

Target audience expertise
For practitioners

Topic tags
AI agents, Business and strategy

Preferred slot length
25 minutes

I am available as a backup speaker
No
"""

# Same submission, but the optional recording question was left empty -> header missing entirely.
NO_RECORDING = SINGLE.replace("Recording of a previous talk\nhttps://youtube.com/watch?v=example\n\n", "")

# NOTE: the "(second)" label format is an assumption based on the project description.
# Replace with a real second-speaker email once available.
TWO_SPEAKERS = SINGLE.replace("Add a second speaker?\nNo", "Add a second speaker?\nYes") + """
First name (second)
Jane

Last name (second)
Roe

Email address (second)
jane.roe@example.com

Role or job title (second)
CTO

Organisation (second)
Other Corp

Bio (second)
Second speaker bio.
"""

HTML = """<html><body><table>
<tr><td>First name</td></tr><tr><td>Ada</td></tr>
<tr><td>Last name</td></tr><tr><td>Lovelace</td></tr>
<tr><td>Email address</td></tr><tr><td>ada@example.com</td></tr>
<tr><td>Talk title</td></tr><tr><td>Engines &amp; analysis</td></tr>
<tr><td>Topic tags</td></tr><tr><td>History, AI agents</td></tr>
<tr><td>Add a second speaker?</td></tr><tr><td>No</td></tr>
</table></body></html>"""
