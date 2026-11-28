"""Local web UI. Binds to 127.0.0.1 only."""
import csv
import io
from urllib.parse import urlparse

from flask import Flask, Response, abort, flash, redirect, render_template, request, send_from_directory, url_for

from . import config, db, gmail_sync


def create_app() -> Flask:
    app = Flask(__name__)
    # Only used to sign flash messages; the app is local and holds no sessions.
    app.secret_key = "local-only-flash-messages"

    @app.before_request
    def reject_cross_site_posts():
        # Stops other websites from firing requests at this local app.
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                abort(403)

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.template_filter("safe_url")
    def safe_url(value):
        """Return the URL only if it is http(s), so links from emails can't be javascript: URLs."""
        return value if value and urlparse(value).scheme in ("http", "https") else None

    @app.template_filter("date")
    def date(value):
        return (value or "")[:10]

    @app.route("/")
    def index():
        f = {k: request.args.get(k, "") for k in ("q", "tag", "status", "expertise", "slot", "backup")}
        sort = request.args.get("sort", "received")
        conn = db.connect()
        rows = db.list_submissions(conn, sort=sort, **f)
        options = db.filter_options(conn)
        total = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
        conn.close()
        return render_template("list.html", rows=rows, f=f, sort=sort, options=options, total=total,
                               statuses=config.STATUSES)

    @app.route("/s/<int:sid>")
    def detail(sid):
        conn = db.connect()
        sub = db.get_submission(conn, sid)
        conn.close()
        if sub is None:
            abort(404)
        return render_template("detail.html", s=sub, statuses=config.STATUSES, criteria=config.CRITERIA,
                               smin=config.SCORE_MIN, smax=config.SCORE_MAX)

    @app.post("/s/<int:sid>/review")
    def review(sid):
        status = request.form.get("status", "new")
        if status not in config.STATUSES:
            abort(400)
        scores = {}
        for key, _ in config.CRITERIA:
            raw = request.form.get(key, "")
            if raw:
                try:
                    val = int(raw)
                except ValueError:
                    abort(400)
                if not config.SCORE_MIN <= val <= config.SCORE_MAX:
                    abort(400)
                scores[key] = val
        conn = db.connect()
        if db.get_submission(conn, sid) is None:
            abort(404)
        db.save_review(conn, sid, status, request.form.get("notes", "").strip(),
                       scores, request.form.get("comment", "").strip())
        conn.commit()
        conn.close()
        flash("Saved")
        return redirect(url_for("detail", sid=sid))

    @app.post("/sync")
    def sync():
        try:
            stats = gmail_sync.sync(log=lambda *_: None)
            flash(f"Sync done: {stats['new']} new, {stats['ignored']} ignored (Re:/Fwd:), "
                  f"{stats['warnings']} with parse warnings, photos {stats['photos_ok']} ok / {stats['photos_failed']} failed.")
        except gmail_sync.SetupError as e:
            flash(str(e))
        except Exception as e:  # network or auth problems: show them instead of a stack trace
            flash(f"Sync failed: {type(e).__name__}: {e}")
        return redirect(url_for("index"))

    @app.route("/photos/<path:name>")
    def photo(name):
        return send_from_directory(config.PHOTO_DIR, name)

    @app.route("/export.csv")
    def export():
        conn = db.connect()
        rows = db.list_submissions(conn, sort="score")
        out = io.StringIO()
        w = csv.writer(out)
        cols = ["id", "received", "title", "speakers", "organisation", "tags", "audience", "expertise",
                "slot_length", "backup", "status", "score"] + [k for k, _ in config.CRITERIA] + ["comment", "notes"]
        w.writerow(cols)
        for r in rows:
            def cell(v):  # neutralise spreadsheet formulas in exported text
                return "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v
            w.writerow([cell(v) for v in [
                r["id"], date_(r["received_at"]), r["title"], r["speaker_names"], r["organisation"], r["tag_list"],
                r["audience"], r["expertise"], r["slot_length"], {1: "yes", 0: "no"}.get(r["backup"], ""),
                r["status"], r["score"], *[r[k] for k, _ in config.CRITERIA], r["rating_comment"], r["notes"]]])
        conn.close()
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=submissions.csv"})

    return app


def date_(value):
    return (value or "")[:10]
