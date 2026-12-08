#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/isox-desktop-ready.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin"
: > "$TMP/xauthority"

cat > "$TMP/bin/id" <<'ID'
#!/bin/sh
[ "${1:-}" = "-u" ] && [ "${2:-}" = "user" ] || exit 2
printf '1000\n'
ID
cat > "$TMP/bin/pgrep" <<'PGREP'
#!/bin/sh
case "$*" in
  *'/usr/share/iso-x/iso_x_gtk[.]py'*) [ "${FAKE_APP_PRESENT:-0}" = 1 ] ;;
  *'-x openbox'*) [ "${FAKE_OPENBOX_PRESENT:-0}" = 1 ] ;;
  *'-x tint2'*) [ "${FAKE_TINT2_PRESENT:-0}" = 1 ] ;;
  *'-x xfwm4'*) [ "${FAKE_XFWM4_PRESENT:-0}" = 1 ] ;;
  *'-x xfce4-panel'*) [ "${FAKE_XFCE_PANEL_PRESENT:-0}" = 1 ] ;;
  *) exit 2 ;;
esac
PGREP
cat > "$TMP/bin/xwininfo" <<'XWININFO'
#!/bin/sh
[ "${1:-}" = "-root" ] && [ "${2:-}" = "-tree" ] || exit 2
[ "${FAKE_XWININFO_STATUS:-0}" = 0 ] || exit "${FAKE_XWININFO_STATUS}"
[ -z "${FAKE_XWININFO_LOG:-}" ] || printf x >> "$FAKE_XWININFO_LOG"
printf '%s\n' "${FAKE_WINDOWS:-}"
XWININFO
cat > "$TMP/bin/sleep" <<'SLEEP'
#!/bin/sh
exit 0
SLEEP
chmod 0755 "$TMP/bin/id" "$TMP/bin/pgrep" "$TMP/bin/xwininfo"
chmod 0755 "$TMP/bin/sleep"

VALID_WINDOW='     0x03a00007 "ISO-X Desktop": ("iso-x" "ISO-X")  1160x740+0+0  +0+0'
if ! FAKE_APP_PRESENT=1 FAKE_OPENBOX_PRESENT=1 FAKE_TINT2_PRESENT=1 FAKE_WINDOWS="$VALID_WINDOW" PATH="$TMP/bin:$PATH" \
  sh "$ROOT/scripts/isox-desktop-window-ready.sh" user :0 "$TMP/xauthority"; then
  echo "FAIL: a running ISO-X window with desktop dimensions was rejected." >&2
  exit 1
fi
if ! FAKE_APP_PRESENT=1 FAKE_XFWM4_PRESENT=1 FAKE_XFCE_PANEL_PRESENT=1 FAKE_WINDOWS="$VALID_WINDOW" PATH="$TMP/bin:$PATH" \
  sh "$ROOT/scripts/isox-desktop-window-ready.sh" user :0 "$TMP/xauthority"; then
  echo "FAIL: the primary XFCE desktop was rejected." >&2
  exit 1
fi

for scenario in missing-app missing-openbox missing-tint2 missing-xfwm4 missing-xfce-panel missing-window small-window wrong-title xwininfo-failure missing-auth; do
  app_present=1
  openbox_present=1
  tint2_present=1
  xfwm4_present=0
  xfce_panel_present=0
  xwininfo_status=0
  windows="$VALID_WINDOW"
  auth="$TMP/xauthority"
  case "$scenario" in
    missing-app) app_present=0 ;;
    missing-openbox) openbox_present=0 ;;
    missing-tint2) tint2_present=0 ;;
    missing-xfwm4) openbox_present=0; tint2_present=0; xfwm4_present=0; xfce_panel_present=1 ;;
    missing-xfce-panel) openbox_present=0; tint2_present=0; xfwm4_present=1; xfce_panel_present=0 ;;
    missing-window) windows='' ;;
    small-window) windows='     0x03a00007 "ISO-X Desktop": ("iso-x" "ISO-X")  100x100+0+0  +0+0' ;;
    wrong-title) windows='     0x03a00007 "Terminal": ("xterm" "XTerm")  1160x740+0+0  +0+0' ;;
    xwininfo-failure) xwininfo_status=139 ;;
    missing-auth) auth="$TMP/missing" ;;
  esac
  if FAKE_APP_PRESENT="$app_present" FAKE_OPENBOX_PRESENT="$openbox_present" FAKE_TINT2_PRESENT="$tint2_present" \
    FAKE_XFWM4_PRESENT="$xfwm4_present" FAKE_XFCE_PANEL_PRESENT="$xfce_panel_present" \
    FAKE_XWININFO_STATUS="$xwininfo_status" FAKE_WINDOWS="$windows" PATH="$TMP/bin:$PATH" \
    sh "$ROOT/scripts/isox-desktop-window-ready.sh" user :0 "$auth"; then
    echo "FAIL: invalid desktop readiness was accepted ($scenario)." >&2
    exit 1
  fi
done

NONCE=0123456789abcdef0123456789abcdef
FAKE_XWININFO_LOG="$TMP/stability-checks" \
ISOX_CI_STABILITY_SERIAL="$TMP/stability-serial" \
ISOX_CI_STABILITY_CONSOLE="$TMP/stability-console" \
FAKE_APP_PRESENT=1 FAKE_OPENBOX_PRESENT=1 FAKE_TINT2_PRESENT=1 FAKE_WINDOWS="$VALID_WINDOW" PATH="$TMP/bin:$PATH" \
  sh "$ROOT/scripts/isox-ci-stability.sh" user :0 "$TMP/xauthority" "$NONCE" 3
grep -Fq "ISOX_CI_STABLE nonce=$NONCE seconds=3" "$TMP/stability-serial"
grep -Fq "ISOX_CI_STABLE nonce=$NONCE seconds=3" "$TMP/stability-console"
[[ "$(wc -c < "$TMP/stability-checks")" -eq 3 ]]

if ISOX_CI_STABILITY_SERIAL="$TMP/unstable-serial" \
  ISOX_CI_STABILITY_CONSOLE="$TMP/unstable-console" \
  FAKE_APP_PRESENT=1 FAKE_OPENBOX_PRESENT=1 FAKE_TINT2_PRESENT=0 FAKE_WINDOWS="$VALID_WINDOW" PATH="$TMP/bin:$PATH" \
  sh "$ROOT/scripts/isox-ci-stability.sh" user :0 "$TMP/xauthority" "$NONCE" 3; then
  echo "FAIL: stability monitor accepted a desktop after Tint2 exited." >&2
  exit 1
fi
grep -Fq "ISOX_CI_STABILITY_FAIL nonce=$NONCE elapsed=1" "$TMP/unstable-serial"
grep -Fq "ISOX_CI_STABILITY_FAIL nonce=$NONCE elapsed=1" "$TMP/unstable-console"

if PATH="$TMP/bin:$PATH" sh "$ROOT/scripts/isox-ci-stability.sh" user :0 "$TMP/xauthority" "$NONCE" 0; then
  echo "FAIL: stability monitor accepted a zero-second interval." >&2
  exit 1
fi

echo 'PASS: readiness accepts either XFCE/xfwm4/panel or Openbox/tint2, requires the ISO-X process and a titled desktop-sized X11 window, and detects loss.'
