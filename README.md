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
- `python run.py renumber`: renumber submissions 1..N in the order they were received. New syncs already number oldest first; run this once on a database created by an older version. Ratings, statuses and notes move with their submission, but numbers you wrote down earlier may change.
- `python run.py reparse`: re-run the parser on stored emails after a parser change. Ratings, statuses and notes are kept.
- Start from scratch: stop the app, delete the `data/` folder contents, sync again.

## Gmail access

The app reads your mailbox through the Gmail API with **read-only** access (`gmail.readonly`). Each person signs in with their own account, and their emails and sign-in token stay on their own machine.

The API needs an OAuth client file, `credentials.json`, in the project root (next to `run.py`). It is git-ignored and must never be committed.

### If someone already set the project up: get `credentials.json` from them

Ask the project owner for the file (through a private channel, not the repo), put it in the project root, then:

1. Run the app and click **Sync from Gmail** (or run `python run.py sync`).
2. A browser window opens. Sign in with **your own account** and approve read-only access.

That creates your personal `token.json` in `data/`. Never share `token.json` or the `data/` folder: they give access to your mailbox and the submission data. The `credentials.json` file only identifies the app and contains no personal data, but if it ever leaks outside the group, the owner can reset its secret in the Cloud Console and hand out a new file.

If the project uses the *Internal* audience (see below), only people in the same Google Workspace organisation can sign in.

### If you are the first to set it up: create `credentials.json` (once per group)

The app uses your own Google Cloud project (free). Only one person per group needs to do this.

**If you have a Google Workspace account (work or organisation account), use it for all of these steps.** It lets you choose the *Internal* audience, which means no test-user list, no "unverified app" warning and no weekly re-login. Everyone who runs the app must then be in the same Workspace organisation.

1. Go to <https://console.cloud.google.com/> signed in with that account and create a project (any name).
2. **APIs & Services → Library**: enable the **Gmail API**.
3. **APIs & Services → OAuth consent screen** (Google may call it "Google Auth Platform"): fill in the app name and your email, and choose **Internal** as the audience.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID → Desktop app**.
5. Download the JSON and save it as `credentials.json` in the project root, then share it with your collaborators as described above.
6. Run a sync and approve the access in the browser window that opens.

If you see "access blocked" or "admin approval required", ask a Workspace admin to allow the app under Admin console → Security → Access and data control → API controls.

<details>
<summary>Not on a Workspace account, or collaborators from other organisations? Use the External audience instead</summary>

In step 3 choose **External** and, under **Audience / Test users**, add the Gmail address of everyone who will use the app. Google then shows an "unverified app" warning because it is your own app in testing mode; choose Advanced and continue. In testing mode the authorisation expires after about 7 days, after which the app simply asks you to sign in again.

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

**Photo download fails with `SSLError` / "certificate not trusted".** Some company networks re-sign HTTPS traffic with their own certificate. The app uses your operating system's certificate store (via the `truststore` package), which normally fixes this. If it still fails, point Python at your company's CA file, then run `python run.py photos`:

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
