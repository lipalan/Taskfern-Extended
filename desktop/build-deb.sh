#!/bin/sh
set -eu
umask 022

source_dir=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
version=${1:-0.1.0}
output=${2:-"$source_dir/release-dist"}
mkdir -p "$output"
output=$(CDPATH= cd -- "$output" && pwd)
cd "$source_dir"
root=$(mktemp -d)
trap 'rm -r -- "$root"' EXIT
package="$root/taskfern-extended"

install -Dm755 sync/desktop.py "$package/usr/bin/taskfern-extended"
install -Dm644 sync/liquid.py "$package/usr/lib/python3/dist-packages/liquid.py"
install -Dm644 desktop/taskfern-extended.desktop \
    "$package/usr/share/applications/taskfern-extended.desktop"
install -Dm644 LICENSE "$package/usr/share/doc/taskfern-extended/copyright"
install -Dm644 desktop/apply-liquid-layout.js "$package/usr/share/taskfern-extended/apply-liquid-layout.js"
install -Dm644 desktop/taskfern-sync.service "$package/usr/lib/systemd/user/taskfern-sync.service"
install -Dm644 desktop/taskfern-sync.timer "$package/usr/lib/systemd/user/taskfern-sync.timer"
install -Dm644 desktop/plasma/metadata.json \
    "$package/usr/share/plasma/plasmoids/org.taskfern.agenda/metadata.json"
install -Dm644 desktop/plasma/contents/ui/main.qml \
    "$package/usr/share/plasma/plasmoids/org.taskfern.agenda/contents/ui/main.qml"
install -Dm644 desktop/liquid/metadata.json \
    "$package/usr/share/plasma/plasmoids/org.taskfern.liquidtile/metadata.json"
install -Dm644 desktop/liquid/contents/config/main.xml \
    "$package/usr/share/plasma/plasmoids/org.taskfern.liquidtile/contents/config/main.xml"
install -Dm644 desktop/liquid/contents/ui/main.qml \
    "$package/usr/share/plasma/plasmoids/org.taskfern.liquidtile/contents/ui/main.qml"
install -Dm644 desktop/liquid/contents/ui/Ascii.js \
    "$package/usr/share/plasma/plasmoids/org.taskfern.liquidtile/contents/ui/Ascii.js"
mkdir -p "$package/DEBIAN"
cat > "$package/DEBIAN/control" <<EOF
Package: taskfern-extended
Version: $version
Architecture: all
Maintainer: Taskfern Extended contributors
Section: office
Priority: optional
Depends: python3, python3-tk
Suggests: plasma-workspace (>= 6), qml6-module-org-kde-plasma-plasma5support, libsecret-tools
Description: Offline Taskfern task and schedule client for Debian
 Includes the desktop client and Taskfern Agenda widget for Plasma 6.
EOF
dpkg-deb --root-owner-group --build "$package" "$output"
