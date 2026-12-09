#!/usr/bin/env bash
set -Eeuo pipefail

# ISO-X 0.4.0 Debian Trixie Live build.
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${ISOX_BUILD_DIR:-${PROJECT_DIR}/build-live}"
KEY_IN="${ISOX_RELEASE_KEY:-}"
CERT_IN="${ISOX_RELEASE_CERT:-}"
WATERMARK_ENABLED="${ISOX_ENABLE_WATERMARK:-0}"
CI_BOOT="${ISOX_CI_BOOT:-0}"
CI_NONCE="${ISOX_CI_NONCE:-}"
OUTPUT_ISO="${ISOX_OUTPUT_ISO:-${PROJECT_DIR}/ISO-X-0.4.0-live-amd64.iso}"
[[ "$OUTPUT_ISO" == /* ]] || OUTPUT_ISO="${PROJECT_DIR}/${OUTPUT_ISO}"
OUTPUT_SHA256="${OUTPUT_ISO}.sha256"
STAGED_KEY="${BUILD_DIR}/config/includes.chroot/var/lib/isox-build-secrets/isox-release.key"
STAGED_CERT="${BUILD_DIR}/config/includes.chroot/var/lib/isox-build-secrets/isox-release.crt"
CLEAN_STAGED=0
BOOT_CONFIG_TMP=""

cleanup() {
  if [[ -n "$BOOT_CONFIG_TMP" && -d "$BOOT_CONFIG_TMP" ]]; then
    rm -f -- "$BOOT_CONFIG_TMP/isolinux.cfg" "$BOOT_CONFIG_TMP/live.cfg" "$BOOT_CONFIG_TMP/grub.cfg"
    rmdir -- "$BOOT_CONFIG_TMP" 2>/dev/null || true
  fi
  # Only remove staged secrets if this invocation created/staged them. In
  # particular, an existing build directory is never modified by the error path.
  if [[ "$CLEAN_STAGED" -eq 1 ]]; then
    rm -f "$STAGED_KEY" "$STAGED_CERT"
    # A failed live-build can leave copied secrets in its working chroot. Remove
    # only the two known build-only files; never wipe the build directory.
    rm -f "$BUILD_DIR/chroot/var/lib/isox-build-secrets/isox-release.key" \
          "$BUILD_DIR/chroot/var/lib/isox-build-secrets/isox-release.crt"
    rmdir "$(dirname "$STAGED_KEY")" 2>/dev/null || true
    rmdir "$BUILD_DIR/chroot/var/lib/isox-build-secrets" 2>/dev/null || true
  fi
}
trap cleanup EXIT

if [[ "${EUID}" -ne 0 ]]; then
  echo "شغّل البناء على Linux بصلاحيات root: sudo $0" >&2; exit 2
fi
# When invoked through sudo, retain the caller's rustup-managed stable toolchain.
BUILD_USER="${SUDO_USER:-root}"
BUILD_USER_HOME="$(getent passwd "$BUILD_USER" | cut -d: -f6 || true)"
if [[ -n "$BUILD_USER_HOME" && "$BUILD_USER" != root && -x "$BUILD_USER_HOME/.cargo/bin/cargo" ]]; then
  export PATH="$BUILD_USER_HOME/.cargo/bin:$PATH"
  export CARGO_HOME="$BUILD_USER_HOME/.cargo"
  export RUSTUP_HOME="$BUILD_USER_HOME/.rustup"
fi
# shellcheck source=/etc/os-release
. /etc/os-release
OS_ID="${ID:-unknown}"
OS_CODENAME="${VERSION_CODENAME:-unknown}"
if [[ "$OS_ID" != debian || "$OS_CODENAME" != trixie ]]; then
  if [[ "${ISOX_ALLOW_FOREIGN_BUILD_HOST:-0}" == 1 && ( "$OS_ID" == ubuntu || "$OS_ID" == debian ) ]]; then
    echo "تحذير: مضيف البناء ${OS_ID}/${OS_CODENAME} غير Trixie؛ صورة الهدف تبقى Debian Trixie، لكن القبول النهائي يتطلب اختبارًا مستقلًا." >&2
  else
    echo "مضيف البناء المطلوب Debian 13 Trixie؛ الموجود: ${OS_ID}/${OS_CODENAME}. لبناء محلي، استخدم Debian 13 Trixie؛ السماح بمضيف آخر مخصص لبناء CI فقط." >&2; exit 2
  fi
fi
[[ "$(dpkg --print-architecture)" == amd64 ]] || { echo "يتطلب البناء معمارية amd64." >&2; exit 2; }
[[ "$WATERMARK_ENABLED" == 0 || "$WATERMARK_ENABLED" == 1 ]] || { echo "ISOX_ENABLE_WATERMARK يقبل 0 أو 1 فقط." >&2; exit 2; }
[[ "$CI_BOOT" == 0 || "$CI_BOOT" == 1 ]] || { echo "ISOX_CI_BOOT يقبل 0 أو 1 فقط." >&2; exit 2; }
if [[ "$CI_BOOT" == 1 && ! "$CI_NONCE" =~ ^[a-f0-9]{32}$ ]]; then
  echo "ISOX_CI_BOOT=1 يتطلب ISOX_CI_NONCE من 32 خانة hex صغيرة." >&2
  exit 2
fi
FREE_KB="$(df -Pk "$PROJECT_DIR" | awk 'NR==2 {print $4}')"
MEM_KB="$(awk '/MemTotal:/ {print $2}' /proc/meminfo)"
(( FREE_KB >= 20*1024*1024 )) || { echo "تحتاج مساحة فارغة لا تقل عن 20 GiB؛ المتاح: $((FREE_KB/1024/1024)) GiB." >&2; exit 2; }
(( MEM_KB >= 4*1024*1024 )) || { echo "تحتاج ذاكرة RAM لا تقل عن 4 GiB؛ المتاح: $((MEM_KB/1024/1024)) MiB." >&2; exit 2; }
for cmd in lb xorriso debootstrap mksquashfs openssl; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "المتطلب غير موجود: $cmd" >&2; exit 3; }
done
python3 -c 'from PIL import Image' || {
  echo "Missing Python image dependency: install Debian package python3-pil." >&2
  exit 3
}
if [[ "$WATERMARK_ENABLED" == 1 ]]; then
  for cmd in make openssl; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "المتطلب الاختياري غير موجود: $cmd" >&2; exit 3; }
  done
  if [[ -z "$KEY_IN" || -z "$CERT_IN" || ! -r "$KEY_IN" || ! -r "$CERT_IN" ]]; then
    echo "عند تفعيل watermark، مرّر ISOX_RELEASE_KEY وISOX_RELEASE_CERT من خارج المستودع." >&2
    exit 5
  fi
else
  echo "وحدة watermark معطّلة افتراضيًا ولا تشارك في الإقلاع الأساسي."
fi
  if [[ "$CI_BOOT" == 1 ]]; then
    echo "إنشاء CI-only boot variant؛ probe لن يصدر علامة ما لم يُتحقق من الجلسة الرسومية."
  fi
if [[ -e "${BUILD_DIR}/config" || ( -d "$BUILD_DIR" && -n "$(find "$BUILD_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ) ]]; then
  echo "مجلد بناء غير فارغ: ${BUILD_DIR}; لن أحذفه أو أعيد استخدامه تلقائيًا. انقله/احذفه يدويًا بعد التأكد من محتوياته." >&2; exit 7
fi
for artifact in "$OUTPUT_ISO" "$OUTPUT_SHA256"; do
  if [[ -e "$artifact" ]]; then
    echo "ناتج إصدار سابق موجود: $artifact؛ انقله يدوياً قبل بدء بناء جديد كي لا يلتبس مع ناتج هذه المحاولة." >&2
    exit 7
  fi
done

# Never place private material under the source tree permanently.
# Generate the source header as the project owner (not root where invoked via sudo).
CINEMATIC_BIN="$PROJECT_DIR/three-d-login/target/release/isox-cinematic"
CINEMATIC_READY=0
if [[ "${ISOX_BUILD_CINEMATIC:-0}" == 1 ]]; then
  if command -v cargo >/dev/null 2>&1 && command -v rustc >/dev/null 2>&1; then
    if [[ "$BUILD_USER" != root && -n "$BUILD_USER_HOME" ]]; then
      if sudo -u "$BUILD_USER" env HOME="$BUILD_USER_HOME" \
        CARGO_HOME="$BUILD_USER_HOME/.cargo" RUSTUP_HOME="$BUILD_USER_HOME/.rustup" \
        PATH="$BUILD_USER_HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin" \
        cargo build --release --manifest-path "$PROJECT_DIR/three-d-login/Cargo.toml"; then
        CINEMATIC_READY=1
      fi
    else
      echo "تحذير: لن تُبنى تبعيات Bevy بصلاحيات root؛ استخدم sudo من حساب عادي أو عطّل المشهد." >&2
    fi
    if [[ "$CINEMATIC_READY" -ne 1 ]]; then
      echo "تحذير: تعذر بناء مشهد Bevy الاختياري؛ سيستمر بناء سطح المكتب بدونه." >&2
    fi
  else
    echo "تحذير: ISOX_BUILD_CINEMATIC=1 لكن Rust/Cargo غير متوفرين؛ سيُبنى النظام من دونه." >&2
  fi
else
  echo "مشهد Bevy معطّل افتراضيًا؛ استخدم ISOX_BUILD_CINEMATIC=1 لبنائه اختياريًا."
fi

mkdir -p "$BUILD_DIR"
BUILD_LOG="${ISOX_BUILD_LOG:-${BUILD_DIR}/isox-build.log}"
mkdir -p "$(dirname -- "$BUILD_LOG")"
exec > >(tee -a "$BUILD_LOG") 2>&1
cd "$BUILD_DIR"
printf 'ISO-X build started: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf 'Host: %s/%s %s\n' "$OS_ID" "$OS_CODENAME" "$(dpkg --print-architecture)"
uname -a
for cmd in lb xorriso debootstrap mksquashfs openssl; do
  printf '%s: ' "$cmd"
  "$cmd" --version 2>&1 | sed -n '1p' || true
done
dpkg-query -W -f='${Package}=${Version}\n' live-build debootstrap squashfs-tools xorriso openssl
df -h "$PROJECT_DIR"
"$PROJECT_DIR/auto/config"

mkdir -p config/includes.chroot/etc/initramfs-tools/hooks \
  config/includes.chroot/etc/initramfs-tools/scripts/init-premount
install -m 0755 "$PROJECT_DIR/initramfs/hooks/isox-persistent-luks" \
  config/includes.chroot/etc/initramfs-tools/hooks/isox-persistent-luks
install -m 0755 "$PROJECT_DIR/initramfs/scripts/init-premount/isox-persistent-luks" \
  config/includes.chroot/etc/initramfs-tools/scripts/init-premount/isox-persistent-luks

mkdir -p config/package-lists \
  config/bootloaders/isolinux \
  config/bootloaders/syslinux_common \
  config/bootloaders/grub-pc \
  config/includes.chroot/usr/share/iso-x/assets \
  config/includes.chroot/usr/share/iso-x/assets/sounds \
  config/includes.chroot/usr/share/doc/iso-x \
  config/includes.chroot/usr/share/backgrounds/iso-x \
  config/includes.chroot/usr/share/icons/hicolor/scalable/apps \
  config/includes.chroot/usr/local/bin \
  config/includes.chroot/usr/local/sbin \
  config/includes.chroot/usr/share/applications \
  config/includes.chroot/usr/lib/systemd/user \
  config/includes.chroot/usr/share/iso-x/db/migrations \
  config/includes.chroot/etc/systemd/system/multi-user.target.wants \
  config/includes.chroot/etc/systemd/user/default.target.wants \
  config/includes.chroot/etc/skel/.config/openbox \
  config/includes.chroot/etc/skel/.config/tint2 \
  config/includes.chroot/etc/skel/.config/systemd/user/timers.target.wants \
  "config/includes.chroot/etc/skel/سطح المكتب" \
  config/includes.chroot/etc/xdg/openbox \
  config/includes.chroot/etc/xdg/picom \
  config/includes.chroot/etc/xdg/autostart \
  config/includes.chroot/etc/xdg/Thunar \
  config/includes.chroot/etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml \
  config/hooks/live \
  config/includes.chroot/etc/NetworkManager

install -m 0644 "$PROJECT_DIR/config/package-lists/iso-x.list.chroot" config/package-lists/iso-x.list.chroot
install -m 0644 "$PROJECT_DIR/config/bootloaders/isolinux/isolinux.cfg" config/bootloaders/isolinux/isolinux.cfg
install -m 0644 "$PROJECT_DIR/config/bootloaders/syslinux_common/live.cfg.in" config/bootloaders/syslinux_common/live.cfg.in
install -m 0644 "$PROJECT_DIR/config/bootloaders/grub-pc/grub.cfg" config/bootloaders/grub-pc/grub.cfg
if [[ "$WATERMARK_ENABLED" == 1 ]]; then
  mkdir -p config/includes.chroot/usr/src/isox-watermark-0.3.1 \
    config/includes.chroot/etc/initramfs-tools/hooks \
    config/includes.chroot/etc/initramfs-tools/scripts/init-premount \
    config/includes.chroot/var/lib/isox-build-secrets
  printf '%s\n' build-essential linux-headers-amd64 >> config/package-lists/iso-x.list.chroot
  ISOX_WATERMARK_OUTPUT="$BUILD_DIR/config/includes.chroot/usr/src/isox-watermark-0.3.1/watermark_bytes.h" \
    "$PROJECT_DIR/scripts/encode-watermark.py"
  CLEAN_STAGED=1
  install -m 0600 "$KEY_IN" "$STAGED_KEY"
  install -m 0644 "$CERT_IN" "$STAGED_CERT"
fi


install -m 0644 "$PROJECT_DIR/app/iso_x_gtk.py" config/includes.chroot/usr/share/iso-x/iso_x_gtk.py
install -m 0644 "$PROJECT_DIR/app/isox_appcenter.py" config/includes.chroot/usr/share/iso-x/isox_appcenter.py
install -m 0644 "$PROJECT_DIR/app/isox_driver_manager.py" config/includes.chroot/usr/share/iso-x/isox_driver_manager.py
install -m 0644 "$PROJECT_DIR/app/isox_store_backend.py" config/includes.chroot/usr/share/iso-x/isox_store_backend.py
install -m 0644 "$PROJECT_DIR/app/isox_launcher.py" config/includes.chroot/usr/share/iso-x/isox_launcher.py
install -m 0644 "$PROJECT_DIR/app/isox_keyboard.py" config/includes.chroot/usr/share/iso-x/isox_keyboard.py
install -m 0644 "$PROJECT_DIR/app/isox_network.py" config/includes.chroot/usr/share/iso-x/isox_network.py
install -m 0644 "$PROJECT_DIR/app/isox_wifi_panel.py" config/includes.chroot/usr/share/iso-x/isox_wifi_panel.py
install -m 0644 "$PROJECT_DIR"/assets/sounds/*.wav config/includes.chroot/usr/share/iso-x/assets/sounds/
ln -sfn /usr/lib/systemd/user/pipewire.socket \
  config/includes.chroot/etc/systemd/user/default.target.wants/pipewire.socket
ln -sfn /usr/lib/systemd/user/pipewire-pulse.socket \
  config/includes.chroot/etc/systemd/user/default.target.wants/pipewire-pulse.socket
ln -sfn /usr/lib/systemd/user/wireplumber.service \
  config/includes.chroot/etc/systemd/user/default.target.wants/wireplumber.service
install -m 0644 "$PROJECT_DIR/app/isox_welcome.py" config/includes.chroot/usr/share/iso-x/isox_welcome.py
install -m 0644 "$PROJECT_DIR/assets/iso-x.html" config/includes.chroot/usr/share/iso-x/start.html
install -m 0644 "$PROJECT_DIR/README.md" config/includes.chroot/usr/share/doc/iso-x/README.md
install -m 0644 "$PROJECT_DIR/README_AR.md" config/includes.chroot/usr/share/doc/iso-x/README_AR.md
install -m 0644 "$PROJECT_DIR/THIRD_PARTY_NOTICES.md" config/includes.chroot/usr/share/doc/iso-x/THIRD_PARTY_NOTICES.md
install -m 0644 "$PROJECT_DIR/docs/THIRD_PARTY_LICENSES.md" config/includes.chroot/usr/share/doc/iso-x/THIRD_PARTY_LICENSES.md
install -m 0644 "$PROJECT_DIR/docs/UPSTREAM_INTEGRATION_AR.md" config/includes.chroot/usr/share/doc/iso-x/UPSTREAM_INTEGRATION_AR.md
install -m 0644 "$PROJECT_DIR/docs/ARCHITECTURE_AR.md" config/includes.chroot/usr/share/doc/iso-x/ARCHITECTURE_AR.md
install -m 0644 "$PROJECT_DIR/docs/REFERENCE_DESIGN_MAPPING_AR.md" config/includes.chroot/usr/share/doc/iso-x/REFERENCE_DESIGN_MAPPING_AR.md
install -m 0644 "$PROJECT_DIR/docs/UX_STANDARDS_AR.md" config/includes.chroot/usr/share/doc/iso-x/UX_STANDARDS_AR.md
install -m 0644 "$PROJECT_DIR/docs/BUILD_AND_TEST_RESULTS_AR.md" config/includes.chroot/usr/share/doc/iso-x/BUILD_AND_TEST_RESULTS_AR.md
install -m 0644 "$PROJECT_DIR/docs/HARDWARE_ACCEPTANCE_CHECKLIST_AR.md" config/includes.chroot/usr/share/doc/iso-x/HARDWARE_ACCEPTANCE_CHECKLIST_AR.md
install -m 0644 "$PROJECT_DIR/docs/REAL_HARDWARE_TEST_PLAN_AR.md" config/includes.chroot/usr/share/doc/iso-x/REAL_HARDWARE_TEST_PLAN_AR.md
install -m 0644 "$PROJECT_DIR/docs/SHORTCUTS_AR.md" config/includes.chroot/usr/share/doc/iso-x/SHORTCUTS_AR.md
install -m 0644 "$PROJECT_DIR/docs/KNOWN_WARNINGS_AR.md" config/includes.chroot/usr/share/doc/iso-x/KNOWN_WARNINGS_AR.md
install -m 0644 "$PROJECT_DIR/docs/UPSTREAM_REVIEW_AR.md" config/includes.chroot/usr/share/doc/iso-x/UPSTREAM_REVIEW_AR.md
install -m 0755 "$PROJECT_DIR/scripts/isox-speedtest" config/includes.chroot/usr/local/bin/isox-speedtest
install -m 0755 "$PROJECT_DIR/scripts/isox-hardware-probe.py" config/includes.chroot/usr/local/bin/isox-hardware-probe
install -m 0755 "$PROJECT_DIR/scripts/isox-driver-manager.py" config/includes.chroot/usr/local/bin/isox-driver-manager
install -m 0755 "$PROJECT_DIR/scripts/isox-system-control.py" config/includes.chroot/usr/local/bin/isox-system-control
install -m 0755 "$PROJECT_DIR/scripts/isox-power-profile.py" config/includes.chroot/usr/local/bin/isox-power-profile
cat > config/includes.chroot/usr/local/bin/isox-wifi-panel <<'WIFI_PANEL'
#!/bin/sh
exec /usr/bin/python3 /usr/share/iso-x/isox_wifi_panel.py "$@"
WIFI_PANEL
chmod 0755 config/includes.chroot/usr/local/bin/isox-wifi-panel
cat > config/includes.chroot/etc/xdg/picom/isox.conf <<'PICOM'
backend = "glx";
vsync = true;
shadow = true;
shadow-radius = 12;
shadow-opacity = 0.38;
fading = true;
fade-in-step = 0.035;
fade-out-step = 0.035;
fade-delta = 4;
corner-radius = 8;
active-opacity = 1.0;
inactive-opacity = 0.96;
PICOM
cat > config/includes.chroot/etc/xdg/autostart/isox-compositor.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=ISO-X Compositor
Exec=picom --config /etc/xdg/picom/isox.conf --daemon
Terminal=false
OnlyShowIn=XFCE;
X-GNOME-Autostart-enabled=true
DESKTOP
install -m 0755 "$PROJECT_DIR/scripts/write-usb.sh" config/includes.chroot/usr/local/sbin/isox-write-usb
install -m 0644 "$PROJECT_DIR/db/schema.sql" config/includes.chroot/usr/share/iso-x/db/schema.sql
install -m 0644 "$PROJECT_DIR/db/migrations/002_isox_020.sql" config/includes.chroot/usr/share/iso-x/db/migrations/002_isox_020.sql
install -m 0644 "$PROJECT_DIR/db/migrations/003_isox_031.sql" config/includes.chroot/usr/share/iso-x/db/migrations/003_isox_031.sql
install -m 0644 "$PROJECT_DIR/db/migrations/004_isox_040.sql" config/includes.chroot/usr/share/iso-x/db/migrations/004_isox_040.sql
BRAND_ASSET_DIR="$BUILD_DIR/generated-brand-assets"
python3 "$PROJECT_DIR/scripts/generate-brand-assets.py" --output-dir "$BRAND_ASSET_DIR"
install -m 0644 "$BRAND_ASSET_DIR/reference-assets.json" config/includes.chroot/usr/share/iso-x/assets/reference-assets.json
install -d -m 0755 config/includes.chroot/usr/share/iso-x/assets/reference
install -m 0644 "$BRAND_ASSET_DIR/boot-screen-original.jpg" config/includes.chroot/usr/share/iso-x/assets/reference/boot-screen-original.jpg
install -m 0644 "$BRAND_ASSET_DIR/dragon-mark-original.jpg" config/includes.chroot/usr/share/iso-x/assets/reference-dragon-mark.jpg
install -D -m 0644 "$BRAND_ASSET_DIR/dragon-mark-icon-96.png" config/includes.chroot/usr/share/icons/hicolor/96x96/apps/iso-x.png
install -m 0644 "$BRAND_ASSET_DIR/desktop-wallpaper-original.jpg" config/includes.chroot/usr/share/backgrounds/iso-x/iso-x-desktop-wallpaper.jpg
install -D -m 0644 "$BRAND_ASSET_DIR/boot-screen.png" config/includes.chroot/usr/share/plymouth/themes/isox/iso-x-plymouth.png
install -m 0644 "$PROJECT_DIR/plymouth/isox/isox.plymouth" config/includes.chroot/usr/share/plymouth/themes/isox/isox.plymouth
install -m 0644 "$PROJECT_DIR/plymouth/isox/isox.script" config/includes.chroot/usr/share/plymouth/themes/isox/isox.script
for reference_image in "$BRAND_ASSET_DIR"/embedded-*-original.*; do
  if [[ -f "$reference_image" ]]; then
    reference_name="${reference_image##*/}"
    install -D -m 0644 "$reference_image" \
      "config/includes.chroot/usr/share/iso-x/assets/reference/$reference_name"
  fi
done
if [[ "$CINEMATIC_READY" -eq 1 && -x "$CINEMATIC_BIN" ]]; then
  FONT_SOURCE="$(find /usr/share/fonts -type f \( -iname 'NotoSansArabic-Regular.ttf' -o -iname 'NotoSansArabic-VF.ttf' \) -print -quit 2>/dev/null || true)"
  if [[ -n "$FONT_SOURCE" ]]; then
    install -m 0755 "$CINEMATIC_BIN" config/includes.chroot/usr/local/bin/isox-cinematic
    install -D -m 0644 "$FONT_SOURCE" config/includes.chroot/usr/share/iso-x/cinematic-assets/fonts/NotoSansArabic-Regular.ttf
    install -D -m 0644 "$BRAND_ASSET_DIR/dragon-mark.png" config/includes.chroot/usr/share/iso-x/cinematic-assets/images/iso-x-dragon.png
  else
    echo "تحذير: لا يوجد خط مشهد Bevy على المضيف؛ سيُستبعد المشهد من الصورة." >&2
  fi
fi
python3 "$PROJECT_DIR/scripts/verify-reference-assets.py" \
  --manifest "$BRAND_ASSET_DIR/reference-assets.json" \
  --rootfs config/includes.chroot \
  --source "$PROJECT_DIR/design/reference/iso-x-reference.html"
if [[ "$WATERMARK_ENABLED" == 1 ]]; then
  install -m 0644 "$PROJECT_DIR/kernel/isox-watermark/isox_watermark.c" config/includes.chroot/usr/src/isox-watermark-0.3.1/isox_watermark.c
  install -m 0644 "$PROJECT_DIR/kernel/isox-watermark/Makefile" config/includes.chroot/usr/src/isox-watermark-0.3.1/Makefile
  install -m 0644 "$PROJECT_DIR/initramfs/hooks/isox-watermark" config/includes.chroot/etc/initramfs-tools/hooks/isox-watermark
  install -m 0755 "$PROJECT_DIR/initramfs/scripts/init-premount/isox-watermark-guard" config/includes.chroot/etc/initramfs-tools/scripts/init-premount/isox-watermark-guard
fi
install -m 0755 "$PROJECT_DIR/scripts/isox-zram-setup" config/includes.chroot/usr/local/sbin/isox-zram-setup
install -m 0755 "$PROJECT_DIR/scripts/isox-preload.py" config/includes.chroot/usr/local/bin/isox-preload
install -m 0644 "$PROJECT_DIR/systemd/isox-zram.service" config/includes.chroot/etc/systemd/system/isox-zram.service
ln -sfn ../isox-zram.service config/includes.chroot/etc/systemd/system/multi-user.target.wants/isox-zram.service
if [[ "$CI_BOOT" == 1 ]]; then
  install -m 0755 "$PROJECT_DIR/scripts/isox-ci-ready.sh" config/includes.chroot/usr/local/sbin/isox-ci-ready
  install -m 0755 "$PROJECT_DIR/scripts/isox-desktop-window-ready.sh" config/includes.chroot/usr/local/sbin/isox-desktop-window-ready.sh
  install -m 0755 "$PROJECT_DIR/scripts/isox-ci-stability.sh" config/includes.chroot/usr/local/sbin/isox-ci-stability.sh
  install -m 0644 "$PROJECT_DIR/systemd/isox-ci-ready.service" config/includes.chroot/etc/systemd/system/isox-ci-ready.service
  install -m 0644 "$PROJECT_DIR/systemd/isox-ci-ready.timer" config/includes.chroot/etc/systemd/system/isox-ci-ready.timer
  mkdir -p config/includes.chroot/etc/systemd/system/multi-user.target.wants
  ln -sfn ../isox-ci-ready.timer config/includes.chroot/etc/systemd/system/multi-user.target.wants/isox-ci-ready.timer
fi
install -m 0644 "$PROJECT_DIR/systemd/isox-preload.service" config/includes.chroot/usr/lib/systemd/user/isox-preload.service
install -m 0644 "$PROJECT_DIR/systemd/isox-preload.timer" config/includes.chroot/usr/lib/systemd/user/isox-preload.timer
# The timer runs only for a user's own session, but the program is a no-op unless
# the user enables preload in ISO-X settings; no telemetry or application launches.
ln -sfn /usr/lib/systemd/user/isox-preload.timer config/includes.chroot/etc/skel/.config/systemd/user/timers.target.wants/isox-preload.timer
install -m 0755 "$PROJECT_DIR/config/hooks/live/0050-isox-locales.hook.chroot" config/hooks/live/0050-isox-locales.hook.chroot
if [[ "$WATERMARK_ENABLED" == 1 ]]; then
  install -m 0755 "$PROJECT_DIR/config/hooks/live/0100-isox-watermark.hook.chroot" config/hooks/live/0100-isox-watermark.hook.chroot
fi
install -m 0755 "$PROJECT_DIR/config/hooks/live/0200-isox-plymouth.hook.chroot" config/hooks/live/0200-isox-plymouth.hook.chroot
install -m 0755 "$PROJECT_DIR/config/hooks/live/0300-isox-services.hook.chroot" config/hooks/live/0300-isox-services.hook.chroot
install -m 0755 "$PROJECT_DIR/config/hooks/live/0400-isox-firefox-defaults.hook.chroot" config/hooks/live/0400-isox-firefox-defaults.hook.chroot
install -m 0755 "$PROJECT_DIR/config/hooks/live/0500-isox-menu-contrast.hook.chroot" config/hooks/live/0500-isox-menu-contrast.hook.chroot
install -m 0644 "$PROJECT_DIR/desktop/tint2rc" config/includes.chroot/etc/skel/.config/tint2/tint2rc
install -m 0644 "$PROJECT_DIR/desktop/openbox-menu.xml" config/includes.chroot/etc/skel/.config/openbox/menu.xml
install -m 0644 "$PROJECT_DIR/desktop/openbox-menu.xml" config/includes.chroot/etc/xdg/openbox/menu.xml
install -m 0644 "$PROJECT_DIR/desktop/openbox-rc.xml" config/includes.chroot/etc/xdg/openbox/rc.xml
install -m 0644 "$PROJECT_DIR/desktop/openbox-rc.xml" config/includes.chroot/etc/skel/.config/openbox/rc.xml
install -m 0755 "$PROJECT_DIR/scripts/isox-run.py" config/includes.chroot/usr/local/bin/isox-run
cat > config/includes.chroot/usr/local/bin/isox-welcome <<'WELCOME_LAUNCH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/iso-x/isox_welcome.py "$@"
WELCOME_LAUNCH
chmod 0755 config/includes.chroot/usr/local/bin/isox-welcome
install -m 0755 "$PROJECT_DIR/scripts/isox-snap-window.sh" config/includes.chroot/usr/local/bin/isox-snap-window
install -m 0755 "$PROJECT_DIR/scripts/toggle-airplane.sh" config/includes.chroot/usr/local/bin/isox-toggle-airplane
install -m 0755 "$PROJECT_DIR/scripts/apply-windows-look.sh" config/includes.chroot/usr/local/sbin/apply-windows-look
install -m 0755 "$PROJECT_DIR/scripts/secure-vault.sh" config/includes.chroot/usr/local/bin/isox-vault
install -m 0644 "$PROJECT_DIR/scripts/secure-vault.py" config/includes.chroot/usr/share/iso-x/secure-vault.py

install -D -m 0644 "$PROJECT_DIR/desktop/tint2rc" config/includes.chroot/etc/iso-x/tint2rc
install -D -m 0644 "$PROJECT_DIR/desktop/openbox-menu.xml" config/includes.chroot/etc/iso-x/openbox-menu.xml
install -D -m 0644 "$PROJECT_DIR/desktop/thunar-uca.xml" config/includes.chroot/etc/xdg/Thunar/uca.xml
install -m 0644 "$PROJECT_DIR/desktop/xfce4-panel.xml" config/includes.chroot/etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml
install -m 0644 "$PROJECT_DIR/desktop/xfwm4.xml" config/includes.chroot/etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml
install -m 0644 "$PROJECT_DIR/desktop/xfce4-desktop.xml" config/includes.chroot/etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml

# Seed GTK/PCManFM dark theme, Arabic special folders, wallpaper, and the user desktop profile.
ISOX_TARGET_HOME="$BUILD_DIR/config/includes.chroot/etc/skel" "$PROJECT_DIR/scripts/apply-windows-look.sh"
# Arabic-first locale and Baghdad time; keep English available for mixed-language workflows.
mkdir -p config/includes.chroot/etc/default
cat > config/includes.chroot/etc/locale.gen <<'LOCALES'
ar_IQ.UTF-8 UTF-8
ar_SA.UTF-8 UTF-8
en_US.UTF-8 UTF-8
LOCALES
cat > config/includes.chroot/etc/default/locale <<'LOCALE'
LANG=ar_IQ.UTF-8
LANGUAGE=ar_IQ:ar:en_US:en
LOCALE
ln -sfn /usr/share/zoneinfo/Asia/Baghdad config/includes.chroot/etc/localtime
printf '%s\n' 'Asia/Baghdad' > config/includes.chroot/etc/timezone
cat > config/includes.chroot/etc/default/keyboard <<'KEYBOARD'
XKBMODEL="pc105"
XKBLAYOUT="ara,us"
XKBVARIANT=","
XKBOPTIONS="grp:alt_shift_toggle_bidir"
BACKSPACE="guess"
KEYBOARD
cat > config/includes.chroot/etc/environment <<'ENVIRONMENT'
GTK_IM_MODULE=ibus
QT_IM_MODULE=ibus
XMODIFIERS=@im=ibus
ENVIRONMENT
cat > config/includes.chroot/usr/local/bin/iso-x <<'LAUNCH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/iso-x/iso_x_gtk.py "$@"
LAUNCH
chmod 0755 config/includes.chroot/usr/local/bin/iso-x
cat > config/includes.chroot/usr/local/bin/isox-keyboard <<'KEYBOARD_LAUNCH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/iso-x/isox_keyboard.py "$@"
KEYBOARD_LAUNCH
chmod 0755 config/includes.chroot/usr/local/bin/isox-keyboard
install -m 0644 "$PROJECT_DIR/desktop/isox-welcome.desktop" config/includes.chroot/usr/share/applications/isox-welcome.desktop
install -m 0644 "$PROJECT_DIR/desktop/isox-store.desktop" config/includes.chroot/usr/share/applications/isox-store.desktop
install -m 0644 "$PROJECT_DIR/desktop/isox-drivers.desktop" config/includes.chroot/usr/share/applications/isox-drivers.desktop
install -m 0644 "$PROJECT_DIR/desktop/isox-wifi.desktop" config/includes.chroot/usr/share/applications/isox-wifi.desktop
install -m 0644 "$PROJECT_DIR/desktop/isox-wifi-autostart.desktop" config/includes.chroot/etc/xdg/autostart/isox-wifi-panel.desktop
install -m 0644 "$PROJECT_DIR/desktop/nm-applet-disable.desktop" config/includes.chroot/etc/xdg/autostart/nm-applet.desktop
install -m 0644 "$PROJECT_DIR/desktop/pasystray-disable.desktop" config/includes.chroot/etc/xdg/autostart/pasystray.desktop
cat > config/includes.chroot/etc/xdg/autostart/isox-shell.desktop <<'ISOX_AUTOSTART'
[Desktop Entry]
Type=Application
Name=ISO-X Desktop Shell
Exec=/usr/local/bin/iso-x
OnlyShowIn=XFCE;
NoDisplay=true
Terminal=false
X-GNOME-Autostart-enabled=true
ISOX_AUTOSTART
cat > config/includes.chroot/etc/xdg/autostart/user-dirs-update-gtk.desktop <<'USER_DIRS_AUTOSTART'
[Desktop Entry]
Type=Application
Name=ISO-X User Directories
Hidden=true
USER_DIRS_AUTOSTART
cat > config/includes.chroot/usr/local/bin/isox-apps <<'APP_LAUNCHER'
#!/bin/sh
exec /usr/bin/python3 /usr/share/iso-x/isox_launcher.py "$@"
APP_LAUNCHER
chmod 0755 config/includes.chroot/usr/local/bin/isox-apps
install -m 0644 "$PROJECT_DIR/desktop/isox-launcher.desktop" config/includes.chroot/usr/share/applications/isox-launcher.desktop
cat > config/includes.chroot/usr/share/applications/iso-x.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=ISO-X Desktop
Comment=Lightweight GTK3 desktop shell
Exec=/usr/local/bin/iso-x
Icon=iso-x
Terminal=false
Categories=System;Utility;
NoDisplay=true
DESKTOP
cat > config/includes.chroot/usr/share/applications/isox-installer.desktop <<'INSTALLER_DESKTOP'
[Desktop Entry]
Type=Application
Name=Install ISO-X to Disk
Name[ar]=تثبيت ISO-X على القرص
Comment=Install the running ISO-X live system to this computer
Comment[ar]=تثبيت نظام ISO-X الحي على هذا الحاسوب
Exec=debian-installer-launcher
Icon=system-software-install
Terminal=false
Categories=System;
INSTALLER_DESKTOP
cat > config/includes.chroot/usr/share/applications/isox-run.desktop <<'RUN_DESKTOP'
[Desktop Entry]
Type=Application
Name=Run Command
Name[ar]=تشغيل أمر
Exec=/usr/local/bin/isox-run
Icon=system-run
Terminal=false
Categories=Utility;
RUN_DESKTOP
cat > config/includes.chroot/usr/share/applications/isox-airplane.desktop <<'AIRPLANE_DESKTOP'
[Desktop Entry]
Type=Application
Name=Toggle Airplane Mode
Name[ar]=تبديل وضع الطيران
Comment=Block or unblock radio devices using rfkill
Comment[ar]=حظر أو رفع حظر الأجهزة اللاسلكية بواسطة rfkill
Exec=/usr/local/bin/isox-toggle-airplane
Icon=network-wireless-offline
Terminal=false
Categories=System;Network;
AIRPLANE_DESKTOP
# Icons use the localized XDG desktop directory configured in /etc/skel/.config/user-dirs.dirs.
install -m 0644 "$PROJECT_DIR/desktop/isox-welcome.desktop" "config/includes.chroot/etc/skel/سطح المكتب/مرحباً بك في ISO-X.desktop"
cat > "config/includes.chroot/etc/skel/سطح المكتب/ISO-X.desktop" <<'ICON_ISOX'
[Desktop Entry]
Type=Application
Name=ISO-X Start
Name[ar]=ابدأ ISO-X
Exec=/usr/local/bin/iso-x
Icon=iso-x
Terminal=false
Categories=System;Utility;
ICON_ISOX
cat > "config/includes.chroot/etc/skel/سطح المكتب/This-PC.desktop" <<'ICON_PC'
[Desktop Entry]
Type=Application
Name=This PC
Name[ar]=هذا الكمبيوتر
Exec=thunar computer:///
Icon=computer
Terminal=false
Categories=System;FileManager;
ICON_PC
cat > "config/includes.chroot/etc/skel/سطح المكتب/Home.desktop" <<'ICON_HOME'
[Desktop Entry]
Type=Application
Name=Home Folder
Name[ar]=المجلد الشخصي
Exec=thunar %U
Icon=user-home
Terminal=false
Categories=System;FileManager;
ICON_HOME
cat > "config/includes.chroot/etc/skel/سطح المكتب/Trash.desktop" <<'ICON_TRASH'
[Desktop Entry]
Type=Link
Name=Trash
Name[ar]=سلة المحذوفات
URL=trash:///
Icon=user-trash
ICON_TRASH
for shortcut in google youtube chatgpt; do
  install -m 0644 "$PROJECT_DIR/desktop/$shortcut.desktop" \
    "config/includes.chroot/etc/skel/سطح المكتب/$shortcut.desktop"
done
cat > "config/includes.chroot/etc/skel/سطح المكتب/Network.desktop" <<'ICON_NETWORK'
[Desktop Entry]
Type=Application
Name=Network / Wi-Fi
Name[ar]=الشبكة / Wi-Fi
Exec=/usr/local/bin/isox-wifi-panel
Icon=network-workgroup
Terminal=false
Categories=System;Network;
ICON_NETWORK
for item in "مرحباً بك في ISO-X.desktop" ISO-X.desktop This-PC.desktop Home.desktop Trash.desktop Network.desktop; do
  chmod 0755 "config/includes.chroot/etc/skel/سطح المكتب/$item"
done
cat > config/includes.chroot/etc/skel/.config/openbox/autostart <<'AUTOSTART'
#!/bin/sh
# Start user-session facilities only after LightDM's actual login.
# PCManFM draws the wallpaper and the real desktop icons in the localized XDG desktop folder.
if command -v pcmanfm >/dev/null 2>&1; then
  pcmanfm --desktop --profile=isox >/tmp/isox-pcmanfm-desktop.log 2>&1 &
fi
if command -v tint2 >/dev/null 2>&1; then
  tint2 -c /etc/iso-x/tint2rc >/tmp/isox-tint2.log 2>&1 &
fi
if command -v isox-wifi-panel >/dev/null 2>&1; then
  isox-wifi-panel >/tmp/isox-wifi-panel.log 2>&1 &
fi
if command -v isox-keyboard >/dev/null 2>&1; then
  isox-keyboard restore >/tmp/isox-keyboard.log 2>&1 ||
    printf '%s\n' 'Failed to restore the Arabic/English keyboard layout.' >>/tmp/isox-keyboard.log
fi
if command -v blueman-applet >/dev/null 2>&1; then
  blueman-applet >/tmp/isox-blueman.log 2>&1 &
fi
if command -v pasystray >/dev/null 2>&1; then
  pasystray >/tmp/isox-audio.log 2>&1 &
fi
if command -v xfce4-power-manager >/dev/null 2>&1; then
  xfce4-power-manager >/tmp/isox-power.log 2>&1 &
fi
if command -v picom >/dev/null 2>&1; then
  picom --config /etc/xdg/picom/isox.conf --daemon >/tmp/isox-picom.log 2>&1 &
fi
if command -v lxpolkit >/dev/null 2>&1; then
  lxpolkit >/tmp/isox-polkit.log 2>&1 &
fi
if command -v ibus-daemon >/dev/null 2>&1; then
  ibus-daemon -drx >/tmp/isox-ibus.log 2>&1 &
fi
if [[ -x /usr/lib/x86_64-linux-gnu/xfce4/notifyd/xfce4-notifyd ]]; then
  /usr/lib/x86_64-linux-gnu/xfce4/notifyd/xfce4-notifyd >/tmp/isox-notifyd.log 2>&1 &
fi
if command -v light-locker >/dev/null 2>&1; then
  light-locker >/tmp/isox-light-locker.log 2>&1 &
fi
if [[ -e /dev/virtio-ports/com.redhat.spice.0 ]] && command -v spice-vdagent >/dev/null 2>&1; then
  spice-vdagent >/tmp/isox-spice-vdagent.log 2>&1 &
fi
exec /usr/local/bin/iso-x
AUTOSTART
chmod 0755 config/includes.chroot/etc/skel/.config/openbox/autostart

# Build, verify output exists, then create release hash.
echo "Build log: ${BUILD_LOG}"
lb build
ISO_PATH="${BUILD_DIR}/live-image-amd64.hybrid.iso"
[[ -s "$ISO_PATH" ]] || { echo "لم ينتج live-build ملف ISO متوقعًا؛ افحص سجل البناء." >&2; exit 9; }
BOOT_CONFIG_TMP="$(mktemp -d "${TMPDIR:-/tmp}/isox-boot-config.XXXXXX")"
xorriso -osirrox on -indev "$ISO_PATH" \
  -extract /isolinux/isolinux.cfg "$BOOT_CONFIG_TMP/isolinux.cfg" \
  -extract /isolinux/live.cfg "$BOOT_CONFIG_TMP/live.cfg" \
  -extract /boot/grub/grub.cfg "$BOOT_CONFIG_TMP/grub.cfg"
bash "$PROJECT_DIR/scripts/validate-iso-boot-config.sh" \
  "$BOOT_CONFIG_TMP/isolinux.cfg" "$BOOT_CONFIG_TMP/live.cfg" "$BOOT_CONFIG_TMP/grub.cfg" \
  "$CI_BOOT" "$CI_NONCE"
xorriso -indev "$ISO_PATH" -pvd_info >/dev/null || { echo "فشل فحص بنية ISO الناتجة؛ لن تُنشر الصورة." >&2; exit 10; }
mkdir -p "$(dirname -- "$OUTPUT_ISO")"
cp -f "$ISO_PATH" "$OUTPUT_ISO"
(
  cd "$(dirname -- "$OUTPUT_ISO")"
  sha256sum "$(basename -- "$OUTPUT_ISO")" > "$(basename -- "$OUTPUT_SHA256")"
  sha256sum --check "$(basename -- "$OUTPUT_SHA256")" >/dev/null
) || { echo "فشل تحقق SHA-256 للصورة الناتجة." >&2; exit 11; }
echo "ISO generated: $OUTPUT_ISO"
echo "SHA256: $(cut -d' ' -f1 "$OUTPUT_SHA256")"
echo "NOTE: boot-performance and GUI acceptance testing remain a separate required step."
