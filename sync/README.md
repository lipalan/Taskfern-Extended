# Self-hosted synchronization

This is an optional, single-account service for devices you own. Issue a random
shared token (at least 32 alphanumeric characters); enter it and the same HTTPS
snapshot URL on each device. The token grants full account access and is kept
in memory by the clients. Sync runs on demand; data stays usable offline.

On Android open **Settings → Backup → Self-hosted synchronization**. On Debian
install the `.deb`, open **Taskfern Extended**, and choose **Synchronize**.
In Plasma 6 add **Taskfern Agenda** to a panel or desktop. The applet reads the
local copy, including today’s classes and overdue/current tasks.

Sync carries backup-format data (including linked tasks, reminders, routines,
shopping, templates, and focus sessions) and cached classes. Desktop currently
edits basic tasks; other collections and classes are carried through. Device
settings, lesson notes, university preferences and launcher widget settings
stay local. Android remains the source for fetching the university timetable.

A revision check prevents concurrent overwrites. When both sides changed
offline, choose a complete version; the client saves the rejected version in
a private `conflict-*.json` file (Debian) or its private recovery directory
(Android; export the latest copy from the synchronization section). There is no automatic field merge. Back up existing data before
pairing devices, and seed the server from the device whose data you want to keep.

## Deployment preparation

Run `python3 -m unittest discover -s sync -v` locally. Copy `server.py` to
`/usr/local/lib/taskfern-sync/server.py` and the example service to
`/etc/systemd/system/taskfern-sync.service`. Create a root-owned credential file
outside the repository with mode `0600`; for example, generate it using
`openssl rand -hex 32` inside a root shell with `umask 077`. Install it at
`/etc/taskfern-sync/sync-token`. Do not pass the token as a command argument,
environment value, or query parameter.

Use the nginx location template in the intended HTTPS virtual host. The
backend must stay on loopback. Before enabling the proxy, validate nginx and
confirm startup and unauthorized rejection on loopback. After enabling HTTPS,
verify rejection without a token and then run a two-device test with disposable
data. Back up the SQLite database privately; it contains the synchronized data
in plaintext on the server.
