"""Konfiguracja i ścieżki aplikacji FusionLine."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

APP_ID = "io.github.JohnnyEngland.FusionLine"
APP_NAME = "FusionLine"
APP_VERSION = "0.1.2"
APP_COMMENT = "Prosty mikrofon wirtualny i soundboard oparty na PipeWire."

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
CONFIG_DIR = CONFIG_HOME / "fusionline"
CONFIG_FILE = CONFIG_DIR / "config.json"
LEGACY_CONFIG_FILE = CONFIG_HOME / "bindymix" / "config.json"
AUTOSTART_FILE = CONFIG_HOME / "autostart" / "fusionline-audio.desktop"
LEGACY_AUTOSTART_FILE = CONFIG_HOME / "autostart" / "bindy-audio.desktop"
DEFAULT_SOUNDS_DIR = DATA_HOME / "bindy" / "sounds"

AUDIO_SUFFIXES = (".mp3", ".ogg", ".oga", ".wav", ".flac", ".opus", ".m4a", ".aac")

DEFAULT_CONFIG: dict[str, Any] = {
    "sounds_dir": "",
    "sounds_dirs": [],
    "mic_source": "",
    "output_sink": "",
    "bind_volume": 100,
    "mic_volume": 100,
    "audio_enabled": True,
    "apps_audio": False,
}


def _audio_like(directory: Path) -> bool:
    suffix_set = set(AUDIO_SUFFIXES)
    try:
        return any(
            p.is_file() and p.suffix.lower() in suffix_set
            for p in directory.rglob("*")
            if not any(part.startswith(".") for part in p.relative_to(directory).parts)
        )
    except OSError:
        return False


def _legacy_bindy_home() -> Path | None:
    """Odczytaj BINDY_HOME ze starej konfiguracji ~/.config/bindy/config (jeśli jest)."""
    legacy = CONFIG_HOME / "bindy" / "config"
    try:
        text = legacy.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() != "BINDY_HOME":
            continue
        value = value.strip().strip('"').strip("'")
        if not value:
            return None
        path = Path(os.path.expandvars(os.path.expanduser(value)))
        if path.is_dir() and _audio_like(path):
            return path
    return None


def detect_sounds_dir() -> str:
    legacy = _legacy_bindy_home()
    if legacy is not None:
        return str(legacy)
    DEFAULT_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    return str(DEFAULT_SOUNDS_DIR)


def _clamp_volume(value: Any, default: int = 100) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(150, number))


def load_config() -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    source = CONFIG_FILE if CONFIG_FILE.is_file() else LEGACY_CONFIG_FILE
    try:
        loaded = json.loads(source.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            config.update(loaded)
    except (OSError, ValueError):
        pass

    if not isinstance(config.get("sounds_dir"), str) or not config["sounds_dir"]:
        config["sounds_dir"] = detect_sounds_dir()
    config["sounds_dir"] = str(Path(os.path.expandvars(os.path.expanduser(config["sounds_dir"]))))
    config["sounds_dirs"] = _normalize_sound_dirs(config.get("sounds_dirs"), config["sounds_dir"])
    if not isinstance(config.get("mic_source"), str):
        config["mic_source"] = ""
    if not isinstance(config.get("output_sink"), str):
        config["output_sink"] = ""
    if not isinstance(config.get("audio_enabled"), bool):
        config["audio_enabled"] = True
    if not isinstance(config.get("apps_audio"), bool):
        config["apps_audio"] = False
    config["bind_volume"] = _clamp_volume(config.get("bind_volume", 100))
    config["mic_volume"] = _clamp_volume(config.get("mic_volume", 100))
    return config


def save_config(config: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)


def _script(kind: str, filename: str) -> str:
    env_name = "FUSIONLINE_AUDIO_SCRIPT" if kind == "audio" else "FUSIONLINE_PLAY_SCRIPT"
    candidates: list[Path] = []
    env_value = os.environ.get(env_name) or os.environ.get(env_name.replace("FUSIONLINE_", "BINDYMIX_"))
    if env_value:
        candidates.append(Path(env_value).expanduser())
    candidates.append(PACKAGE_ROOT / "scripts" / filename)
    # Zgodność ze starszą instalacją Bindy, gdy skrypty nie leżą obok aplikacji.
    if kind == "audio":
        candidates.append(Path.home() / ".local" / "bin" / "bindy-audio.sh")
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return str(candidates[0])


def audio_script() -> str:
    return _script("audio", "bindy-audio.sh")


def play_script() -> str:
    return _script("play", "bindy-play")


def launcher_path() -> str:
    """Ścieżka do działającego programu fusionline (do wpisu autostartu)."""
    env_value = os.environ.get("FUSIONLINE_BIN") or os.environ.get("BINDYMIX_BIN")
    if env_value:
        candidate = Path(env_value).expanduser()
        if candidate.is_file():
            return str(candidate)
    installed = Path.home() / ".local" / "bin" / "fusionline"
    if installed.is_file() and os.access(installed, os.X_OK):
        return str(installed)
    dev = PACKAGE_ROOT / "bin" / "fusionline"
    if dev.is_file():
        return str(dev)
    return str(installed)


def _exec_quote(value: str) -> str:
    """Bezpieczny zapis ścieżki w polu Exec pliku .desktop."""
    if not any(ch in value for ch in ' \t\n"\'\\><~|&;$*?#()`'):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def is_autostart_enabled() -> bool:
    return AUTOSTART_FILE.is_file() or LEGACY_AUTOSTART_FILE.is_file()


def set_autostart(enabled: bool, launcher: str | None = None) -> None:
    """Włącza/wyłącza autostart wirtualnego mikrofonu po zalogowaniu."""
    if not enabled:
        for path in (AUTOSTART_FILE, LEGACY_AUTOSTART_FILE):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        return
    target = launcher or launcher_path()
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=FusionLine audio (wirtualny mikrofon)\n"
        "Comment=Wirtualny mikrofon FusionLine — uruchamiany po zalogowaniu\n"
        f"Exec={_exec_quote(target)} --apply-audio\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    AUTOSTART_FILE.write_text(content, encoding="utf-8")


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def _normalize_sound_dirs(value: Any, primary: str) -> list[str]:
    """Dodatkowe foldery z bindami — bez duplikatów i bez folderu głównego."""
    if not isinstance(value, (list, tuple)):
        return []
    primary_path = Path(primary).resolve()
    result: list[str] = []
    seen = {primary_path}
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            continue
        path = Path(os.path.expandvars(os.path.expanduser(entry.strip())))
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        result.append(str(path))
    return result


def add_sound_sources(config: dict[str, Any], directories: list[str | Path]) -> list[str]:
    """Dopisuje foldery jako źródła bindów (bez kopiowania plików)."""
    candidates = [*config.get("sounds_dirs", []), *(str(item) for item in directories)]
    config["sounds_dirs"] = _normalize_sound_dirs(candidates, str(config.get("sounds_dir") or ""))
    return list(config["sounds_dirs"])


def library_roots(config: dict[str, Any]) -> list[Path]:
    """Wszystkie foldery źródłowe biblioteki: główny i dodatkowe."""
    roots = [Path(config["sounds_dir"]).expanduser()]
    for extra in config.get("sounds_dirs", []):
        roots.append(Path(extra).expanduser())
    return roots


def list_sound_files(directory: str | Path) -> list[Path]:
    """Pliki audio z folderu i jego podfolderów, posortowane naturalnie po ścieżce."""
    path = Path(directory).expanduser()
    if not path.is_dir():
        return []
    suffix_set = set(AUDIO_SUFFIXES)
    files: list[Path] = []
    try:
        for entry in path.rglob("*"):
            try:
                relative = entry.relative_to(path)
            except ValueError:
                continue
            if any(part.startswith(".") for part in relative.parts):
                continue
            if entry.is_file() and entry.suffix.lower() in suffix_set:
                files.append(entry)
    except OSError:
        return []
    return sorted(files, key=lambda entry: _path_key(entry.relative_to(path)))


def list_library_sounds(config: dict[str, Any]) -> list[Path]:
    """Wszystkie dźwięki ze źródeł biblioteki (bez duplikatów po ścieżce)."""
    files: list[Path] = []
    seen: set[Path] = set()
    for root in library_roots(config):
        for entry in list_sound_files(root):
            resolved = entry.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            files.append(entry)
    return sorted(files, key=lambda entry: _path_key(entry))


def sound_folder_label(file_path: str | Path, config: dict[str, Any]) -> str:
    """Czytelna nazwa folderu dźwięku względem jego źródła (np. 'Bindy1')."""
    path = Path(file_path)
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    for root in library_roots(config):
        root_path = Path(root)
        try:
            relative = path.relative_to(root_path)
        except ValueError:
            try:
                relative = resolved.relative_to(root_path.resolve())
            except ValueError:
                continue
        folder_parts = relative.parts[:-1]
        if folder_parts:
            return "/".join(folder_parts)
        return root_path.name
    return ""


def _path_key(path: Path) -> list[Any]:
    key: list[Any] = []
    for part in path.parts:
        key.extend(_natural_key(part))
    return key


def _natural_key(text: str) -> list[Any]:
    parts = re.split(r"(\d+)", text.casefold())
    return [int(part) if part.isdigit() else part for part in parts]


def display_sound_name(stem: str) -> str:
    """Czytelna nazwa dźwięku z nazwy pliku: myślniki/podkreślniki -> spacje."""
    pretty = re.sub(r"[-_]+", " ", stem).strip()
    return pretty or stem
