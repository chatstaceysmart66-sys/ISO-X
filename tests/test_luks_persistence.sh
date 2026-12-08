#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/isox-luks-persistence.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin"

cat > "$TMP/bin/blkid" <<'BLKID'
#!/bin/sh
printf '%s\n' "$*" >> "$MOCK_CALLS"
printf '%s\n' "${MOCK_DEVICES:-}"
BLKID
cat > "$TMP/bin/cryptsetup" <<'CRYPTSETUP'
#!/bin/sh
printf 'cryptsetup %s\n' "$*" >> "$MOCK_CALLS"
case "$1" in
    isLuks) exit 0 ;;
    open) exit "${MOCK_OPEN_STATUS:-0}" ;;
    *) exit 2 ;;
esac
CRYPTSETUP
cat > "$TMP/bin/udevadm" <<'UDEVADM'
#!/bin/sh
printf 'udevadm %s\n' "$*" >> "$MOCK_CALLS"
UDEVADM
chmod 0755 "$TMP/bin/blkid" "$TMP/bin/cryptsetup" "$TMP/bin/udevadm"

SCRIPT="$ROOT/initramfs/scripts/init-premount/isox-persistent-luks"
sh -n "$SCRIPT"
MOCK_CALLS="$TMP/calls" PATH="$TMP/bin:/usr/bin:/bin" \
    sh "$SCRIPT" >"$TMP/no-device.out" 2>&1
grep -Fq -- '-t LABEL=isox-persistence -t TYPE=crypto_LUKS -o device' "$TMP/calls"
! grep -Fq 'cryptsetup ' "$TMP/calls"

MOCK_CALLS="$TMP/calls" MOCK_DEVICES="/dev/sdb3" PATH="$TMP/bin:/usr/bin:/bin" \
    sh "$SCRIPT" >"$TMP/unlocked.out" 2>&1
grep -Fxq 'cryptsetup isLuks /dev/sdb3' "$TMP/calls"
grep -Fxq 'cryptsetup open /dev/sdb3 isox-persistence' "$TMP/calls"
grep -Fxq 'udevadm settle' "$TMP/calls"

: > "$TMP/calls"
MOCK_CALLS="$TMP/calls" MOCK_DEVICES="/dev/sdb3" MOCK_OPEN_STATUS=1 PATH="$TMP/bin:/usr/bin:/bin" \
    sh "$SCRIPT" >"$TMP/locked.out" 2>&1
grep -Fq 'continuing without persistence' "$TMP/locked.out"
grep -Fxq 'cryptsetup open /dev/sdb3 isox-persistence' "$TMP/calls"
! grep -Fq 'udevadm settle' "$TMP/calls"

grep -Fxq -- '-t LABEL=isox-persistence -t TYPE=crypto_LUKS -o device' "$TMP/calls"
printf 'PASS: only explicitly labeled LUKS persistence is opened; a failed unlock continues without persistence.\n'
