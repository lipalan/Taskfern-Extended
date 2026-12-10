# Self-hosted synchronization

This is an optional, single-account service for devices you own. Issue a random
shared token (at least 32 alphanumeric characters); enter it and the same HTTPS
snapshot URL on each device. The token grants full account access. For manual
sync it is kept in memory; background sync stores it with Android Keystore
or the Debian desktop keyring. Offline edits stay on the device until sync.

On Android open **Settings → Backup → Self-hosted synchronization**. On Debian
install the `.deb`, open **Taskfern Extended**, and choose **Synchronize**.
To opt into periodic sync, use **Enable background synchronization** on
Android or **Background sync** on Debian (requires `libsecret-tools`, an
unlocked Secret Service keyring and a systemd user session).
In Plasma 6 add **Taskfern Agenda** to a panel or desktop. The applet reads the
local copy, including today’s classes and overdue/current tasks.

Sync carries backup-format data (including linked tasks, reminders, routines,
shopping, templates, and focus sessions) and cached classes. Desktop currently
edits basic tasks; other collections and classes are carried through. Device
settings, lesson notes, university preferences and launcher widget settings
stay local. Android remains the source for fetching the university timetable.

A revision check prevents concurrent overwrites. The server uses up to eight
recent revisions to merge independent record and field changes. Colliding
new IDs, competing changes to the same field and ambiguous deletions require
a manual choice. The client saves the rejected version in
a private `conflict-*.json` file (Debian) or its private recovery directory
(Android; export the latest copy from the synchronization section). Back up existing data before
pairing devices, and seed the server from the device whose data you want to keep.

The server returns HTTP 422 for a snapshot with dangling references and leaves
the current revision unchanged. Debian retries once when the only repair it
can make is to omit reminders whose task has been permanently removed. It
saves the original snapshot locally first. Reminders for tasks in the trash
are kept. If a submission is still rejected, edits remain on the device and
the next synchronization uses the latest local state.

## Deployment preparation

Run `python3 -m unittest discover -s sync -v` locally. Copy `server.py` and
`merge.py` to `/usr/local/lib/taskfern-sync/` and the example service to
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

When upgrading an existing deployment, back up `server.py`, `merge.py` and
the SQLite database privately, replace both modules together, and restart
only `taskfern-sync.service`. Keep the existing credential and proxy settings.
Verify that an unauthenticated request returns 401 and an authenticated GET
can still read the existing snapshot. If the upgrade fails, restore both
modules from the same backup and restart the service.
