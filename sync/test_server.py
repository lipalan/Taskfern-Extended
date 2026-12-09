import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from server import SyncServer


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "sync.sqlite"
        self.token = "localTest" * 5
        self.server = SyncServer(0, self.database, self.token)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def request(self, method, body=None, revision=None, authenticated=True):
        headers = {}
        if authenticated:
            headers["Authorization"] = f"Bearer {self.token}"
        if revision is not None:
            headers["If-Match"] = revision
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, "/v1/snapshot", body, headers)
            response = conn.getresponse()
            return response.status, response.getheader("ETag"), response.read()
        finally:
            conn.close()

    def test_round_trip_and_retry(self):
        body = b'{"format":"taskfern-backup","version":1,"exportedAt":0,"tasks":[]}'
        status, empty, _ = self.request("GET")
        self.assertEqual(status, 204)
        status, saved, _ = self.request("PUT", body, empty)
        self.assertEqual(status, 204)
        self.assertEqual(self.request("GET"), (200, saved, body))
        self.assertEqual(self.request("PUT", body, empty)[:2], (204, saved))

    def test_stale_update_preserves_winner(self):
        original = self.request("GET")[1]
        first = json.dumps(dict(format="taskfern-backup", version=1, exportedAt=0, tasks=[]))
        second = first.replace('"tasks": []', '"tasks": [{"id": 1}]')
        self.assertEqual(self.request("PUT", first, original)[0], 204)
        self.assertEqual(self.request("PUT", second, original)[0], 412)
        self.assertEqual(self.request("GET")[2], first.encode())

    def test_rejects_unauthorized_and_unconditional_writes(self):
        self.assertEqual(self.request("GET", authenticated=False)[0], 401)
        self.assertEqual(self.request("PUT", b"{}")[0], 428)
        self.assertEqual(self.request("PUT", b"{}", self.request("GET")[1])[0], 400)
