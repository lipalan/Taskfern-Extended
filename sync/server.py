"""Single-account Taskfern snapshot service. Run behind a TLS reverse proxy."""

import argparse
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from merge import MergeConflict, merge_snapshots, validate_references

LIMIT = 16 * 1024 * 1024
PATH = "/v1/snapshot"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def reply(self, status, revision=None, body=b""):
        self.send_response(status)
        if revision is not None:
            self.send_header("ETag", f'"{revision}"')
        self.send_header("Cache-Control", "no-store")
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        if body:
            self.send_header("Content-Type", "application/json")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def authorized(self):
        if self.path != PATH:
            self.reply(404)
            return False
        header = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(header, self.server.authorization):
            self.reply(401)
            return False
        return True

    def do_GET(self):
        if self.authorized():
            with closing(sqlite3.connect(self.server.database)) as db:
                revision, body = db.execute("SELECT rev, body FROM snapshot").fetchone()
            self.reply(204 if body is None else 200, revision, body or b"")

    def read_snapshot(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= LIMIT:
            self.reply(413)
            return None
        try:
            body = self.rfile.read(length)
            value = json.loads(body.decode("utf-8"))
            if (len(body) != length or not isinstance(value, dict)
                    or value.get("format") != "taskfern-backup"
                    or type(value.get("version")) is not int or value["version"] != 1
                    or type(value.get("exportedAt")) is not int or value["exportedAt"] != 0
                    or value.get("settings") is not None):
                raise ValueError("Invalid snapshot envelope")
        except (ValueError, RecursionError):
            self.reply(400)
            return None
        return body, value

    def do_POST(self):
        if not self.authorized():
            return
        expected = self.headers.get("If-Match")
        if expected is None:
            self.reply(428)
            return
        incoming = self.read_snapshot()
        if incoming is None:
            return
        with closing(sqlite3.connect(self.server.database)) as db, db:
            db.execute("BEGIN")
            revision, body = db.execute("SELECT rev, body FROM snapshot").fetchone()
            ancestor = db.execute("SELECT body FROM history WHERE rev = ?", (expected.strip('"'),)).fetchone()
        if ancestor is None or body is None:
            self.reply(409)
            return
        try:
            merged = merge_snapshots(json.loads(ancestor[0]), incoming[1], json.loads(body))
            candidate = json.dumps(merged, ensure_ascii=False, allow_nan=False).encode()
            if len(candidate) > LIMIT:
                raise MergeConflict()
        except (ValueError, RecursionError):
            self.reply(409)
            return
        self.reply(200, revision, candidate)

    def do_PUT(self):
        if not self.authorized():
            return
        expected = self.headers.get("If-Match")
        if expected is None:
            self.reply(428)
            return
        incoming = self.read_snapshot()
        if incoming is None:
            return
        body, snapshot = incoming
        try:
            validate_references(snapshot)
            valid = True
        except MergeConflict:
            valid = False
        with closing(sqlite3.connect(self.server.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            revision, previous = db.execute("SELECT rev, body FROM snapshot").fetchone()
            if not valid:
                status = 422
            elif body == previous:
                status = 204
            elif expected != f'"{revision}"':
                status = 412
            else:
                if previous is not None:
                    db.execute("INSERT INTO history VALUES (?, ?)", (revision, previous))
                    db.execute("DELETE FROM history WHERE rowid NOT IN "
                               "(SELECT rowid FROM history ORDER BY rowid DESC LIMIT 8)")
                revision = secrets.token_hex(16)
                db.execute("UPDATE snapshot SET rev = ?, body = ?", (revision, body))
                status = 204
        self.reply(status, revision)


class SyncServer(ThreadingHTTPServer):
    def __init__(self, port, database, token):
        if len(token) < 32 or not token.isascii() or not token.isalnum():
            raise ValueError("Use a random alphanumeric token of at least 32 characters")
        self.authorization = f"Bearer {token}".encode()
        self.database = database
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS snapshot (rev TEXT NOT NULL, body BLOB)")
            db.execute("CREATE TABLE IF NOT EXISTS history (rev TEXT PRIMARY KEY, body BLOB NOT NULL)")
            db.execute("INSERT INTO snapshot SELECT '0', NULL WHERE NOT EXISTS (SELECT 1 FROM snapshot)")
        super().__init__(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    token_file = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "sync-token"
    with SyncServer(args.port, args.database, token_file.read_text().strip()) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
