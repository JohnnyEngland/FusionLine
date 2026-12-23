"""Polecenia CLI FusionLine (bez importowania GTK)."""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fusionline",
        description="FusionLine — mikrofon wirtualny i soundboard dla PipeWire.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--play", metavar="NAZWA", help="odtwórz dźwięk (ponowne wywołanie tego samego zatrzymuje go)")
    group.add_argument("--stop", action="store_true", help="zatrzymaj aktualnie odtwarzany dźwięk")
    group.add_argument("--list", action="store_true", help="wypisz dźwięki z biblioteki")
    group.add_argument("--apply-audio", action="store_true", help="włącz wirtualny mikrofon z zapisaną konfiguracją")
    group.add_argument("--enable-autostart", action="store_true", help="włącz uruchamianie audio po zalogowaniu")
    group.add_argument("--disable-autostart", action="store_true", help="wyłącz uruchamianie audio po zalogowaniu")
    parser.add_argument("--version", action="version", version=f"FusionLine {__version__}")
    return parser


def _exec_play_script(script: str, args: list[str], env: dict[str, str]) -> int:
    if not os.path.isfile(script) or not os.access(script, os.X_OK):
        print(f"fusionline: brak skryptu odtwarzania: {script}", file=sys.stderr)
        return 1
    try:
        os.execve(script, [script, *args], env)
    except OSError as exc:
        print(f"fusionline: nie można uruchomić {script}: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int | None:
    """Obsłuż tryb CLI. Zwraca None, gdy należy uruchomić GUI."""
    parser = _build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    # Brak opcji trybu CLI oznacza zwykłe uruchomienie okna aplikacji.
    if not any(
        (
            args.play is not None,
            args.stop,
            args.list,
            args.apply_audio,
            args.enable_autostart,
            args.disable_autostart,
        )
    ):
        return None

    from . import backend, config

    cfg = config.load_config()

    if args.play is not None:
        return _exec_play_script(config.play_script(), [args.play], backend.play_env(cfg))
    if args.stop:
        return _exec_play_script(config.play_script(), ["--stop"], backend.play_env(cfg))
    if args.list:
        return _exec_play_script(config.play_script(), ["--list"], backend.play_env(cfg))
    if args.apply_audio:
        config.save_config(cfg)
        try:
            output = backend.start_audio(cfg)
        except backend.BackendError as exc:
            print(f"fusionline: nie udało się włączyć audio: {exc}", file=sys.stderr)
            return 1
        if output:
            print(output)
        return 0
    if args.enable_autostart:
        config.set_autostart(True)
        print(f"Włączono autostart: {config.AUTOSTART_FILE}")
        return 0
    if args.disable_autostart:
        config.set_autostart(False)
        print("Wyłączono autostart.")
        return 0
    return 0
