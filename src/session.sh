#!/usr/bin/env bash
set -u
export PATH=/usr/local/bin:/usr/bin:/bin

if [[ ! -f /etc/family-cinema/enabled ]]; then
    exit 1
fi

lock_media() {
    /usr/bin/python3 -I /opt/family-cinema/client.py lock >/dev/null 2>&1 || true
}
cleanup() {
    lock_media
    if [[ -n "${window_manager:-}" ]]; then
        kill "$window_manager" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 0' HUP INT TERM
lock_media
/usr/bin/xset s off
/usr/bin/xset -dpms
/usr/bin/openbox --config-file /opt/family-cinema/openbox.xml &
window_manager=$!
while [[ -f /etc/family-cinema/enabled ]] && kill -0 "$window_manager" 2>/dev/null; do
    /usr/bin/python3 -I /opt/family-cinema/client.py home
    lock_media
    sleep 1
done
