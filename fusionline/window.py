"""Okno główne FusionLine (GTK 4 + libadwaita)."""
from __future__ import annotations

import threading
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from . import backend, config  # noqa: E402


def _count_sounds(count: int) -> str:
    if count == 1:
        return "1 dźwięk"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f"{count} dźwięki"
    return f"{count} dźwięków"


def _register_sound_folders(
    cfg: dict[str, Any], sources: list[Path]
) -> tuple[list[Path], int, int]:
    """Dopisuje foldery wybranych plików do biblioteki — bez kopiowania plików."""
    allowed = set(config.AUDIO_SUFFIXES)
    primary = Path(cfg["sounds_dir"]).resolve()
    existing = {Path(item).resolve() for item in cfg.get("sounds_dirs", [])}
    new_dirs: list[Path] = []
    audio_files = 0
    skipped = 0
    for source in sources:
        if not source.is_file() or source.suffix.lower() not in allowed:
            skipped += 1
            continue
        audio_files += 1
        parent = source.parent.resolve()
        # Podfoldery głównego folderu i tak są skanowane automatycznie.
        if parent == primary or primary in parent.parents:
            continue
        if parent not in existing:
            existing.add(parent)
            new_dirs.append(parent)
    if new_dirs:
        config.add_sound_sources(cfg, [str(item) for item in new_dirs])
    return new_dirs, audio_files, skipped


def _group_sounds_by_folder(cfg: dict[str, Any]) -> list[tuple[str, str, list[Path]]]:
    """Grupuje dźwięki według folderu na dysku: (podpis, ścieżka, pliki)."""
    grouped: dict[str, list[Path]] = {}
    for file_path in config.list_library_sounds(cfg):
        grouped.setdefault(str(file_path.resolve().parent), []).append(file_path)
    sections = [
        (config.sound_folder_label(files[0], cfg) or Path(folder_path).name, folder_path, files)
        for folder_path, files in grouped.items()
    ]
    return sorted(sections, key=lambda item: (config._natural_key(item[0]), config._natural_key(item[1])))


class FusionLineWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title=config.APP_NAME)
        self.config: dict[str, Any] = config.load_config()
        self._state = backend.SystemAudioState()
        self._device_signature: tuple[Any, ...] | None = None
        self._mic_choices: list[tuple[str, str]] = []
        self._out_choices: list[tuple[str, str]] = []
        self._syncing = False
        self._autostart_syncing = False
        self._busy_audio = False
        self._busy_reason = ""
        self._pending_play: str | None = None
        self._closing = False
        self._refresh_inflight = False
        self._volume_timer_id = 0
        self._play_timer_id = 0
        self._audio_timer_id = 0
        self._sound_buttons: dict[str, Gtk.Button] = {}
        self._sound_titles: dict[str, str] = {}
        self._sound_sections: list[dict[str, Any]] = []
        self._playing_file: str | None = None
        self._sound_stack: Gtk.Stack
        self._apps_group: Adw.PreferencesGroup
        self._apps_placeholder: Adw.ActionRow
        self._app_rows: dict[int, Adw.SwitchRow] = {}
        self._app_signatures: dict[int, tuple[str, str, str]] = {}
        self._app_original_sink: dict[int, str] = {}
        self._apps_inflight = False

        self.set_default_size(1020, 760)
        self.set_size_request(680, 520)

        self._build_ui()
        self._install_actions()
        self._apply_state(backend.query_system(), initial=True)
        self._load_sounds()
        self._update_folder_row()
        self._update_sources_group()
        self._update_autostart_row()

        self.connect("close-request", self._on_close_request)
        self._play_timer_id = GLib.timeout_add(350, self._poll_playback)
        self._audio_timer_id = GLib.timeout_add(2000, self._poll_audio)
        if self.config.get("audio_enabled", True) and not self._state.active and self._state.available:
            GLib.idle_add(self._auto_start)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        self._stack = Adw.ViewStack()
        self._switcher = Adw.ViewSwitcher(stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE)

        header = Adw.HeaderBar()
        header.set_title_widget(self._switcher)

        self.stop_button = Gtk.Button.new_from_icon_name("media-playback-stop-symbolic")
        self.stop_button.set_tooltip_text("Zatrzymaj odtwarzanie (Ctrl+.)")
        self.stop_button.add_css_class("flat")
        self.stop_button.set_sensitive(False)
        self.stop_button.connect("clicked", self._on_stop_clicked)
        header.pack_end(self.stop_button)

        refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_button.set_tooltip_text("Odśwież (Ctrl+R)")
        refresh_button.add_css_class("flat")
        refresh_button.set_action_name("win.refresh")
        header.pack_end(refresh_button)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self._stack)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(header)
        toolbar_view.set_content(self.toast_overlay)
        self.set_content(toolbar_view)

        self._stack.add_titled_with_icon(
            self._build_mixer_page(), "mixer", "Mikser", "audio-input-microphone-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._build_soundboard_page(), "soundboard", "Soundboard", "media-playback-start-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._build_settings_page(), "settings", "Ustawienia", "emblem-system-symbolic"
        )

    def _build_mixer_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        page.set_title("Mikser")
        page.set_icon_name("audio-input-microphone-symbolic")

        # --- Wirtualny mikrofon ---
        status_group = Adw.PreferencesGroup()
        status_group.set_title("Wirtualny mikrofon")
        status_group.set_description("Jeden przełącznik udostępnia mikrofon i dźwięki z bindów rozmówcom.")
        self.mic_switch_row = Adw.SwitchRow()
        self.mic_switch_row.set_title("Wirtualny mikrofon FusionLine")
        self.mic_switch_row.set_icon_name("audio-input-microphone-symbolic")
        self.mic_switch_row.set_subtitle("Sprawdzanie stanu…")
        self.mic_switch_row.connect("notify::active", self._on_mic_switch_toggled)
        status_group.add(self.mic_switch_row)

        self.apps_switch_row = Adw.SwitchRow()
        self.apps_switch_row.set_title("Dźwięk aplikacji")
        self.apps_switch_row.set_icon_name("audio-speakers-symbolic")
        self.apps_switch_row.set_subtitle(
            "Udostępniaj wybrane programy z listy poniżej, a nie cały system."
        )
        self.apps_switch_row.set_active(bool(self.config.get("apps_audio", False)))
        self.apps_switch_row.connect("notify::active", self._on_apps_switch_toggled)
        status_group.add(self.apps_switch_row)
        page.add(status_group)

        # --- Urządzenia ---
        devices_group = Adw.PreferencesGroup()
        devices_group.set_title("Urządzenia")
        devices_group.set_description("Mikrofon, który ma być słyszalny, oraz wyjście do lokalnego odsłuchu.")

        self.mic_row = Adw.ComboRow()
        self.mic_row.set_title("Mikrofon")
        self.mic_row.set_icon_name("audio-input-microphone-symbolic")
        self.mic_row.connect("notify::selected", self._on_mic_selected)
        devices_group.add(self.mic_row)

        self.out_row = Adw.ComboRow()
        self.out_row.set_title("Odsłuch lokalny")
        self.out_row.set_icon_name("audio-speakers-symbolic")
        self.out_row.connect("notify::selected", self._on_output_selected)
        devices_group.add(self.out_row)
        page.add(devices_group)

        # --- Aplikacje w mikrofonie (wybór per aplikacja) ---
        self._apps_group = Adw.PreferencesGroup()
        self._apps_group.set_title("Aplikacje w mikrofonie")
        self._apps_group.set_description(
            "Do mikrofonu trafiają tylko programy, które przełączysz tutaj. "
            "Głos rozmówców (Discord/WebRTC) jest zawsze wykluczony."
        )
        self._apps_group.set_visible(bool(self.config.get("apps_audio", False)))
        self._apps_placeholder = Adw.ActionRow()
        self._apps_placeholder.set_title("Brak aktywnych aplikacji")
        self._apps_placeholder.set_subtitle("Odtwórz coś w przeglądarce lub innym programie — pojawi się tutaj.")
        self._apps_group.add(self._apps_placeholder)
        page.add(self._apps_group)

        # --- Poziomy ---
        levels_group = Adw.PreferencesGroup()
        levels_group.set_title("Poziomy")
        levels_group.set_description(
            "Suwak bindów działa lokalnie i w miksie. Drugi suwak reguluje cały miks wysyłany do rozmówców."
        )
        _, self.bind_scale, _ = self._add_slider_row(
            levels_group,
            "Głośność bindów",
            "Lokalnie i dla rozmówców.",
            int(self.config["bind_volume"]),
            "audio-volume-high-symbolic",
            self._on_bind_volume_changed,
        )
        _, self.mic_volume_scale, _ = self._add_slider_row(
            levels_group,
            "Głośność mikrofonu",
            "Miks wysyłany do Discorda.",
            int(self.config["mic_volume"]),
            "audio-input-microphone-symbolic",
            self._on_mic_volume_changed,
        )
        page.add(levels_group)

        # --- Discord ---
        discord_group = Adw.PreferencesGroup()
        discord_group.set_title("Discord i rozmowy")
        self.discord_row = Adw.ActionRow()
        self.discord_row.set_title("Wejście mikrofonu w Discordzie")
        self.discord_row.set_icon_name("avatar-default-symbolic")
        self.discord_row.set_subtitle(
            "Wybierz „Default” lub „BindyMic”. Wyłącz w Discordzie Krisp, redukcję echa i AGC."
        )
        self.discord_row.set_subtitle_lines(2)
        discord_group.add(self.discord_row)
        page.add(discord_group)

        return page

    def _add_slider_row(
        self,
        group: Adw.PreferencesGroup,
        title: str,
        subtitle: str,
        value: int,
        icon_name: str,
        callback: Callable[..., None],
    ) -> tuple[Adw.ActionRow, Gtk.Scale, Gtk.Label]:
        row = Adw.ActionRow()
        row.set_title(title)
        row.set_subtitle(subtitle)
        row.set_icon_name(icon_name)

        value_label = Gtk.Label(label=f"{value}%")
        value_label.add_css_class("numeric")
        value_label.set_width_chars(4)
        value_label.set_xalign(1.0)

        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 5)
        scale.set_digits(0)
        scale.set_draw_value(False)
        scale.set_size_request(170, -1)
        scale.set_valign(Gtk.Align.CENTER)
        scale.set_value(value)
        scale.set_tooltip_text(f"{title} (0–150%)")

        suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        suffix.set_valign(Gtk.Align.CENTER)
        suffix.append(scale)
        suffix.append(value_label)
        row.add_suffix(suffix)

        group.add(row)
        scale.connect("value-changed", callback, value_label)
        return row, scale, value_label

    def _build_soundboard_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.set_hexpand(True)
        page.set_vexpand(True)

        toolbar_clamp = Adw.Clamp()
        toolbar_clamp.set_maximum_size(1100)
        toolbar_clamp.set_tightening_threshold(800)
        toolbar_clamp.set_margin_top(18)
        toolbar_clamp.set_margin_bottom(6)
        toolbar_clamp.set_margin_start(18)
        toolbar_clamp.set_margin_end(18)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Szukaj dźwięku…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("activate", self._on_search_activate)
        top_row.append(self.search_entry)

        add_button = self._icon_button("list-add-symbolic", "Dodaj dźwięki")
        add_button.add_css_class("suggested-action")
        add_button.set_tooltip_text("Wskaż pliki audio w ich folderach — bez kopiowania (Ctrl+O)")
        add_button.connect("clicked", lambda *_: self._choose_files())
        top_row.append(add_button)

        add_folder_button = Gtk.Button.new_from_icon_name("folder-add-symbolic")
        add_folder_button.set_tooltip_text("Dodaj cały folder z bindami jako źródło (bez kopiowania)")
        add_folder_button.connect("clicked", lambda *_: self._choose_sound_source_folder())
        top_row.append(add_folder_button)

        open_button = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        open_button.set_tooltip_text("Otwórz folder z dźwiękami")
        open_button.connect("clicked", lambda *_: self._open_folder())
        top_row.append(open_button)

        toolbar.append(top_row)

        self.now_label = Gtk.Label(xalign=0)
        self.now_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.now_label.add_css_class("dim-label")
        self.now_label.set_label("Nic teraz nie gra  •  kliknij kafelek, aby odtworzyć dźwięk")
        toolbar.append(self.now_label)

        toolbar_clamp.set_child(toolbar)
        page.append(toolbar_clamp)

        self._sound_stack = Gtk.Stack()
        self._sound_stack.set_vexpand(True)
        self._sound_stack.set_hexpand(True)
        self._sound_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        grid_clamp = Adw.Clamp()
        grid_clamp.set_maximum_size(1100)
        grid_clamp.set_tightening_threshold(800)
        grid_clamp.set_margin_start(18)
        grid_clamp.set_margin_end(18)
        grid_clamp.set_margin_bottom(18)

        self.sound_sections = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.sound_sections.set_valign(Gtk.Align.START)
        self.sound_sections.set_halign(Gtk.Align.FILL)
        self.sound_sections.set_margin_top(6)
        grid_clamp.set_child(self.sound_sections)
        scroller.set_child(grid_clamp)
        self._sound_stack.add_named(scroller, "grid")

        empty_page = Adw.StatusPage()
        empty_page.set_icon_name("folder-music-symbolic")
        empty_page.set_title("Brak dźwięków")
        empty_page.set_description(
            "Dodaj pliki MP3, OGG, WAV lub FLAC albo cały folder z bindami — pliki zostają w swoich folderach."
        )
        empty_button = Gtk.Button(label="Dodaj dźwięki")
        empty_button.add_css_class("pill")
        empty_button.add_css_class("suggested-action")
        empty_button.set_halign(Gtk.Align.CENTER)
        empty_button.connect("clicked", lambda *_: self._choose_files())
        empty_page.set_child(empty_button)
        self._sound_stack.add_named(empty_page, "empty")

        no_results_page = Adw.StatusPage()
        no_results_page.set_icon_name("system-search-symbolic")
        no_results_page.set_title("Brak wyników")
        no_results_page.set_description("Żaden dźwięk nie pasuje do wpisanej frazy. Spróbuj czegoś krótszego.")
        self._sound_stack.add_named(no_results_page, "no-results")

        page.append(self._sound_stack)
        return page

    def _build_settings_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        page.set_title("Ustawienia")
        page.set_icon_name("emblem-system-symbolic")

        start_group = Adw.PreferencesGroup()
        start_group.set_title("Start programu")
        self.autostart_row = Adw.SwitchRow()
        self.autostart_row.set_title("Uruchamiaj wirtualny mikrofon przy logowaniu")
        self.autostart_row.set_icon_name("system-run-symbolic")
        self.autostart_row.set_subtitle(
            "Po zalogowaniu FusionLine od razu udostępni mikrofon i bindy w Discordzie."
        )
        self.autostart_row.connect("notify::active", self._on_autostart_toggled)
        start_group.add(self.autostart_row)
        page.add(start_group)

        library_group = Adw.PreferencesGroup()
        library_group.set_title("Biblioteka dźwięków")
        library_group.set_description(
            "Kafelki tworzą pliki z tego folderu, jego podfolderów oraz dodatkowych folderów "
            "— bez kopiowania i bez zmiany nazw."
        )

        self.folder_row = Adw.ActionRow()
        self.folder_row.set_title("Główny folder z dźwiękami")
        self.folder_row.set_icon_name("folder-music-symbolic")
        change_button = Gtk.Button.new_with_label("Zmień…")
        change_button.set_valign(Gtk.Align.CENTER)
        change_button.set_tooltip_text("Wybierz inny główny folder z biblioteką dźwięków")
        change_button.connect("clicked", lambda *_: self._choose_sounds_folder())
        self.folder_row.add_suffix(change_button)
        library_group.add(self.folder_row)

        open_row = Adw.ActionRow()
        open_row.set_title("Otwórz folder w menedżerze plików")
        open_row.set_icon_name("folder-open-symbolic")
        open_row.set_activatable(True)
        open_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        open_row.connect("activated", lambda *_: self._open_folder())
        library_group.add(open_row)

        add_row = Adw.ActionRow()
        add_row.set_title("Dodaj dźwięki…")
        add_row.set_icon_name("list-add-symbolic")
        add_row.set_activatable(True)
        add_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        add_row.connect("activated", lambda *_: self._choose_files())
        library_group.add(add_row)
        page.add(library_group)

        sources_group = Adw.PreferencesGroup()
        sources_group.set_title("Dodatkowe foldery z bindami")
        sources_group.set_description(
            "Dodaj dowolny folder z dysku — jego dźwięki pojawią się w Soundboardzie bez kopiowania."
        )
        add_source_row = Adw.ActionRow()
        add_source_row.set_title("Dodaj folder jako źródło…")
        add_source_row.set_icon_name("folder-add-symbolic")
        add_source_row.set_activatable(True)
        add_source_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        add_source_row.connect("activated", lambda *_: self._choose_sound_source_folder())
        sources_group.add(add_source_row)
        self.sources_list_rows: list[Gtk.Widget] = []
        self.sources_group = sources_group
        page.add(sources_group)

        info_group = Adw.PreferencesGroup()
        info_group.set_title("Informacje")

        opendeck_row = Adw.ActionRow()
        opendeck_row.set_title("Sterowanie z OpenDeck / Stream Deck")
        opendeck_row.set_icon_name("input-keyboard-symbolic")
        opendeck_row.set_subtitle(
            "W akcji Run Command wpisz:\n"
            f"{config.launcher_path()} --play \"nazwa-dźwięku\"\n"
            "Zatrzymanie: ten sam przycisk lub --stop."
        )
        opendeck_row.set_subtitle_lines(4)
        opendeck_row.set_subtitle_selectable(True)
        info_group.add(opendeck_row)

        about_row = Adw.ActionRow()
        about_row.set_title(f"{config.APP_NAME} {config.APP_VERSION}")
        about_row.set_icon_name("help-about-symbolic")
        about_row.set_subtitle("Mikrofon wirtualny i soundboard oparty na PipeWire. Interfejs po polsku.")
        about_row.set_subtitle_lines(2)
        info_group.add(about_row)
        page.add(info_group)

        return page

    def _icon_button(self, icon_name: str, label: str) -> Gtk.Button:
        button = Gtk.Button()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_halign(Gtk.Align.CENTER)
        box.append(Gtk.Image.new_from_icon_name(icon_name))
        text = Gtk.Label(label=label)
        text.set_use_underline(False)
        box.append(text)
        button.set_child(box)
        return button

    def _install_actions(self) -> None:
        def add(name: str, callback: Callable[..., None]) -> None:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)

        add("settings", lambda *_: self._stack.set_visible_child_name("settings"))
        add("refresh", lambda *_: self._refresh_all())
        add("add-sounds", lambda *_: self._choose_files())
        add("stop", lambda *_: self._stop_and_update())

    # ------------------------------------------------------------ stan audio

    def _apply_state(self, state: backend.SystemAudioState, *, initial: bool = False) -> None:
        previous = self._state
        self._state = state
        signature = (
            tuple((device.name, device.description) for device in state.mics),
            tuple((device.name, device.description) for device in state.outputs),
        )
        if signature != self._device_signature:
            self._populate_devices()

        if not self._busy_audio:
            self._syncing = True
            try:
                self.mic_switch_row.set_active(state.active)
            finally:
                self._syncing = False
            self.mic_switch_row.set_sensitive(True)
            self.apps_switch_row.set_sensitive(True)
            self.mic_row.set_sensitive(True)
            self.out_row.set_sensitive(True)
            self._set_app_rows_sensitive(True)
            self._update_audio_ui()

        if state.active and not previous.active and not self._busy_audio:
            self._apply_volumes_async()

        if initial and state.error:
            GLib.idle_add(self._notify_backend_problem)

    def _notify_backend_problem(self) -> bool:
        if not self._closing and self._state.error:
            self._show_error("Brak połączenia z audio", self._state.error)
        return False

    def _populate_devices(self) -> None:
        mic_choices = self._device_choices(
            self._state.mics,
            str(self.config.get("mic_source") or ""),
            "Automatycznie",
        )
        out_choices = self._device_choices(
            self._state.outputs,
            str(self.config.get("output_sink") or ""),
            "Automatycznie",
        )
        self._mic_choices = mic_choices
        self._out_choices = out_choices
        self._syncing = True
        try:
            self.mic_row.set_model(Gtk.StringList.new([label for _, label in mic_choices]))
            self.mic_row.set_selected(self._index_for(mic_choices, str(self.config.get("mic_source") or "")))
            self.out_row.set_model(Gtk.StringList.new([label for _, label in out_choices]))
            self.out_row.set_selected(self._index_for(out_choices, str(self.config.get("output_sink") or "")))
        finally:
            self._syncing = False
        self._device_signature = (
            tuple((device.name, device.description) for device in self._state.mics),
            tuple((device.name, device.description) for device in self._state.outputs),
        )

    @staticmethod
    def _device_choices(
        devices: tuple[backend.Device, ...], selected: str, automatic_label: str
    ) -> list[tuple[str, str]]:
        counts = Counter(device.description for device in devices)
        choices: list[tuple[str, str]] = [("", automatic_label)]
        for device in devices:
            label = device.description
            if counts[device.description] > 1:
                label = f"{device.description} — {device.name}"
            choices.append((device.name, label))
        if selected and all(name != selected for name, _ in choices):
            choices.append((selected, f"{selected} (niedostępny)"))
        return choices

    @staticmethod
    def _index_for(choices: list[tuple[str, str]], selected: str) -> int:
        for index, (name, _) in enumerate(choices):
            if name == selected:
                return index
        return 0

    def _update_audio_ui(self) -> None:
        state = self._state
        if state.error:
            subtitle = "Brak połączenia z PipeWire/PulseAudio — sprawdź, czy audio działa."
            discord = "Nie można sprawdzić urządzeń audio."
        elif state.active:
            if self.config.get("apps_audio"):
                subtitle = "Włączony — mikrofon, bindy i wybrane aplikacje są słyszalne dla rozmówców."
            else:
                subtitle = "Włączony — Twój mikrofon i dźwięki z bindów są słyszalne dla rozmówców."
            if state.default_source and state.default_source != backend.SOURCE_MIC:
                discord = (
                    f"Domyślne wejście systemowe to „{state.default_source}”. "
                    "W Discordzie wybierz ręcznie „BindyMic” albo „Default” po naprawieniu routingu."
                )
            else:
                discord = (
                    "BindyMic jest domyślnym wejściem systemowym. W Discordzie wybierz „Default” "
                    "i wyłącz Krisp, redukcję echa oraz AGC."
                )
        else:
            subtitle = "Wyłączony — dźwięki nie trafiają do rozmówców."
            discord = "Po włączeniu wirtualnego mikrofonu wybierz w Discordzie wejście „Default”."
        self.mic_switch_row.set_subtitle(subtitle)
        self.discord_row.set_subtitle(discord)

    def _begin_busy(self, reason: str) -> None:
        self._busy_audio = True
        self._busy_reason = reason
        labels = {
            "stop": "Wyłączanie wirtualnego mikrofonu…",
            "device": "Zmienianie urządzenia…",
            "auto": "Włączanie wirtualnego mikrofonu…",
            "sound": "Włączanie mikrofonu, żeby odtworzyć dźwięk…",
            "user": "Włączanie wirtualnego mikrofonu…",
        }
        self.mic_switch_row.set_subtitle(labels.get(reason, "Przetwarzanie…"))
        self.mic_switch_row.set_sensitive(False)
        self.apps_switch_row.set_sensitive(False)
        self.mic_row.set_sensitive(False)
        self.out_row.set_sensitive(False)
        self._set_app_rows_sensitive(False)
        # Pokaż docelowy stan przełącznika, zanim wróci odpowiedź z audio.
        self._syncing = True
        try:
            self.mic_switch_row.set_active(reason != "stop")
        finally:
            self._syncing = False

    def _auto_start(self) -> bool:
        if not self._closing and not self._state.active and not self._busy_audio:
            self._start_audio("auto")
        return False

    def _start_audio(self, reason: str) -> None:
        if self._busy_audio or self._closing:
            if reason == "sound" and self._pending_play and not self._busy_audio:
                self._pending_play = None
            return
        self._begin_busy(reason)
        cfg = dict(self.config)

        def work() -> tuple[str, backend.SystemAudioState]:
            output = backend.start_audio(cfg)
            return output, backend.query_system()

        self._run_async(work, self._on_audio_started, self._on_audio_start_failed)

    def _on_audio_started(self, result: tuple[str, backend.SystemAudioState]) -> None:
        _, state = result
        reason = self._busy_reason
        self._busy_audio = False
        self._busy_reason = ""
        self._apply_state(state)
        if not state.active:
            self._pending_play = None
            self._show_error(
                "Nie udało się włączyć wirtualnego mikrofonu",
                "Skrypt zakończył się, ale urządzenie BindyMic nie jest dostępne. "
                "Sprawdź, czy PipeWire działa, i spróbuj ponownie.",
            )
            return
        if reason in ("user", "sound"):
            self._toast("Wirtualny mikrofon włączony")
        elif reason == "device":
            self._toast("Zmieniono ustawienia audio")
        pending = self._pending_play
        self._pending_play = None
        if pending:
            self._play_sound(pending)

    def _on_audio_start_failed(self, exc: Exception) -> None:
        reason = self._busy_reason
        self._busy_audio = False
        self._busy_reason = ""
        self._pending_play = None
        state = backend.query_system()
        self._apply_state(state)
        title = (
            "Nie udało się zmienić urządzenia"
            if reason == "device"
            else "Nie udało się włączyć wirtualnego mikrofonu"
        )
        self._show_error(title, str(exc))

    def _stop_audio(self) -> None:
        if self._busy_audio or self._closing:
            return
        self._begin_busy("stop")
        self._pending_play = None
        cfg = dict(self.config)

        def work() -> tuple[Exception | None, backend.SystemAudioState]:
            error: Exception | None = None
            try:
                backend.stop_audio(cfg)
            except Exception as exc:  # noqa: BLE001 - błąd przekazujemy do UI
                error = exc
            return error, backend.query_system()

        self._run_async(work, self._on_audio_stopped, self._on_audio_stop_failed)

    def _on_audio_stopped(self, result: tuple[Exception | None, backend.SystemAudioState]) -> None:
        error, state = result
        self._busy_audio = False
        self._busy_reason = ""
        self._apply_state(state)
        if error is not None:
            self._show_error("Nie udało się wyłączyć wirtualnego mikrofonu", str(error))
        else:
            self._toast("Wirtualny mikrofon wyłączony")

    def _on_audio_stop_failed(self, exc: Exception) -> None:
        self._busy_audio = False
        self._busy_reason = ""
        self._apply_state(backend.query_system())
        self._show_error("Nie udało się wyłączyć wirtualnego mikrofonu", str(exc))

    def _restart_audio_if_active(self) -> None:
        config.save_config(self.config)
        if self._busy_audio:
            return
        if self._state.active:
            self._start_audio("device")

    def _on_mic_switch_toggled(self, row: Adw.SwitchRow, _pspec: Any) -> None:
        if self._syncing or self._busy_audio or self._closing:
            return
        desired = row.get_active()
        if desired == self._state.active:
            return
        self.config["audio_enabled"] = desired
        config.save_config(self.config)
        if desired:
            self._start_audio("user")
        else:
            self._stop_audio()

    def _on_apps_switch_toggled(self, row: Adw.SwitchRow, _pspec: Any) -> None:
        if self._syncing or self._busy_audio or self._closing:
            return
        desired = row.get_active()
        if desired == bool(self.config.get("apps_audio", False)):
            return
        self.config["apps_audio"] = desired
        self._apps_group.set_visible(desired)
        self._clear_app_rows()
        self._app_original_sink.clear()
        self._restart_audio_if_active()
        if desired:
            self._run_bg(backend.protect_voice_streams)
        if self._state.active:
            self._toast("Wybór aplikacji włączony" if desired else "Dźwięk aplikacji wyłączony")

    # ------------------------------------------------- aplikacje w mikrofonie

    def _set_app_rows_sensitive(self, sensitive: bool) -> None:
        for row in self._app_rows.values():
            row.set_sensitive(sensitive)

    def _clear_app_rows(self) -> None:
        for row in self._app_rows.values():
            self._apps_group.remove(row)
        self._app_rows.clear()
        self._app_signatures.clear()
        self._apps_placeholder.set_visible(True)

    @staticmethod
    def _app_subtitle(stream: backend.AppStream) -> str:
        title = " ".join(stream.title.split())
        if len(title) > 90:
            title = title[:89].rstrip() + "…"
        return title or f"Wyjście: {stream.sink}"

    def _refresh_apps_async(self) -> None:
        if self._closing or self._apps_inflight:
            return
        self._apps_inflight = True

        def failed(exc: Exception) -> None:
            self._apps_inflight = False

        self._run_async(backend.list_app_streams, self._on_app_streams, failed)

    def _on_app_streams(self, streams: tuple[backend.AppStream, ...]) -> None:
        self._apps_inflight = False
        if self._closing or not self.config.get("apps_audio") or not self._state.active:
            self._clear_app_rows()
            return

        current = {stream.index: stream for stream in streams}
        for index in list(self._app_rows):
            if index not in current:
                self._apps_group.remove(self._app_rows.pop(index))
                self._app_signatures.pop(index, None)
                self._app_original_sink.pop(index, None)

        for stream in streams:
            signature = (stream.app, stream.title, stream.sink)
            row = self._app_rows.get(stream.index)
            if row is None:
                row = Adw.SwitchRow()
                row.set_icon_name("applications-multimedia-symbolic")
                row.connect("notify::active", self._on_app_switch_toggled, stream.index)
                self._app_rows[stream.index] = row
                self._apps_group.add(row)
            if signature != self._app_signatures.get(stream.index):
                self._app_signatures[stream.index] = signature
                self._syncing = True
                try:
                    row.set_title(stream.app)
                    row.set_subtitle(self._app_subtitle(stream))
                    row.set_tooltip_text(stream.title or stream.app)
                    row.set_active(stream.sink == backend.SINK_APPS)
                    row.set_sensitive(not self._busy_audio)
                finally:
                    self._syncing = False
        self._apps_placeholder.set_visible(not self._app_rows)

    def _on_app_switch_toggled(self, row: Adw.SwitchRow, _pspec: Any, index: int) -> None:
        if self._syncing or self._busy_audio or self._closing:
            return
        desired = row.get_active()
        if desired:
            stream = next((item for item in backend.list_app_streams() if item.index == index), None)
            if stream is None:
                self._syncing = True
                row.set_active(False)
                self._syncing = False
                return
            if stream.sink != backend.SINK_APPS:
                self._app_original_sink[index] = stream.sink
            target = backend.SINK_APPS
            app_name = stream.app
        else:
            target = self._app_original_sink.pop(index, "")
            if not target or target == backend.SINK_APPS:
                state = backend.query_system()
                target = str(self.config.get("output_sink") or "")
                if not target and state.outputs:
                    target = state.outputs[0].name
            app_name = row.get_title()

        if not target:
            self._syncing = True
            row.set_active(not desired)
            self._syncing = False
            self._show_error("Nie można przenieść aplikacji", "Brak dostępnego wyjścia audio.")
            return

        def work() -> None:
            backend.move_app_stream(index, target)

        def done(_: Any) -> None:
            self._toast(
                f"„{app_name}” trafia teraz do mikrofonu"
                if desired
                else f"Przywrócono wyjście „{app_name}”"
            )
            GLib.timeout_add(400, lambda: (self._refresh_apps_async(), False)[1])

        def failed(exc: Exception) -> None:
            self._syncing = True
            row.set_active(not desired)
            self._syncing = False
            self._show_error("Nie można przenieść aplikacji", str(exc))

        self._run_async(work, done, failed)

    def _on_mic_selected(self, row: Adw.ComboRow, _pspec: Any) -> None:
        if self._syncing:
            return
        index = row.get_selected()
        if index == Gtk.INVALID_LIST_POSITION or index >= len(self._mic_choices):
            return
        name = self._mic_choices[index][0]
        if name == self.config.get("mic_source"):
            return
        self.config["mic_source"] = name
        self._restart_audio_if_active()

    def _on_output_selected(self, row: Adw.ComboRow, _pspec: Any) -> None:
        if self._syncing:
            return
        index = row.get_selected()
        if index == Gtk.INVALID_LIST_POSITION or index >= len(self._out_choices):
            return
        name = self._out_choices[index][0]
        if name == self.config.get("output_sink"):
            return
        self.config["output_sink"] = name
        self._restart_audio_if_active()

    # -------------------------------------------------------------- głośność

    def _update_volume_label(self, scale: Gtk.Scale, label: Gtk.Label, key: str) -> int:
        value = max(0, min(150, int(round(scale.get_value() / 5.0) * 5)))
        label.set_label(f"{value}%")
        if value != self.config.get(key):
            self.config[key] = value
            self._schedule_volume_save()
        return value

    def _on_bind_volume_changed(self, scale: Gtk.Scale, label: Gtk.Label) -> None:
        if self._syncing:
            return
        self._update_volume_label(scale, label, "bind_volume")

    def _on_mic_volume_changed(self, scale: Gtk.Scale, label: Gtk.Label) -> None:
        if self._syncing:
            return
        self._update_volume_label(scale, label, "mic_volume")

    def _schedule_volume_save(self) -> None:
        if self._volume_timer_id:
            GLib.source_remove(self._volume_timer_id)
        self._volume_timer_id = GLib.timeout_add(150, self._flush_volumes)

    def _flush_volumes(self) -> bool:
        self._volume_timer_id = 0
        if self._closing:
            return False
        config.save_config(self.config)
        if self._state.active and not self._busy_audio:
            self._apply_volumes_async()
        return False

    def _apply_volumes_async(self) -> None:
        cfg = dict(self.config)

        def work() -> None:
            backend.apply_volumes(cfg)

        self._run_bg(work)

    # ------------------------------------------------------------- soundboard

    def _load_sounds(self) -> None:
        directory = Path(self.config["sounds_dir"])
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        while True:
            child = self.sound_sections.get_first_child()
            if child is None:
                break
            self.sound_sections.remove(child)

        self._sound_buttons = {}
        self._sound_titles = {}
        self._sound_sections = []

        for folder, folder_path, group_files in _group_sounds_by_folder(self.config):
            section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            header = self._sound_section_header(folder, folder_path, len(group_files))

            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(True)
            flow.set_min_children_per_line(2)
            flow.set_max_children_per_line(5)
            flow.set_row_spacing(12)
            flow.set_column_spacing(12)
            flow.set_valign(Gtk.Align.START)
            flow.set_halign(Gtk.Align.FILL)

            keys: list[str] = []
            for file_path in group_files:
                key = str(file_path.resolve())
                title = config.display_sound_name(file_path.stem)
                button = Gtk.Button()
                button.add_css_class("sound-card")
                button.set_tooltip_text(
                    f"{title}\n{folder}/{file_path.name}" if folder else f"{title}\n{file_path.name}"
                )
                button.set_hexpand(True)

                content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                content.set_halign(Gtk.Align.CENTER)
                content.set_valign(Gtk.Align.CENTER)
                icon = Gtk.Image.new_from_icon_name("audio-x-generic")
                icon.set_pixel_size(36)
                icon.add_css_class("sound-icon")
                label = Gtk.Label(label=title)
                label.add_css_class("sound-label")
                label.set_wrap(True)
                label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                label.set_justify(Gtk.Justification.CENTER)
                label.set_max_width_chars(18)
                label.set_lines(2)
                label.set_ellipsize(Pango.EllipsizeMode.END)
                content.append(icon)
                content.append(label)
                button.set_child(content)
                button.connect("clicked", self._on_sound_clicked, key)

                flow.append(button)
                keys.append(key)
                self._sound_buttons[key] = button
                self._sound_titles[key] = title

            section.append(header["widget"])
            section.append(flow)
            self.sound_sections.append(section)
            self._sound_sections.append(
                {
                    "widget": section,
                    "header": header["widget"],
                    "count": header["count"],
                    "folder": folder,
                    "flow": flow,
                    "keys": keys,
                }
            )

        self._update_sound_stack()
        self._refresh_playback()

    def _sound_section_header(self, folder: str, folder_path: str, count: int) -> dict[str, Gtk.Widget]:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.add_css_class("sound-section-header")

        icon = Gtk.Image.new_from_icon_name("folder-symbolic")
        icon.add_css_class("dim-label")
        icon.set_valign(Gtk.Align.START)
        icon.set_margin_top(3)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        titles.set_hexpand(True)
        title = Gtk.Label(label=folder, xalign=0)
        title.add_css_class("sound-section-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_tooltip_text(folder)
        path = Gtk.Label(label=folder_path, xalign=0)
        path.add_css_class("sound-section-path")
        path.add_css_class("dim-label")
        path.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        path.set_tooltip_text(folder_path)
        titles.append(title)
        titles.append(path)

        count_label = Gtk.Label(label=_count_sounds(count))
        count_label.add_css_class("dim-label")
        count_label.set_valign(Gtk.Align.CENTER)

        header.append(icon)
        header.append(titles)
        header.append(count_label)
        return {"widget": header, "count": count_label}

    def _update_sound_stack(self) -> None:
        query = self.search_entry.get_text().strip().casefold() if hasattr(self, "search_entry") else ""
        if not self._sound_buttons:
            self._sound_stack.set_visible_child_name("empty")
            return
        visible = 0
        for section in self._sound_sections:
            section_visible = 0
            for key in section["keys"]:
                searchable = (
                    f"{Path(key).stem} {self._sound_titles.get(key, '')} {section['folder']}"
                ).casefold()
                matches = not query or query in searchable
                self._sound_buttons[key].set_visible(matches)
                if matches:
                    section_visible += 1
            section["widget"].set_visible(section_visible > 0)
            section["count"].set_label(
                _count_sounds(section_visible) if query else _count_sounds(len(section["keys"]))
            )
            visible += section_visible
        if visible == 0:
            self._sound_stack.set_visible_child_name("no-results")
        else:
            self._sound_stack.set_visible_child_name("grid")

    def _on_search_changed(self, _entry: Gtk.SearchEntry) -> None:
        self._update_sound_stack()

    def _on_search_activate(self, _entry: Gtk.SearchEntry) -> None:
        query = self.search_entry.get_text().strip().casefold()
        if not query:
            return
        matches = [
            key
            for key in self._sound_buttons
            if query in key.casefold() or query in self._sound_titles.get(key, "").casefold()
        ]
        if len(matches) == 1:
            self._on_sound_clicked(None, matches[0])

    def _on_sound_clicked(self, _button: Gtk.Button | None, key: str) -> None:
        if self._closing:
            return
        if self._busy_audio:
            if self._busy_reason == "stop":
                self._toast("Trwa wyłączanie wirtualnego mikrofonu…")
                return
            # Dokończ bieżące włączanie, a potem odtwórz ostatnio kliknięty dźwięk.
            self._pending_play = key
            return
        if not self._state.active:
            if not self.config.get("audio_enabled", True):
                self.config["audio_enabled"] = True
                config.save_config(self.config)
            self._pending_play = key
            self._start_audio("sound")
            return
        self._play_sound(key)

    def _play_sound(self, key: str) -> None:
        try:
            backend.play_sound(self.config, key)
        except Exception as exc:  # noqa: BLE001
            self._show_error("Nie można odtworzyć dźwięku", str(exc))
            return
        GLib.timeout_add(120, self._poll_playback_once)
        GLib.timeout_add(350, self._poll_playback_once)

    def _poll_playback_once(self) -> bool:
        self._refresh_playback()
        return False

    def _refresh_playback(self) -> None:
        if self._closing:
            return
        try:
            playback = backend.current_playback()
        except Exception:  # noqa: BLE001
            playback = None
        self._apply_playback_state(playback)

    def _apply_playback_state(self, playback: backend.Playback | None) -> None:
        playing = playback.file if playback is not None else None
        if playing != self._playing_file:
            if self._playing_file in self._sound_buttons:
                self._sound_buttons[self._playing_file].remove_css_class("sound-active")
            if playing in self._sound_buttons:
                self._sound_buttons[playing].add_css_class("sound-active")
            self._playing_file = playing

        if playback is not None:
            title = self._sound_titles.get(playback.file) or playback.name
            self.now_label.set_label(f"Teraz gra: {title}  •  kliknij ponownie, aby zatrzymać")
            self.now_label.remove_css_class("dim-label")
            self.now_label.add_css_class("now-playing")
            self.stop_button.set_sensitive(True)
        else:
            self.now_label.set_label("Nic teraz nie gra  •  kliknij kafelek, aby odtworzyć dźwięk")
            self.now_label.remove_css_class("now-playing")
            self.now_label.add_css_class("dim-label")
            self.stop_button.set_sensitive(False)

    def _poll_playback(self) -> bool:
        self._refresh_playback()
        return True

    def _on_stop_clicked(self, _button: Gtk.Button | None) -> None:
        self._stop_and_update()

    def _stop_and_update(self) -> None:
        if self._closing:
            return
        self._pending_play = None
        try:
            backend.stop_sound(self.config)
        except Exception as exc:  # noqa: BLE001
            self._show_error("Nie udało się zatrzymać dźwięku", str(exc))
            return
        GLib.timeout_add(120, self._poll_playback_once)

    # ----------------------------------------------------- dialogi i foldery

    def _file_dialog_audio_filters(self) -> tuple[Gio.ListStore, Gtk.FileFilter]:
        audio_filter = Gtk.FileFilter()
        audio_filter.set_name("Pliki audio (MP3, OGG, WAV, FLAC, OPUS, M4A, AAC)")
        for suffix in config.AUDIO_SUFFIXES:
            audio_filter.add_pattern(f"*{suffix}")
            audio_filter.add_pattern(f"*{suffix.upper()}")
        audio_filter.add_mime_type("audio/*")

        all_filter = Gtk.FileFilter()
        all_filter.set_name("Wszystkie pliki")
        all_filter.add_pattern("*")

        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(audio_filter)
        store.append(all_filter)
        return store, audio_filter

    def _is_dialog_dismissed(self, exc: GLib.Error) -> bool:
        return exc.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED) or exc.matches(
            Gtk.dialog_error_quark(), Gtk.DialogError.CANCELLED
        )

    def _choose_files(self) -> None:
        if self._closing:
            return
        dialog = Gtk.FileDialog()
        dialog.set_title("Wskaż dźwięki w ich folderach (bez kopiowania)")
        dialog.set_modal(True)
        filters, audio_filter = self._file_dialog_audio_filters()
        dialog.set_filters(filters)
        dialog.set_default_filter(audio_filter)
        sounds_dir = Path(self.config["sounds_dir"])
        if sounds_dir.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(sounds_dir)))
        dialog.open_multiple(self, None, self._on_files_chosen)

    def _on_files_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error as exc:
            if not self._is_dialog_dismissed(exc):
                self._show_error("Nie można wybrać plików", str(exc))
            return
        if files is None:
            return
        sources: list[Path] = []
        for index in range(files.get_n_items()):
            gfile = files.get_item(index)
            path = gfile.get_path() if gfile is not None else None
            if path:
                sources.append(Path(path))
        if not sources:
            self._toast("Nie wybrano lokalnych plików audio")
            return
        new_dirs, audio_files, skipped = _register_sound_folders(self.config, sources)
        if not audio_files:
            self._toast("Nie wybrano plików audio")
            return
        config.save_config(self.config)
        self._update_sources_group()
        self._load_sounds()
        if new_dirs:
            message = f"Dodano {_count_sounds(audio_files)} z {len(new_dirs)} nowych folderów bez kopiowania"
        else:
            message = f"Dodano {_count_sounds(audio_files)} — pliki zostały w swoich folderach"
        if skipped:
            message += f"; pominięto {skipped} innych plików"
        self._toast(message)

    def _choose_sounds_folder(self) -> None:
        if self._closing:
            return
        dialog = Gtk.FileDialog()
        dialog.set_title("Wybierz folder z dźwiękami")
        dialog.set_modal(True)
        current = Path(self.config["sounds_dir"])
        if current.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(current)))
        dialog.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error as exc:
            if not self._is_dialog_dismissed(exc):
                self._show_error("Nie można wybrać folderu", str(exc))
            return
        path = folder.get_path() if folder is not None else None
        if not path:
            return
        new_dir = str(Path(path))
        if new_dir == self.config.get("sounds_dir"):
            return
        self.config["sounds_dir"] = new_dir
        self.config["sounds_dirs"] = config._normalize_sound_dirs(
            self.config.get("sounds_dirs"), new_dir
        )
        config.save_config(self.config)
        self._update_folder_row()
        self._update_sources_group()
        self._load_sounds()
        self._toast("Zmieniono główny folder z dźwiękami")

    def _update_folder_row(self) -> None:
        path = str(self.config["sounds_dir"])
        self.folder_row.set_subtitle(path)
        self.folder_row.set_subtitle_selectable(True)
        self.folder_row.set_tooltip_text(path)

    def _choose_sound_source_folder(self) -> None:
        if self._closing:
            return
        dialog = Gtk.FileDialog()
        dialog.set_title("Dodaj folder z bindami jako źródło")
        dialog.set_modal(True)
        for candidate in (
            Path(self.config["sounds_dir"]),
            *(Path(item) for item in self.config.get("sounds_dirs", [])),
        ):
            if candidate.is_dir():
                dialog.set_initial_folder(Gio.File.new_for_path(str(candidate)))
                break
        dialog.select_folder(self, None, self._on_sound_source_folder_chosen)

    def _on_sound_source_folder_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error as exc:
            if not self._is_dialog_dismissed(exc):
                self._show_error("Nie można wybrać folderu", str(exc))
            return
        path = folder.get_path() if folder is not None else None
        if not path:
            return
        self._add_sound_source(path)

    def _add_sound_source(self, path: str) -> None:
        before = list(self.config.get("sounds_dirs", []))
        config.add_sound_sources(self.config, [path])
        if self.config["sounds_dirs"] == before:
            self._toast("Ten folder jest już w bibliotece")
            return
        config.save_config(self.config)
        self._update_sources_group()
        self._load_sounds()
        self._toast("Dodano folder z bindami (bez kopiowania plików)")

    def _update_sources_group(self) -> None:
        for row in self.sources_list_rows:
            self.sources_group.remove(row)
        self.sources_list_rows = []
        for folder in self.config.get("sounds_dirs", []):
            count = len(config.list_sound_files(folder))
            row = Adw.ActionRow()
            row.set_title(Path(folder).name or folder)
            row.set_subtitle(folder)
            row.set_subtitle_selectable(True)
            row.set_tooltip_text(folder)
            row.add_prefix(Gtk.Image.new_from_icon_name("folder-symbolic"))
            suffix_label = Gtk.Label(label=_count_sounds(count))
            suffix_label.add_css_class("dim-label")
            row.add_suffix(suffix_label)
            remove_button = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            remove_button.set_tooltip_text("Usuń folder z biblioteki (pliki zostają na dysku)")
            remove_button.add_css_class("flat")
            remove_button.set_valign(Gtk.Align.CENTER)
            remove_button.connect("clicked", self._on_remove_sound_source, folder)
            row.add_suffix(remove_button)
            self.sources_group.add(row)
            self.sources_list_rows.append(row)

    def _on_remove_sound_source(self, _button: Gtk.Button, folder: str) -> None:
        self.config["sounds_dirs"] = [
            item for item in self.config.get("sounds_dirs", []) if item != folder
        ]
        config.save_config(self.config)
        self._update_sources_group()
        self._load_sounds()
        self._toast("Usunięto folder z biblioteki — pliki zostały na dysku")

    def _open_folder(self) -> None:
        directory = Path(self.config["sounds_dir"])
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._show_error("Nie można utworzyć folderu", str(exc))
            return
        try:
            backend.spawn_detached(["xdg-open", str(directory)])
        except backend.BackendError as exc:
            self._show_error("Nie można otworzyć folderu", str(exc))

    # ----------------------------------------------------------- autostart itd.

    def _update_autostart_row(self) -> None:
        self._autostart_syncing = True
        try:
            self.autostart_row.set_active(config.is_autostart_enabled())
        finally:
            self._autostart_syncing = False

    def _on_autostart_toggled(self, row: Adw.SwitchRow, _pspec: Any) -> None:
        if self._autostart_syncing or self._closing:
            return
        enabled = row.get_active()
        try:
            config.set_autostart(enabled)
        except OSError as exc:
            self._autostart_syncing = True
            try:
                row.set_active(not enabled)
            finally:
                self._autostart_syncing = False
            self._show_error("Nie można zmienić autostartu", str(exc))
            return
        self._toast("Autostart włączony" if enabled else "Autostart wyłączony")

    def _refresh_all(self) -> None:
        self.config["sounds_dirs"] = config._normalize_sound_dirs(
            self.config.get("sounds_dirs"), str(self.config["sounds_dir"])
        )
        self._load_sounds()
        self._update_folder_row()
        self._update_sources_group()
        self._update_autostart_row()
        self._refresh_audio_async(force=True)
        if self.config.get("apps_audio"):
            self._refresh_apps_async()
        self._toast("Odświeżono")

    # -------------------------------------------------------------- pętle tła

    def _poll_audio(self) -> bool:
        self._refresh_audio_async()
        if self.config.get("apps_audio") and self._state.active and not self._busy_audio:
            self._run_bg(backend.protect_voice_streams)
            self._refresh_apps_async()
        return True

    def _refresh_audio_async(self, *, force: bool = False) -> None:
        if self._closing or self._refresh_inflight or (self._busy_audio and not force):
            return
        if self._busy_audio:
            return
        self._refresh_inflight = True

        def work() -> backend.SystemAudioState:
            return backend.query_system()

        def done(state: backend.SystemAudioState) -> None:
            self._refresh_inflight = False
            if not self._busy_audio and not self._closing:
                self._apply_state(state)

        def failed(exc: Exception) -> None:
            self._refresh_inflight = False
            if not self._closing:
                self._apply_state(
                    backend.SystemAudioState(available=False, error=str(exc))
                )

        self._run_async(work, done, failed)

    def _run_async(
        self,
        work: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        def runner() -> None:
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 - wyjątek trafia do wątku UI
                GLib.idle_add(self._deliver_error, on_error, exc)
                return
            GLib.idle_add(self._deliver_success, on_success, result)

        threading.Thread(target=runner, daemon=True).start()

    def _deliver_success(self, callback: Callable[[Any], None], result: Any) -> bool:
        if not self._closing:
            callback(result)
        return False

    def _deliver_error(self, callback: Callable[[Exception], None] | None, exc: Exception) -> bool:
        if not self._closing:
            if callback is not None:
                callback(exc)
            else:
                self._show_error("Wystąpił błąd", str(exc))
        return False

    def _run_bg(self, work: Callable[[], None]) -> None:
        def runner() -> None:
            try:
                work()
            except Exception:  # noqa: BLE001 - zadanie w tle nie może wywalić UI
                pass

        threading.Thread(target=runner, daemon=True).start()

    # --------------------------------------------------------------- pomocnicze

    def _toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _show_error(self, title: str, body: str) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading(title)
        text = (body or "").strip()
        if len(text) > 2000:
            text = text[:2000] + "…"
        dialog.set_body(text or "Nieznany błąd.")
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.present(self)

    def _on_close_request(self, *_args: Any) -> bool:
        self._closing = True
        for attr in ("_play_timer_id", "_audio_timer_id", "_volume_timer_id"):
            timer_id = getattr(self, attr, 0)
            if timer_id:
                GLib.source_remove(timer_id)
                setattr(self, attr, 0)
        try:
            config.save_config(self.config)
        except OSError:
            pass
        return False
