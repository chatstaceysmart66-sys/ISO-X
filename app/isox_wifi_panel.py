#!/usr/bin/env python3
"""GTK tray panel for NetworkManager Wi-Fi, shared by XFCE and Openbox."""
from __future__ import annotations

import threading
import subprocess

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

try:
    from .isox_network import AccessPoint, NetworkManager, NetworkManagerError, SavedProfile
except ImportError:
    from isox_network import AccessPoint, NetworkManager, NetworkManagerError, SavedProfile


class WifiPanel:
    def __init__(self, manager: NetworkManager | None = None):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        self.manager = manager or NetworkManager()
        self._refreshing = False
        self._scanning = False
        self._updating_radio = False
        self._access_points: list[AccessPoint] = []
        self._saved_profiles: list[SavedProfile] = []

        self.icon = Gtk.StatusIcon.new_from_icon_name(
            "network-wireless-signal-none-symbolic"
        )
        self.icon.set_title("ISO-X Wi-Fi")
        self.icon.set_tooltip_text("ISO-X NetworkManager")
        self.icon.set_visible(True)
        self.icon.connect("activate", self._toggle_window)

        self.window = Gtk.Window(title="ISO-X | الشبكة والإنترنت")
        self.window.set_default_size(420, 520)
        self.window.set_border_width(12)
        self.window.connect("delete-event", self._hide_window)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.window.add(outer)
        self.status_label = Gtk.Label(label="جارٍ قراءة حالة الشبكة…")
        self.status_label.set_xalign(0)
        self.status_label.set_line_wrap(True)
        outer.pack_start(self.status_label, False, False, 4)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.wifi_enabled = Gtk.CheckButton(label="تشغيل Wi-Fi")
        self.wifi_enabled.connect("toggled", self._on_wifi_toggled)
        controls.pack_start(self.wifi_enabled, False, False, 0)
        self.disconnect_button = Gtk.Button(label="قطع اتصال Wi-Fi")
        self.disconnect_button.connect("clicked", self._disconnect)
        controls.pack_end(self.disconnect_button, False, False, 0)
        outer.pack_start(controls, False, False, 0)

        self.airplane_button = Gtk.Button(label="تبديل وضع الطيران")
        self.airplane_button.connect("clicked", self._toggle_airplane)
        outer.pack_start(self.airplane_button, False, False, 0)

        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        refresh = Gtk.Button(label="بحث عن الشبكات")
        refresh.connect("clicked", lambda *_: self.refresh_networks())
        hidden = Gtk.Button(label="اتصال بشبكة مخفية")
        hidden.connect("clicked", self._ask_hidden_network)
        action_row.pack_start(refresh, True, True, 0)
        action_row.pack_end(hidden, True, True, 0)
        outer.pack_start(action_row, False, False, 0)
        advanced = Gtk.Button(label="إعدادات NetworkManager المتقدمة")
        advanced.connect("clicked", self._open_advanced_settings)
        outer.pack_start(advanced, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.network_list = Gtk.ListBox()
        self.network_list.set_selection_mode(Gtk.SelectionMode.NONE)
        scroll.add(self.network_list)
        outer.pack_start(scroll, True, True, 0)

        self.refresh_status()
        self.refresh_networks()
        GLib.timeout_add_seconds(5, self._periodic_status)
        GLib.timeout_add_seconds(30, self._periodic_scan)

    def _toggle_window(self, *_args):
        if self.window.get_visible():
            self.window.hide()
            return
        self.window.show_all()
        self.refresh_networks()
        self.refresh_status()

    def _hide_window(self, *_args):
        self.window.hide()
        return True

    def _run_async(self, work, finished):
        def worker():
            try:
                result = work()
            except NetworkManagerError as error:
                result = error
            GLib.idle_add(finished, result)

        threading.Thread(target=worker, daemon=True).start()

    def refresh_status(self):
        if self._refreshing:
            return
        self._refreshing = True
        self._run_async(self.manager.status, self._status_loaded)

    def _periodic_status(self):
        if not self._refreshing:
            self.refresh_status()
        return True

    def _periodic_scan(self):
        if not self._scanning:
            self.refresh_networks()
        return True

    def _status_loaded(self, result):
        self._refreshing = False
        if isinstance(result, NetworkManagerError):
            self.status_label.set_text(f"تعذر قراءة الشبكة: {result}")
            self.icon.set_from_icon_name("network-wireless-offline-symbolic")
            self.icon.set_tooltip_text("NetworkManager غير متاح")
            return False

        self._updating_radio = True
        self.wifi_enabled.set_active(result["wifi_enabled"])
        self._updating_radio = False
        devices = result["devices"]
        wireless = next(
            (item for item in devices if item["type"] in ("wifi", "802-11-wireless")),
            None,
        )
        wired = next(
            (item for item in devices if item["type"] in ("ethernet", "802-3-ethernet")),
            None,
        )
        if wired and wired["state"].lower().startswith("connected"):
            message = f"متصل سلكياً: {wired['connection'] or wired['device']}"
            icon_name = "network-wired-symbolic"
        elif wireless and wireless["state"].lower().startswith("connected"):
            active_ap = next((ap for ap in self._access_points if ap.active), None)
            signal = f" · الإشارة {active_ap.signal}%" if active_ap else ""
            message = f"متصل عبر Wi-Fi: {wireless['connection'] or wireless['device']}{signal}"
            icon_name = self._signal_icon(active_ap.signal if active_ap else None)
        elif wireless and wireless["state"].lower().startswith("connecting"):
            message = "جارٍ الاتصال بشبكة Wi-Fi…"
            icon_name = "network-wireless-acquiring-symbolic"
        elif not result["wifi_enabled"]:
            message = "Wi-Fi متوقف"
            icon_name = "network-wireless-offline-symbolic"
        else:
            message = "غير متصل — ابحث عن الشبكات القريبة"
            icon_name = "network-wireless-signal-none-symbolic"
        self.status_label.set_text(message)
        self.icon.set_from_icon_name(icon_name)
        self.icon.set_tooltip_text(message)
        return False

    @staticmethod
    def _signal_icon(signal: int | None) -> str:
        if signal is None or signal < 20:
            return "network-wireless-signal-weak-symbolic"
        if signal < 45:
            return "network-wireless-signal-ok-symbolic"
        if signal < 70:
            return "network-wireless-signal-good-symbolic"
        return "network-wireless-signal-excellent-symbolic"

    def refresh_networks(self):
        if self._scanning:
            return
        self._scanning = True
        self.status_label.set_text("جارٍ البحث عن شبكات Wi-Fi…")

        def scan():
            return self.manager.scan(), self.manager.saved_profiles()

        self._run_async(scan, self._networks_loaded)

    def _networks_loaded(self, result):
        self._scanning = False
        if isinstance(result, NetworkManagerError):
            self.status_label.set_text(f"تعذر البحث عن الشبكات: {result}")
            return False
        self._access_points, self._saved_profiles = result
        visible_ssids = {access_point.ssid for access_point in self._access_points}
        for profile in self._saved_profiles:
            if not profile.ssid or profile.ssid in visible_ssids:
                continue
            security = (
                "WPA3" if profile.security == "sae"
                else ("WPA2" if profile.security else "")
            )
            self._access_points.append(
                AccessPoint(profile.ssid, security, None, False)
            )
            visible_ssids.add(profile.ssid)
        self._access_points.sort(
            key=lambda access_point: (
                access_point.signal is None,
                -(access_point.signal or 0),
                access_point.ssid.casefold(),
            )
        )
        for row in self.network_list.get_children():
            self.network_list.remove(row)
        saved_ssids = {profile.ssid for profile in self._saved_profiles}
        if not self._access_points:
            empty = Gtk.Label(label="لم تُكتشف شبكات ظاهرة. جرّب البحث أو الاتصال بشبكة مخفية.")
            empty.set_line_wrap(True)
            self.network_list.add(empty)
        for access_point in self._access_points:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            saved = access_point.ssid in saved_ssids
            marker = "✓ " if access_point.active else ("★ " if saved else "")
            lock = "🔒 " if access_point.secured else ""
            signal = (
                f"{access_point.signal}%"
                if access_point.signal is not None
                else "محفوظة"
            )
            connect = Gtk.Button(
                label=f"{marker}{lock}{access_point.ssid} · {signal}"
            )
            connect.set_halign(Gtk.Align.FILL)
            connect.set_tooltip_text(
                f"{access_point.security or 'مفتوحة'} · "
                + (
                    f"قوة الإشارة {access_point.signal}%"
                    if access_point.signal is not None
                    else "شبكة محفوظة غير ظاهرة حالياً"
                )
            )
            connect.connect(
                "clicked", self._connect_access_point, access_point, saved,
            )
            box.pack_start(connect, True, True, 0)
            if saved:
                forget = Gtk.Button(label="نسيان")
                forget.set_tooltip_text(f"حذف ملف الاتصال المحفوظ: {access_point.ssid}")
                forget.connect("clicked", self._forget_network, access_point.ssid)
                box.pack_end(forget, False, False, 0)
            row.add(box)
            self.network_list.add(row)
        self.network_list.show_all()
        self.refresh_status()
        return False

    def _connect_access_point(self, _button, access_point: AccessPoint, saved: bool):
        if access_point.secured and not saved:
            self._ask_password(access_point.ssid, access_point.security)
            return
        self._connect(access_point.ssid, security="auto", password=None)

    def _ask_password(self, ssid: str, security: str, *, hidden: bool = False):
        dialog = Gtk.Dialog(
            title=f"الاتصال بـ {ssid}",
            transient_for=self.window,
            modal=True,
        )
        dialog.add_button("إلغاء", Gtk.ResponseType.CANCEL)
        dialog.add_button("اتصال", Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_spacing(8)
        prompt = Gtk.Label(label="أدخل كلمة مرور الشبكة. سيُحفظ الملف على مستوى النظام للتشغيل التلقائي.")
        prompt.set_line_wrap(True)
        content.pack_start(prompt, False, False, 4)
        password = Gtk.Entry()
        password.set_visibility(False)
        password.set_activates_default(True)
        reveal = Gtk.CheckButton(label="إظهار كلمة المرور")
        reveal.connect("toggled", lambda button: password.set_visibility(button.get_active()))
        content.pack_start(password, False, False, 4)
        content.pack_start(reveal, False, False, 4)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        response = dialog.run()
        entered = password.get_text()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self._connect(
                ssid,
                security=self._security_mode(security),
                password=entered,
                hidden=hidden,
            )

    @staticmethod
    def _security_mode(security: str) -> str:
        return "sae" if "WPA3" in security.upper() and "WPA2" not in security.upper() else "wpa-psk"

    def _ask_hidden_network(self, *_args):
        dialog = Gtk.Dialog(
            title="اتصال بشبكة مخفية",
            transient_for=self.window,
            modal=True,
        )
        dialog.add_button("إلغاء", Gtk.ResponseType.CANCEL)
        dialog.add_button("اتصال", Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_spacing(8)
        ssid = Gtk.Entry()
        ssid.set_placeholder_text("اسم الشبكة (SSID)")
        security = Gtk.ComboBoxText()
        security.append("open", "مفتوحة دون كلمة مرور")
        security.append("wpa-psk", "WPA/WPA2 شخصي")
        security.append("sae", "WPA3 شخصي (SAE)")
        security.set_active(1)
        password = Gtk.Entry()
        password.set_placeholder_text("كلمة المرور")
        password.set_visibility(False)
        reveal = Gtk.CheckButton(label="إظهار كلمة المرور")
        reveal.connect("toggled", lambda button: password.set_visibility(button.get_active()))
        for widget in (Gtk.Label(label="اسم الشبكة"), ssid, Gtk.Label(label="نوع الأمان"),
                       security, password, reveal):
            content.pack_start(widget, False, False, 4)
        security.connect(
            "changed",
            lambda combo: password.set_sensitive(combo.get_active_id() != "open"),
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        password.set_sensitive(security.get_active_id() != "open")
        response = dialog.run()
        values = (ssid.get_text(), security.get_active_id(), password.get_text())
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            name, mode, secret = values
            self._connect(
                name,
                security=mode or "open",
                password=secret if mode != "open" else None,
                hidden=True,
            )

    def _connect(self, ssid: str, *, security: str, password: str | None, hidden: bool = False):
        self.status_label.set_text(f"جارٍ الاتصال بـ {ssid}…")

        def finished(result):
            if isinstance(result, NetworkManagerError):
                detail = str(result)
                if "password was rejected" in detail.lower():
                    detail = "كلمة المرور غير صحيحة أو لم يقبلها جهاز التوجيه."
                self._show_message(
                    Gtk.MessageType.ERROR, "تعذر الاتصال",
                    f"لم يتم الاتصال بـ {ssid}.\n{detail}",
                )
            else:
                self._show_message(
                    Gtk.MessageType.INFO, "تم الاتصال",
                    f"اتصل النظام بـ {ssid}. حُفظ الملف للاتصال التلقائي.",
                )
                self.refresh_networks()
                self.refresh_status()
            return False

        self._run_async(
            lambda: self.manager.connect(
                ssid, security=security, password=password, hidden=hidden,
            ),
            finished,
        )

    def _forget_network(self, _button, ssid: str):
        confirmation = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.CANCEL,
            text=f"هل تريد نسيان شبكة {ssid}؟",
        )
        confirmation.add_button("نسيان الشبكة", Gtk.ResponseType.OK)
        response = confirmation.run()
        confirmation.destroy()
        if response != Gtk.ResponseType.OK:
            return

        def finished(result):
            if isinstance(result, NetworkManagerError):
                self._show_message(Gtk.MessageType.ERROR, "تعذر نسيان الشبكة", str(result))
            else:
                self.refresh_networks()
            return False

        self._run_async(lambda: self.manager.forget(ssid), finished)

    def _disconnect(self, *_args):
        self._run_async(self.manager.disconnect_wifi, self._action_finished)

    def _toggle_airplane(self, button):
        button.set_sensitive(False)

        def toggle():
            try:
                result = subprocess.run(
                    ["/usr/local/bin/isox-toggle-airplane"],
                    capture_output=True,
                    text=True,
                    timeout=45,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise NetworkManagerError(str(error)) from error
            if result.returncode:
                raise NetworkManagerError(
                    result.stderr.strip() or "تعذر تبديل وضع الطيران"
                )
            return result.stdout.strip()

        def finished(result):
            button.set_sensitive(True)
            self._action_finished(result)
            return False

        self._run_async(toggle, finished)

    def _open_advanced_settings(self, *_args):
        try:
            subprocess.Popen(
                ["nm-connection-editor"],
                close_fds=True,
                start_new_session=True,
            )
        except OSError as error:
            self._show_message(
                Gtk.MessageType.ERROR,
                "تعذر فتح إعدادات الشبكة",
                str(error),
            )

    def _on_wifi_toggled(self, button):
        if self._updating_radio:
            return
        button.set_sensitive(False)
        enabled = button.get_active()

        def finished(result):
            button.set_sensitive(True)
            if isinstance(result, NetworkManagerError):
                self._show_message(Gtk.MessageType.ERROR, "تعذر تغيير Wi-Fi", str(result))
                self._updating_radio = True
                button.set_active(not enabled)
                self._updating_radio = False
            else:
                self.refresh_networks()
                self.refresh_status()
            return False

        self._run_async(lambda: self.manager.set_wifi_enabled(enabled), finished)

    def _action_finished(self, result):
        if isinstance(result, NetworkManagerError):
            self._show_message(Gtk.MessageType.ERROR, "تعذر تنفيذ إجراء الشبكة", str(result))
        else:
            self.status_label.set_text(str(result))
            self.refresh_status()
        return False

    def _show_message(self, kind, title: str, body: str):
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=kind,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(body)
        dialog.run()
        dialog.destroy()


def main() -> int:
    Gtk.init([])
    panel = WifiPanel()
    panel.window.connect("destroy", Gtk.main_quit)
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
