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

    def test_purging_a_task_cannot_publish_its_orphaned_reminder(self):
        baseline = dict(format="taskfern-backup", version=1, exportedAt=0,
                        tasks=[{"id": 5, "deletedAt": 3}], reminders=[{"id": 2, "taskId": 5}])
        initial = self.request("GET")[1]
        status, revision, _ = self.request("PUT", json.dumps(baseline), initial)
        self.assertEqual(status, 204, "A trashed task can still be restored with its reminders")
        purged = {**baseline, "tasks": []}
        self.assertEqual(self.request("PUT", json.dumps(purged), revision)[0], 422)
        self.assertEqual(json.loads(self.request("GET")[2]), baseline)
        purged["reminders"] = []
        self.assertEqual(self.request("PUT", json.dumps(purged), revision)[0], 204)

    def test_all_collections_survive_edits_deletes_and_a_server_restart(self):
        groups = {
            "taskLists": {"id": 1, "name": "list"},
            "tasks": {"id": 1, "listId": 1, "title": "task"},
            "subtasks": {"id": 1, "taskId": 1, "title": "step"},
            "reminders": {"id": 1, "taskId": 1, "offsetMinutes": 10},
            "occurrenceLog": {"id": 1, "taskId": 1, "occurrenceDate": "2026-12-10"},
            "shoppingLists": {"id": 1, "name": "shopping"},
            "shoppingItems": {"id": 1, "listId": 1, "name": "item"},
            "itemMemory": {"nameKey": "item", "name": "Item"},
            "routines": {"id": 1, "name": "routine"},
            "routineSteps": {"id": 1, "routineId": 1, "title": "step"},
            "routineChecks": {"stepId": 1, "routineId": 1, "date": "2026-12-10"},
            "templates": {"id": 1, "name": "template"},
            "focusSessions": {"id": 1, "taskId": 1, "durationSeconds": 60},
            "universityLessons": {"id": "test-lesson", "subject": "Lesson"},
        }
        envelope = dict(format="taskfern-backup", version=1, exportedAt=0)
        seeded = {**envelope, **{name: [row] for name, row in groups.items()}}
        original = self.request("GET")[1]
        status, common, _ = self.request("PUT", json.dumps(seeded), original)
        self.assertEqual(status, 204)
        self.assertEqual(json.loads(self.request("GET")[2]), seeded)

        left = {**envelope, **{name: [{**row, "left": True}] for name, row in groups.items()}}
        right = {**envelope, **{name: [{**row, "right": True}] for name, row in groups.items()}}
        self.assertEqual(self.request("PUT", json.dumps(left), common)[0], 204)
        status, current, preview = self.request("POST", json.dumps(right), common)
        self.assertEqual(status, 200)
        self.assertEqual(self.request("PUT", preview, current)[0], 204)
        self.assertEqual(json.loads(preview), {
            **envelope, **{name: [{**row, "left": True, "right": True}] for name, row in groups.items()},
        })

        running = self.server
        self.server = SyncServer(0, self.database, self.token)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        try:
            status, revision, body = self.request("GET")
            self.assertEqual((status, body), (200, preview))
            cleared = {**envelope, **{name: [] for name in groups}}
            self.assertEqual(self.request("PUT", json.dumps(cleared), revision)[0], 204)
            self.assertEqual(json.loads(self.request("GET")[2]), cleared)
        finally:
            self.server.shutdown()
            self.server.server_close()
            self.server = running
