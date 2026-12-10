import datetime as dt
import os
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from desktop import Document
from server import SyncServer


class DesktopTest(unittest.TestCase):
    def test_rejected_orphan_does_not_block_later_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            document = Document(Path(directory) / "state.json")
            task = document.add("Locally edited", None)
            orphan = {"id": 2, "taskId": task["id"] + 1, "offsetMinutes": 5}
            document.snapshot["reminders"] = [orphan]
            document.save()
            with patch("desktop.Remote") as remote:
                exchange = remote.return_value.exchange
                exchange.side_effect = [
                    ('"0"', None),
                    urllib.error.HTTPError(None, 422, "Invalid references", None, None),
                    ('"1"', None),
                ]
                self.assertTrue(document.sync("https://example.invalid/v1/snapshot", "unused", lambda _: None))
                self.assertEqual(exchange.call_args.args[1]["reminders"], [])
            reloaded = Document(document.path)
            self.assertEqual(reloaded.task(task["id"])["title"], "Locally edited")
            self.assertEqual(reloaded.snapshot, reloaded.baseline)
            self.assertEqual(len(list(document.path.parent.glob("conflict-*.json"))), 1)

    def test_upcoming_uses_cached_lessons_and_excludes_finished_or_unconfirmed_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            document = Document(Path(directory) / "state.json")
            document.snapshot["universityLessons"] = [
                dict(subject="Later", date="2026-12-11", start="09:00", end="10:00", status="scheduled"),
                dict(subject="Finished", date="2026-12-10", start="09:00", end="10:00", status="scheduled"),
                dict(subject="Current", date="2026-12-10", start="10:00", end="11:00", status="scheduled"),
                dict(subject="Unconfirmed", date="2026-12-10", start="11:00", end="12:00", status="unconfirmed"),
            ]
            upcoming = document.upcoming_lessons(dt.datetime(2026, 12, 10, 10, 30))
            self.assertEqual([lesson["subject"] for _, _, lesson in upcoming], ["Current", "Later"])
            document.snapshot["universityLessons"].append(
                dict(subject="Parallel", date="2026-12-10", start="10:15", end="11:00", status="scheduled"))
            in_class = document.schedule_window(dt.datetime(2026, 12, 10, 10, 30))
            self.assertEqual([lesson["subject"] for _, _, lesson in in_class], ["Current", "Later"])
            at_end = document.schedule_window(dt.datetime(2026, 12, 10, 11, 0))
            self.assertEqual([lesson["subject"] for _, _, lesson in at_end], ["Later"])

    def test_persistent_offline_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            document = Document(path)
            task = document.add("Offline", "2026-12-10")
            document.toggle(task["id"])
            reloaded = Document(path)
            self.assertTrue(reloaded.snapshot["tasks"][0]["completed"])
            reloaded.delete(task["id"])
            self.assertEqual(Document(path).agenda("2026-12-10"), [])

    def test_two_devices_exchange_over_tls_and_recover_conflict(self):
        destination = tempfile.TemporaryDirectory()
        self.addCleanup(destination.cleanup)
        root = Path(destination.name)
        cert, key = root / "cert.pem", root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        token = "localTest" * 5
        server = SyncServer(0, root / "server.sqlite", token)
        self.addCleanup(server.server_close)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"https://127.0.0.1:{server.server_port}/v1/snapshot"
        first = Document(root / "first/state.json")
        second = Document(root / "second/state.json")

        def unexpected_conflict(_):
            self.fail("Unexpected merge conflict")

        with patch.dict(os.environ, {"SSL_CERT_FILE": str(cert), "no_proxy": "127.0.0.1"}):
            task = first.add("Offline example", None)
            with self.assertRaises((urllib.error.URLError, OSError)):
                first.sync("https://127.0.0.1:1/v1/snapshot", token, unexpected_conflict)
            first = Document(first.path)
            self.assertEqual(first.task(task["id"])["title"], "Offline example")
            first.sync(url, token, unexpected_conflict)
            second.sync(url, token, unexpected_conflict)
            self.assertEqual(second.task(task["id"])["title"], "Offline example")
            second.toggle(task["id"])
            second.sync(url, token, unexpected_conflict)
            first.sync(url, token, unexpected_conflict)
            self.assertTrue(first.task(task["id"])["completed"])
            first.update(first.task(task["id"]), title="Renamed while offline")
            second.toggle(task["id"])
            first.sync(url, token, unexpected_conflict)
            second.sync(url, token, unexpected_conflict)
            self.assertEqual(second.task(task["id"])["title"], "Renamed while offline")
            self.assertFalse(second.task(task["id"])["completed"])
            first.sync(url, token, unexpected_conflict)
            first.update(first.task(task["id"]), title="First device")
            second.update(second.task(task["id"]), title="Second device")
            first.sync(url, token, unexpected_conflict)
            self.assertFalse(second.sync(url, token, lambda _: None))
            self.assertEqual(second.task(task["id"])["title"], "Second device")
            self.assertTrue(second.sync(url, token, lambda _: "server"))
            self.assertEqual(second.task(task["id"])["title"], "First device")
            self.assertEqual(len(list(second.path.parent.glob("conflict-*.json"))), 1)
            second.update(second.task(task["id"]), title="Edit after rejected snapshot")
            second.snapshot["reminders"] = [{"id": 9, "taskId": task["id"] + 1, "offsetMinutes": 5}]
            second.save()
            self.assertTrue(second.sync(url, token, unexpected_conflict))
            self.assertTrue(first.sync(url, token, unexpected_conflict))
            self.assertEqual(first.task(task["id"])["title"], "Edit after rejected snapshot")
            self.assertEqual(first.snapshot["reminders"], [])
            second.update(second.task(task["id"]), title="Next edit after recovery")
            self.assertTrue(second.sync(url, token, unexpected_conflict))
            self.assertTrue(first.sync(url, token, unexpected_conflict))
            self.assertEqual(first.task(task["id"])["title"], "Next edit after recovery")
