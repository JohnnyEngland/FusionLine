"""Warstwa audio FusionLine: wykrywanie urządzeń, sterowanie skryptami i stan odtwarzania."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SINK_SOUNDS = "Bindy"
SINK_MIX = "BindyMix"
SINK_APPS = "BindyApps"
SOURCE_MIC = "BindyMic"
VIRTUAL_SINKS = frozenset({SINK_SOUNDS, SINK_MIX, SINK_APPS})
VIRTUAL_SOURCES = frozenset({SOURCE_MIC, f"{SINK_SOUNDS}.monitor", f"{SINK_MIX}.monitor", f"{SINK_APPS}.monitor"})


class BackendError(RuntimeError):
    """Błąd zgłaszany do interfejsu użytkownika."""


@dataclass(frozen=True)
class Device:
    name: str
    description: str


@dataclass(frozen=True)
class SystemAudioState:
    available: bool = True
    active: bool = False
    default_source: str = ""
    mics: tuple[Device, ...] = ()
    outputs: tuple[Device, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class Playback:
    pid: int
    file: str
    name: str


@dataclass(frozen=True)
class AppStream:
    """Strumień wyjściowy jednej aplikacji (pactl sink-input)."""

    index: int
    app: str
    title: str
    sink: str


def _run(argv: list[str], *, timeout: float = 5.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise BackendError(f"Nie znaleziono polecenia: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackendError(f"Przekroczono czas oczekiwania polecenia: {' '.join(argv[:2])}") from exc


def _pactl_json(command: str) -> list[dict[str, Any]]:
    proc = _run(["pactl", "--format=json", "list", command])
    if proc.returncode != 0:
        raise BackendError(proc.stderr.strip() or f"pactl nie odpowiedział (kod {proc.returncode})")
    try:
        data = json.loads(proc.stdout or "[]")
    except ValueError as exc:
        raise BackendError("Nieprawidłowa odpowiedź pactl (JSON)") from exc
    if not isinstance(data, list):
        raise BackendError("Nieprawidłowa odpowiedź pactl")
    return data


def _pactl_short(command: str) -> list[dict[str, str]]:
    proc = _run(["pactl", "list", "short", command])
    if proc.returncode != 0:
        raise BackendError(proc.stderr.strip() or "pactl nie odpowiedział")
    items: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) >= 2:
            items.append({"name": fields[1], "description": fields[1]})
    return items


def _pactl_items(command: str) -> list[dict[str, Any]]:
    try:
        return _pactl_json(command)
    except BackendError:
        # Starsze wersje pactl nie znają --format=json.
        return _pactl_short(command)


def _describe(entry: dict[str, Any]) -> str:
    name = str(entry.get("name") or "")
    description = str(entry.get("description") or "").strip()
    if not description or description == name:
        return name
    return description


def query_system() -> SystemAudioState:
    """Sprawdź urządzenia audio i to, czy wirtualny mikrofon FusionLine działa."""
    try:
        sources = _pactl_items("sources")
        sinks = _pactl_items("sinks")
        default_proc = _run(["pactl", "get-default-source"])
        default_source = default_proc.stdout.strip() if default_proc.returncode == 0 else ""
    except BackendError as exc:
        return SystemAudioState(available=False, error=str(exc))

    source_names: set[str] = set()
    mics: list[Device] = []
    for entry in sources:
        name = str(entry.get("name") or "")
        if not name:
            continue
        source_names.add(name)
        if name in VIRTUAL_SOURCES:
            continue
        # Źródła monitorujące są tylko kopią wyjścia, nie prawdziwym mikrofonem.
        if entry.get("monitor_source") or name.endswith(".monitor"):
            continue
        mics.append(Device(name=name, description=_describe(entry)))

    sink_names: set[str] = set()
    outputs: list[Device] = []
    for entry in sinks:
        name = str(entry.get("name") or "")
        if not name:
            continue
        sink_names.add(name)
        if name in VIRTUAL_SINKS:
            continue
        outputs.append(Device(name=name, description=_describe(entry)))

    mics.sort(key=lambda device: device.description.casefold())
    outputs.sort(key=lambda device: device.description.casefold())

    active = SOURCE_MIC in source_names and SINK_SOUNDS in sink_names and SINK_MIX in sink_names
    return SystemAudioState(
        available=True,
        active=active,
        default_source=default_source,
        mics=tuple(mics),
        outputs=tuple(outputs),
    )


def _audio_env(config: dict[str, Any]) -> dict[str, str]:
    env = os.environ.copy()
    env["BINDY_MIC_SOURCE"] = str(config.get("mic_source") or "")
    env["BINDY_OUT_SINK"] = str(config.get("output_sink") or "")
    env["BINDY_SOUNDS_VOLUME"] = str(int(config.get("bind_volume", 100)))
    env["BINDY_MIC_VOLUME"] = str(int(config.get("mic_volume", 100)))
    env["BINDY_APPS_AUDIO"] = "1" if config.get("apps_audio") else "0"
    return env


def play_env(config: dict[str, Any]) -> dict[str, str]:
    env = _audio_env(config)
    env["BINDY_SOUNDS_DIR"] = str(config.get("sounds_dir") or "")
    env["BINDY_SOUNDS_DIRS"] = "\n".join(str(item) for item in (config.get("sounds_dirs") or []))
    return env


def _script_path(kind: str) -> str:
    from . import config as app_config

    if kind == "audio":
        return app_config.audio_script()
    return app_config.play_script()


def run_audio_action(config: dict[str, Any], action: str) -> str:
    script = _script_path("audio")
    if not os.path.isfile(script) or not os.access(script, os.X_OK):
        raise BackendError(f"Brak skryptu audio: {script}")
    try:
        proc = subprocess.run(
            [script, action],
            env=_audio_env(config),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError as exc:
        raise BackendError(f"Nie można uruchomić skryptu audio: {script}") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackendError("Skrypt audio nie zdążył zakończyć działania.") from exc
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip() or f"kod błędu {proc.returncode}"
        raise BackendError(message)
    return proc.stdout.strip()


def start_audio(config: dict[str, Any]) -> str:
    return run_audio_action(config, "start")


def stop_audio(config: dict[str, Any]) -> str:
    return run_audio_action(config, "stop")


def set_sink_volume(sink: str, percent: int) -> None:
    try:
        _run(["pactl", "set-sink-volume", sink, f"{int(percent)}%"], timeout=3.0)
    except BackendError:
        pass


def apply_volumes(config: dict[str, Any]) -> None:
    set_sink_volume(SINK_SOUNDS, int(config.get("bind_volume", 100)))
    set_sink_volume(SINK_MIX, int(config.get("mic_volume", 100)))


def _is_voice_stream(props: dict[str, Any]) -> bool:
    """Głos innych osób (Discord/WebRTC) — nigdy nie może wrócić do mikrofonu."""
    app = str(props.get("application.name") or "").casefold()
    binary = str(props.get("application.process.binary") or "").casefold()
    media = str(props.get("media.name") or "").casefold()
    if "webrtc voiceengine" in app or "webrtc voiceengine" in media:
        return True
    return media == "playstream" and ("discord" in app or "discord" in binary)


def list_app_streams() -> tuple[AppStream, ...]:
    """Aplikacje aktualnie odtwarzające dźwięk (bez naszych pętli, bindów i głosu rozmówców)."""
    try:
        inputs = _pactl_json("sink-inputs")
        sinks = _pactl_json("sinks")
    except BackendError:
        return ()
    sink_names = {int(entry.get("index", -1)): str(entry.get("name") or "") for entry in sinks}
    streams: list[AppStream] = []
    for entry in inputs:
        try:
            index = int(entry["index"])
        except (KeyError, TypeError, ValueError):
            continue
        props = entry.get("properties") or {}
        if _is_voice_stream(props):
            continue
        sink = sink_names.get(int(entry.get("sink", -1)), "")
        app = str(props.get("application.name") or "").strip()
        title = str(props.get("media.name") or "").strip()
        # Wewnętrzne pętle FusionLine i odtwarzacz bindów nie są wybieralne.
        if sink == SINK_SOUNDS:
            continue
        if not app and title.startswith("loopback-"):
            continue
        if not app:
            app = str(props.get("application.process.binary") or "").strip() or "Aplikacja"
        streams.append(AppStream(index=index, app=app, title=title, sink=sink))
    streams.sort(key=lambda stream: (stream.app.casefold(), stream.title.casefold(), stream.index))
    return tuple(streams)


def move_app_stream(index: int, sink: str) -> None:
    """Przenieś dźwięk jednej aplikacji na wskazane wyjście."""
    proc = _run(["pactl", "move-sink-input", str(int(index)), sink], timeout=5.0)
    if proc.returncode != 0:
        raise BackendError(proc.stderr.strip() or f"nie można przenieść aplikacji na {sink}")


def protect_voice_streams() -> None:
    """Pilnuje, by głos rozmówców nie trafił do BindyApps i nie wrócił do mikrofonu."""
    try:
        inputs = _pactl_json("sink-inputs")
        sinks = _pactl_json("sinks")
        default_proc = _run(["pactl", "get-default-sink"])
    except BackendError:
        return
    sink_names = {int(entry.get("index", -1)): str(entry.get("name") or "") for entry in sinks}
    physical = [
        str(entry.get("name") or "")
        for entry in sinks
        if str(entry.get("name") or "") and str(entry.get("name")) not in VIRTUAL_SINKS
    ]
    default_sink = default_proc.stdout.strip() if default_proc.returncode == 0 else ""
    fallback = default_sink if default_sink in physical else (physical[0] if physical else "")
    if not fallback:
        return
    if default_sink == SINK_APPS:
        _run(["pactl", "set-default-sink", fallback], timeout=5.0)
    for entry in inputs:
        try:
            index = int(entry["index"])
        except (KeyError, TypeError, ValueError):
            continue
        props = entry.get("properties") or {}
        if sink_names.get(int(entry.get("sink", -1))) == SINK_APPS and _is_voice_stream(props):
            try:
                move_app_stream(index, fallback)
            except BackendError:
                pass


def _reap(proc: subprocess.Popen[Any]) -> None:
    try:
        proc.wait()
    except Exception:
        pass


def spawn_detached(argv: list[str], env: dict[str, str] | None = None) -> subprocess.Popen[Any]:
    try:
        proc = subprocess.Popen(
            argv,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        raise BackendError(f"Nie znaleziono polecenia: {argv[0]}") from exc
    threading.Thread(target=_reap, args=(proc,), daemon=True).start()
    return proc


def play_sound(config: dict[str, Any], sound: str) -> None:
    """Uruchom bindy-play w tle. Sam bindy-play obsługuje toggle i czekanie na odtwarzacz."""
    script = _script_path("play")
    if not os.path.isfile(script) or not os.access(script, os.X_OK):
        raise BackendError(f"Brak skryptu odtwarzania: {script}")
    # Sprawdź wcześniej ścieżkę, żeby literówka nie kończyła się cichym błędem w tle.
    if os.path.isabs(sound):
        if not os.path.isfile(sound):
            raise BackendError(f"Plik dźwięku nie istnieje: {sound}")
    else:
        proc = _run([script, "--list"], timeout=5.0)
        names = {line.casefold() for line in proc.stdout.splitlines()} if proc.returncode == 0 else set()
        query = Path(sound).stem.casefold()
        if names and query not in names:
            raise BackendError(f"Nie znaleziono dźwięku w bibliotece: {sound}")
    spawn_detached([script, sound], env=play_env(config))


def stop_sound(config: dict[str, Any]) -> None:
    script = _script_path("play")
    if not os.path.isfile(script) or not os.access(script, os.X_OK):
        raise BackendError(f"Brak skryptu odtwarzania: {script}")
    spawn_detached([script, "--stop"], env=play_env(config))


def runtime_playback_dir() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / "bindy-play"
    return Path("/tmp") / f"bindy-play-{os.getuid()}"


def _is_player_cmdline(cmdline: str) -> bool:
    return any(
        marker in cmdline
        for marker in (
            f"pulse/{SINK_SOUNDS}",
            f"--target={SINK_SOUNDS}",
            f"--device={SINK_SOUNDS}",
        )
    )


def current_playback() -> Playback | None:
    """Odczytaj aktualnie grający dźwięk ze stanu bindy-play (bez uruchamiania procesów)."""
    state_dir = runtime_playback_dir()
    try:
        pid = int((state_dir / "current.pid").read_text(encoding="utf-8").strip())
        file_path = (state_dir / "current.file").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    if not file_path:
        return None
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return None
    if not _is_player_cmdline(cmdline):
        return None
    from . import config as app_config

    return Playback(pid=pid, file=file_path, name=app_config.display_sound_name(Path(file_path).stem))


def wait_for_playback_state(timeout: float = 1.0) -> Playback | None:
    """Krótko poczekaj, aż bindy-play zapisze stan (przydatne w testach)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        playback = current_playback()
        if playback is not None:
            return playback
        time.sleep(0.05)
    return None
