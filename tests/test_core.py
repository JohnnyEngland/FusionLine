"""Testy jednostkowe części niewymagającej działającego PipeWire ani ekranu."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fusionline import backend, config


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config_home = self.root / "xdg-config"
        self.data_home = self.root / "xdg-data"
        self.config_dir = self.config_home / "fusionline"
        self.config_file = self.config_dir / "config.json"
        self.autostart_file = self.config_home / "autostart" / "fusionline-audio.desktop"
        self.legacy_config_file = self.config_home / "bindymix" / "config.json"
        self.legacy_autostart_file = self.config_home / "autostart" / "bindy-audio.desktop"
        self.default_sounds = self.data_home / "bindy" / "sounds"
        self.patches = [
            mock.patch.object(config, "CONFIG_HOME", self.config_home),
            mock.patch.object(config, "DATA_HOME", self.data_home),
            mock.patch.object(config, "CONFIG_DIR", self.config_dir),
            mock.patch.object(config, "CONFIG_FILE", self.config_file),
            mock.patch.object(config, "LEGACY_CONFIG_FILE", self.legacy_config_file),
            mock.patch.object(config, "AUTOSTART_FILE", self.autostart_file),
            mock.patch.object(config, "LEGACY_AUTOSTART_FILE", self.legacy_autostart_file),
            mock.patch.object(config, "DEFAULT_SOUNDS_DIR", self.default_sounds),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_defaults_create_sounds_dir(self) -> None:
        cfg = config.load_config()
        self.assertEqual(cfg["sounds_dir"], str(self.default_sounds))
        self.assertTrue(self.default_sounds.is_dir())
        self.assertEqual(cfg["bind_volume"], 100)
        self.assertEqual(cfg["mic_volume"], 100)
        self.assertTrue(cfg["audio_enabled"])
        self.assertFalse(cfg["apps_audio"])
        self.assertEqual(cfg["mic_source"], "")
        self.assertEqual(cfg["output_sink"], "")
        self.assertEqual(cfg["sounds_dirs"], [])

    def test_save_and_load_roundtrip_with_clamping(self) -> None:
        cfg = config.load_config()
        cfg.update(
            {
                "sounds_dir": str(self.root / "moje dzwieki"),
                "mic_source": "alsa_input.example",
                "output_sink": "alsa_output.example",
                "bind_volume": 999,
                "mic_volume": -5,
                "audio_enabled": False,
                "apps_audio": True,
            }
        )
        config.save_config(cfg)
        loaded = config.load_config()
        self.assertEqual(loaded["bind_volume"], 150)
        self.assertEqual(loaded["mic_volume"], 0)
        self.assertFalse(loaded["audio_enabled"])
        self.assertTrue(loaded["apps_audio"])
        self.assertEqual(loaded["mic_source"], "alsa_input.example")
        self.assertEqual(loaded["output_sink"], "alsa_output.example")
        self.assertTrue(self.config_file.is_file())

    def test_invalid_values_are_repaired(self) -> None:
        self.config_dir.mkdir(parents=True)
        self.config_file.write_text(
            json.dumps(
                {
                    "sounds_dir": 123,
                    "mic_source": None,
                    "output_sink": 42,
                    "bind_volume": "nie-liczba",
                    "mic_volume": None,
                    "audio_enabled": "tak",
                    "apps_audio": "tak",
                    "sounds_dirs": "nie-lista",
                }
            ),
            encoding="utf-8",
        )
        cfg = config.load_config()
        self.assertEqual(cfg["sounds_dirs"], [])
        self.assertEqual(cfg["sounds_dir"], str(self.default_sounds))
        self.assertEqual(cfg["mic_source"], "")
        self.assertEqual(cfg["output_sink"], "")
        self.assertEqual(cfg["bind_volume"], 100)
        self.assertEqual(cfg["mic_volume"], 100)
        self.assertTrue(cfg["audio_enabled"])
        self.assertFalse(cfg["apps_audio"])

    def test_legacy_bindy_home_migration(self) -> None:
        legacy_sounds = self.root / "dysk" / "Bindy"
        legacy_sounds.mkdir(parents=True)
        (legacy_sounds / "test.mp3").write_bytes(b"x")
        legacy_config = self.config_home / "bindy" / "config"
        legacy_config.parent.mkdir(parents=True)
        legacy_config.write_text(f"BINDY_HOME={legacy_sounds}\n", encoding="utf-8")
        cfg = config.load_config()
        self.assertEqual(cfg["sounds_dir"], str(legacy_sounds))

    def test_legacy_home_requires_audio_files(self) -> None:
        empty_dir = self.root / "pusty"
        empty_dir.mkdir()
        legacy_config = self.config_home / "bindy" / "config"
        legacy_config.parent.mkdir(parents=True)
        legacy_config.write_text(f"BINDY_HOME={empty_dir}\n", encoding="utf-8")
        cfg = config.load_config()
        self.assertEqual(cfg["sounds_dir"], str(self.default_sounds))

    def test_legacy_config_is_loaded_when_new_config_missing(self) -> None:
        self.legacy_config_file.parent.mkdir(parents=True)
        self.legacy_config_file.write_text(
            json.dumps({"sounds_dir": "/mnt/hdd/Bindy", "bind_volume": 75, "apps_audio": True}),
            encoding="utf-8",
        )
        cfg = config.load_config()
        self.assertEqual(cfg["sounds_dir"], "/mnt/hdd/Bindy")
        self.assertEqual(cfg["bind_volume"], 75)
        self.assertTrue(cfg["apps_audio"])

    def test_autostart_enable_and_disable(self) -> None:
        config.set_autostart(True, launcher="/home/user/My Apps/fusionline")
        self.assertTrue(self.autostart_file.is_file())
        text = self.autostart_file.read_text(encoding="utf-8")
        self.assertIn('Exec="/home/user/My Apps/fusionline" --apply-audio', text)
        self.assertIn("NoDisplay=true", text)
        self.legacy_autostart_file.write_text("[Desktop Entry]\n", encoding="utf-8")
        self.assertTrue(config.is_autostart_enabled())
        config.set_autostart(False)
        self.assertFalse(self.autostart_file.exists())
        self.assertFalse(self.legacy_autostart_file.exists())
        # Wyłączenie po raz drugi nie może rzucać błędu.
        config.set_autostart(False)


class SoundLibraryTests(unittest.TestCase):
    def test_list_sound_files_scans_subfolders_and_filters(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("utwor-10.MP3", "utwor-2.ogg", "utwor-1.wav", "notatka.txt", ".ukryty.mp3"):
                (root / name).write_bytes(b"x")
            nested = root / "podkatalog"
            nested.mkdir()
            (nested / "w-srodku.mp3").write_bytes(b"x")
            (nested / ".ukryty-folder").mkdir()
            (nested / ".ukryty-folder" / "też-ukryty.mp3").write_bytes(b"x")
            (root / "folder.mp3").mkdir()
            files = config.list_sound_files(root)
            self.assertEqual(
                [item.relative_to(root).as_posix() for item in files],
                [
                    "podkatalog/w-srodku.mp3",
                    "utwor-1.wav",
                    "utwor-2.ogg",
                    "utwor-10.MP3",
                ],
            )

    def test_missing_directory_is_empty(self) -> None:
        self.assertEqual(config.list_sound_files("/nie/ma/takiego/katalogu"), [])

    def test_display_sound_name(self) -> None:
        self.assertEqual(config.display_sound_name("do-lewiatana_jeden-krok"), "do lewiatana jeden krok")
        self.assertEqual(config.display_sound_name("sus-violin"), "sus violin")
        self.assertEqual(config.display_sound_name("---"), "---")

    def test_extra_sources_and_folder_labels(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            primary = root / "Bindy"
            extra = root / "Inne bindy"
            nested = primary / "Bindy1"
            nested.mkdir(parents=True)
            extra.mkdir()
            (nested / "bmw-bong.mp3").write_bytes(b"x")
            (extra / "extra-sound.ogg").write_bytes(b"x")
            cfg = {
                "sounds_dir": str(primary),
                "sounds_dirs": [str(extra), str(primary), str(extra)],
            }
            cfg["sounds_dirs"] = config._normalize_sound_dirs(cfg["sounds_dirs"], cfg["sounds_dir"])
            self.assertEqual(cfg["sounds_dirs"], [str(extra)])
            sounds = config.list_library_sounds(cfg)
            self.assertEqual([item.name for item in sounds], ["bmw-bong.mp3", "extra-sound.ogg"])
            self.assertEqual(config.sound_folder_label(sounds[0], cfg), "Bindy1")
            self.assertEqual(config.sound_folder_label(sounds[1], cfg), "Inne bindy")

    def test_add_sound_sources_deduplicates_and_skips_primary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = {"sounds_dir": str(root / "Bindy"), "sounds_dirs": []}
            (root / "Bindy").mkdir()
            (root / "Extra").mkdir()
            config.add_sound_sources(cfg, [cfg["sounds_dir"], root / "Extra", root / "Extra"])
            self.assertEqual(cfg["sounds_dirs"], [str(root / "Extra")])

    def test_play_env_passes_extra_sound_dirs(self) -> None:
        env = backend.play_env({"sounds_dir": "/mnt/hdd/Bindy", "sounds_dirs": ["/tmp/A", "/tmp/B"]})
        self.assertEqual(env["BINDY_SOUNDS_DIR"], "/mnt/hdd/Bindy")
        self.assertEqual(env["BINDY_SOUNDS_DIRS"], "/tmp/A\n/tmp/B")


class BackendPureTests(unittest.TestCase):
    @staticmethod
    def _completed(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["pactl"], returncode, stdout=stdout, stderr="")

    def test_query_system_parses_and_filters_devices(self) -> None:
        sources = [
            {
                "name": "alsa_output.speakers.analog-stereo.monitor",
                "description": "Monitor of Speakers",
                "monitor_source": "alsa_output.speakers.analog-stereo",
            },
            {
                "name": "alsa_input.usb-mic",
                "description": "USB Microphone Mono",
                "monitor_source": "",
            },
            {"name": "BindyMic", "description": "BindyMic", "monitor_source": ""},
            {"name": "Bindy.monitor", "description": "Monitor of Bindy", "monitor_source": "Bindy"},
            {"name": "BindyMix.monitor", "description": "Monitor of BindyMix", "monitor_source": "BindyMix"},
        ]
        sinks = [
            {"name": "alsa_output.speakers.analog-stereo", "description": "Speakers"},
            {"name": "Bindy", "description": "Bindy"},
            {"name": "BindyMix", "description": "BindyMix"},
        ]

        def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[:2] == ["pactl", "get-default-source"]:
                return self._completed("BindyMic\n")
            raise AssertionError(f"nieoczekiwane polecenie: {argv}")

        with mock.patch.object(backend, "_pactl_items", side_effect=[sources, sinks]), mock.patch.object(
            backend, "_run", side_effect=fake_run
        ):
            state = backend.query_system()

        self.assertTrue(state.available)
        self.assertTrue(state.active)
        self.assertEqual(state.default_source, "BindyMic")
        self.assertEqual([device.name for device in state.mics], ["alsa_input.usb-mic"])
        self.assertEqual(state.mics[0].description, "USB Microphone Mono")
        self.assertEqual([device.name for device in state.outputs], ["alsa_output.speakers.analog-stereo"])

    def test_query_system_inactive_when_virtual_sink_missing(self) -> None:
        sources = [{"name": "alsa_input.mic", "description": "Mic", "monitor_source": ""}]
        sinks = [{"name": "alsa_output.out", "description": "Out"}]
        with mock.patch.object(backend, "_pactl_items", side_effect=[sources, sinks]), mock.patch.object(
            backend, "_run", return_value=self._completed("alsa_input.mic\n")
        ):
            state = backend.query_system()
        self.assertTrue(state.available)
        self.assertFalse(state.active)
        self.assertEqual([device.name for device in state.outputs], ["alsa_output.out"])

    def test_query_system_reports_unavailable(self) -> None:
        with mock.patch.object(backend, "_pactl_items", side_effect=backend.BackendError("brak pactl")):
            state = backend.query_system()
        self.assertFalse(state.available)
        self.assertFalse(state.active)
        self.assertIn("brak pactl", state.error)

    def test_list_app_streams_filters_internal_streams(self) -> None:
        inputs = [
            {"index": 10, "sink": 53, "properties": {"application.name": "Firefox", "media.name": "YouTube"}},
            {"index": 11, "sink": 7154, "properties": {"application.name": "mpv", "media.name": "bmw-bong.mp3"}},
            {"index": 12, "sink": 7153, "properties": {"application.name": None, "media.name": "loopback-1-2 output"}},
            {"index": 13, "sink": 7155, "properties": {"application.name": "Spotify", "media.name": ""}},
            {
                "index": 14,
                "sink": 7155,
                "properties": {
                    "application.name": "WEBRTC VoiceEngine",
                    "application.process.binary": "Discord",
                    "media.name": "playStream",
                },
            },
        ]
        sinks = [
            {"index": 53, "name": "alsa_output.headphones"},
            {"index": 7153, "name": backend.SINK_MIX},
            {"index": 7155, "name": backend.SINK_APPS},
            {"index": 7154, "name": backend.SINK_SOUNDS},
        ]
        with mock.patch.object(backend, "_pactl_json", side_effect=[inputs, sinks]):
            streams = backend.list_app_streams()
        self.assertEqual([s.index for s in streams], [10, 13])
        self.assertEqual(streams[0].app, "Firefox")
        self.assertEqual(streams[0].sink, "alsa_output.headphones")
        self.assertEqual(streams[1].sink, backend.SINK_APPS)
        self.assertIn(backend.SINK_APPS, backend.VIRTUAL_SINKS)

    def test_protect_voice_streams_kicks_discord_out_of_bindy_apps(self) -> None:
        inputs = [
            {
                "index": 545,
                "sink": 7155,
                "properties": {
                    "application.name": "WEBRTC VoiceEngine",
                    "application.process.binary": "Discord",
                    "media.name": "playStream",
                },
            },
            {
                "index": 559,
                "sink": 7155,
                "properties": {"application.name": "Firefox", "media.name": "YouTube"},
            },
        ]
        sinks = [
            {"index": 53, "name": "alsa_output.headphones"},
            {"index": 7155, "name": backend.SINK_APPS},
        ]
        commands: list[list[str]] = []

        def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            commands.append(argv)
            if argv[:2] == ["pactl", "get-default-sink"]:
                return self._completed(backend.SINK_APPS + "\n")
            return self._completed()

        with mock.patch.object(backend, "_pactl_json", side_effect=[inputs, sinks]), mock.patch.object(
            backend, "_run", side_effect=fake_run
        ):
            backend.protect_voice_streams()

        self.assertIn(["pactl", "set-default-sink", "alsa_output.headphones"], commands)
        self.assertIn(["pactl", "move-sink-input", "545", "alsa_output.headphones"], commands)
        self.assertNotIn(["pactl", "move-sink-input", "559", "alsa_output.headphones"], commands)

    def test_move_app_stream_calls_pactl(self) -> None:
        with mock.patch.object(backend, "_run", return_value=self._completed()) as run:
            backend.move_app_stream(10, backend.SINK_APPS)
        run.assert_called_once_with(["pactl", "move-sink-input", "10", backend.SINK_APPS], timeout=5.0)

    def test_play_env_contains_configuration(self) -> None:
        env = backend.play_env(
            {
                "sounds_dir": "/muzyka/bindy",
                "mic_source": "mic1",
                "output_sink": "out1",
                "bind_volume": 80,
                "mic_volume": 120,
                "apps_audio": True,
            }
        )
        self.assertEqual(env["BINDY_SOUNDS_DIR"], "/muzyka/bindy")
        self.assertEqual(env["BINDY_MIC_SOURCE"], "mic1")
        self.assertEqual(env["BINDY_OUT_SINK"], "out1")
        self.assertEqual(env["BINDY_SOUNDS_VOLUME"], "80")
        self.assertEqual(env["BINDY_MIC_VOLUME"], "120")
        self.assertEqual(env["BINDY_APPS_AUDIO"], "1")


class SoundSourcesTests(unittest.TestCase):
    def setUp(self) -> None:
        # Import dopiero tutaj: window.py wymaga bibliotek GTK, ale nie ekranu.
        from fusionline import window

        self.window = window

    def test_register_sound_folders_adds_sources_without_copying(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            primary = root / "biblioteka"
            source_dir = root / "zrodlo"
            primary.mkdir()
            source_dir.mkdir()
            a = source_dir / "dzwiek.mp3"
            b = source_dir / "dzwiek.ogg"
            note = source_dir / "opis.txt"
            a.write_bytes(b"a")
            b.write_bytes(b"b")
            note.write_bytes(b"n")
            cfg = {"sounds_dir": str(primary), "sounds_dirs": []}
            new_dirs, audio_files, skipped = self.window._register_sound_folders(
                cfg, [a, b, note]
            )
            self.assertEqual(new_dirs, [source_dir])
            self.assertEqual((audio_files, skipped), (2, 1))
            self.assertEqual(cfg["sounds_dirs"], [str(source_dir)])
            self.assertEqual(sorted(p.name for p in source_dir.iterdir()), ["dzwiek.mp3", "dzwiek.ogg", "opis.txt"])
            self.assertEqual(list(primary.iterdir()), [])

            # Ponowne dodanie tych samych plików nic nie zmienia.
            again = self.window._register_sound_folders(cfg, [a, b])
            self.assertEqual(again, ([], 2, 0))
            self.assertEqual(cfg["sounds_dirs"], [str(source_dir)])

    def test_register_sound_folders_skips_primary_subfolders(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            nested = root / "Bindy1"
            nested.mkdir(parents=True)
            existing = nested / "utwor.mp3"
            existing.write_bytes(b"x")
            cfg = {"sounds_dir": str(root), "sounds_dirs": []}
            result = self.window._register_sound_folders(cfg, [existing])
            self.assertEqual(result, ([], 1, 0))
            self.assertEqual(cfg["sounds_dirs"], [])
            self.assertEqual(sorted(p.name for p in nested.iterdir()), ["utwor.mp3"])

    def test_group_sounds_by_folder(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            primary = root / "Bindy"
            b1 = primary / "Bindy1"
            b2 = primary / "Bindy2"
            extra = root / "Inne"
            for folder in (primary, b1, b2, extra):
                folder.mkdir(parents=True)
            (primary / "root.mp3").write_bytes(b"x")
            (b1 / "jeden.mp3").write_bytes(b"x")
            (b1 / "dwa.mp3").write_bytes(b"x")
            (b2 / "trzy.mp3").write_bytes(b"x")
            (extra / "cztery.mp3").write_bytes(b"x")
            cfg = {"sounds_dir": str(primary), "sounds_dirs": [str(extra)]}
            groups = self.window._group_sounds_by_folder(cfg)
            self.assertEqual(
                [(label, sorted(p.name for p in items)) for label, _, items in groups],
                [
                    ("Bindy", ["root.mp3"]),
                    ("Bindy1", ["dwa.mp3", "jeden.mp3"]),
                    ("Bindy2", ["trzy.mp3"]),
                    ("Inne", ["cztery.mp3"]),
                ],
            )
            self.assertEqual(groups[1][1], str(b1.resolve()))

    def test_device_choices_marks_duplicates_and_missing_selection(self) -> None:
        devices = (
            backend.Device("alsa_input.a", "USB Audio"),
            backend.Device("alsa_input.b", "USB Audio"),
            backend.Device("alsa_input.c", "Built-in Mic"),
        )
        choices = self.window.FusionLineWindow._device_choices(devices, "usb-missing", "Automatycznie")
        self.assertEqual(choices[0], ("", "Automatycznie"))
        self.assertEqual(choices[1], ("alsa_input.a", "USB Audio — alsa_input.a"))
        self.assertEqual(choices[3], ("alsa_input.c", "Built-in Mic"))
        self.assertEqual(choices[4], ("usb-missing", "usb-missing (niedostępny)"))


if __name__ == "__main__":
    unittest.main()
