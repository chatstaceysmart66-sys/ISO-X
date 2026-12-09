#!/usr/bin/env python3
"""Small GTK launcher backed by the installed desktop-entry catalog."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango


def _application_roots() -> tuple[str, ...]:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path(GLib.get_home_dir()) / ".local/share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    roots = [
        data_home / "applications",
        data_home / "flatpak/exports/share/applications",
    ]
    for data_dir in data_dirs.split(os.pathsep):
        if data_dir:
            root = Path(data_dir)
            roots.extend((
                root / "applications",
                root / "flatpak/exports/share/applications",
            ))
    return tuple(dict.fromkeys(str(root) for root in roots))


APPLICATION_ROOTS = _application_roots()
PREFERRED_IDS = (
    "firefox-esr.desktop",
    "thunar.desktop",
    "isox-store.desktop",
    "galculator.desktop",
    "xfce4-terminal.desktop",
    "xfce4-settings-manager.desktop",
    "vlc.desktop",
    "xfce4-screenshooter.desktop",
)
INTERNAL_DESKTOP_IDS = frozenset({"iso-x.desktop", "isox-launcher.desktop"})
CATEGORY_LABELS_AR = {
    "AudioVideo": "الصوت والفيديو",
    "Development": "التطوير",
    "Education": "التعليم",
    "Game": "الألعاب",
    "Graphics": "الرسوم",
    "Network": "الإنترنت",
    "Office": "المكتب",
    "Science": "العلوم",
    "Settings": "الإعدادات",
    "System": "النظام",
    "Utility": "الأدوات",
}


def installed_applications() -> list[Gio.DesktopAppInfo]:
    apps: dict[str, Gio.DesktopAppInfo] = {}
    seen_entries: set[str] = set()
    for root in APPLICATION_ROOTS:
        root_path = Path(root)
        try:
            entries = sorted(
                root_path.rglob("*.desktop"),
                key=lambda path: path.relative_to(root_path).as_posix().casefold(),
            )
        except OSError:
            continue
        for path in entries:
            relative = path.relative_to(root_path)
            entry = "-".join(part.replace("-", "--") for part in relative.parts)
            if (
                not entry.endswith(".desktop")
                or entry in INTERNAL_DESKTOP_IDS
                or entry in seen_entries
                or not path.is_file()
            ):
                continue
            try:
                app = Gio.DesktopAppInfo.new_from_filename(str(path))
            except TypeError:
                continue
            if app is None:
                continue
            seen_entries.add(entry)
            executable = app.get_executable()
            if (
                app.get_is_hidden()
                or not app.should_show()
                or not executable
                or shutil.which(executable) is None
            ):
                continue
            apps[entry] = app
    return sorted(
        apps.values(),
        key=lambda app: (
            (app.get_categories() or "Other").split(";", 1)[0].casefold(),
            app.get_display_name().casefold(),
            app.get_id() or "",
        ),
    )


class LauncherWindow(Gtk.Window):
    def __init__(self, application: Gtk.Application):
        super().__init__(application=application, type=Gtk.WindowType.TOPLEVEL)
        self.set_title("ISO-X Applications")
        self.set_direction(
            Gtk.TextDirection.RTL if self._is_arabic() else Gtk.TextDirection.LTR
        )
        self.set_default_size(420, 560)
        self.set_size_request(340, 420)
        self.set_resizable(False)
        self.set_decorated(False)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.get_style_context().add_class("isox-launcher")
        self._install_css()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.TOUCH_MASK)
        self.connect("key-press-event", self._key_pressed)
        self.connect("focus-out-event", self._focus_out)
        self.connect("button-press-event", self._outside_button_press)
        self.connect("touch-event", self._outside_touch)
        self.connect("map-event", self._window_mapped)

        self.apps = installed_applications()
        self.preferred = self._preferred_apps()
        self.filtered_apps = self.apps
        config_home = Path(
            os.environ.get("XDG_CONFIG_HOME")
            or Path(GLib.get_home_dir()) / ".config"
        )
        self.preferences_path = config_home / "iso-x" / "launcher.json"
        self.favorite_ids: set[str] = set()
        self.recent_ids: list[str] = []
        self.preferences_error: str | None = None
        self._updating_favorite = False
        self._load_preferences()
        self.showing_all = True
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.set_no_show_all(True)
        self._build_ui()
        if self.preferences_error:
            self.status.set_text(self.preferences_error)
            self.status.show()

    def _install_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(b"""
            window.isox-launcher { background: #0b1020; color: #cfeaff; }
            .isox-launcher .title { color: #4fb4ff; font-weight: 700; font-size: 15pt; }
            .isox-launcher button.launcher-app {
                background: #132239; color: #cfeaff; border: 1px solid #5aaaff;
                border-radius: 10px; padding: 8px; min-height: 54px;
            }
            .isox-launcher button.launcher-app:hover {
                background: #1e6bff; border-color: #4fb4ff;
            }
            .isox-launcher button.suggested-action {
                background: #1e6bff; color: white; border-radius: 9px;
            }
            .isox-launcher .category-heading {
                color: #4fb4ff; font-weight: 700; padding-top: 6px;
            }
        """)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _preferred_apps(self) -> list[Gio.DesktopAppInfo]:
        by_id = {
            (app.get_id() or "").casefold(): app
            for app in self.apps
        }
        selected: list[Gio.DesktopAppInfo] = []
        seen: set[str] = set()
        for app_id in PREFERRED_IDS:
            app = by_id.get(app_id.casefold())
            if app is not None:
                selected.append(app)
                seen.add(app.get_id() or app_id)
        for app in self.apps:
            app_id = app.get_id() or ""
            if len(selected) >= 8:
                break
            if app_id not in seen:
                selected.append(app)
                seen.add(app_id)
        return selected[:8]

    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_border_width(14)
        outer.get_style_context().add_class("launcher")
        self.add(outer)

        self.primary_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        title = Gtk.Label(label="التطبيقات" if self._is_arabic() else "Applications")
        title.get_style_context().add_class("title")
        self.primary_page.pack_start(title, False, False, 4)
        self.primary_grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.primary_grid.set_column_homogeneous(True)
        self._render_primary()
        self.primary_page.pack_start(self.primary_grid, False, False, 0)
        self.more_button = Gtk.Button(label="المزيد" if self._is_arabic() else "More")
        self.more_button.get_style_context().add_class("suggested-action")
        self.more_button.connect("clicked", self._show_all)
        self.primary_page.pack_end(self.more_button, False, False, 0)
        outer.pack_start(self.primary_page, True, True, 0)

        self.all_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.back_button = Gtk.Button(label="رجوع" if self._is_arabic() else "Back")
        self.back_button.connect("clicked", self._show_primary)
        top.pack_start(self.back_button, False, False, 0)
        all_title = Gtk.Label(label="كل التطبيقات" if self._is_arabic() else "All applications")
        all_title.get_style_context().add_class("title")
        top.pack_start(all_title, True, True, 0)
        self.all_page.pack_start(top, False, False, 0)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text(
            "ابحث في التطبيقات" if self._is_arabic() else "Search applications"
        )
        self.search.connect("search-changed", self._search_changed)
        self.all_page.pack_start(self.search, False, False, 0)
        filters = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.mode_filter = Gtk.ComboBoxText()
        self.mode_filter.append("all", "كل التطبيقات" if self._is_arabic() else "All apps")
        self.mode_filter.append("favorites", "المفضلة" if self._is_arabic() else "Favorites")
        self.mode_filter.append("recent", "المستخدمة مؤخراً" if self._is_arabic() else "Recently used")
        self.mode_filter.set_active_id("all")
        self.mode_filter.connect("changed", self._filter_changed)
        filters.pack_start(self.mode_filter, True, True, 0)
        self.category_filter = Gtk.ComboBoxText()
        self._populate_category_filter()
        self.category_filter.connect("changed", self._filter_changed)
        filters.pack_start(self.category_filter, True, True, 0)
        self.all_page.pack_start(filters, False, False, 0)
        self.all_list = Gtk.ListBox()
        self.all_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.all_list.set_header_func(self._set_category_header)
        self.all_scroll = Gtk.ScrolledWindow()
        self.all_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.all_scroll.add(self.all_list)
        self.all_page.pack_start(self.all_scroll, True, True, 0)
        outer.pack_start(self.all_page, True, True, 0)
        outer.pack_end(self.status, False, False, 0)
        self.primary_page.hide()
        self._render_all()

    def _load_preferences(self) -> None:
        try:
            data = json.loads(self.preferences_path.read_text(encoding="utf-8"))
            favorites = data["favorites"]
            recent = data["recent"]
            if (
                not isinstance(favorites, list)
                or not all(isinstance(item, str) for item in favorites)
                or not isinstance(recent, list)
                or not all(isinstance(item, str) for item in recent)
            ):
                raise ValueError("favorite and recent entries must be string lists")
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.preferences_error = (
                f"تعذر قراءة تفضيلات المشغّل؛ ستُستخدم إعدادات مؤقتة: {error}"
                if self._is_arabic()
                else f"Could not read launcher preferences; using temporary settings: {error}"
            )
            return
        self.favorite_ids = set(favorites)
        self.recent_ids = list(dict.fromkeys(recent))[:12]

    def _save_preferences(self) -> None:
        self.preferences_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.preferences_path.parent,
            prefix=".launcher-",
            suffix=".json",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(
                {
                    "favorites": sorted(self.favorite_ids),
                    "recent": self.recent_ids[:12],
                },
                temporary,
                ensure_ascii=False,
                indent=2,
            )
            temporary.write("\n")
        os.replace(temporary_path, self.preferences_path)

    @staticmethod
    def _app_id(app: Gio.DesktopAppInfo) -> str:
        return app.get_id() or app.get_executable() or app.get_display_name()

    @staticmethod
    def _app_category(app: Gio.DesktopAppInfo) -> str:
        categories = (app.get_categories() or "").split(";")
        return next(
            (category for category in categories if category in CATEGORY_LABELS_AR),
            next((category for category in categories if category), "Other"),
        )

    def _populate_category_filter(self) -> None:
        selected = self.category_filter.get_active_id()
        self.category_filter.remove_all()
        self.category_filter.append("all", "كل الفئات" if self._is_arabic() else "All categories")
        categories = sorted(
            {self._app_category(app) for app in self.apps},
            key=str.casefold,
        )
        for category in categories:
            label = (
                CATEGORY_LABELS_AR.get(category, category)
                if self._is_arabic()
                else category
            )
            self.category_filter.append(category, label)
        self.category_filter.set_active_id(
            selected if selected in categories else "all"
        )

    def _render_primary(self) -> None:
        for child in self.primary_grid.get_children():
            self.primary_grid.remove(child)
        for index, app in enumerate(self.preferred):
            button = self._app_button(app, compact=True)
            self.primary_grid.attach(button, index % 2, index // 2, 1, 1)
        if not self.preferred:
            empty = Gtk.Label(
                label="لا توجد تطبيقات قابلة للتشغيل." if self._is_arabic()
                else "No launchable applications are installed."
            )
            empty.set_line_wrap(True)
            self.primary_grid.attach(empty, 0, 0, 2, 1)
        self.primary_grid.show_all()

    def _refresh_applications(self) -> None:
        self.apps = installed_applications()
        self.preferred = self._preferred_apps()
        self._populate_category_filter()
        self._render_primary()
        self._apply_filters()

    @staticmethod
    def _is_arabic() -> bool:
        return os.environ.get("LANGUAGE", os.environ.get("LANG", "")).lower().startswith("ar")

    def _app_button(self, app: Gio.DesktopAppInfo, *, compact: bool) -> Gtk.Button:
        button = Gtk.Button()
        button.get_style_context().add_class("launcher-app")
        box = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL if compact else Gtk.Orientation.VERTICAL,
            spacing=9,
        )
        app_icon = app.get_icon()
        theme = Gtk.IconTheme.get_default()
        if isinstance(app_icon, Gio.ThemedIcon) and not any(
            theme.has_icon(name) for name in app_icon.get_names()
        ):
            app_icon = None
        elif isinstance(app_icon, Gio.FileIcon) and not app_icon.get_file().query_exists(None):
            app_icon = None
        icon = Gtk.Image.new_from_gicon(app_icon, Gtk.IconSize.DIALOG) if app_icon else (
            Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DIALOG)
        )
        icon.set_pixel_size(40 if compact else 36)
        box.pack_start(icon, False, False, 0)
        label = Gtk.Label(label=app.get_display_name(), xalign=0 if compact else 0.5)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(22)
        box.pack_start(label, True, True, 0)
        button.add(box)
        description = app.get_description() or app.get_display_name()
        button.set_tooltip_text(description)
        button.connect("clicked", self._launch_app, app)
        return button

    def _show_all(self, _button: Gtk.Button) -> None:
        self.showing_all = True
        self.primary_page.hide()
        self.all_page.show_all()
        self.search.grab_focus()

    def _show_primary(self, _button: Gtk.Button) -> None:
        self.showing_all = False
        self.all_page.hide()
        self.primary_page.show_all()

    def _search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._apply_filters(entry.get_text())

    def _filter_changed(self, *_args) -> None:
        if hasattr(self, "search"):
            self._apply_filters()

    def _apply_filters(self, query: str | None = None) -> None:
        if query is None:
            query = self.search.get_text() if hasattr(self, "search") else ""
        terms = query.casefold().split()
        mode = self.mode_filter.get_active_id() if hasattr(self, "mode_filter") else "all"
        category = (
            self.category_filter.get_active_id()
            if hasattr(self, "category_filter")
            else "all"
        )
        apps = self.apps
        if mode == "favorites":
            apps = [app for app in apps if self._app_id(app) in self.favorite_ids]
        elif mode == "recent":
            recent_order = {app_id: index for index, app_id in enumerate(self.recent_ids)}
            apps = [app for app in apps if self._app_id(app) in recent_order]
            apps.sort(key=lambda app: recent_order[self._app_id(app)])
        if category != "all":
            apps = [app for app in apps if self._app_category(app) == category]
        self.filtered_apps = [
            app for app in apps
            if all(
                term in " ".join((
                    app.get_display_name(),
                    app.get_description() or "",
                    app.get_executable() or "",
                    app.get_categories() or "",
                    app.get_id() or "",
                )).casefold()
                for term in terms
            )
        ]
        if mode != "recent":
            self.filtered_apps.sort(
                key=lambda app: (
                    self._app_category(app).casefold(),
                    app.get_display_name().casefold(),
                    self._app_id(app).casefold(),
                )
            )
        self._render_all()

    def _render_all(self) -> None:
        for row in self.all_list.get_children():
            self.all_list.remove(row)
        if not self.filtered_apps:
            empty_row = Gtk.ListBoxRow()
            empty = Gtk.Label(
                label="لا توجد تطبيقات مطابقة." if self._is_arabic()
                else "No matching applications."
            )
            empty.set_margin_top(12)
            empty_row.add(empty)
            self.all_list.add(empty_row)
            empty_row.show_all()
            return
        self._append_apps(0, len(self.filtered_apps))

    def _set_category_header(self, row, before, *_args) -> None:
        index = row.get_index()
        if index < 0 or index >= len(self.filtered_apps):
            row.set_header(None)
            return
        category = self._app_category(self.filtered_apps[index])
        previous_category = None
        if before is not None:
            previous_index = before.get_index()
            if 0 <= previous_index < len(self.filtered_apps):
                previous_category = self._app_category(
                    self.filtered_apps[previous_index]
                )
        if category == previous_category:
            row.set_header(None)
            return
        heading = Gtk.Label(
            label=(
                CATEGORY_LABELS_AR.get(category, category)
                if self._is_arabic()
                else category
            ),
            xalign=0,
        )
        heading.get_style_context().add_class("category-heading")
        row.set_header(heading)

    def _append_apps(self, start: int, end: int) -> None:
        for app in self.filtered_apps[start:end]:
            row = Gtk.ListBoxRow()
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            content.pack_start(self._app_button(app, compact=True), True, True, 0)
            favorite = Gtk.ToggleButton(label="★" if self._app_id(app) in self.favorite_ids else "☆")
            favorite.set_active(self._app_id(app) in self.favorite_ids)
            favorite.set_tooltip_text(
                "إزالة من المفضلة" if favorite.get_active() else "إضافة إلى المفضلة"
            )
            favorite.connect("toggled", self._toggle_favorite, app)
            content.pack_end(favorite, False, False, 0)
            row.add(content)
            self.all_list.add(row)
            row.show_all()

    def _toggle_favorite(
        self, button: Gtk.ToggleButton, app: Gio.DesktopAppInfo
    ) -> None:
        if self._updating_favorite:
            return
        app_id = self._app_id(app)
        was_favorite = app_id in self.favorite_ids
        if button.get_active():
            self.favorite_ids.add(app_id)
        else:
            self.favorite_ids.discard(app_id)
        try:
            self._save_preferences()
        except OSError as error:
            if was_favorite:
                self.favorite_ids.add(app_id)
            else:
                self.favorite_ids.discard(app_id)
            self.status.set_text(f"تعذر حفظ المفضلة: {error}")
            self.status.show()
            self._updating_favorite = True
            button.set_active(was_favorite)
            self._updating_favorite = False
            button.set_label("★" if was_favorite else "☆")
            button.set_tooltip_text(
                "إزالة من المفضلة" if was_favorite else "إضافة إلى المفضلة"
            )
            return
        button.set_label("★" if button.get_active() else "☆")
        button.set_tooltip_text(
            "إزالة من المفضلة" if button.get_active() else "إضافة إلى المفضلة"
        )
        self._apply_filters()

    def _launch_app(self, _button: Gtk.Button, app: Gio.DesktopAppInfo) -> None:
        previous_recent = self.recent_ids
        try:
            if not app.launch([], None):
                self.status.set_text(
                    "تعذر تشغيل التطبيق." if self._is_arabic()
                    else "The application did not accept the launch request."
                )
                self.status.show()
                return
            app_id = self._app_id(app)
            self.recent_ids = [app_id, *(
                item for item in self.recent_ids if item != app_id
            )][:12]
            self._save_preferences()
        except GLib.Error as error:
            self.status.set_text(str(error))
            self.status.show()
            return
        except OSError as error:
            self.recent_ids = previous_recent
            self.status.set_text(f"تعذر حفظ سجل التطبيقات المستخدمة: {error}")
            self.status.show()
            return
        self._hide()

    def _key_pressed(self, _window: Gtk.Window, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._hide()
            return True
        return False

    def _focus_out(self, *_args) -> bool:
        GLib.idle_add(self._hide)
        return False

    def _window_mapped(self, *_args) -> bool:
        self._grab_pointer()
        return False

    def _outside_button_press(self, _window: Gtk.Window, event: Gdk.EventButton) -> bool:
        return self._close_if_outside(event.x_root, event.y_root)

    def _outside_touch(self, _window: Gtk.Window, event: Gdk.Event) -> bool:
        if event.type != Gdk.EventType.TOUCH_BEGIN:
            return False
        x_root, y_root = event.get_root_coords()
        return self._close_if_outside(x_root, y_root)

    def _close_if_outside(self, x_root: float, y_root: float) -> bool:
        x, y = self.get_position()
        width, height = self.get_size()
        if x <= x_root < x + width and y <= y_root < y + height:
            return False
        self._hide()
        return True

    def _grab_pointer(self) -> None:
        display = Gdk.Display.get_default()
        seat = display.get_default_seat() if display is not None else None
        window = self.get_window()
        status = Gdk.GrabStatus.FAILED
        if seat is not None and window is not None:
            status = seat.grab(
                window,
                Gdk.SeatCapabilities.POINTER | Gdk.SeatCapabilities.TOUCH,
                True,
                None,
                None,
                None,
            )
            if status != Gdk.GrabStatus.SUCCESS:
                status = seat.grab(
                    window,
                    Gdk.SeatCapabilities.POINTER,
                    True,
                    None,
                    None,
                    None,
                )
        if status != Gdk.GrabStatus.SUCCESS:
            self.status.set_text(
                "تعذر تفعيل إغلاق النقر الخارجي." if self._is_arabic()
                else f"Could not grab pointer input ({status.value_nick})."
            )
            self.status.show()

    @staticmethod
    def _ungrab_pointer() -> None:
        display = Gdk.Display.get_default()
        seat = display.get_default_seat() if display is not None else None
        if seat is not None:
            seat.ungrab()

    def _hide(self) -> bool:
        self._ungrab_pointer()
        self.hide()
        return GLib.SOURCE_REMOVE

    def toggle(self) -> None:
        if self.get_visible():
            self._hide()
        else:
            self._refresh_applications()
            self.show_all()
            if self.showing_all:
                self.primary_page.hide()
                self.all_page.show_all()
                self.search.grab_focus()
            else:
                self.all_page.hide()
                self.primary_page.show_all()
                self.grab_focus()
            screen = Gdk.Screen.get_default()
            if screen is not None:
                width, height = self.get_size()
                x = (
                    screen.get_width() - width - 24
                    if self._is_arabic()
                    else 24
                )
                y = screen.get_height() - height - 58
                self.move(max(0, x), max(0, y))
                self.present()


class LauncherApplication(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="org.iso-x.AppLauncher",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self.window: LauncherWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = LauncherWindow(self)
        self.window.toggle()


if __name__ == "__main__":
    raise SystemExit(LauncherApplication().run(None))
