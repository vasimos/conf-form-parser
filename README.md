# Conference submission rating app

A small **local-only** app for organising and rating talk submissions that arrive by email
(Tally form: "New Tally Form Submission for Call for speakers 2027").

- Fetches the submission emails from **your own Gmail** (read-only) into a **local SQLite database**.
- Parses them with plain Python. **No AI or other external service ever sees submission data.**
- Browse, filter, search, rate (relevance, content quality, speaker 1–5), set a status, add notes, export CSV.
- Everything private (database, photos, Gmail token) lives in `data/`, which is git-ignored, as are `credentials.json` and `token.json`.

Each collaborator runs the app on their own machine against their own mailbox, so everyone can regenerate the database locally. Ratings are personal and not shared.

## Run it

Requires Python 3.10+ (nothing to compile). Pick one of the two ways to install.

**With [uv](https://docs.astral.sh/uv/) (recommended, fast):**

```bash
uv venv                            # creates .venv (uv picks a suitable Python)
source .venv/bin/activate          # Windows: .venv\Scripts\activate
uv pip install -r requirements.txt
python run.py                      # opens on http://127.0.0.1:5050
```

Or skip activating the environment and let uv do it for you:

```bash
uv run --with-requirements requirements.txt python run.py
```

(Tests: `uv run --with-requirements requirements.txt pytest`.)

**With plain pip:**

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                      # opens on http://127.0.0.1:5050
```

Click **Sync from Gmail** in the app (or run `python run.py sync`). The first time, a browser window asks you to authorise read-only access to your Gmail.

Other commands:

- `python run.py sync`: import new submission emails (safe to repeat; already-imported emails are skipped).
- `python run.py photos`: retry photo downloads and print the reason for any that fail (also shown on each submission's page).
- `python run.py refetch`: download the stored emails from Gmail again and re-parse them (needed once after upgrading from the first version, so photo link addresses are picked up). Ratings, statuses and notes are kept.
- `python run.py reparse`: re-run the parser on stored emails after a parser change. Ratings, statuses and notes are kept.
- Start from scratch: stop the app, delete the `data/` folder contents, sync again.

## One-time Gmail setup (per collaborator)

The app uses the Gmail API with your own Google Cloud credentials (free). These are never committed.

**If you have a Google Workspace account (for example your work or organisation account), use it for all of these steps.** It lets you choose the *Internal* audience, which means no test-user list, no "unverified app" warning and no weekly re-login. Everyone who runs the app must then be in the same Workspace organisation.

1. Go to <https://console.cloud.google.com/> signed in with that account and create a project (any name).
2. **APIs & Services → Library**: enable the **Gmail API**.
3. **APIs & Services → OAuth consent screen** (Google may call it "Google Auth Platform"): fill in the app name and your email, and choose **Internal** as the audience.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID → Desktop app**.
5. Download the JSON and save it as `credentials.json` in the project root (next to `run.py`).
6. Run a sync and approve the access in the browser window that opens.

The only scope requested is `gmail.readonly`.

If you see "access blocked" or "admin approval required", ask a Workspace admin to allow the app under Admin console → Security → Access and data control → API controls.

<details>
<summary>Not on a Workspace account, or collaborators from other organisations? Use the External audience instead</summary>

In step 3 choose **External** and, under **Audience / Test users**, add your own Gmail address. Google then shows an "unverified app" warning because it is your own app in testing mode; choose Advanced and continue. In testing mode the authorisation expires after about 7 days, after which the app simply asks you to sign in again.

</details>

## Which emails are imported

Emails whose subject is exactly `New Tally Form Submission for Call for speakers 2027` (case-insensitive). Replies and forwards (`Re:`, `Fwd:`) are ignored. Change the subject with the `CFP_SUBJECT` environment variable. Each Gmail message is imported once, even when messages sit in the same thread.

## Behaviour worth knowing

- **Optional questions** left empty are missing from the email; they are stored as empty and never cause errors (e.g. "Recording of a previous talk").
- **Second speaker**: fields with a `(second)` suffix (e.g. `First name (second)`) become a second speaker.
- **Possible duplicates**: submissions sharing a speaker email or the same title are all kept and flagged.
- **Photos** are downloaded from the link in the email into `data/photos/` and shown in the app. Only http(s) links to public hosts that return an image are fetched; otherwise the link is shown instead.
- Emails that can't be fully parsed are still imported and marked "check parsing".
- The server only listens on `127.0.0.1`.

## Troubleshooting

**Photo download fails with `SSLError` / "certificate not trusted".** Some company networks re-sign HTTPS traffic with their own certificate. The app uses your operating system's certificate store (via the `truststore` package), which normally fixes this; run `pip install -r requirements.txt` again if you installed before this was added. If it still fails, point Python at your company's CA file, then run `python run.py photos`:

```bash
export REQUESTS_CA_BUNDLE=/path/to/company-ca.pem     # Windows (PowerShell): $env:REQUESTS_CA_BUNDLE="C:\path\company-ca.pem"
```

Never disable certificate checking. The photo links contain private access tokens.

## Tests

```bash
pytest
```

Tests use made-up sample submissions only (`tests/sample_emails.py`). Please never commit real submissions.

## Configuration (environment variables)

| Variable | Default |
| --- | --- |
| `CFP_SUBJECT` | `New Tally Form Submission for Call for speakers 2027` |
| `CFP_DATA_DIR` | `./data` |
| `CFP_CREDENTIALS` | `./credentials.json` |
| `CFP_PORT` / `CFP_HOST` | `5050` / `127.0.0.1` |

## License

[MIT](LICENSE)
