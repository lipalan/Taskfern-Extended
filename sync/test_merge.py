import unittest

from merge import MergeConflict, merge_snapshots


def snapshot(*tasks):
    return {"format": "taskfern-backup", "version": 1, "exportedAt": 0, "tasks": list(tasks)}


class MergeTest(unittest.TestCase):
    def test_disjoint_edits_survive(self):
        first = {"id": 1, "title": "first"}
        second = {"id": 2, "title": "second"}
        local = {**first, "title": "renamed"}
        remote = {**second, "completed": True}
        self.assertEqual(
            merge_snapshots(snapshot(first, second), snapshot(local, second), snapshot(first, remote)),
            snapshot(local, remote),
        )

    def test_concurrent_fields_on_one_record(self):
        base = {"id": 1, "title": "first", "completed": False, "updatedAt": 1}
        local = {**base, "title": "renamed", "updatedAt": 2}
        remote = {**base, "completed": True, "updatedAt": 3}
        self.assertEqual(
            merge_snapshots(snapshot(base), snapshot(local), snapshot(remote)),
            snapshot({**local, "completed": True, "updatedAt": 3}),
        )

    def test_colliding_new_ids_are_a_conflict(self):
        with self.assertRaises(MergeConflict):
            merge_snapshots(snapshot(), snapshot({"id": 1, "title": "a"}), snapshot({"id": 1, "title": "b"}))

    def test_concurrent_delete_and_edit_are_a_conflict(self):
        base = {"id": 1, "title": "first"}
        with self.assertRaises(MergeConflict):
            merge_snapshots(snapshot(base), snapshot(), snapshot({**base, "title": "edited"}))

    def test_new_child_of_concurrently_deleted_parent_is_a_conflict(self):
        base = snapshot({"id": 1, "title": "first"})
        remote = {**base, "subtasks": [{"id": 1, "taskId": 1, "title": "child"}]}
        with self.assertRaises(MergeConflict):
            merge_snapshots(base, snapshot(), remote)
