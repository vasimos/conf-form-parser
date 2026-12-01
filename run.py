#!/usr/bin/env python3
"""Entry point.  python run.py [serve|sync|reparse|refetch|photos|renumber]"""
import argparse

from cfp import config


def main():
    ap = argparse.ArgumentParser(description="Conference submission rating app (local only)")
    ap.add_argument("command", nargs="?", default="serve", choices=["serve", "sync", "reparse", "refetch", "photos", "renumber"])
    args = ap.parse_args()

    if args.command == "serve":
        from cfp.web import create_app
        print(f"Open http://{config.HOST}:{config.PORT}")
        create_app().run(host=config.HOST, port=config.PORT, debug=False)
    elif args.command == "sync":
        from cfp import gmail_sync
        print(gmail_sync.sync())
    elif args.command == "photos":
        from cfp import db, photos
        conn = db.connect()
        ok, failed = photos.fetch_pending(conn)
        print(f"Photos downloaded: {ok}, failed: {failed}")
        for r in conn.execute("SELECT submission_id, position, photo_error FROM speakers WHERE photo_error IS NOT NULL"):
            print(f"  submission #{r['submission_id']} speaker {r['position']}: {r['photo_error']}")
    elif args.command == "renumber":
        from cfp import db
        conn = db.connect()
        print(f"Renumbered {db.renumber(conn)} submissions (1..N in received order)")
    elif args.command == "refetch":
        from cfp import gmail_sync
        gmail_sync.refetch()
    else:
        from cfp import gmail_sync
        gmail_sync.reparse()


if __name__ == "__main__":
    main()
