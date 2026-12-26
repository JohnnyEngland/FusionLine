#!/usr/bin/env bash
# bindy-audio.sh
# Tworzy wirtualne urządzenia audio dla Bindy:
#   Bindy    – tu trafiają dźwięki z bindów (bindy-play / mpv --audio-device=pulse/Bindy)
#   BindyMix – wewnętrzny miks Twojego mikrofonu i bindów
#   BindyMic – wirtualny mikrofon (remap BindyMix), ustawiany jako DOMYŚLNE wejście
#              systemowe, więc Discord (z wejściem "Default") odbiera go jak mikrofon.
# Pętle: mikrofon -> BindyMix, Bindy -> słuchawki (odsłuch) oraz:
#   - Bindy -> BindyMix (bindy dla rozmówców),
#   - z BINDY_APPS_AUDIO=1 dodatkowo:
#       BindyApps -> BindyMix (wybrane aplikacje dla rozmówców)
#       BindyApps -> słuchawki (żebyś Ty też je słyszał)
#     aplikacje wybiera się w GUI FusionLine albo ustawiając ich wyjście na BindyApps.
#
# Użycie:
#   ./bindy-audio.sh start      # uruchom (domyślne)
#   ./bindy-audio.sh stop       # zatrzymaj i przywróć poprzednie domyślne wejście
#   ./bindy-audio.sh restart    # przeładuj
#   ./bindy-audio.sh install    # skopiuj do ~/.local/bin, dodaj autostart i uruchom

set -euo pipefail

SINK_SOUNDS="Bindy"
SINK_MIX="BindyMix"
SINK_APPS="BindyApps"
SOURCE_MIC="BindyMic"
DESC_SOUNDS="Bindy (dźwięki z bindów)"
DESC_MIX="BindyMix (mikrofon + bindy)"
DESC_APPS="BindyApps (wybrane aplikacje dla mikrofonu)"
DESC_MIC="BindyMic (mikrofon + bindy)"
LATENCY_MS=20
# Opcjonalne wymuszenie urządzeń i poziomów (używane przez GUI FusionLine).
MIC_OVERRIDE="${BINDY_MIC_SOURCE:-}"
OUT_OVERRIDE="${BINDY_OUT_SINK:-}"
sanitize_volume() {
	local v="${1:-100}"
	[[ "$v" =~ ^[0-9]{1,3}$ ]] || v=100
	(( v > 150 )) && v=150
	printf '%s' "$v"
}
VOL_SOUNDS=$(sanitize_volume "${BINDY_SOUNDS_VOLUME:-100}")
VOL_MIX=$(sanitize_volume "${BINDY_MIC_VOLUME:-100}")
APPS_AUDIO=0
case "${BINDY_APPS_AUDIO:-0}" in
	1|yes|true|on) APPS_AUDIO=1 ;;
esac

STATE_DIR="${XDG_RUNTIME_DIR:-/tmp}/bindy-audio"
LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/bindy-audio.lock"
INSTALL_BIN="$HOME/.local/bin/bindy-audio.sh"
AUTOSTART="$HOME/.config/autostart/bindy-audio.desktop"

die() { echo "Błąd: $*" >&2; exit 1; }
require() { command -v "$1" >/dev/null 2>&1 || die "brak polecenia: $1"; }

wait_for_pulse() {
	local i
	for i in {1..40}; do
		if pactl info >/dev/null 2>&1; then
			return 0
		fi
		sleep 0.25
	done
	return 1
}

acquire_lock() {
	mkdir -p "$(dirname "$LOCK_FILE")"
	if command -v flock >/dev/null 2>&1; then
		exec 9>"$LOCK_FILE"
		flock -w 15 9 || true
	fi
}

save_id() { printf '%s\n' "$2" > "$STATE_DIR/$1.id"; }
unload_id() { pactl unload-module "$1" 2>/dev/null || true; }

source_exists() {
	pactl list short sources 2>/dev/null | awk -F'\t' '{print $2}' | grep -Fxq "$1"
}

sink_exists() {
	pactl list short sinks 2>/dev/null | awk -F'\t' '{print $2}' | grep -Fxq "$1"
}

cleanup_modules() {
	# Usuwa moduły Bindy także wtedy, gdy zniknęły pliki stanu.
	pactl list short modules 2>/dev/null | awk -F'\t' '
		($2=="module-null-sink" && ($3 ~ /sink_name=Bindy( |$)/ || $3 ~ /sink_name=BindyMix( |$)/ || $3 ~ /sink_name=BindyApps( |$)/)) ||
		($2=="module-loopback" && ($3 ~ /source=Bindy\.monitor/ || $3 ~ /source=BindyApps\.monitor/ || $3 ~ /sink=BindyMix( |$)/)) ||
		($2=="module-remap-source" && ($3 ~ /source_name=BindyMic( |$)/ || $3 ~ /master=BindyMix\.monitor/)) { print $1 }
	' | while read -r mid; do
		[[ -n "$mid" ]] && pactl unload-module "$mid" 2>/dev/null || true
	done
}

restore_app_streams() {
	# Zanim zniknie BindyApps, przenieś przekierowane aplikacje z powrotem na
	# domyślne wyjście, żeby ich dźwięk nie zamilkł.
	local target
	target=$(pactl get-default-sink 2>/dev/null || true)
	case "$target" in
		"$SINK_SOUNDS"|"$SINK_MIX"|"$SINK_APPS"|"") target="" ;;
	esac
	if [[ -z "$target" ]]; then
		target=$(pactl list short sinks 2>/dev/null | awk -v a="$SINK_SOUNDS" -v b="$SINK_MIX" -v c="$SINK_APPS" \
			'$2 != a && $2 != b && $2 != c { print $2; exit }')
	fi
	[[ -z "$target" ]] && return 0
	local apps_idx
	apps_idx=$(pactl list short sinks 2>/dev/null | awk -F'\t' -v apps="$SINK_APPS" '$2 == apps { print $1; exit }')
	[[ -z "$apps_idx" ]] && return 0
	pactl list short sink-inputs 2>/dev/null | awk -F'\t' -v apps="$apps_idx" '$2 == apps { print $1 }' |
		while read -r idx; do
			[[ -n "$idx" ]] && pactl move-sink-input "$idx" "$target" 2>/dev/null || true
		done
}

restore_default_source() {
	local prev=""
	if [[ -f "$STATE_DIR/prev-default-source" ]]; then
		prev=$(cat "$STATE_DIR/prev-default-source" 2>/dev/null || true)
		rm -f "$STATE_DIR/prev-default-source"
	fi
	if [[ -z "$prev" || "$prev" == "$SINK_MIX.monitor" || "$prev" == "$SINK_SOUNDS.monitor" || "$prev" == "$SOURCE_MIC" ]] || ! source_exists "$prev"; then
		return 0
	fi
	pactl set-default-source "$prev" 2>/dev/null || true
}

stop() {
	if command -v pactl >/dev/null 2>&1; then
		restore_app_streams
	fi
	if [[ -d "$STATE_DIR" ]]; then
		for f in "$STATE_DIR"/*.id; do
			[[ -e "$f" ]] || continue
			unload_id "$(cat "$f")"
			rm -f "$f"
		done
	fi
	if command -v pactl >/dev/null 2>&1; then
		cleanup_modules
	fi
	restore_default_source
}

start() {
	require pactl
	wait_for_pulse || die "PipeWire/PulseAudio nie odpowiada (pactl info)"
	stop
	mkdir -p "$STATE_DIR"

	# Zapamiętaj dotychczasowe domyślne wejście (prawdziwy mikrofon), żeby przy
	# zatrzymywaniu móc je przywrócić.
	local prev_source=""
	prev_source=$(pactl get-default-source 2>/dev/null || true)
	case "$prev_source" in
		"$SINK_SOUNDS.monitor"|"$SINK_MIX.monitor"|"$SOURCE_MIC"|"") prev_source="" ;;
	esac

	# 1. Wirtualne wyjście na dźwięki z bindów
	local id
	id=$(pactl load-module module-null-sink \
		sink_name="$SINK_SOUNDS" rate=48000 channels=2 \
		sink_properties="device.description='$DESC_SOUNDS'")
	save_id sounds "$id"

	# 2. Wirtualny "mikrofon" dla Discorda (miks prawdziwego mikrofonu i bindów)
	id=$(pactl load-module module-null-sink \
		sink_name="$SINK_MIX" rate=48000 channels=2 \
		sink_properties="device.description='$DESC_MIX'")
	save_id mix "$id"

	# 3. Wyjście do lokalnego odsłuchu (słuchawki/głośniki).
	#    Wyznaczamy je przed pętlami; monitor tego wyjścia NIE zasila mikrofonu —
	#    do miksu trafiają tylko wyraźnie wybrane strumienie aplikacji.
	local out="" candidate
	if [[ -n "$OUT_OVERRIDE" ]]; then
		case "$OUT_OVERRIDE" in
			"$SINK_SOUNDS"|"$SINK_MIX"|"$SINK_APPS"|"") ;;
			*) sink_exists "$OUT_OVERRIDE" && out="$OUT_OVERRIDE" ;;
		esac
	fi
	if [[ -z "$out" ]]; then
		candidate=$(pactl get-default-sink 2>/dev/null || true)
		case "$candidate" in
			"$SINK_SOUNDS"|"$SINK_MIX"|"$SINK_APPS"|"") ;;
			*) out="$candidate" ;;
		esac
	fi
	if [[ -z "$out" ]]; then
		out=$(pactl list short sinks | awk -v a="$SINK_SOUNDS" -v b="$SINK_MIX" -v c="$SINK_APPS" \
			'$2 != a && $2 != b && $2 != c { print $2; exit }')
	fi
	if [[ -z "$out" ]]; then
		echo "Uwaga: nie znaleziono wyjścia audio – bindy nie będą odsłuchiwane lokalnie." >&2
	fi

	# 4. Prawdziwy mikrofon -> BindyMix
	local mic=""
	if [[ -n "$MIC_OVERRIDE" ]]; then
		case "$MIC_OVERRIDE" in
			*.monitor|"$SOURCE_MIC"|"$SINK_SOUNDS.monitor"|"$SINK_MIX.monitor") ;;
			*) source_exists "$MIC_OVERRIDE" && mic="$MIC_OVERRIDE" ;;
		esac
	fi
	if [[ -z "$mic" ]]; then
		candidate="$prev_source"
		case "$candidate" in
			"") ;;
			*)
				if source_exists "$candidate"; then
					mic="$candidate"
				fi
				;;
		esac
	fi
	if [[ -z "$mic" ]]; then
		mic=$(pactl list short sources | awk -v a="$SINK_SOUNDS.monitor" -v b="$SINK_MIX.monitor" \
			'$2 != a && $2 != b && $2 !~ /\.monitor$/ { print $2; exit }')
	fi
	if [[ -n "$mic" ]]; then
		id=$(pactl load-module module-loopback \
			source="$mic" sink="$SINK_MIX" latency_msec="$LATENCY_MS" \
			source_dont_move=true)
		save_id mic-to-mix "$id"
	else
		echo "Uwaga: nie znaleziono mikrofonu – BindyMix będzie zawierał tylko bindy." >&2
	fi

	# 5. Dźwięki z bindów -> słuchawki/głośniki (żebyś Ty też je słyszał)
	if [[ -n "$out" ]]; then
		id=$(pactl load-module module-loopback \
			source="$SINK_SOUNDS.monitor" sink="$out" latency_msec="$LATENCY_MS" \
			sink_dont_move=true)
		save_id sounds-to-out "$id"
	fi

	# 6. Dźwięki z bindów -> BindyMix (to usłyszą inni na Discordzie)
	id=$(pactl load-module module-loopback \
		source="$SINK_SOUNDS.monitor" sink="$SINK_MIX" latency_msec="$LATENCY_MS")
	save_id sounds-to-mix "$id"

	# 7. Opcjonalne wyjście dla wybranych aplikacji: tylko to, co użytkownik
	#    przełączy do "BindyApps" (w GUI albo w ustawieniach systemu), trafia
	#    do miksu i jednocześnie do słuchawek.
	if ((APPS_AUDIO)); then
		id=$(pactl load-module module-null-sink \
			sink_name="$SINK_APPS" rate=48000 channels=2 \
			sink_properties="device.description='$DESC_APPS'")
		save_id apps "$id"

		# Wyjście startuje puste: nic nie może trafić do mikrofonu „z pamięci”
		# systemu (stream-restore), zwłaszcza głos rozmówców z Discorda.
		local target="$out"
		if [[ -z "$target" ]]; then
			target=$(pactl get-default-sink 2>/dev/null || true)
			case "$target" in
				"$SINK_SOUNDS"|"$SINK_MIX"|"$SINK_APPS"|"")
					target=$(pactl list short sinks | awk -v a="$SINK_SOUNDS" -v b="$SINK_MIX" -v c="$SINK_APPS" \
						'$2 != a && $2 != b && $2 != c { print $2; exit }')
					;;
			esac
		fi
		if [[ -n "$target" ]]; then
			pactl set-default-sink "$target" 2>/dev/null || true
			local idx
			while IFS= read -r idx; do
				[[ -n "$idx" ]] && pactl move-sink-input "$idx" "$target" 2>/dev/null || true
			done < <(pactl list sink-inputs | awk -v sink="$SINK_APPS" '
				/^Sink Input #/ { idx=$3; sub("#", "", idx); inside=1; found=0; next }
				/^$/ { if (inside && found) print idx; inside=0; next }
				inside && $1 == "Sink:" && $2 == sink { found=1 }
			')
		fi

		id=$(pactl load-module module-loopback \
			source="$SINK_APPS.monitor" sink="$SINK_MIX" latency_msec="$LATENCY_MS")
		save_id apps-to-mix "$id"

		if [[ -n "$out" ]]; then
			id=$(pactl load-module module-loopback \
				source="$SINK_APPS.monitor" sink="$out" latency_msec="$LATENCY_MS" \
				sink_dont_move=true)
			save_id apps-to-out "$id"
		else
			echo "Uwaga: brak wyjścia odsłuchu – wybrane aplikacje nie będą słyszalne lokalnie." >&2
		fi
		pactl set-sink-mute "$SINK_APPS" 0 2>/dev/null || true
		pactl set-sink-volume "$SINK_APPS" 100% 2>/dev/null || true
	fi

	# 8. Prawdziwy wirtualny mikrofon (źródło Audio/Source) na bazie BindyMix.
	#    Dzięki temu może być domyślnym wejściem systemowym i Discord widzi go
	#    jak zwykły mikrofon, a nie tylko "Monitor of ...".
	id=$(pactl load-module module-remap-source \
		master="$SINK_MIX.monitor" source_name="$SOURCE_MIC" \
		source_properties="device.description='$DESC_MIC'")
	save_id mic-remap "$id"

	# Stałe, przewidywalne poziomy głośności (możesz zmienić w pavucontrol
	# albo suwakami w FusionLine).
	pactl set-sink-mute "$SINK_SOUNDS" 0 2>/dev/null || true
	pactl set-sink-volume "$SINK_SOUNDS" "${VOL_SOUNDS}%" 2>/dev/null || true
	pactl set-sink-mute "$SINK_MIX" 0 2>/dev/null || true
	pactl set-sink-volume "$SINK_MIX" "${VOL_MIX}%" 2>/dev/null || true

	# 9. Ustaw BindyMic jako domyślne wejście systemowe – dzięki temu Discord
	#    (z ustawieniem "Default") korzysta z BindyMic jak z Twojego mikrofonu.
	#    Poczekaj, aż źródło będzie zarejestrowane w PipeWire (inaczej zmiana
	#    domyślnego wejścia zostanie zignorowana).
	local i
	for i in {1..40}; do
		source_exists "$SOURCE_MIC" && break
		sleep 0.05
	done
	if [[ -n "$prev_source" ]]; then
		printf '%s\n' "$prev_source" > "$STATE_DIR/prev-default-source"
	fi
	for i in {1..40}; do
		pactl set-default-source "$SOURCE_MIC" 2>/dev/null || true
		[[ "$(pactl get-default-source 2>/dev/null || true)" == "$SOURCE_MIC" ]] && break
		sleep 0.05
	done
	if [[ "$(pactl get-default-source 2>/dev/null || true)" != "$SOURCE_MIC" ]]; then
		echo "Uwaga: nie udało się ustawić BindyMic jako domyślnego wejścia." >&2
	fi

	echo "Bindy audio gotowe."
	echo "  Dźwięki graj na:              $SINK_SOUNDS   (np. bindy-play NAZWA)"
	if ((APPS_AUDIO)); then
		echo "  Wybrane aplikacje:            ustaw wyjście na $SINK_APPS (lub przełącz w FusionLine)"
	fi
	echo "  Domyślne wejście systemowe:   $SOURCE_MIC (mikrofon + bindy)"
	echo "  W Discordzie wystarczy wejście: Default"
}

install_self() {
	local self
	self=$(readlink -f "$0")
	mkdir -p "$(dirname "$INSTALL_BIN")" "$(dirname "$AUTOSTART")"

	if [[ "$self" != "$(readlink -f "$INSTALL_BIN" 2>/dev/null || echo "$INSTALL_BIN")" ]]; then
		install -m 755 "$self" "$INSTALL_BIN"
	fi

	cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=Bindy audio (wirtualny mikrofon)
Comment=Wirtualny mikrofon FusionLine dla Discorda
Exec=$INSTALL_BIN start
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
EOF

	echo "Zainstalowano: $INSTALL_BIN"
	echo "Autostart:     $AUTOSTART"
	start
}

usage() {
	cat <<EOF
Użycie: $(basename "$0") [start|stop|restart|install]
  start    uruchom wirtualny mikrofon i odsłuch (domyślne)
  stop     zatrzymaj, usuń wirtualne urządzenia i przywróć domyślne wejście
  restart  przeładuj
  install  skopiuj do ~/.local/bin, dodaj autostart i uruchom
EOF
}

case "${1:-start}" in
	start) acquire_lock; start ;;
	stop) acquire_lock; stop; echo "Bindy audio zatrzymane." ;;
	restart) acquire_lock; stop; start ;;
	install|--install) acquire_lock; install_self ;;
	-h|--help|help) usage ;;
	*) usage; exit 2 ;;
esac
