#!/usr/bin/env python3
"""Taskfern Extended desktop client and local Plasma agenda provider."""

import datetime as dt
import fcntl
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LIMIT = 16 * 1024 * 1024
EMPTY = {"format": "taskfern-backup", "version": 1, "exportedAt": 0, "tasks": []}


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, ensure_ascii=False, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Document:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.exists():
            state = json.loads(path.read_text())
            self.snapshot = state["snapshot"]
            self.baseline = state["baseline"]
            self.revision = state["revision"]
            self.endpoint = state["endpoint"]
        else:
            self.snapshot = {**EMPTY, "tasks": []}
            self.baseline = None
            self.revision = None
            self.endpoint = None

    def save(self):
        atomic_json(self.path, {
            "snapshot": self.snapshot, "baseline": self.baseline,
            "revision": self.revision, "endpoint": self.endpoint,
        })

    def add(self, title, day):
        if not title.strip() or len(title.encode("utf-16-le")) // 2 > 100_000:
            raise ValueError("Invalid task title.")
        tasks = self.snapshot.setdefault("tasks", [])
        now = time.time_ns() // 1_000_000
        task = {"id": max((row["id"] for row in tasks), default=0) + 1,
                "title": title, "dueDate": day, "createdAt": now, "updatedAt": now}
        tasks.append(task)
        self.save()
        return task

    def task(self, task_id):
        return next(task for task in self.snapshot["tasks"] if task["id"] == task_id)

    def update(self, task, **fields):
        task.update(fields, updatedAt=time.time_ns() // 1_000_000)
        self.save()

    def toggle(self, task_id):
        task = self.task(task_id)
        if task.get("recurrence"):
            raise ValueError("Complete recurring tasks in the Android app.")
        completed = not task.get("completed", False)
        self.update(task, completed=completed, completedAt=time.time_ns() // 1_000_000 if completed else None)

    def delete(self, task_id):
        self.update(self.task(task_id), deletedAt=time.time_ns() // 1_000_000)

    def agenda(self, day=None):
        tasks = (task for task in self.snapshot.get("tasks", [])
                 if not task.get("deletedAt") and not task.get("archived"))
        return sorted(
            (task for task in tasks if day is None or (
                not task.get("completed") and task.get("dueDate") and task["dueDate"] <= day)),
            key=lambda task: (task.get("dueDate") or "9999", task.get("dueTime") or "", task["id"]),
        )

    def lessons(self, day):
        return sorted(
            (row for row in self.snapshot.get("universityLessons") or []
             if row["date"] == day and row["status"] == "scheduled"),
            key=lambda row: row["start"],
        )

    def preserve(self, snapshot):
        atomic_json(self.path.parent / f"conflict-{time.time_ns()}.json", snapshot)

    def sync(self, endpoint, token, decide):
        remote = Remote(endpoint, token)
        revision, incoming = remote.exchange()
        same_server = self.endpoint == endpoint
        known_revision = self.revision if same_server else None
        baseline = self.baseline if same_server else None
        if incoming == self.snapshot:
            pass
        elif incoming is None and known_revision is None:
            revision, _ = remote.exchange(revision, self.snapshot)
        elif revision == known_revision and self.snapshot == baseline:
            return True
        elif revision == known_revision:
            revision, _ = remote.exchange(revision, self.snapshot)
        elif incoming is not None and (self.snapshot == baseline or self.snapshot == EMPTY):
            self.snapshot = incoming
        else:
            choice = decide(incoming is not None)
            if choice == "device":
                if incoming is not None:
                    self.preserve(incoming)
                revision, _ = remote.exchange(revision, self.snapshot)
            elif choice == "server" and incoming is not None:
                self.preserve(self.snapshot)
                self.snapshot = incoming
            else:
                return False
        self.endpoint, self.revision, self.baseline = endpoint, revision, self.snapshot
        self.save()
        # Keep the baseline independent of subsequent offline edits.
        self.baseline = json.loads(json.dumps(self.snapshot))
        return True


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Remote:
    def __init__(self, endpoint, token):
        url = urllib.parse.urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.query or url.fragment or not url.path.endswith("/v1/snapshot")):
            raise ValueError("Use an HTTPS URL ending in /v1/snapshot.")
        if not re.fullmatch(r"[a-zA-Z0-9]{32,}", token):
            raise ValueError("Invalid access token.")
        self.endpoint = endpoint
        self.token = token

    def exchange(self, revision=None, snapshot=None):
        headers = {"Authorization": f"Bearer {self.token}"}
        body = None
        if snapshot is not None:
            body = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode()
            if len(body) > LIMIT:
                raise ValueError("Snapshot exceeds 16 MiB.")
            headers.update({"If-Match": revision, "Content-Type": "application/json"})
        request = urllib.request.Request(self.endpoint, body, headers, method="PUT" if body else "GET")
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
            revision = response.headers.get("ETag")
            if not revision:
                raise ValueError("Missing server revision.")
            if response.status == 204:
                return revision, None
            body = response.read(LIMIT + 1)
            if len(body) > LIMIT:
                raise ValueError("Snapshot exceeds 16 MiB.")
            incoming = json.loads(body)
            if (not isinstance(incoming, dict) or incoming.get("format") != EMPTY["format"]
                    or incoming.get("version") != EMPTY["version"] or incoming.get("exportedAt") != 0
                    or incoming.get("settings") is not None):
                raise ValueError("Invalid server snapshot.")
            return revision, incoming


def gui(document):
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    window = tk.Tk()
    window.title("Taskfern Extended")
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    tasks = ttk.Treeview(frame, columns=("date", "status"), selectmode="browse")
    tasks.heading("#0", text="Task")
    tasks.heading("date", text="Due")
    tasks.heading("status", text="Status")
    tasks.pack(fill="both", expand=True)
    schedule = ttk.Label(frame, wraplength=560)
    schedule.pack(fill="x", pady=(12, 0))
    buttons = ttk.Frame(frame, padding=(0, 12, 0, 0))
    buttons.pack()

    def refresh():
        tasks.delete(*tasks.get_children())
        for task in document.agenda():
            tasks.insert("", "end", iid=str(task["id"]), text=task["title"],
                         values=(task.get("dueDate") or "—", "Done" if task.get("completed") else "Open"))
        lessons = document.lessons(dt.date.today().isoformat())
        schedule.configure(text="Today’s schedule\n" + ("\n".join(
            f'{lesson["start"]}  {lesson["subject"]}  {lesson.get("room") or ""}' for lesson in lessons
        ) or "—"))

    def edit(existing=False):
        selected = tasks.selection()
        if existing and not selected:
            return
        task = document.task(int(selected[0])) if existing else {}
        title = simpledialog.askstring("Taskfern", "Task title", initialvalue=task.get("title", ""), parent=window)
        if not title or not title.strip():
            return
        if len(title.encode("utf-16-le")) // 2 > 100_000:
            raise ValueError("Task title is too long.")
        day = simpledialog.askstring("Taskfern", "Due date (YYYY-MM-DD, or empty)", parent=window,
                                     initialvalue=task.get("dueDate") or "")
        if day is None:
            return
        day = dt.date.fromisoformat(day).isoformat() if day else None
        if existing:
            if task.get("recurrence") and day != task.get("dueDate"):
                raise ValueError("Reschedule recurring tasks in the Android app.")
            due_time = task.get("dueTime") if day else None
            due_scope = task.get("dueScope") if day else None
            document.update(task, title=title.strip(), dueDate=day, dueTime=due_time, dueScope=due_scope)
        else:
            document.add(title.strip(), day)

    def synchronize():
        endpoint = simpledialog.askstring("Synchronization", "HTTPS snapshot URL", parent=window,
                                          initialvalue=document.endpoint or "https://")
        if not endpoint:
            return
        token = simpledialog.askstring("Synchronization", "Access token", show="•", parent=window)
        if not token:
            return

        def decide(has_remote):
            if not has_remote:
                return "device" if messagebox.askyesno("Conflict", "The server is empty. Upload this device?") else None
            choice = messagebox.askyesnocancel(
                "Conflict", "Keep this device’s version?\nYes: device. No: server.\nA recovery copy will be saved.")
            return {True: "device", False: "server", None: None}[choice]

        if document.sync(endpoint.strip(), token, decide):
            messagebox.showinfo("Taskfern", "Synchronization complete.")

    def delete(task_id):
        if messagebox.askyesno("Taskfern", "Move this task to trash?"):
            document.delete(task_id)

    def selected_action(action):
        if tasks.selection():
            action(int(tasks.selection()[0]))

    def run(action):
        try:
            action()
        except urllib.error.HTTPError as error:
            messagebox.showerror("Taskfern", f"Synchronization failed (HTTP {error.code}).")
        except (OSError, ValueError) as error:
            messagebox.showerror("Taskfern", str(error))
        refresh()

    for label, action in (
        ("Add", edit), ("Edit", lambda: edit(True)), ("Complete / reopen", lambda: selected_action(document.toggle)),
        ("Trash", lambda: selected_action(delete)), ("Synchronize", synchronize),
    ):
        ttk.Button(buttons, text=label, command=lambda action=action: run(action)).pack(side="left", padx=3)
    refresh()
    window.mainloop()


def main():
    state = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "taskfern"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if sys.argv[1:] == ["--agenda"]:
        document = Document(state / "state.json")
        today = dt.date.today().isoformat()
        tasks = [{"title": row["title"], "date": row["dueDate"], "time": row.get("dueTime")}
                 for row in document.agenda(today)[:12]]
        lessons = [{"title": row["subject"], "time": row["start"], "room": row.get("room")}
                   for row in document.lessons(today)[:12]]
        print(json.dumps({"tasks": tasks, "lessons": lessons}, ensure_ascii=False))
        return
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        gui(Document(state / "state.json"))


if __name__ == "__main__":
    main()
