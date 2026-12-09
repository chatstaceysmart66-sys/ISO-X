#!/usr/bin/env python3
"""GTK front end for ISO-X's Debian hardware package manager."""
from __future__ import annotations

import os
import subprocess
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk


BACKEND = "/usr/local/bin/isox-driver-manager"
CSS = b"""
window { background: #0b1020; color: #cfeaff; }
label { color: #cfeaff; }
label.muted { color: #a9b9d0; }
headerbar { background: #060e26; color: #cfeaff; border-bottom: 1px solid #5aaaff; }
button { background: #182840; color: #edf4ff; border: 1px solid #2c4565; border-radius: 8px; padding: 7px 12px; }
button.suggested-action { background: #1e6bff; color: #fff; }
"""


def parse_status(output: str) -> list[tuple[str, str, str]]:
    packages = []
    for line in output.splitlines():
        name, separator, details = line.partition(": ")
        status, _, version = details.partition(" ")
        if not separator or not name or status not in {"available", "installed"}:
            raise ValueError(f"Unrecognized driver status response: {line!r}")
        packages.append((name, status, version))
    return packages


class DriverManagerWindow(Gtk.Window):
    def __init__(self, backend: str = BACKEND, runner=None):
        super().__init__(title="ISO-X | إدارة التعريفات")
        self.backend = backend
        self.runner = runner or subprocess.run
        self.rows: dict[str, tuple[Gtk.CheckButton, str]] = {}
        self.busy = False
        self.set_default_size(700, 500)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.connect("delete-event", self._on_delete)
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if os.environ.get("LANG", "").lower().startswith("ar") else Gtk.TextDirection.LTR)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen:
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_border_width(18)
        self.add(outer)
        title = Gtk.Label(label="إدارة تعريفات الأجهزة")
        title.set_xalign(0)
        title.get_style_context().add_class("title")
        outer.pack_start(title, False, False, 0)
        explanation = Gtk.Label(
            label="يعرض النظام حزم Debian المناسبة للأجهزة المكتشفة. يتطلب التثبيت اتصالاً بمستودعات Debian، "
            "وتظهر مطالبة صلاحيات النظام عند الحاجة."
        )
        explanation.set_xalign(0)
        explanation.set_line_wrap(True)
        explanation.get_style_context().add_class("muted")
        outer.pack_start(explanation, False, False, 0)

        self.package_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.package_list)
        outer.pack_start(scroll, True, True, 0)
        self.status = Gtk.Label(label="جارٍ فحص الأجهزة والحزم...")
        self.status.set_xalign(0)
        self.status.set_line_wrap(True)
        outer.pack_start(self.status, False, False, 0)

        buttons = Gtk.ButtonBox(orientation=Gtk.Orientation.HORIZONTAL)
        buttons.set_layout(Gtk.ButtonBoxStyle.END)
        self.install_button = Gtk.Button(label="تثبيت المحدد")
        self.install_button.get_style_context().add_class("suggested-action")
        self.install_button.connect("clicked", self._confirm_install)
        self.refresh_button = Gtk.Button(label="إعادة الفحص")
        self.refresh_button.connect("clicked", lambda *_: self.refresh())
        buttons.add(self.refresh_button)
        buttons.add(self.install_button)
        outer.pack_start(buttons, False, False, 0)
        self.show_all()
        self.refresh()

    def _on_delete(self, *_args) -> bool:
        if self.busy:
            self.status.set_text("انتظر اكتمال عملية الحزم قبل إغلاق النافذة.")
            return True
        return False

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.install_button.set_sensitive(not busy)
        self.refresh_button.set_sensitive(not busy)

    def refresh(self) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self.status.set_text("جارٍ فحص الأجهزة والحزم...")
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self) -> None:
        try:
            result = self.runner(
                [self.backend, "status"], capture_output=True, text=True, timeout=60, check=False
            )
            if result.returncode:
                details = (result.stderr or result.stdout or "تعذر قراءة حالة الحزم.").strip()
                GLib.idle_add(self._show_error, "فشل فحص الحزم", details)
                return
            packages = parse_status(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            GLib.idle_add(self._show_error, "تعذر فحص التعريفات", str(error))
            return
        GLib.idle_add(self._display_packages, packages)

    def _display_packages(self, packages: list[tuple[str, str, str]]) -> bool:
        for child in self.package_list.get_children():
            self.package_list.remove(child)
        self.rows.clear()
        for name, state, version in packages:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            checkbox = Gtk.CheckButton(label=name)
            checkbox.set_sensitive(state == "available")
            state_text = "مثبّت " + version if state == "installed" else "غير مثبّت — سيتحقق APT من التوفر عند التثبيت"
            status = Gtk.Label(label=state_text)
            status.set_xalign(0)
            status.set_line_wrap(True)
            status.get_style_context().add_class("muted")
            row.pack_start(checkbox, False, False, 0)
            row.pack_start(status, True, True, 0)
            self.package_list.pack_start(row, False, False, 0)
            self.rows[name] = (checkbox, state)
        self.package_list.show_all()
        self.status.set_text(
            "لم يتم العثور على حزم تعريفات موصى بها لهذا الجهاز."
            if not packages
            else f"حزم موصى بها: {len(packages)}. اختر الحزم المطلوبة ثم ثبّتها."
        )
        self._set_busy(False)
        return GLib.SOURCE_REMOVE

    def _confirm_install(self, *_args) -> None:
        selected = [
            name for name, (checkbox, state) in self.rows.items()
            if state == "available" and checkbox.get_active()
        ]
        if not selected:
            self._show_error("لم يتم اختيار حزم", "حدد حزمة واحدة على الأقل غير مثبّتة.")
            return
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text="تثبيت حزم تعريفات Debian",
        )
        dialog.format_secondary_text(
            "سيثبت APT الحزم المحددة من المستودعات المفعّلة، وقد يحتاج إلى تنزيل ملفات. "
            "راجع مطالبة الصلاحيات قبل الموافقة.\n\n" + ", ".join(selected)
        )
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self._set_busy(True)
            self.status.set_text("جارٍ تشغيل APT؛ قد يستغرق ذلك عدة دقائق...")
            threading.Thread(target=self._install_worker, args=(selected,), daemon=True).start()

    def _install_worker(self, packages: list[str]) -> None:
        try:
            result = self.runner(
                [self.backend, "install", *packages],
                capture_output=True,
                text=True,
                timeout=1810,
                check=False,
            )
            details = (result.stderr or result.stdout or "لم يُرجع APT تفاصيل العملية.").strip()
            title = "اكتمل تثبيت الحزم" if result.returncode == 0 else "فشل تثبيت الحزم"
            GLib.idle_add(self._finish_install, result.returncode == 0, title, details)
        except (OSError, subprocess.TimeoutExpired) as error:
            GLib.idle_add(self._finish_install, False, "تعذر تثبيت الحزم", str(error))

    def _finish_install(self, success: bool, title: str, details: str) -> bool:
        self._set_busy(False)
        self._show_error(title, details, Gtk.MessageType.INFO if success else Gtk.MessageType.ERROR)
        if success:
            self.refresh()
        return GLib.SOURCE_REMOVE

    def _show_error(self, title: str, details: str, kind=Gtk.MessageType.ERROR) -> bool:
        self._set_busy(False)
        self.status.set_text(title)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=kind,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(details)
        dialog.run()
        dialog.destroy()
        return GLib.SOURCE_REMOVE


def main() -> int:
    window = DriverManagerWindow()
    window.connect("destroy", Gtk.main_quit)
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
