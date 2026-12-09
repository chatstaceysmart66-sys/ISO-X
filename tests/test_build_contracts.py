#!/usr/bin/env python3
"""Static regression checks; these do not imply successful ISO build or boot."""
from pathlib import Path
import base64
import configparser
import hashlib
import json
import re
import os
import shutil
import sys
import subprocess
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
auto = (ROOT / "auto/config").read_text(encoding="utf-8")
build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
packages_text = (ROOT / "config/package-lists/iso-x.list.chroot").read_text(encoding="utf-8")
packages = {line.strip() for line in packages_text.splitlines() if line.strip() and not line.lstrip().startswith("#")}
licenses = (ROOT / "docs/THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
assert {"fdisk", "e2fsprogs"} <= packages, "Persistence requires MBR tooling and ext4 utilities."
assert "gdisk" not in packages, "The ISO hybrid GPT entries intentionally overlap; persistence uses the MBR."
assert {
    "thunar-volman", "xfce4-notifyd", "light-locker", "spice-vdagent",
    "open-vm-tools", "qemu-guest-agent", "deja-dup", "rsync", "cups",
    "system-config-printer", "sane-utils", "sane-airscan",
} <= packages, "Desktop devices, notifications, VM integration, and backup/printing support are incomplete."

# BIOS-compatible SYSLINUX plus UEFI GRUB are explicit for deterministic output.
assert '--binary-images iso-hybrid' in auto
assert '--bootloaders "syslinux grub-efi"' in auto
assert 'if [ "${ISOX_CI_BOOT:-0}" = 1 ]; then' in auto
assert 'BOOTAPPEND_LIVE="boot=live config components quiet splash username=user hostname=iso-x console=ttyS0,115200n8 systemd.show_status=yes systemd.log_target=console"' in auto
assert 'loglevel=7 systemd.show_status=yes systemd.log_target=console isox.ci=1 isox.ci.nonce=' in auto
isolinux_template = (ROOT / "config/bootloaders/isolinux/isolinux.cfg").read_text(encoding="utf-8")
syslinux_template = (ROOT / "config/bootloaders/syslinux_common/live.cfg.in").read_text(encoding="utf-8")
grub_template = (ROOT / "config/bootloaders/grub-pc/grub.cfg").read_text(encoding="utf-8")
assert "timeout 100" in isolinux_template
assert "live-@FLAVOUR@-persistence" in syslinux_template
assert "append @APPEND_LIVE@ persistence" in syslinux_template
assert "\tmenu default" in syslinux_template
assert "set timeout=10" in grub_template
assert 'set default="Live system (amd64) with Persistence"' in grub_template
assert "with Persistence" in grub_template
assert "--memtest memtest86+" in auto
assert "label live-@FLAVOUR@-failsafe" in syslinux_template
assert "append @APPEND_LIVE_FAILSAFE@" in syslinux_template
assert "label live-@FLAVOUR@-toram" in syslinux_template
assert "append @APPEND_LIVE@ toram" in syslinux_template
assert 'menuentry "Live system (amd64, fail-safe mode)"' in grub_template
assert "linux @KERNEL_LIVE@ @APPEND_LIVE_FAILSAFE@" in grub_template
assert 'menuentry "Live system (amd64) copied to memory"' in grub_template
assert "linux @KERNEL_LIVE@ @APPEND_LIVE@ toram" in grub_template
usb_writer = (ROOT / "scripts/write-usb.sh").read_text(encoding="utf-8")
assert 'mode="${2:-persistence}"' in usb_writer
assert "sfdisk --append --no-reread --wipe never" in usb_writer
assert 'expected an MBR (dos) table' in usb_writer
assert "sgdisk" not in usb_writer
assert "CREATE PERSISTENCE" in usb_writer
assert '"status": "NOT_RUN"' in (ROOT / "scripts/create-ci-results.py").read_text(encoding="utf-8")
for template in (
    "config/bootloaders/isolinux/isolinux.cfg",
    "config/bootloaders/syslinux_common/live.cfg.in",
    "config/bootloaders/grub-pc/grub.cfg",
):
    assert f'"$PROJECT_DIR/{template}"' in build, f"Build staging omits bootloader template: {template}"
assert "validate-iso-boot-config.sh" in build

# All source SQL migration files must be installed into the image at their matching paths.
migrations = sorted((ROOT / "db/migrations").glob("*.sql"))
assert migrations, "No database migrations found"
for migration in migrations:
    source_ref = f'"$PROJECT_DIR/db/migrations/{migration.name}"'
    destination_ref = f'config/includes.chroot/usr/share/iso-x/db/migrations/{migration.name}'
    assert source_ref in build and destination_ref in build, f"Build staging omits database migration: {migration.name}"
assert '004_isox_040.sql' in (ROOT / "app/iso_x_gtk.py").read_text(encoding="utf-8")

# The package set names exactly one top-level WM, login manager, network manager and audio stack.
for package in ("openbox", "lightdm", "network-manager", "pipewire-audio", "pipewire-alsa", "pipewire-pulse", "wireplumber"):
    assert package in packages, f"Expected desktop component missing: {package}"
for package in ("alsa-ucm-conf", "firmware-intel-sound", "firmware-sof-signed", "alsa-utils"):
    assert package in packages, f"Audio hardware support package missing: {package}"
for package in ("xfwm4", "lxde", "lxqt", "wicd", "connman", "pulseaudio"):
    assert package not in packages, f"Unexpected second core manager/audio server present: {package}"

assert "nodiscc/debian-live-config" in licenses and "GPL-3.0" in licenses
assert "OxyHQ/OxyOS" in licenses and "No OxyOS source files" in licenses
assert 'mkdir -p config/includes.chroot/etc/default' in build
assert build.index('mkdir -p config/includes.chroot/etc/default') < build.index('config/includes.chroot/etc/default/locale')
assert build.index('mkdir -p config/includes.chroot/etc/default') < build.index('config/includes.chroot/etc/default/keyboard')
assert 'ناتج إصدار سابق موجود' in build
assert 'cd "$(dirname -- "$OUTPUT_ISO")"' in build
assert 'sha256sum "$(basename -- "$OUTPUT_ISO")"' in build
assert 'if [[ "$CI_BOOT" == 1 ]]' in build
assert 'isox-ci-ready.timer' in build
assert 'CERT_IN="${ISOX_RELEASE_CERT:-}"' in build
assert build.index('if [[ "${EUID}" -ne 0 ]]') < build.index('ISOX_WATERMARK_OUTPUT=')
assert build.count('ISOX_WATERMARK_OUTPUT=') == 1
upstream_report = (ROOT / "docs/UPSTREAM_INTEGRATION_AR.md").read_text(encoding="utf-8")
assert "nodiscc/debian-live-config" in upstream_report and "OxyHQ/OxyOS" in upstream_report
assert 'THIRD_PARTY_LICENSES.md" config/includes.chroot/usr/share/doc/iso-x/THIRD_PARTY_LICENSES.md' in build
assert 'UPSTREAM_INTEGRATION_AR.md" config/includes.chroot/usr/share/doc/iso-x/UPSTREAM_INTEGRATION_AR.md' in build
assert 'ARCHITECTURE_AR.md" config/includes.chroot/usr/share/doc/iso-x/ARCHITECTURE_AR.md' in build
assert 'BUILD_AND_TEST_RESULTS_AR.md" config/includes.chroot/usr/share/doc/iso-x/BUILD_AND_TEST_RESULTS_AR.md' in build
assert 'README.md" config/includes.chroot/usr/share/doc/iso-x/README.md' in build

print("PASS: explicit BIOS+UEFI bootloader config, all SQL migrations staged, core package managers non-duplicated, and upstream license boundary documented.")


def test_live_build_apt_indices_argument_is_passed_to_lb():
    with tempfile.TemporaryDirectory(prefix="isox-live-config-") as temporary:
        temp = Path(temporary)
        fake_lb = temp / "lb"
        args_file = temp / "args"
        fake_lb.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$@" > "$LB_ARGUMENTS_FILE"\n',
            encoding="utf-8",
        )
        fake_lb.chmod(0o755)
        env = os.environ.copy()
        env["PATH"] = f"{temp}:{env['PATH']}"
        env["LB_ARGUMENTS_FILE"] = str(args_file)
        subprocess.run(["/bin/sh", str(ROOT / "auto/config")], env=env, check=True)
        args = args_file.read_text(encoding="utf-8").splitlines()
    assert args[args.index("--apt-indices") + 1] == "true"


def test_browser_homepage_is_staged_and_configured():
    build_script = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    hook = (ROOT / "config/hooks/live/0400-isox-firefox-defaults.hook.chroot").read_text(encoding="utf-8")
    page = (ROOT / "assets/iso-x.html").read_text(encoding="utf-8")
    local_paths = set(re.findall(r"""(?:src|href)\s*=\s*["']file:///([^"']+)["']""", page))
    assert 'assets/iso-x.html" config/includes.chroot/usr/share/iso-x/start.html' in build_script
    assert '0400-isox-firefox-defaults.hook.chroot' in build_script
    assert 'pref("browser.startup.homepage", "%s");' in hook
    assert 'file:///usr/share/iso-x/start.html' in hook
    assert 'lang="ar" dir="rtl"' in page
    assert 'name="q"' in page and 'action="https://duckduckgo.com/"' in page
    assert local_paths == {
        "usr/share/iso-x/assets/reference-dragon-mark.jpg",
        "usr/share/doc/iso-x/README_AR.md",
    }
    for path in local_paths:
        assert f"config/includes.chroot/{path}" in build_script, (
            f"Local browser-page resource is not staged: /{path}"
        )


def test_pipewire_user_session_and_saved_network_profiles_are_configured():
    build_script = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    hook = (ROOT / "config/hooks/live/0300-isox-services.hook.chroot").read_text(encoding="utf-8")
    packages = (ROOT / "config/package-lists/iso-x.list.chroot").read_text(encoding="utf-8")
    panel = ET.parse(ROOT / "desktop/xfce4-panel.xml").getroot()
    for unit in ("pipewire.socket", "pipewire-pulse.socket", "wireplumber.service"):
        assert f"default.target.wants/{unit}" in build_script
    assert "install -d -o root -g root -m 0700 /etc/NetworkManager/system-connections" in hook
    assert "pasystray" in packages
    assert "volumeicon-alsa" not in packages
    assert "command -v pasystray" in build_script
    assert "pasystray >/tmp/isox-audio.log" in build_script
    assert "volumeicon >/tmp/isox-volume.log" not in build_script
    assert "pasystray-disable.desktop" in build_script
    disabled_pasystray = (ROOT / "desktop/pasystray-disable.desktop").read_text(encoding="utf-8")
    assert "Hidden=true" in disabled_pasystray
    panel_plugins = [
        prop.attrib.get("value")
        for prop in panel.findall(".//property[@name='plugins']/property")
    ]
    assert "pulseaudio" in panel_plugins
    assert any(
        plugin == "systray" for plugin in panel_plugins
    )
    assert "panel_items = LTESBC" in (ROOT / "desktop/tint2rc").read_text(encoding="utf-8")


def test_openbox_panel_exposes_battery_status():
    tint2 = (ROOT / "desktop/tint2rc").read_text(encoding="utf-8")
    assert re.search(r"^panel_items\s*=\s*\S*B\S*$", tint2, re.MULTILINE)
    assert "battery_hide = never" in tint2
    assert "battery_tooltip_enabled = 1" in tint2
    assert "bat1_format = %p" in tint2
    assert "bat2_format = %t" in tint2


def test_openbox_network_bluetooth_and_audio_shortcuts_use_packaged_controls():
    root = ET.parse(ROOT / "desktop/openbox-rc.xml").getroot()
    namespace = {"ob": "http://openbox.org/3.4/rc"}
    bindings = {}
    for keybind in root.findall(".//ob:keybind", namespace):
        command = keybind.find("./ob:action[@name='Execute']/ob:command", namespace)
        if command is not None and command.text:
            bindings[keybind.attrib["key"]] = command.text

    assert bindings["W-n"] == "/usr/local/bin/isox-wifi-panel"
    assert bindings["W-b"] == "blueman-manager"
    assert bindings["XF86AudioRaiseVolume"] == (
        "/usr/local/bin/isox-system-control audio up"
    )
    assert bindings["XF86AudioLowerVolume"] == (
        "/usr/local/bin/isox-system-control audio down"
    )
    assert bindings["XF86AudioMute"] == (
        "/usr/local/bin/isox-system-control audio mute"
    )
    assert {"network-manager-gnome", "blueman"} <= packages
    assert "blueman-applet >/tmp/isox-blueman.log" in build
    assert "systemctl enable bluetooth.service" in (
        ROOT / "config/hooks/live/0300-isox-services.hook.chroot"
    ).read_text(encoding="utf-8")
    assert (
        'isox-system-control.py" config/includes.chroot/usr/local/bin/isox-system-control'
        in build
    )


def test_isox_wifi_panel_is_staged_and_replaces_the_duplicate_applet():
    backend = (ROOT / "app/isox_network.py").read_text(encoding="utf-8")
    panel = (ROOT / "app/isox_wifi_panel.py").read_text(encoding="utf-8")
    shell = (ROOT / "app/iso_x_gtk.py").read_text(encoding="utf-8")
    openbox_autostart = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    xfce_panel = ET.parse(ROOT / "desktop/xfce4-panel.xml").getroot()
    packages = {
        line.strip()
        for line in (ROOT / "config/package-lists/iso-x.list.chroot").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert {
        "network-manager", "network-manager-gnome", "python3-gi",
        "gir1.2-gtk-3.0", "adwaita-icon-theme",
    } <= packages
    for source, destination in (
        ("app/isox_network.py", "usr/share/iso-x/isox_network.py"),
        ("app/isox_wifi_panel.py", "usr/share/iso-x/isox_wifi_panel.py"),
        ("desktop/isox-wifi.desktop", "usr/share/applications/isox-wifi.desktop"),
        ("desktop/isox-wifi-autostart.desktop", "etc/xdg/autostart/isox-wifi-panel.desktop"),
        ("desktop/nm-applet-disable.desktop", "etc/xdg/autostart/nm-applet.desktop"),
    ):
        assert f'"$PROJECT_DIR/{source}"' in openbox_autostart
        assert destination in openbox_autostart
    assert "isox-wifi-panel >/tmp/isox-wifi-panel.log" in openbox_autostart
    assert "nm-applet >/tmp/isox-nm-applet.log" not in openbox_autostart
    assert "/usr/lib/x86_64-linux-gnu/xfce4/notifyd/xfce4-notifyd" in openbox_autostart
    assert "light-locker >/tmp/isox-light-locker.log" in openbox_autostart
    assert '[[ -e /dev/virtio-ports/com.redhat.spice.0 ]]' in openbox_autostart
    assert "systray" in (ROOT / "desktop/tint2rc").read_text(encoding="utf-8")
    assert any(
        prop.attrib.get("value") == "systray"
        for prop in xfce_panel.findall(".//property[@name='plugin-5']")
    )
    autostart = (ROOT / "desktop/isox-wifi-autostart.desktop").read_text(encoding="utf-8")
    disabled_applet = (ROOT / "desktop/nm-applet-disable.desktop").read_text(encoding="utf-8")
    assert "OnlyShowIn=XFCE;" in autostart and "Exec=/usr/local/bin/isox-wifi-panel" in autostart
    assert "Hidden=true" in disabled_applet
    assert "connection.permissions" in backend
    assert "connection.autoconnect" in backend
    assert "802-11-wireless-security.psk-flags" in backend
    assert "--show-secrets" in backend
    assert "Gtk.StatusIcon.new_from_icon_name" in panel
    assert "network-wireless-signal-excellent-symbolic" in panel
    assert "nm-connection-editor" in panel
    assert '("/usr/local/bin/isox-wifi-panel",)' in shell
    assert "network-manager-gnome" in packages


def test_firefox_defaults_hook_applies_after_existing_packaged_prefs():
    hook = ROOT / "config/hooks/live/0400-isox-firefox-defaults.hook.chroot"
    with tempfile.TemporaryDirectory(prefix="isox-firefox-hook-") as temporary:
        rootfs = Path(temporary)
        prefs_dir = rootfs / "etc/firefox-esr"
        page = rootfs / "usr/share/iso-x/start.html"
        prefs_dir.mkdir(parents=True)
        page.parent.mkdir(parents=True)
        (prefs_dir / "firefox-esr.js").write_text('pref("browser.startup.homepage", "about:blank");\n', encoding="utf-8")
        page.write_text('<html lang="ar" dir="rtl"></html>\n', encoding="utf-8")
        env = os.environ.copy()
        env["ISOX_HOOK_ROOT"] = str(rootfs)
        subprocess.run(["/bin/sh", str(hook)], env=env, check=True, capture_output=True, text=True)
        result = (prefs_dir / "firefox-esr.js").read_text(encoding="utf-8")
        assert result.rstrip().endswith('pref("browser.startup.page", 1);')
        assert result.count("ISO-X local start page") == 1
        assert 'pref("browser.startup.homepage", "file:///usr/share/iso-x/start.html");' in result
        subprocess.run(["/bin/sh", str(hook)], env=env, check=True, capture_output=True, text=True)
        result_again = (prefs_dir / "firefox-esr.js").read_text(encoding="utf-8")
        assert result_again == result, "Firefox defaults hook should be idempotent"


def test_app_center_queries_and_package_operations_are_background_and_privileged():
    source = (ROOT / "app/isox_appcenter.py").read_text(encoding="utf-8")
    backend = (ROOT / "app/isox_store_backend.py").read_text(encoding="utf-8")
    assert "self.backend.search_page(" in source
    assert "self.backend.all_apt_packages(" in source
    assert "CATALOG_PAGE_SIZE = 24" in source
    assert '("packages", "كل الحزم", "All packages")' in source
    assert "BRAND_IMAGE_PATH" in source
    assert "GdkPixbuf.Pixbuf.new_from_file_at_scale" in source
    assert "threading.Thread(target=work, daemon=True).start()" in source
    assert '["pkexec", "/usr/bin/apt-get", *arguments]' in backend
    assert '"--no-install-recommends"' in backend
    assert '"--no-auto-remove"' in backend
    assert "buttons=Gtk.ButtonsType.OK_CANCEL" in source
    assert "self.backend.invalidate_catalog_cache()" in source
    assert "self.backend.is_installed(app.source, app.package_id)" in source
    assert "subprocess.Popen" in backend and "shell=True" not in backend
    assert 'FLATHUB_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"' in backend


def test_launcher_uses_installed_desktop_entries_without_plain_letter_hotkeys():
    launcher = (ROOT / "app/isox_launcher.py").read_text(encoding="utf-8")
    openbox = (ROOT / "desktop/openbox-rc.xml").read_text(encoding="utf-8")
    tint2 = (ROOT / "desktop/tint2rc").read_text(encoding="utf-8")
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    assert "Gio.DesktopAppInfo.new_from_filename" in launcher
    assert "app.should_show()" in launcher
    assert "app.get_is_hidden()" in launcher
    assert "self.showing_all = True" in launcher
    assert "self.all_scroll = Gtk.ScrolledWindow()" in launcher
    assert "self._show_all" in launcher and "self._show_primary" in launcher
    assert "Gdk.KEY_Escape" in launcher and "focus-out-event" in launcher
    assert "set_skip_taskbar_hint(True)" not in launcher
    assert 'key="W"' not in openbox
    assert "isox-launcher.desktop" in tint2
    assert "isox_launcher.py" in build and "isox-apps" in build
    assert "Exec=/usr/local/bin/isox-wifi-panel" in build
    assert "Exec=nm-connection-editor" not in build
    assert 'for shortcut in google youtube chatgpt; do' in build
    assert (
        'isox-launcher.desktop" config/includes.chroot/usr/share/applications/isox-launcher.desktop'
        in build
    )
    assert "INTERNAL_DESKTOP_IDS" in launcher
    assert "_refresh_applications()" in launcher
    assert "XDG_DATA_HOME" in launcher and "flatpak" in launcher
    assert "shutil.which(executable)" in launcher
    assert "Gtk.ComboBoxText()" in launcher
    assert '"favorites"' in launcher and '"recent"' in launcher
    assert "self.favorite_ids" in launcher and "self.recent_ids" in launcher
    assert "Gtk.ToggleButton" in launcher
    assert 'application-x-executable' in launcher
    assert "self._app_category(app)" in launcher


def test_file_operations_are_confirmed_and_run_in_background():
    source = (ROOT / "app/iso_x_gtk.py").read_text(encoding="utf-8")
    assert '"نقل للجهة الأخرى", self.move_selected' in source
    assert '"حذف المحدد", self.delete_selected' in source
    assert '"نسخ ←", lambda: self.copy_selected("left")' in source
    assert '"نسخ →", lambda: self.copy_selected("right")' in source
    assert "def move_selected(" in source and "def delete_selected(" in source
    assert "threading.Thread(target=self._file_operation_worker" in source
    assert "buttons=Gtk.ButtonsType.YES_NO" in source
    assert source.count("set_default_response(Gtk.ResponseType.NO)") >= 3
    assert "لا يمكن نقل مجلد إلى داخله أو إلى أحد مجلداته الفرعية" in source
    assert "shutil.rmtree(source)" in source


def test_cinematic_is_optional_and_does_not_replace_the_welcome_ui():
    welcome = (ROOT / "app/isox_welcome.py").read_text(encoding="utf-8")
    scene = (ROOT / "three-d-login/src/main.rs").read_text(encoding="utf-8")
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    assert "button_data.insert(1" in welcome and '"cinematic"' in welcome
    assert "_monitor_cinematic" in welcome
    assert 'ISOX_BUILD_CINEMATIC:-0' in build
    assert "لن تُبنى تبعيات Bevy بصلاحيات root" in build
    assert "العودة إلى لوحة الترحيب" in scene
    assert "المتابعة إلى الجلسة الآمنة" not in scene


def test_driver_manager_is_packaged_and_exposed_from_welcome():
    welcome = (ROOT / "app/isox_welcome.py").read_text(encoding="utf-8")
    manager = (ROOT / "app/isox_driver_manager.py").read_text(encoding="utf-8")
    desktop = (ROOT / "desktop/isox-drivers.desktop").read_text(encoding="utf-8")
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    assert '"drivers"' in welcome and "isox_driver_manager.py" in welcome
    assert "install -m 0644 \"$PROJECT_DIR/app/isox_driver_manager.py\"" in build
    assert "isox-drivers.desktop" in build
    assert "isox-driver-manager" in manager and "Gtk.CheckButton" in manager
    assert "Exec=/usr/bin/python3 /usr/share/iso-x/isox_driver_manager.py" in desktop
    assert "nvidia-driver" not in manager, "The UI must delegate package policy to the Debian-only backend."
    assert "OnlyShowIn=XFCE;" in build and "Exec=/usr/local/bin/iso-x" in build
    assert "user-dirs-update-gtk.desktop" in build and "Hidden=true" in build


def test_settings_center_routes_to_installed_debian_panels():
    source = (ROOT / "app/iso_x_gtk.py").read_text(encoding="utf-8")
    packages = (ROOT / "config/package-lists/iso-x.list.chroot").read_text(encoding="utf-8")
    assert "def settings_action_available(argv):" in source
    assert "self.settings_buttons[action] = button" in source
    for action in (
        "blueman-manager",
        "pavucontrol",
        "xfce4-display-settings",
        "xfce4-power-manager-settings",
        "xfce4-keyboard-settings",
        "ibus-setup",
        "xfce4-mouse-settings",
        "xfce4-appearance-settings",
        "xfce4-accessibility-settings",
        "xfce4-mime-settings",
        "system-config-printer",
        "xfce4-settings-manager",
    ):
        assert action in source
    assert "system-config-printer" in packages


def test_ibus_has_one_openbox_autostart_entry():
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    assert build.count("ibus-daemon -drx") == 1
    assert "ibus-daemon.desktop" not in build
    assert "isox-keyboard restore" in build
    assert 'PREFERENCE_PATH = Path(' in (ROOT / "app/isox_keyboard.py").read_text(encoding="utf-8")
    for doc in ("SHORTCUTS_AR.md", "KNOWN_WARNINGS_AR.md"):
        assert f'"$PROJECT_DIR/docs/{doc}"' in build


def test_real_hardware_test_plan_is_included_in_the_image():
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    plan = ROOT / "docs/REAL_HARDWARE_TEST_PLAN_AR.md"
    assert plan.is_file()
    assert (
        '"$PROJECT_DIR/docs/REAL_HARDWARE_TEST_PLAN_AR.md" '
        "config/includes.chroot/usr/share/doc/iso-x/REAL_HARDWARE_TEST_PLAN_AR.md"
    ) in build


def test_user_click_and_menu_contrast_settings_are_applied_and_built():
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    look_script = ROOT / "scripts/apply-windows-look.sh"
    theme_hook = ROOT / "config/hooks/live/0500-isox-menu-contrast.hook.chroot"
    assert 'config/hooks/live/0500-isox-menu-contrast.hook.chroot' in build
    assert '<name>Clearlooks</name>' in (ROOT / "desktop/openbox-rc.xml").read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="isox-click-theme-") as temporary:
        home = Path(temporary) / "home"
        home.mkdir()
        subprocess.run([str(look_script), str(home)], check=True, capture_output=True, text=True)

        libfm = configparser.ConfigParser(interpolation=None)
        libfm.read(home / ".config/libfm/libfm.conf", encoding="utf-8")
        assert libfm.getboolean("config", "single_click") is True
        assert libfm.getboolean("config", "confirm_del") is True
        assert libfm.getboolean("config", "confirm_trash") is True
        desktop_profile = (
            home / ".config/pcmanfm/isox/desktop-items-0.conf"
        ).read_text(encoding="utf-8")
        assert "wallpaper_mode=fit" in desktop_profile
        assert "wallpaper_mode=stretch" not in desktop_profile

        gtkrc = (home / ".gtkrc-2.0").read_text(encoding="utf-8")
        gtk_css = (home / ".config/gtk-3.0/gtk.css").read_text(encoding="utf-8")
        for content in (gtkrc, gtk_css):
            assert "#000000" in content and "#ffffff" in content

        rootfs = Path(temporary) / "rootfs"
        theme_file = rootfs / "usr/share/themes/Clearlooks/openbox-3/themerc"
        theme_file.parent.mkdir(parents=True)
        theme_file.write_text(
            "\n".join((
                "menu.items.bg: Flat Solid",
                "menu.items.bg.color: #ffffff",
                "menu.items.text.color: #111111",
                "menu.items.disabled.text.color: #aaaaaa",
                "menu.items.active.bg: Flat Gradient splitvertical border",
                "menu.items.active.bg.color: #97b8e2",
                "menu.items.active.text.color: #ffffff",
                "menu.title.bg: Flat Solid",
                "menu.title.bg.color: #E6E7E6",
                "menu.title.text.color: #111111",
                "menu.border.color: #aaaaaa",
                "menu.separator.color: #aaaaaa",
                "window.active.title.bg: Raised Gradient",
            )) + "\n",
            encoding="utf-8",
        )
        environment = os.environ.copy()
        environment["ISOX_HOOK_ROOT"] = str(rootfs)
        subprocess.run(["/bin/sh", str(theme_hook)], env=environment, check=True,
                       capture_output=True, text=True)
        result = theme_file.read_text(encoding="utf-8")
        assert "menu.items.bg.color: #000000" in result
        assert "menu.items.text.color: #ffffff" in result
        assert "menu.items.active.bg.color: #0078d4" in result
        assert "menu.items.active.text.color: #ffffff" in result
        assert "window.active.title.bg: Raised Gradient" in result
        subprocess.run(["/bin/sh", str(theme_hook)], env=environment, check=True,
                       capture_output=True, text=True)
        assert theme_file.read_text(encoding="utf-8") == result


def test_reference_design_assets_are_extracted_and_staged():
    generator = ROOT / "scripts/generate-brand-assets.py"
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    deps = (ROOT / "scripts/install-build-deps.sh").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/iso-build.yml").read_text(encoding="utf-8")
    reference = ROOT / "design/reference/iso-x-reference.html"
    assert "python3-pil" in deps and "python3-pil" in workflow
    assert 'generate-brand-assets.py" --output-dir "$BRAND_ASSET_DIR"' in build
    assert "iso-x (1).txt" in (ROOT / "scripts/extract-reference-assets.py").read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="isox-brand-render-") as temporary:
        output = Path(temporary)
        subprocess.run([sys.executable, str(generator), "--output-dir", str(output)],
                       check=True, capture_output=True, text=True)
        manifest = json.loads((output / "reference-assets.json").read_text(encoding="utf-8"))
        checked_in = json.loads(
            (ROOT / "assets/reference/reference-assets.json").read_text(encoding="utf-8")
        )
        assert manifest["source"]["reported_attachment_found"] is False
        assert manifest["source"]["source_identity_verified_as_attachment"] is False
        assert manifest["source"]["sha256"] == hashlib.sha256(reference.read_bytes()).hexdigest()
        assert checked_in["source"]["sha256"] == manifest["source"]["sha256"]
        assert manifest["source"]["data_uri_count"] == 6
        assert {asset["role"] for asset in manifest["assets"]} == {
            "desktop-wallpaper", "boot-screen", "dragon-mark",
        }
        by_role = {asset["role"]: asset for asset in manifest["assets"]}
        assert by_role["desktop-wallpaper"]["rootfs_original_path"] == (
            "/usr/share/backgrounds/iso-x/iso-x-desktop-wallpaper.jpg"
        )
        assert by_role["boot-screen"]["rootfs_original_path"] == (
            "/usr/share/iso-x/assets/reference/boot-screen-original.jpg"
        )
        assert by_role["boot-screen"]["derived_files"][0]["rootfs_path"] == (
            "/usr/share/plymouth/themes/isox/iso-x-plymouth.png"
        )
        assert by_role["dragon-mark"]["rootfs_original_path"] == (
            "/usr/share/iso-x/assets/reference-dragon-mark.jpg"
        )
        assert by_role["dragon-mark"]["derived_files"][1]["rootfs_path"] == (
            "/usr/share/icons/hicolor/96x96/apps/iso-x.png"
        )
        expected = {
            "dragon-mark.png": (100, 106),
            "boot-screen.png": (1920, 1080),
            "dragon-mark-icon-96.png": (96, 96),
        }
        for name, dimensions in expected.items():
            image = output / name
            assert image.is_file() and image.stat().st_size > 1000
            assert image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            assert __import__("struct").unpack(">II", image.read_bytes()[16:24]) == dimensions
        for asset in manifest["assets"]:
            original = output / asset["original_file"]
            assert hashlib.sha256(original.read_bytes()).hexdigest() == asset["original_sha256"]
            assert original.read_bytes()[:3] == b"\xff\xd8\xff"
            tracked_original = ROOT / "assets/reference" / asset["original_file"]
            assert tracked_original.read_bytes() == original.read_bytes()
        assert all(
            asset["data_uri_occurrences"] == 2 and
            asset["width"] > 0 and asset["height"] > 0 and
            asset["aspect_ratio_decimal"] > 0 and
            asset["dominant_colors_rgb_approx"]
            for asset in manifest["assets"]
        )
        assert not (output / "desktop-wallpaper.png").exists()
        with tempfile.TemporaryDirectory(prefix="isox-reference-rootfs-") as temporary:
            rootfs = Path(temporary) / "rootfs"
            for asset in manifest["assets"]:
                original_path = rootfs / asset["rootfs_original_path"].lstrip("/")
                original_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(output / asset["original_file"], original_path)
                for derived in asset["derived_files"]:
                    if derived.get("rootfs_path"):
                        derived_path = rootfs / derived["rootfs_path"].lstrip("/")
                        derived_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(output / derived["file"], derived_path)
            staged_manifest = rootfs / "usr/share/iso-x/assets/reference-assets.json"
            staged_manifest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(output / "reference-assets.json", staged_manifest)
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/verify-reference-assets.py"),
                    "--manifest",
                    str(output / "reference-assets.json"),
                    "--rootfs",
                    str(rootfs),
                    "--source",
                    str(reference),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            assert "PASS: verified reference source and 5 installed image files." in result.stdout
    assert 'usr/share/backgrounds/iso-x/iso-x-desktop-wallpaper.jpg' in build
    assert 'usr/share/iso-x/assets/reference-dragon-mark.jpg' in build
    assert 'usr/share/icons/hicolor/96x96/apps/iso-x.png' in build
    assert 'usr/share/plymouth/themes/isox/iso-x-plymouth.png' in build
    assert 'usr/share/iso-x/assets/reference/boot-screen-original.jpg' in build
    assert 'usr/share/doc/iso-x/design-reference.html' not in build
    assert "verify-reference-assets.py" in build
    assert "iso-x-desktop-wallpaper.png" not in build
    assert "assets/iso-x-dragon.svg" not in build


def test_reference_wallpaper_and_boot_scene_fit_supported_resolutions():
    resolutions = (
        (1366, 768), (1280, 720), (1920, 1080),
        (1920, 1200), (2560, 1440), (3840, 2160),
    )
    wallpaper = (1920, 1080)
    for screen_width, screen_height in resolutions:
        scale = min(screen_width / wallpaper[0], screen_height / wallpaper[1])
        image_width = round(wallpaper[0] * scale)
        image_height = round(wallpaper[1] * scale)
        assert image_width <= screen_width and image_height <= screen_height
        assert abs(image_width / image_height - wallpaper[0] / wallpaper[1]) < 0.002
    desktop_setup = (ROOT / "scripts/apply-windows-look.sh").read_text(encoding="utf-8")
    plymouth_script = (ROOT / "plymouth/isox/isox.script").read_text(encoding="utf-8")
    assert "wallpaper_mode=fit" in desktop_setup
    assert "Math.Min(screen_width / source_image.GetWidth()" in plymouth_script
    assert "logo_sprite.SetX((screen_width - image_width) / 2)" in plymouth_script
    assert "logo_sprite.SetY((screen_height - image_height) / 2)" in plymouth_script
    assert "panel_size = 100% 48" in (ROOT / "desktop/tint2rc").read_text(encoding="utf-8")


def test_extractor_preserves_additional_unique_inline_images():
    source = (ROOT / "design/reference/iso-x-reference.html").read_bytes()
    extra_png = base64.b64encode(
        (ROOT / "assets/reference/dragon-mark-icon-96.png").read_bytes()
    )
    addition = b"<script>about:()=>'<img src=\"data:image/png;base64," + extra_png + b"\">'</script>"
    source = source.replace(b"</html>", addition + b"</html>", 1)
    with tempfile.TemporaryDirectory(prefix="isox-reference-extra-") as temporary:
        root = Path(temporary)
        reference = root / "reference.html"
        output = root / "assets"
        reference.write_bytes(source)
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/extract-reference-assets.py"),
                "--source",
                str(reference),
                "--output-dir",
                str(output),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        manifest = json.loads((output / "reference-assets.json").read_text(encoding="utf-8"))
        assert manifest["source"]["data_uri_count"] == 7
        assert manifest["source"]["unique_image_count"] == 4
        extra = next(asset for asset in manifest["assets"] if asset["role"].startswith("embedded-"))
        assert extra["mime_type"] == "image/png"
        assert extra["usages"][0]["element"] == "About view"
        assert (output / extra["original_file"]).read_bytes() == base64.b64decode(extra_png)
        assert extra["rootfs_original_path"] == (
            f"/usr/share/iso-x/assets/reference/{extra['original_file']}"
        )
        build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
        assert '"/embedded-*-original.*' in build
        rootfs = root / "rootfs"
        for asset in manifest["assets"]:
            original_path = rootfs / asset["rootfs_original_path"].lstrip("/")
            original_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(output / asset["original_file"], original_path)
            for derived in asset["derived_files"]:
                if derived.get("rootfs_path"):
                    derived_path = rootfs / derived["rootfs_path"].lstrip("/")
                    derived_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(output / derived["file"], derived_path)
        staged_manifest = rootfs / "usr/share/iso-x/assets/reference-assets.json"
        staged_manifest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(output / "reference-assets.json", staged_manifest)
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/verify-reference-assets.py"),
                "--manifest",
                str(output / "reference-assets.json"),
                "--rootfs",
                str(rootfs),
                "--source",
                str(reference),
            ],
            check=True,
            capture_output=True,
            text=True,
        )


def test_legacy_tk_shell_is_not_staged_as_a_second_desktop():
    build = (ROOT / "scripts/build-iso.sh").read_text(encoding="utf-8")
    assert "iso_x_shell_0.1.py" not in build
    assert "iso_x_shell.py" not in build


def test_build_script_rejects_unprivileged_invocation_without_staging_files():
    if os.geteuid() == 0:
        return
    with tempfile.TemporaryDirectory(prefix="isox-build-guard-") as temporary:
        build_dir = Path(temporary) / "build"
        env = os.environ.copy()
        env["ISOX_BUILD_DIR"] = str(build_dir)
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/build-iso.sh")],
            env=env, capture_output=True, text=True, check=False,
        )
        assert result.returncode == 2, result.stderr
        assert "صلاحيات root" in result.stderr
        assert not build_dir.exists(), "Rejected build must not create a staging directory"


def test_watermark_header_can_be_generated_without_mutating_the_source_tree():
    source_header = ROOT / "kernel/isox-watermark/watermark_bytes.h"
    original = source_header.read_bytes()
    with tempfile.TemporaryDirectory(prefix="isox-watermark-output-") as temporary:
        output = Path(temporary) / "staging/watermark_bytes.h"
        env = os.environ.copy()
        env["ISOX_WATERMARK_OUTPUT"] = str(output)
        subprocess.run([str(ROOT / "scripts/encode-watermark.py")], env=env, check=True,
                       capture_output=True, text=True)
        assert output.is_file()
        assert output.read_bytes() == original
    assert source_header.read_bytes() == original


def test_qemu_usb_tablet_has_an_explicit_controller():
    qemu_script = (ROOT / "tests/qemu-acceptance.sh").read_text(encoding="utf-8")
    assert '-device "qemu-xhci,id=xhci"' in qemu_script
    assert '-device "usb-tablet,bus=xhci.0"' in qemu_script


def test_generated_boot_config_validator_rejects_stalls_and_ci_leaks():
    validator = ROOT / "scripts/validate-iso-boot-config.sh"
    with tempfile.TemporaryDirectory(prefix="isox-boot-config-") as temporary:
        root = Path(temporary)
        isolinux = root / "isolinux.cfg"
        live = root / "live.cfg"
        grub = root / "grub.cfg"
        isolinux.write_text("include menu.cfg\ndefault vesamenu.c32\nprompt 0\ntimeout 100\n", encoding="utf-8")
        live.write_text(
            "label live-amd64\n\tmenu label ^Live system (amd64)\n"
            "\tlinux /live/vmlinuz\n\tinitrd /live/initrd.img\n\tappend boot=live quiet\n"
            "label live-amd64-persistence\n\tmenu label Live system (amd64) with Persistence\n"
            "\tmenu default\n"
            "\tlinux /live/vmlinuz\n\tinitrd /live/initrd.img\n\tappend boot=live quiet persistence\n"
            "label live-amd64-failsafe\n\tappend boot=live quiet nomodeset\n"
            "label live-amd64-toram\n\tappend boot=live quiet toram\n"
            "label live-amd64-rescue\n\tappend boot=live quiet nomodeset\n",
            encoding="utf-8",
        )
        grub.write_text(
            'set default="Live system (amd64) with Persistence"\nset timeout=10\n'
            'menuentry "Live system (amd64)" {\n linux /live/vmlinuz boot=live quiet\n}\n'
            'menuentry "Live system (amd64) with Persistence" {\n'
            " linux /live/vmlinuz boot=live quiet persistence\n}\n"
            'menuentry "Live system (amd64, fail-safe mode)" {\n'
            " linux /live/vmlinuz boot=live quiet nomodeset\n}\n"
            'menuentry "Live system (amd64) copied to memory" {\n'
            " linux /live/vmlinuz boot=live quiet toram\n}\n"
            'menuentry "ISO-X troubleshooting (failsafe)" {\n'
            " linux /live/vmlinuz boot=live quiet nomodeset\n}\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "0", ""],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        assert "PASS:" in result.stdout

        valid_grub = grub.read_text(encoding="utf-8")
        grub.write_text(valid_grub.replace("boot=live quiet toram", "boot=live quiet"), encoding="utf-8")
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "0", ""],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "BIOS and UEFI toram kernel parameters differ" in result.stderr
        grub.write_text(valid_grub, encoding="utf-8")

        grub.write_text(
            grub.read_text(encoding="utf-8").replace(
                'set default="Live system (amd64) with Persistence"', "set default=0"
            ),
            encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "0", ""],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "UEFI persistent live entry must be the default" in result.stderr
        grub.write_text(
            grub.read_text(encoding="utf-8").replace(
                "set default=0", 'set default="Live system (amd64) with Persistence"'
            ),
            encoding="utf-8",
        )

        isolinux.write_text("include menu.cfg\ndefault vesamenu.c32\nprompt 0\ntimeout 0\n", encoding="utf-8")
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "0", ""],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "BIOS timeout must be finite and non-zero" in result.stderr
        assert "timeout 0" in result.stderr

        isolinux.write_text("include menu.cfg\ndefault vesamenu.c32\nprompt 0\ntimeout 100\n", encoding="utf-8")
        live.write_text(
            live.read_text(encoding="utf-8").replace("boot=live quiet\n", "boot=live quiet isox.ci=1\n"),
            encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "0", ""],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "release boot configuration contains CI-only parameters" in result.stderr

        nonce = "0123456789abcdef0123456789abcdef"
        live.write_text(
            "label live-amd64\nappend boot=live quiet isox.ci=1 "
            f"isox.ci.nonce={nonce}\n"
            "label live-amd64-persistence\nmenu default\nappend boot=live quiet isox.ci=1 "
            f"isox.ci.nonce={nonce} persistence\n"
            "label live-amd64-failsafe\nappend boot=live quiet nomodeset isox.ci=1 "
            f"isox.ci.nonce={nonce}\n"
            "label live-amd64-toram\nappend boot=live quiet toram isox.ci=1 "
            f"isox.ci.nonce={nonce}\n"
            "label live-amd64-rescue\nappend boot=live quiet nomodeset isox.ci=1 "
            f"isox.ci.nonce={nonce}\n",
            encoding="utf-8",
        )
        grub.write_text(
            f'set default="Live system (amd64) with Persistence"\nset timeout=10\n'
            f'menuentry "Live system (amd64)" {{\n linux /live/vmlinuz boot=live quiet isox.ci=1 isox.ci.nonce={nonce}\n}}\n'
            f'menuentry "Live system (amd64) with Persistence" {{\n'
            f" linux /live/vmlinuz boot=live quiet isox.ci=1 isox.ci.nonce={nonce} persistence\n}}\n"
            f'menuentry "Live system (amd64, fail-safe mode)" {{\n'
            f" linux /live/vmlinuz boot=live quiet nomodeset isox.ci=1 isox.ci.nonce={nonce}\n}}\n"
            f'menuentry "Live system (amd64) copied to memory" {{\n'
            f" linux /live/vmlinuz boot=live quiet toram isox.ci=1 isox.ci.nonce={nonce}\n}}\n"
            f'menuentry "ISO-X troubleshooting (failsafe)" {{\n'
            f" linux /live/vmlinuz boot=live quiet nomodeset isox.ci=1 isox.ci.nonce={nonce}\n}}\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "1", nonce],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        result = subprocess.run(
            ["bash", str(validator), str(isolinux), str(live), str(grub), "1", "f" * 32],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "CI nonce parameter is missing or incorrect" in result.stderr


def test_ci_nonce_file_reader_accepts_only_raw_lowercase_hex():
    reader = ROOT / "scripts/read-ci-nonce.sh"
    with tempfile.TemporaryDirectory(prefix="isox-ci-nonce-") as temporary:
        nonce_file = Path(temporary) / "ci-nonce.txt"
        valid_nonce = "0123456789abcdef0123456789abcdef"
        nonce_file.write_text(f"{valid_nonce}\n", encoding="ascii")
        result = subprocess.run(
            ["bash", str(reader), str(nonce_file)],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout == f"{valid_nonce}\n"

        for invalid in (
            f"nonce: {valid_nonce}\n",
            f"{valid_nonce.upper()}\n",
            "0123456789abcdef\n",
            f"{valid_nonce}\nextra\n",
        ):
            nonce_file.write_text(invalid, encoding="ascii")
            result = subprocess.run(
                ["bash", str(reader), str(nonce_file)],
                capture_output=True, text=True, check=False,
            )
            assert result.returncode != 0, repr(invalid)
            assert "exactly 32 lowercase hexadecimal characters" in result.stderr


def test_usb_writer_accepts_only_expected_iso_hybrid_mbr_table():
    writer = ROOT / "scripts/write-usb.sh"
    with tempfile.TemporaryDirectory(prefix="isox-sfdisk-fixture-") as temporary:
        temp = Path(temporary)
        fake_sfdisk = temp / "sfdisk"
        fake_sfdisk.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$SFDISK_FIXTURE\"\n",
            encoding="utf-8",
        )
        fake_sfdisk.chmod(0o755)
        before = {
            "partitiontable": {
                "label": "dos",
                "partitions": [
                    {"node": "/dev/sdb1", "start": 64, "size": 5189696, "type": "0"},
                    {"node": "/dev/sdb2", "start": 6860, "size": 6656, "type": "ef"},
                ],
            },
        }
        env = os.environ.copy()
        env["PATH"] = f"{temp}:{env['PATH']}"
        env["SFDISK_FIXTURE"] = json.dumps(before)
        result = subprocess.run(
            ["bash", "-c", f"source {str(writer)!r}; sfdisk_partition_node /dev/sdb before"],
            env=env, capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "3"

        after = json.loads(json.dumps(before))
        after["partitiontable"]["partitions"].append(
            {"node": "/dev/sdb3", "start": 5191680, "size": 3196928, "type": "83"}
        )
        env["SFDISK_FIXTURE"] = json.dumps(after)
        result = subprocess.run(
            [
                "bash", "-c",
                f"source {str(writer)!r}; sfdisk_partition_node /dev/sdb after 5191680 3196928",
            ],
            env=env, capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "/dev/sdb3"

        after["partitiontable"]["label"] = "gpt"
        env["SFDISK_FIXTURE"] = json.dumps(after)
        result = subprocess.run(
            ["bash", "-c", f"source {str(writer)!r}; sfdisk_partition_node /dev/sdb before"],
            env=env, capture_output=True, text=True, check=False,
        )
        assert result.returncode != 0
        assert "expected an MBR (dos) table" in result.stderr


def test_performance_capture_uses_current_acceptance_matrix():
    guidance = (ROOT / "scripts/collect-performance.sh").read_text(encoding="utf-8")
    for requirement in (
        "4 logical CPUs",
        "6 GiB RAM (primary)",
        "5 GiB RAM (additional)",
        "8 GiB or more is optional",
        "2-4 GiB is diagnostic only",
        "does not establish six-window acceptance",
    ):
        assert requirement in guidance, f"Performance guidance omits {requirement!r}"

if __name__ == "__main__":
    test_live_build_apt_indices_argument_is_passed_to_lb()
    test_browser_homepage_is_staged_and_configured()
    test_firefox_defaults_hook_applies_after_existing_packaged_prefs()
    test_app_center_queries_and_package_operations_are_background_and_privileged()
    test_file_operations_are_confirmed_and_run_in_background()
    test_cinematic_is_optional_and_does_not_replace_the_welcome_ui()
    test_ibus_has_one_openbox_autostart_entry()
    test_legacy_tk_shell_is_not_staged_as_a_second_desktop()
    test_build_script_rejects_unprivileged_invocation_without_staging_files()
    test_watermark_header_can_be_generated_without_mutating_the_source_tree()
    test_qemu_usb_tablet_has_an_explicit_controller()
    test_generated_boot_config_validator_rejects_stalls_and_ci_leaks()
    test_usb_writer_accepts_only_expected_iso_hybrid_mbr_table()
    test_performance_capture_uses_current_acceptance_matrix()
