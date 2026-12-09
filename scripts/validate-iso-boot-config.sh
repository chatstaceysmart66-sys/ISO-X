#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  local check="$1" file="$2" contents
  contents="$(cat "$file" 2>/dev/null || printf '<missing>')"
  contents="${contents//$'\n'/ }"
  printf 'BOOT CONFIG ERROR: %s; file=%s; contents=%s\n' "$check" "$file" "$contents" >&2
  exit 1
}

[[ "$#" -eq 5 ]] || {
  echo "Usage: $0 ISOLINUX_CFG LIVE_CFG GRUB_CFG CI_BOOT NONCE" >&2
  exit 2
}

isolinux_cfg="$1"
live_cfg="$2"
grub_cfg="$3"
ci_boot="$4"
nonce="$5"

for config in "$isolinux_cfg" "$live_cfg" "$grub_cfg"; do
  [[ -s "$config" ]] || fail "required boot configuration is missing or empty" "$config"
done
[[ "$ci_boot" == 0 || "$ci_boot" == 1 ]] || fail "invalid CI boot mode" "$isolinux_cfg"
if [[ "$ci_boot" == 1 && ! "$nonce" =~ ^[a-f0-9]{32}$ ]]; then
  fail "CI boot requires a 32-character lowercase hexadecimal nonce" "$live_cfg"
fi

grep -Eq '^[[:space:]]*timeout[[:space:]]+[1-9][0-9]*[[:space:]]*$' "$isolinux_cfg" ||
  fail "BIOS timeout must be finite and non-zero" "$isolinux_cfg"
grep -Eq '^[[:space:]]*default[[:space:]]+vesamenu\.c32[[:space:]]*$' "$isolinux_cfg" ||
  fail "BIOS default menu is missing" "$isolinux_cfg"

awk '
  /^[[:space:]]*label[[:space:]]/ { label = $2 }
  /^[[:space:]]*menu[[:space:]]+default[[:space:]]*$/ && label ~ /^live-/ && label ~ /-persistence$/ { default_persistence = 1 }
  /^[[:space:]]*append[[:space:]]/ && label ~ /^live-/ && label !~ /failsafe/ {
    if (label ~ /-persistence$/) {
      if ($0 ~ /(^|[[:space:]])persistence([[:space:]]|$)/) persistence = 1
      else invalid = 1
    } else {
      if ($0 ~ /boot=live/ && $0 !~ /(^|[[:space:]])persistence([[:space:]]|$)/) normal = 1
      else invalid = 1
    }
  }
  END { if (!default_persistence || !normal || !persistence || invalid) exit 1 }
' "$live_cfg" || fail "BIOS normal and default persistence entries are invalid" "$live_cfg"

grep -Eq '^set timeout=[1-9][0-9]*$' "$grub_cfg" ||
  fail "UEFI GRUB timeout must be finite and non-zero" "$grub_cfg"
grep -Fqx 'set default="Live system (amd64) with Persistence"' "$grub_cfg" ||
  fail "UEFI persistent live entry must be the default" "$grub_cfg"
awk '
  /^menuentry / {
    in_live = ($0 ~ /Live system/)
    is_persistence = (tolower($0) ~ /persistence/)
  }
  in_live && /^[[:space:]]*linux[[:space:]]/ {
    if (is_persistence) {
      if ($0 ~ /(^|[[:space:]])persistence([[:space:]]|$)/) persistence = 1
      else invalid = 1
    } else {
      if ($0 ~ /boot=live/ && $0 !~ /(^|[[:space:]])persistence([[:space:]]|$)/) normal = 1
      else invalid = 1
    }
  }
  /^}/ { in_live = 0 }
  END { if (!normal || !persistence || invalid) exit 1 }
' "$grub_cfg" || fail "UEFI normal and persistence entries are invalid" "$grub_cfg"

syslinux_args() {
  local suffix="$1"
  awk -v suffix="$suffix" '
    $1 == "label" { label = $2 }
    $1 == "append" && label ~ suffix "$" {
      sub(/^[[:space:]]*append[[:space:]]+/, "")
      print
      found++
    }
    END { if (found != 1) exit 1 }
  ' "$live_cfg"
}

grub_args() {
  local title="$1"
  awk -v title="$title" '
    /^menuentry / { selected = index($0, title) > 0 }
    selected && /^[[:space:]]*linux[[:space:]]/ {
      sub(/^[[:space:]]*linux[[:space:]]+[^[:space:]]+[[:space:]]+/, "")
      gsub(/(^|[[:space:]])findiso=[^[:space:]]+/, "")
      gsub(/[[:space:]]+/, " ")
      sub(/^[[:space:]]+/, "")
      sub(/[[:space:]]+$/, "")
      print
      found++
    }
    /^}/ { selected = 0 }
    END { if (found != 1) exit 1 }
  ' "$grub_cfg"
}

syslinux_failsafe="$(syslinux_args '-failsafe$')" ||
  fail "BIOS fail-safe entry is missing or ambiguous" "$live_cfg"
syslinux_toram="$(syslinux_args '-toram$')" ||
  fail "BIOS toram entry is missing or ambiguous" "$live_cfg"
syslinux_rescue="$(syslinux_args '-rescue$')" ||
  fail "BIOS troubleshooting entry is missing or ambiguous" "$live_cfg"
grub_failsafe="$(grub_args 'fail-safe mode')" ||
  fail "UEFI fail-safe entry is missing or ambiguous" "$grub_cfg"
grub_toram="$(grub_args 'copied to memory')" ||
  fail "UEFI toram entry is missing or ambiguous" "$grub_cfg"
grub_rescue="$(grub_args 'ISO-X troubleshooting (failsafe)')" ||
  fail "UEFI troubleshooting entry is missing or ambiguous" "$grub_cfg"
[[ "$syslinux_failsafe" == "$grub_failsafe" ]] ||
  fail "BIOS and UEFI fail-safe kernel parameters differ (BIOS: $syslinux_failsafe; UEFI: $grub_failsafe)" "$grub_cfg"
[[ "$syslinux_toram" == "$grub_toram" ]] ||
  fail "BIOS and UEFI toram kernel parameters differ" "$grub_cfg"
[[ "$syslinux_failsafe" == "$syslinux_rescue" && "$grub_failsafe" == "$grub_rescue" ]] ||
  fail "BIOS and UEFI troubleshooting parameters must match fail-safe mode" "$grub_cfg"
[[ "$syslinux_toram" == *" toram"* && "$syslinux_toram" == boot=live* ]] ||
  fail "toram entry must use live-boot's toram option" "$live_cfg"
[[ "$syslinux_failsafe" == *" nomodeset"* && "$syslinux_failsafe" == boot=live* ]] ||
  fail "fail-safe entry must include live boot and nomodeset" "$live_cfg"

for config in "$live_cfg" "$grub_cfg"; do
  if [[ "$ci_boot" == 1 ]]; then
    grep -Fq 'isox.ci=1' "$config" || fail "CI diagnostic parameter is missing" "$config"
    grep -Fq "isox.ci.nonce=$nonce" "$config" || fail "CI nonce parameter is missing or incorrect" "$config"
  elif grep -Eq 'isox\.ci(=|\.nonce=)' "$config"; then
    fail "release boot configuration contains CI-only parameters" "$config"
  fi
done

printf 'PASS: BIOS and UEFI have finite timeouts, normal and persistence entries, and correct CI argument isolation.\n'
