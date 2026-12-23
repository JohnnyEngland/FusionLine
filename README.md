# BindyMix

**Prosty mikrofon wirtualny i soundboard dla Linuxa (PipeWire) — w duchu Logitech Mixline.**

BindyMix jednym przełącznikiem udostępnia w Discordzie (lub gdziekolwiek indziej) Twój
mikrofon razem z dźwiękami z soundboardu. Klikasz kafelek z dźwiękiem — słyszą go
rozmówcy i Ty. Ponowne kliknięcie tego samego kafelka zatrzymuje dźwięk, a kliknięcie
innego przełącza dźwięk (gra zawsze tylko jeden). Opcjonalnym przełącznikiem możesz
dodać do miksu **dźwięk innych aplikacji** (muzykę, przeglądarkę, grę) — wtedy
rozmówcy słyszą wszystko, co słyszysz Ty w słuchawkach.

Program jest natywny dla Linuxa, działa lokalnie (bez konta i chmury) i instaluje się
w katalogu użytkownika — nie wymaga roota ani Flatpaka.

![Okno miksera BindyMix](docs/screenshots/mixer.png)

## Funkcje

- **Wirtualny mikrofon `BindyMic`** — miks Twojego mikrofonu i dźwięków z bindów.
  Jest ustawiany jako domyślne wejście systemowe, więc Discord z wejściem `Default`
  od razu go słyszy.
- **Soundboard** — kafelki z dźwiękami z wybranego folderu, wyszukiwanie, dodawanie
  plików MP3/OGG/WAV/FLAC/OPUS/M4A/AAC, odtwarzanie z lokalnym odsłuchem.
- **Przełączanie jednym kliknięciem** — ten sam dźwięk ponownie kliknięty zatrzymuje
  odtwarzanie, inny dźwięk zastępuje poprzedni.
- **Mikser** — wybór mikrofonu i wyjścia do lokalnego odsłuchu (lub tryb automatyczny),
  dwa suwaki głośności: bindów i całego miksu dla rozmówców, oraz przełącznik
  **Dźwięk aplikacji** udostępniający rozmówcom dźwięk z innych programów.
- **Dźwięk aplikacji** — po włączeniu monitor wyjścia odsłuchu trafia do `BindyMix`,
  więc muzyka, film na YouTube czy gra idą do Discorda obok Twojego mikrofonu
  i bindów, bez podwajania dźwięków z soundboardu.
- **Autostart** — wirtualny mikrofon może włączać się sam po zalogowaniu.
- **Sterowanie z OpenDeck / Stream Deck** — akcja **Run Command** wywołuje
  `bindymix --play "nazwa"`.
- **Nie zależysz od okna** — po zamknięciu BindyMix dźwięki i wirtualny mikrofon
  działają dalej (do wylogowania albo do wyłączenia przełącznikiem).

![Soundboard BindyMix](docs/screenshots/soundboard.png)

## Jak to działa

```
                          ┌────────────────► pętla do słuchawek (słyszysz Ty)
                          │                          │
Twoje bindy / OpenDeck    │                          │ monitor wyjścia
        │                 │                          │ (dźwięk aplikacji,
        ▼                 │                          │  gdy przełącznik ON)
  mpv ──► sink "Bindy" ────┘                          ▼
              │                              ┌───────────────┐       Discord
              └──► pętla ───────────────────► │  "BindyMix"   ├──► "BindyMic" ──► (Default)
                   (gdy dźwięk aplikacji OFF) │               │
Twój prawdziwy mikrofon ──► pętla ───────────► └───────────────┘
```

- `bindy-audio.sh` tworzy wirtualne urządzenia: wyjście `Bindy`, miks `BindyMix`
  i źródło `BindyMic`, a przy wyłączeniu usuwa je i przywraca poprzednie domyślne
  wejście systemowe.
- Gdy **Dźwięk aplikacji** jest włączony, do `BindyMix` idzie monitor wybranego
  wyjścia odsłuchu (słuchawek/głośników), a bezpośrednia pętla z `Bindy` jest
  wyłączona — dzięki temu bindy nie nakładają się na siebie dwukrotnie.
- `bindy-play` odtwarza dźwięk na `Bindy` przez `mpv` (albo `pw-play`/`paplay`).
  Stan odtwarzania jest wspólny dla GUI i wywołań z OpenDeck, więc przycisk na
  Stream Decku i kafelek w oknie zatrzymują ten sam dźwięk.

## Wymagania

- Linux z PipeWire (lub PulseAudio) i poleceniem `pactl`,
- Python 3 z PyGObject, GTK 4 i libadwaita,
- odtwarzacz: `mpv` (zalecany) lub `pw-play`/`paplay`,
- opcjonalnie OpenDeck (Stream Deck / klawiatura sterująca) do wywoływania bindów.

Zależności dla typowych dystrybucji:

| Dystrybucja | Polecenie |
|---|---|
| Arch / CachyOS / EndeavourOS | `sudo pacman -S --needed python python-gobject gtk4 libadwaita libpulse pipewire-pulse mpv` |
| Debian / Ubuntu | `sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pulseaudio-utils pipewire-pulse mpv` |
| Fedora | `sudo dnf install python3 python3-gobject gtk4 libadwaita pulseaudio-utils pipewire-pulseaudio mpv` |
| openSUSE | `sudo zypper install python3 python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 pulseaudio-utils pipewire-pulseaudio mpv` |

Instalator sam sprawdza powyższe zależności i podpowiada brakujące pakiety.

## Instalacja

```bash
tar -xzf bindymix-0.1.0.tar.gz     # albo: git clone <adres-repozytorium>
cd BindyMix
./install.sh
```

Instalator:

- kopiuje aplikację do `~/.local/share/bindymix/`,
- tworzy polecenie `~/.local/bin/bindymix` i wpis w menu „BindyMix”,
- włącza autostart audio po zalogowaniu (możesz pominąć: `--no-autostart`),
- od razu uruchamia wirtualny mikrofon (możesz pominąć: `--no-start`).

Po instalacji uruchom **BindyMix** z menu aplikacji albo wpisz `bindymix`.
Jeśli `~/.local/bin` nie jest w `PATH`, możesz przez chwilę używać pełnej ścieżki
`~/.local/bin/bindymix` — w większości polskich konfiguracji KDE/GNOME ten katalog
jest już w `PATH`.

### Pierwsze kroki

1. Otwórz zakładkę **Soundboard** i kliknij **Dodaj dźwięki** (albo wrzuć pliki
   audio do `~/.local/share/bindy/sounds/`). Swoją bibliotekę możesz też ustawić
   w **Ustawienia → Biblioteka dźwięków**.
2. W zakładce **Mikser** włącz **Wirtualny mikrofon BindyMix** (przy pierwszym
   uruchomieniu robi to automatycznie).
3. W Discordzie: **Ustawienia → Głos i wideo → Urządzenie wejściowe: Default**
   (lub `BindyMic`). Wyłącz **Krisp / redukcję szumów**, **eliminację echa**
   i **automatyczną regulację wzmocnienia** — inaczej Discord może wycinać dźwięki
   z bindów albo Twój mikrofon.
4. Kliknij kafelek z dźwiękiem. Ponowne kliknięcie zatrzymuje odtwarzanie.
   Ikona stopu w prawym górnym rogu okna (lub `Ctrl+.`) też zatrzymuje dźwięk.

Jeśli Discord był już uruchomiony, rozłącz i połącz rozmowę głosową albo uruchom
Discorda ponownie, żeby wybrał nowe urządzenie.

## Dźwięk innych aplikacji (muzyka, przeglądarka, gry)

W zakładce **Mikser** włącz **Dźwięk aplikacji**. Od teraz monitor wybranego
wyjścia odsłuchu (słuchawek/głośników) trafia do `BindyMix`, więc rozmówcy
słyszą wszystko, co odtwarzasz na komputerze, obok Twojego mikrofonu i bindów.
Wyłącz ten przełącznik, gdy chcesz udostępniać rozmówcom tylko siebie i bindy.

Warto wiedzieć:

- bindy nie są podwajane — w tym trybie trafiają do miksu razem z odsłuchem,
  a nie osobną drugą pętlą;
- poziom dźwięku aplikacji u rozmówców zależy od głośności wyjścia w systemie
  (oraz suwaka **Głośność mikrofonu** w BindyMix), więc ściszenie słuchawek
  ściszy też to, co słyszy Discord;
- po zmianie słuchawek lub wyjścia w systemie uruchom `bindymix --apply-audio`,
  żeby przełączyć przechwytywanie na nowe urządzenie;
- Twój prawdziwy mikrofon nie wraca do słuchawek, więc nie powstaje pętla
  sprzężenia — mimo to w Discordzie warto wyłączyć Krisp, eliminację echa
  i AGC, żeby nie wycinał cichszych dźwięków ani muzyki.

## OpenDeck / Stream Deck

W OpenDeck utwórz akcję **Run Command** (plugin **OpenDeck Starter Pack**).
W polu **Key down** wpisz:

```bash
~/.local/bin/bindymix --play "nazwa-dzwieku"
```

- `nazwa-dzwieku` to nazwa pliku bez rozszerzenia; dokładną listę wypisze
  `bindymix --list`.
- Ten sam klawisz ponownie naciśnięty zatrzymuje dźwięk; inny klawisz przełącza.
- Klawisz **STOP** może wywoływać `~/.local/bin/bindymix --stop`.

BindyMix współpracuje też ze starą instalacją Bindy (`~/.local/bin/bindy-play`),
jeśli ją masz — nie nadpisuje jej plików. Możesz stopniowo przepinać bindy na
`bindymix --play`.

## Polecenia

```bash
bindymix                         # okno aplikacji
bindymix --play "sus-violin"     # odtwórz dźwięk (albo zatrzymaj ten sam)
bindymix --stop                  # zatrzymaj odtwarzanie
bindymix --list                  # lista dźwięków z biblioteki
bindymix --apply-audio           # (re)uruchom wirtualny mikrofon z konfiguracji
bindymix --enable-autostart      # włącz autostart audio po zalogowaniu
bindymix --disable-autostart     # wyłącz autostart audio
bindymix --version
```

Przydatne, gdy chcesz przeładować routing bez otwierania okna (np. po zmianie
słuchawek):

```bash
bindymix --apply-audio
```

## Konfiguracja

Plik: `~/.config/bindymix/config.json`

| Pole | Znaczenie |
|---|---|
| `sounds_dir` | folder z biblioteką dźwięków |
| `mic_source` | nazwa źródła mikrofonu; `""` = automatycznie |
| `output_sink` | nazwa wyjścia do lokalnego odsłuchu; `""` = automatycznie |
| `bind_volume` | głośność bindów, 0–150% |
| `mic_volume` | głośność całego miksu dla rozmówców, 0–150% |
| `audio_enabled` | czy przy otwarciu okna automatycznie włączyć mikrofon |
| `apps_audio` | czy przesyłać do mikrofonu dźwięk innych aplikacji (monitor odsłuchu) |

Większość ustawień zmienisz w samym oknie aplikacji. Plik jest zwykłym JSON-em,
więc możesz go też edytować ręcznie (po zamknięciu okna), a potem uruchomić
`bindymix --apply-audio`.

Autostart zapisuje się w `~/.config/autostart/bindy-audio.desktop` i wywołuje
`~/.local/bin/bindymix --apply-audio`.

## Zmiany w systemie audio

BindyMix tworzy moduły PipeWire/PulseAudio tylko na czas działania wirtualnego
mikrofonu i sprząta je po wyłączeniu:

- `module-null-sink` → `Bindy`,
- `module-null-sink` → `BindyMix`,
- `module-remap-source` → `BindyMic`,
- `module-loopback` → mikrofon do `BindyMix`, `Bindy` do wybranego wyjścia
  (odsłuch) oraz — zależnie od przełącznika **Dźwięk aplikacji** — `Bindy` do
  `BindyMix` albo monitor wyjścia odsłuchu do `BindyMix`.

Gdy wyłączysz wirtualny mikrofon (albo odinstalujesz program), moduły są usuwane,
a domyślne wejście systemowe wraca do mikrofonu, który był ustawiony wcześniej.

## Rozwiązywanie problemów

- **Rozmówcy nie słyszą bindów, a ja tak** — sprawdź, czy w oknie świeci się
  „Wirtualny mikrofon włączony”, czy `pactl get-default-source` zwraca `BindyMic`
  i czy Discord ma wejście `Default`/`BindyMic`. Wyłącz w Discordzie Krisp, AGC
  i redukcję echa. Jeśli przez chwilę nie ma dźwięku, uruchom
  `bindymix --apply-audio` i połącz rozmowę ponownie.
- **Słychać tylko bindy, nie mnie** — przy starcie nie znaleziono mikrofonu.
  Sprawdź `pactl list short sources` i wybierz mikrofon ręcznie w zakładce
  **Mikser** (albo zostaw „Automatycznie” i uruchom `bindymix --apply-audio`).
- **Bindy są zbyt ciche / obcięte** — zwiększ suwak **Głośność bindów** w Mikserze
  lub `pactl set-sink-volume Bindy 120%`. Sprawdź też, czy w Discordzie wyłączone
  jest automatyczne wzmocnienie.
- **Dźwięk jest, ale cichy dla mnie** — odpowiada za to ten sam suwak bindów
  (lokalny odsłuch idzie z `Bindy`), a nie suwak mikrofonu.
- **Po zmianie słuchawek/mikrofonu dźwięk idzie w złe miejsce** — uruchom
  `bindymix --apply-audio` albo wybierz urządzenie w Mikserze i przełącz
  wirtualny mikrofon. Aktywna zmiana urządzenia od razu przełącza routing.
- **Brak urządzeń po restarcie PipeWire** — otwórz BindyMix; aplikacja wykryje brak
  wirtualnego mikrofonu i spróbuje go odtworzyć. Możesz też użyć
  `bindymix --apply-audio`.
- **Nie ma dźwięków na liście** — sprawdź folder w **Ustawieniach** i czy pliki mają
  jedno z rozszerzeń: `.mp3`, `.ogg`, `.oga`, `.wav`, `.flac`, `.opus`, `.m4a`,
  `.aac`. Podkatalogi nie są przeszukiwane.
- **Brak okna / błąd GTK** — sprawdź zależności z tabeli powyżej i uruchom
  `bindymix` w terminalu, żeby zobaczyć komunikat błędu.

## Odinstalowanie

```bash
./uninstall.sh
# albo:
./install.sh --uninstall
```

Usuwa aplikację, wpis w menu, ikonę, autostart i zatrzymuje wirtualny mikrofon.
Dźwięki i konfiguracja zostają. Aby usunąć także konfigurację oraz domyślny folder
dźwięków (bez zewnętrznej biblioteki, np. na dysku zewnętrznym):

```bash
./uninstall.sh --purge
```

## Licencja i dźwięki

Kod BindyMix jest udostępniany na licencji MIT (zobacz [LICENSE](LICENSE)).
Projekt nie zawiera żadnych plików dźwiękowych — bibliotekę dodajesz sam.
Nie jest powiązany z Logitechiem ani OpenDeckiem; „Mixline” to nazwa używana
wyłącznie na zasadzie porównania funkcji.
