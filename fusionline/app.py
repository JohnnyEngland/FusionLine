"""Aplikacja GTK FusionLine."""
from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import config  # noqa: E402
from .window import FusionLineWindow  # noqa: E402

APP_CSS = """
.sound-card {
    padding: 14px 10px;
    border-radius: 16px;
    min-height: 118px;
}
.sound-card.sound-active {
    background-color: alpha(@accent_bg_color, 0.24);
    box-shadow: inset 0 0 0 2px @accent_color;
}
.sound-card .sound-icon {
    opacity: 0.9;
}
.sound-card .sound-label {
    font-weight: 600;
}
.sound-section-header {
    margin-top: 4px;
}
.sound-section-title {
    font-weight: 700;
}
.sound-section-path {
    font-size: small;
}
.now-playing {
    font-weight: 700;
    color: @accent_color;
}
"""


class FusionLineApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=config.APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.connect("startup", self._on_startup)

    def _on_startup(self, _app: Gtk.Application) -> None:
        GLib.set_application_name(config.APP_NAME)

        display = Gdk.Display.get_default()
        if display is not None:
            icon_root = config.PACKAGE_ROOT / "data" / "icons"
            if icon_root.is_dir():
                Gtk.IconTheme.get_for_display(display).add_search_path(str(icon_root))
            provider = Gtk.CssProvider()
            provider.load_from_data(APP_CSS.encode("utf-8"))
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        self._install_app_actions()
        self._install_accels()

    def _install_app_actions(self) -> None:
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)

    def _install_accels(self) -> None:
        self.set_accels_for_action("app.quit", ["<Ctrl>q"])
        self.set_accels_for_action("win.settings", ["<Ctrl>comma"])
        self.set_accels_for_action("win.refresh", ["<Ctrl>r"])
        self.set_accels_for_action("win.add-sounds", ["<Ctrl>o"])
        self.set_accels_for_action("win.stop", ["<Ctrl>period"])

    def do_activate(self) -> None:  # noqa: N802 - nazwa narzucona przez GObject
        window = self.get_active_window()
        if window is None:
            window = FusionLineWindow(self)
        window.present()


def main(argv: list[str] | None = None) -> int:
    GLib.set_prgname("fusionline")
    app = FusionLineApplication()
    return app.run(list(sys.argv if argv is None else ["fusionline", *argv]))
