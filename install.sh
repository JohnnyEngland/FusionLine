#!/usr/bin/env bash
# Instalator FusionLine dla bieżącego użytkownika (bez roota).
# Użycie: ./install.sh [--no-autostart] [--no-start] [--uninstall] [--purge]
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd)
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
APP_DIR="$DATA_HOME/fusionline"
BIN_DIR="$HOME/.local/bin"
LAUNCHER="$BIN_DIR/fusionline"
DESKTOP_DIR="$DATA_HOME/applications"
DESKTOP_FILE="$DESKTOP_DIR/io.github.JohnnyEngland.FusionLine.desktop"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
ICON_FILE="$ICON_DIR/io.github.JohnnyEngland.FusionLine.svg"
AUTOSTART_FILE="$CONFIG_HOME/autostart/fusionline-audio.desktop"

# Starsza instalacja BindyMix — dane są przenoszone, a nie nadpisywane.
LEGACY_APP_DIR="$DATA_HOME/bindymix"
LEGACY_LAUNCHER="$BIN_DIR/bindymix"
LEGACY_DESKTOP_FILE="$DESKTOP_DIR/io.github.bindymix.BindyMix.desktop"
LEGACY_ICON_FILE="$ICON_DIR/io.github.bindymix.BindyMix.svg"
LEGACY_AUTOSTART_FILE="$CONFIG_HOME/autostart/bindy-audio.desktop"
LEGACY_CONFIG_DIR="$CONFIG_HOME/bindymix"

NO_AUTOSTART=0
NO_START=0
UNINSTALL=0
PURGE=0

usage() {
	cat <<EOF
Użycie: ./install.sh [opcje]
  (bez opcji)       zainstaluj FusionLine, włącz autostart i uruchom audio
  --no-autostart    nie włączaj uruchamiania audio po zalogowaniu
  --no-start        nie uruchamiaj audio od razu po instalacji
  --uninstall       usuń aplikację (zostaw dźwięki i konfigurację)
  --purge           z --uninstall: usuń też konfigurację i domyślny folder dźwięków
  -h, --help        ta pomoc

Instalacja jest per użytkownik:
  aplikacja:  $APP_DIR
  polecenie:  $LAUNCHER
  menu:       $DESKTOP_FILE
EOF
}

while (($#)); do
	case "$1" in
		--no-autostart) NO_AUTOSTART=1 ;;
		--no-start) NO_START=1 ;;
		--uninstall) UNINSTALL=1 ;;
		--purge) PURGE=1 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Nieznana opcja: $1" >&2; usage >&2; exit 2 ;;
	esac
	shift
done

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok() { printf '\033[1;32m  ✓\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m  !\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31mBłąd:\033[0m %s\n' "$*" >&2; exit 1; }

refresh_caches() {
	if command -v update-desktop-database >/dev/null 2>&1; then
		update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
	fi
	if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -f "$DATA_HOME/icons/hicolor/index.theme" ]]; then
		gtk-update-icon-cache -q -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
	fi
}

package_hints() {
	cat <<'EOF' >&2

Brakuje zależności. Dobierz pakiet do swojej dystrybucji:

  Arch / CachyOS / EndeavourOS:
    sudo pacman -S --needed python python-gobject gtk4 libadwaita libpulse pipewire-pulse mpv

  Debian / Ubuntu:
    sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pulseaudio-utils pipewire-pulse mpv

  Fedora:
    sudo dnf install python3 python3-gobject gtk4 libadwaita pulseaudio-utils pipewire-pulseaudio mpv

  openSUSE:
    sudo zypper install python3 python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 pulseaudio-utils pipewire-pulseaudio mpv

Potrzebne jest też działające PipeWire (lub PulseAudio) z pactl.
EOF
}

check_dependencies() {
	local missing=0
	if ! command -v python3 >/dev/null 2>&1; then
		warn "brak python3"
		missing=1
	elif ! python3 - <<'PY' >/dev/null 2>&1
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw  # noqa: F401
PY
	then
		warn "brak Pythona GTK 4 / libadwaita (python3-gi, gtk4, libadwaita)"
		missing=1
	fi
	if ! command -v pactl >/dev/null 2>&1; then
		warn "brak polecenia pactl (libpulse / pulseaudio-utils)"
		missing=1
	fi
	if ! command -v mpv >/dev/null 2>&1 && ! command -v pw-play >/dev/null 2>&1 && ! command -v paplay >/dev/null 2>&1; then
		warn "brak odtwarzacza audio (mpv, pw-play lub paplay)"
		missing=1
	fi
	if ((missing)); then
		package_hints
		exit 1
	fi
	ok "zależności programu są dostępne"
}

stop_running_audio() {
	local stopper=""
	for candidate in "$APP_DIR/scripts/bindy-audio.sh" "$LEGACY_APP_DIR/scripts/bindy-audio.sh" "$HOME/.local/bin/bindy-audio.sh"; do
		if [[ -x "$candidate" ]]; then
			stopper="$candidate"
			break
		fi
	done
	if [[ -n "$stopper" ]]; then
		"$stopper" stop >/dev/null 2>&1 || true
		ok "zatrzymano wirtualny mikrofon"
	fi
}

uninstall() {
	info "Odinstalowywanie FusionLine"
	stop_running_audio
	rm -f "$AUTOSTART_FILE" "$LEGACY_AUTOSTART_FILE" "$DESKTOP_FILE" "$LEGACY_DESKTOP_FILE" "$ICON_FILE" "$LEGACY_ICON_FILE"
	if [[ -L "$LAUNCHER" || -f "$LAUNCHER" ]]; then
		rm -f "$LAUNCHER"
	fi
	if [[ -L "$LEGACY_LAUNCHER" || -f "$LEGACY_LAUNCHER" ]]; then
		rm -f "$LEGACY_LAUNCHER"
	fi
	rm -rf "$APP_DIR" "$LEGACY_APP_DIR"
	if ((PURGE)); then
		rm -rf "$CONFIG_HOME/fusionline" "$LEGACY_CONFIG_DIR" "$DATA_HOME/bindy/sounds"
		# Usuń pusty katalog programu, jeśli został.
		rmdir "$DATA_HOME/bindy" 2>/dev/null || true
		ok "usunięto konfigurację i domyślny folder dźwięków ( --purge )"
	fi
	refresh_caches
	ok "FusionLine odinstalowany"
	if ((!PURGE)); then
		echo "Dźwięki i konfiguracja zostały na miejscu. Użyj --purge, aby usunąć też konfigurację."
	fi
}

check_dependencies

if ((UNINSTALL)); then
	uninstall
	exit 0
fi

[[ -f "$ROOT/bin/fusionline" && -d "$ROOT/fusionline" ]] || die "uruchom instalator z katalogu repozytorium FusionLine"
[[ -f "$ROOT/scripts/bindy-audio.sh" && -f "$ROOT/scripts/bindy-play" ]] || die "brak skryptów audio w $ROOT/scripts"

info "Instalowanie FusionLine"

migrate_legacy() {
	local migrated=0
	if [[ -d "$LEGACY_APP_DIR" || -f "$LEGACY_DESKTOP_FILE" || -L "$LEGACY_LAUNCHER" || -f "$LEGACY_AUTOSTART_FILE" ]]; then
		stop_running_audio
		rm -f "$LEGACY_AUTOSTART_FILE" "$LEGACY_DESKTOP_FILE" "$LEGACY_ICON_FILE"
		if [[ -L "$LEGACY_LAUNCHER" || -f "$LEGACY_LAUNCHER" ]]; then
			rm -f "$LEGACY_LAUNCHER"
		fi
		rm -rf "$LEGACY_APP_DIR"
		migrated=1
	fi
	if [[ -f "$LEGACY_CONFIG_DIR/config.json" && ! -f "$CONFIG_HOME/fusionline/config.json" ]]; then
		mkdir -p "$CONFIG_HOME/fusionline"
		cp -a "$LEGACY_CONFIG_DIR/config.json" "$CONFIG_HOME/fusionline/config.json"
		ok "przeniesiono konfigurację z $LEGACY_CONFIG_DIR"
		migrated=1
	fi
	if ((migrated)); then
		ok "usunięto starą instalację BindyMix (dźwięki i ~/.local/bin/bindy-play zostały)"
	fi
}
migrate_legacy

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"

# Kopia aplikacji (bez śmieci Pythona z repozytorium).
rm -rf "$APP_DIR/fusionline" "$APP_DIR/bin" "$APP_DIR/scripts" "$APP_DIR/data"
cp -a "$ROOT/fusionline" "$ROOT/bin" "$ROOT/scripts" "$ROOT/data" "$APP_DIR/"
find "$APP_DIR" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
find "$APP_DIR" -type f -name '*.py[co]' -delete 2>/dev/null || true
[[ -f "$ROOT/LICENSE" ]] && cp -a "$ROOT/LICENSE" "$APP_DIR/LICENSE"
[[ -f "$ROOT/README.md" ]] && cp -a "$ROOT/README.md" "$APP_DIR/README.md"
chmod +x "$APP_DIR/bin/fusionline" "$APP_DIR/scripts/bindy-audio.sh" "$APP_DIR/scripts/bindy-play"
ok "aplikacja: $APP_DIR"

ln -sfn "$APP_DIR/bin/fusionline" "$LAUNCHER"
ok "polecenie: $LAUNCHER"

# Wpis w menu z absolutną ścieżką do launcher-a.
python3 - "$ROOT/data/io.github.JohnnyEngland.FusionLine.desktop" "$DESKTOP_FILE" "$LAUNCHER" <<'PY'
import re
import sys
from pathlib import Path

source, destination, launcher = sys.argv[1:4]


def exec_quote(value: str) -> str:
    if not any(ch in value for ch in ' \t\n"\'\\><~|&;$*?#()`'):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


text = Path(source).read_text(encoding="utf-8")
text = re.sub(r"^Exec=.*$", "Exec=" + exec_quote(launcher), text, flags=re.MULTILINE)
Path(destination).write_text(text, encoding="utf-8")
PY
ok "menu: $DESKTOP_FILE"

install -m 644 "$ROOT/data/icons/hicolor/scalable/apps/io.github.JohnnyEngland.FusionLine.svg" "$ICON_FILE"
ok "ikona: $ICON_FILE"
refresh_caches

if ((NO_AUTOSTART)); then
	warn "autostart pominięty (--no-autostart)"
else
	"$LAUNCHER" --enable-autostart >/dev/null
	ok "autostart włączony: $AUTOSTART_FILE"
fi

if ((NO_START)); then
	warn "audio nie zostało uruchomione (--no-start)"
else
	info "Uruchamianie audio"
	if command -v pactl >/dev/null 2>&1 && ! pactl info >/dev/null 2>&1; then
		warn "PipeWire/PulseAudio nie odpowiada — audio uruchomi się przy następnym logowaniu"
	elif "$LAUNCHER" --apply-audio >/dev/null; then
		ok "wirtualny mikrofon FusionLine jest aktywny"
	else
		warn "nie udało się uruchomić audio teraz — uruchom FusionLine albo zaloguj się ponownie"
	fi
fi

echo
info "Gotowe!"
echo "  Uruchom z menu jako „FusionLine” albo wpisz: fusionline"
echo "  Dźwięki dodasz w zakładce Soundboard przyciskiem „Dodaj dźwięki”."
echo "  W Discordzie wybierz mikrofon „Default” lub „BindyMic”."
echo "  Odinstalowanie: $ROOT/install.sh --uninstall  (albo uninstall.sh)"
