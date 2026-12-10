#!/usr/bin/env python3
"""Taskfern Extended desktop client and local Plasma agenda provider."""

import datetime as dt
import fcntl
import json
import os
import re
import subprocess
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

    def lessons(self, day=None):
        return sorted(
            (row for row in self.snapshot.get("universityLessons") or []
             if row["status"] == "scheduled" and (day is None or row["date"] == day)),
            key=lambda row: (row["date"], row["start"]),
        )

    def upcoming_lessons(self, now):
        periods = []
        for lesson in self.lessons():
            try:
                start = dt.datetime.fromisoformat(f'{lesson["date"]}T{lesson["start"]}')
                end = dt.datetime.fromisoformat(f'{lesson["date"]}T{lesson["end"]}')
            except (KeyError, ValueError):
                continue
            if end > now:
                periods.append((start, end, lesson))
        return periods

    def schedule_window(self, now):
        periods = self.upcoming_lessons(now)
        current = next((period for period in periods if period[0] <= now), None)
        future = [period for period in periods if period[0] > now][:2]
        return ([current] if current else []) + future

    def preserve(self, snapshot):
        atomic_json(self.path.parent / f"conflict-{time.time_ns()}.json", snapshot)

    def without_orphan_reminders(self):
        tasks = {task["id"] for task in self.snapshot.get("tasks", [])}
        reminders = self.snapshot.get("reminders") or []
        linked = [reminder for reminder in reminders if reminder.get("taskId") in tasks]
        return {**self.snapshot, "reminders": linked} if linked != reminders else self.snapshot

    def upload(self, remote, revision):
        try:
            return remote.exchange(revision, self.snapshot)[0]
        except urllib.error.HTTPError as error:
            if error.code != 422:
                raise
            repaired = self.without_orphan_reminders()
            if repaired is self.snapshot:
                raise
            self.preserve(self.snapshot)
            saved, _ = remote.exchange(revision, repaired)
            self.snapshot = repaired
            return saved

    def sync(self, endpoint, token, decide):
        remote = Remote(endpoint, token)
        revision, incoming = remote.exchange()
        same_server = self.endpoint == endpoint
        known_revision = self.revision if same_server else None
        baseline = self.baseline if same_server else None
        if incoming == self.snapshot:
            pass
        elif incoming is None and known_revision is None:
            revision = self.upload(remote, revision)
        elif revision == known_revision and self.snapshot == baseline:
            return True
        elif revision == known_revision:
            revision = self.upload(remote, revision)
        elif incoming is not None and (self.snapshot == baseline or self.snapshot == EMPTY):
            self.snapshot = incoming
        else:
            candidate = None
            if known_revision is not None and incoming is not None:
                proposed = self.without_orphan_reminders()
                try:
                    expected, candidate = remote.exchange(known_revision, proposed, method="POST")
                except urllib.error.HTTPError as error:
                    if error.code not in (409, 501):
                        raise
            if candidate is not None:
                if proposed is not self.snapshot:
                    self.preserve(self.snapshot)
                revision, _ = remote.exchange(expected, candidate)
                self.snapshot = candidate
            else:
                choice = decide(incoming is not None)
                if choice == "device":
                    if incoming is not None:
                        self.preserve(incoming)
                    revision = self.upload(remote, revision)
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

    def exchange(self, revision=None, snapshot=None, method=None):
        headers = {"Authorization": f"Bearer {self.token}"}
        body = None
        if snapshot is not None:
            body = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode()
            if len(body) > LIMIT:
                raise ValueError("Snapshot exceeds 16 MiB.")
            headers.update({"If-Match": revision, "Content-Type": "application/json"})
        request = urllib.request.Request(self.endpoint, body, headers, method=method or ("PUT" if body else "GET"))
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


KEYRING_ITEM = ("application", "org.taskfern.Extended")


def background_credentials(*, save=None, clear=False):
    if save is not None:
        command = ["store", "--label=Taskfern Extended synchronization"]
    else:
        command = ["clear" if clear else "lookup"]
    result = subprocess.run(
        ["secret-tool", *command, *KEYRING_ITEM],
        input=json.dumps(save) if save is not None else None, text=True,
        capture_output=True, timeout=30, check=False,
    )
    if result.returncode:
        raise ValueError("The desktop keyring is unavailable or locked.")
    if save is None and not clear:
        return json.loads(result.stdout)
    return None


def systemd_user(*args):
    result = subprocess.run(["systemctl", "--user", *args], capture_output=True, timeout=20)
    return result.returncode == 0


def gui(path, data_lock):
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    window = tk.Tk()
    document = Document(path)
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

    def synchronize(enable_background=False):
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
            if enable_background:
                background_credentials(save=(endpoint.strip(), token))
                if not systemd_user("enable", "--now", "taskfern-sync.timer"):
                    background_credentials(clear=True)
                    raise ValueError("Could not start the desktop synchronization timer.")
            messagebox.showinfo("Taskfern", "Synchronization complete.")

    def configure_background():
        if systemd_user("is-enabled", "taskfern-sync.timer"):
            if not systemd_user("disable", "--now", "taskfern-sync.timer"):
                raise ValueError("Could not stop the desktop synchronization timer.")
            systemd_user("stop", "taskfern-sync.service")
            background_credentials(clear=True)
        else:
            synchronize(enable_background=True)

    def delete(task_id):
        if messagebox.askyesno("Taskfern", "Move this task to trash?"):
            document.delete(task_id)

    def selected_action(action):
        if tasks.selection():
            action(int(tasks.selection()[0]))

    def run(action):
        nonlocal document
        try:
            with data_lock.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                document = Document(path)
                action()
        except BlockingIOError:
            messagebox.showinfo("Taskfern", "Background synchronization is in progress. Try again shortly.")
        except urllib.error.HTTPError as error:
            messagebox.showerror("Taskfern", f"Synchronization failed (HTTP {error.code}).")
        except (OSError, ValueError) as error:
            messagebox.showerror("Taskfern", str(error))
        refresh()

    def reload_if_changed():
        nonlocal document, last_update
        stamp = path.stat().st_mtime_ns if path.exists() else None
        if stamp != last_update:
            last_update = stamp
            selected = tasks.selection()
            document = Document(path)
            refresh()
            if selected and tasks.exists(selected[0]):
                tasks.selection_set(selected[0])
        window.after(3000, reload_if_changed)

    for label, action in (
        ("Add", edit), ("Edit", lambda: edit(True)), ("Complete / reopen", lambda: selected_action(document.toggle)),
        ("Trash", lambda: selected_action(delete)), ("Synchronize", synchronize),
        ("Background sync", configure_background),
    ):
        ttk.Button(buttons, text=label, command=lambda action=action: run(action)).pack(side="left", padx=3)
    refresh()
    last_update = None
    window.after(3000, reload_if_changed)
    window.mainloop()


def main():
    state = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "taskfern"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = state / "state.json"
    if sys.argv[1:] == ["--liquid"]:
        from liquid import desktop_sample

        print(json.dumps(desktop_sample(Document(path)), ensure_ascii=False))
        return
    if sys.argv[1:] == ["--agenda"]:
        document = Document(path)
        today = dt.date.today().isoformat()
        tasks = [{"title": row["title"], "date": row["dueDate"], "time": row.get("dueTime")}
                 for row in document.agenda(today)[:12]]
        lessons = [{"title": row["subject"], "time": row["start"], "room": row.get("room")}
                   for row in document.lessons(today)[:12]]
        print(json.dumps({"tasks": tasks, "lessons": lessons}, ensure_ascii=False))
        return
    if sys.argv[1:] == ["--sync-background"]:
        try:
            endpoint, token = background_credentials()
            with (state / "data.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if not Document(path).sync(endpoint, token, lambda _: None):
                    print("Taskfern: a conflict requires manual synchronization.", file=sys.stderr)
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Taskfern: synchronization deferred; check the network and desktop keyring.", file=sys.stderr)
        return
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        gui(path, state / "data.lock")


if __name__ == "__main__":
    main()
