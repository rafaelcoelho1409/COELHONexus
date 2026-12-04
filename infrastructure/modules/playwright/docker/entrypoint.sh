#!/usr/bin/env bash
set -euo pipefail

: "${VNC_PASSWORD:?VNC_PASSWORD must be supplied from the Kubernetes Secret}"
: "${DISPLAY_WIDTH:=1600}"
: "${DISPLAY_HEIGHT:=900}"
: "${DISPLAY:=:0}"

display_number="${DISPLAY#:}"
display_number="${display_number%%.*}"
socket_path="/tmp/.X11-unix/X${display_number}"
password_file="/tmp/.vnc/passwd"

mkdir -p /tmp/.X11-unix /tmp/.vnc
x11vnc -storepasswd "${VNC_PASSWORD}" "${password_file}" >/dev/null
chmod 0600 "${password_file}"
unset VNC_PASSWORD

Xvfb "${DISPLAY}" \
  -screen 0 "${DISPLAY_WIDTH}x${DISPLAY_HEIGHT}x24" \
  -nolisten tcp \
  -ac \
  -noreset &
xvfb_pid=$!

cleanup() {
  kill "${websockify_pid:-}" "${x11vnc_pid:-}" "${fluxbox_pid:-}" "${xvfb_pid:-}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

for _ in $(seq 1 30); do
  [[ -S "${socket_path}" ]] && break
  kill -0 "${xvfb_pid}" 2>/dev/null || {
    echo "Xvfb exited before creating ${socket_path}" >&2
    exit 1
  }
  sleep 1
done

if [[ ! -S "${socket_path}" ]]; then
  echo "Timed out waiting for Xvfb socket ${socket_path}" >&2
  exit 1
fi

fluxbox -display "${DISPLAY}" &
fluxbox_pid=$!

x11vnc \
  -display "${DISPLAY}" \
  -forever \
  -shared \
  -localhost \
  -rfbauth "${password_file}" \
  -rfbport 5900 \
  -quiet &
x11vnc_pid=$!

websockify \
  --web /usr/share/novnc \
  --heartbeat 30 \
  0.0.0.0:8080 \
  127.0.0.1:5900 &
websockify_pid=$!

wait -n "${xvfb_pid}" "${fluxbox_pid}" "${x11vnc_pid}" "${websockify_pid}"
