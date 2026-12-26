# FusionLine

**Prosty mikrofon wirtualny i soundboard dla Linuxa (PipeWire) — w duchu Logitech Mixline.**

FusionLine jednym przełącznikiem udostępnia w Discordzie (lub gdziekolwiek indziej) Twój
mikrofon razem z dźwiękami z soundboardu. Klikasz kafelek z dźwiękiem — słyszą go
rozmówcy i Ty. Ponowne kliknięcie tego samego kafelka zatrzymuje dźwięk, a kliknięcie
innego przełącza dźwięk (gra zawsze tylko jeden). Opcjonalnie możesz też udostępnić
rozmówcom **dźwięk wybranych aplikacji** (np. muzykę albo przeglądarkę) — dokładnie
tych, które sam wskażesz, a nie cały system.

Program jest natywny dla Linuxa, działa lokalnie (bez konta i chmury) i instaluje się
w katalogu użytkownika — nie wymaga roota ani Flatpaka.

![Okno miksera FusionLine](docs/screenshots/mixer.png)

## Funkcje

- **Wirtualny mikrofon `BindyMic`** — miks Twojego mikrofonu i dźwięków z bindów.
  Jest ustawiany jako domyślne wejście systemowe, więc Discord z wejściem `Default`
  od razu go słyszy.
- **Soundboard z folderami** — kafelki podzielone na sekcje z nagłówkiem folderu
  (nazwa, ścieżka na dysku i liczba dźwięków), wyszukiwanie także po nazwie folderu,
  dodawanie plików MP3/OGG/WAV/FLAC/OPUS/M4A/AAC. Pliki **nie są kopiowane**:
  możesz wrzucić dowolny folder z dysku jako źródło i usuwać go z biblioteki
  bez ruszania plików. Podfoldery są skanowane automatycznie.
- **Przełączanie jednym kliknięciem** — ten sam dźwięk ponownie kliknięty zatrzymuje
  odtwarzanie, inny dźwięk zastępuje poprzedni.
- **Mikser** — wybór mikrofonu i wyjścia do lokalnego odsłuchu (lub tryb automatyczny)
  oraz dwa suwaki głośności: bindów i całego miksu dla rozmówców.
- **Wybrane aplikacje w mikrofonie** — osobne wirtualne wyjście `BindyApps` i lista
  działających programów z przełącznikami: do Discorda trafia tylko to, co wybierzesz
  (np. muzyka z jednej karty przeglądarki), bez reszty dźwięków systemu.
- **Autostart** — wirtualny mikrofon może włączać się sam po zalogowaniu.
- **Sterowanie z OpenDeck / Stream Deck** — akcja **Run Command** wywołuje
  `fusionline --play "nazwa"`.
- **Nie zależysz od okna** — po zamknięciu FusionLine dźwięki i wirtualny mikrofon
  działają dalej (do wylogowania albo do wyłączenia przełącznikiem).

![Soundboard FusionLine](docs/screenshots/soundboard.png)

## Jak to działa

```
Twoje bindy / OpenDeck                Wybrane aplikacje (przełączone w GUI)
        │                                        │
        ▼                                        ▼
  mpv ──► sink "Bindy"                    sink "BindyApps"
        │            │                          │            │
        │            └──► pętla do słuchawek ◄──┘            │  (słyszysz Ty)
        │                                                    │
        └──► pętla ──► ┌───────────────┐  ◄──── pętla ───────┘
Twój mikrofon ─► pętla │  "BindyMix"   ├──► "BindyMic" ──► Discord (Default)
                       └───────────────┘
```

- `bindy-audio.sh` tworzy wirtualne urządzenia: wyjście `Bindy` (bindy), opcjonalne
  wyjście `BindyApps` (wybrane aplikacje), miks `BindyMix` i źródło `BindyMic`,
  a przy wyłączeniu usuwa je i przywraca poprzednie domyślne wejście systemowe.
  Nazwy urządzeń audio pozostały `Bindy*`, aby istniejące profile OpenDeck
  i ustawienia Discorda działały bez przestawiania.
- Wybrana aplikacja gra jednocześnie na `BindyApps` (stamtąd do `BindyMix` i do
  słuchawek), więc słyszysz ją normalnie, a rozmówcy dostają ją w mikrofonie.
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
git clone https://github.com/JohnnyEngland/FusionLine.git
cd FusionLine
# albo rozpakuj paczkę: tar -xzf fusionline-0.1.3.tar.gz && cd FusionLine
./install.sh
```

Instalator:

- kopiuje aplikację do `~/.local/share/fusionline/`,
- tworzy polecenie `~/.local/bin/fusionline` i wpis w menu „FusionLine”,
- włącza autostart audio po zalogowaniu (możesz pominąć: `--no-autostart`),
- od razu uruchamia wirtualny mikrofon (możesz pominąć: `--no-start`).

Po instalacji uruchom **FusionLine** z menu aplikacji albo wpisz `fusionline`.
Jeśli `~/.local/bin` nie jest w `PATH`, możesz przez chwilę używać pełnej ścieżki
`~/.local/bin/fusionline` — w większości polskich konfiguracji KDE/GNOME ten katalog
jest już w `PATH`.

### Pierwsze kroki

1. Otwórz zakładkę **Soundboard**:
   - **Dodaj dźwięki** — wskaż pliki audio; FusionLine dopisze ich foldery
     do biblioteki, bez kopiowania plików;
   - **Dodaj folder** — dodaj cały folder z dysku jako źródło bindów
     (również z podfolderami).
   Główny folder możesz zmienić w **Ustawienia → Biblioteka dźwięków**,
   a dodatkowe źródła zarządzać w **Ustawienia → Dodatkowe foldery z bindami**.
   Pliki zostają tam, gdzie są — w katalogu domyślnym nic się nie kopiuje.
2. W zakładce **Mikser** włącz **Wirtualny mikrofon FusionLine** (przy pierwszym
   uruchomieniu robi to automatycznie).
3. W Discordzie: **Ustawienia → Głos i wideo → Urządzenie wejściowe: Default**
   (lub `BindyMic`). Wyłącz **Krisp / redukcję szumów**, **eliminację echa**
   i **automatyczną regulację wzmocnienia** — inaczej Discord może wycinać dźwięki
   z bindów albo Twój mikrofon.
4. Kliknij kafelek z dźwiękiem. Ponowne kliknięcie zatrzymuje odtwarzanie.
   Ikona stopu w prawym górnym rogu okna (lub `Ctrl+.`) też zatrzymuje dźwięk.

Jeśli Discord był już uruchomiony, rozłącz i połącz rozmowę głosową albo uruchom
Discorda ponownie, żeby wybrał nowe urządzenie.

## Wybrane aplikacje w mikrofonie (muzyka, przeglądarka, gry)

W zakładce **Mikser** włącz **Dźwięk aplikacji**. Pojawi się sekcja
**Aplikacje w mikrofonie** z listą programów, które właśnie odtwarzają dźwięk
(np. Firefox, Spotify, gra). Przełącz tylko te, które mają być słyszalne
w Discordzie — pozostałe aplikacje grają dalej normalnie w słuchawkach,
ale nie trafiają do rozmówców. `BindyApps` startuje puste: żaden program nie
przenosi się tam automatycznie „z pamięci” systemu.

**Głos rozmówców (Discord / WebRTC) jest zawsze wykluczony** — nie pojawia się
na liście do przełączenia i jest automatycznie odpinany od `BindyApps`, więc
znajomi nie słyszą samych siebie ani aplikacji, których nie wskażesz.

Możesz też zrobić to od strony systemu: w mikserze KDE/GNOME albo w `pavucontrol`
ustaw wyjście wybranej aplikacji na **„BindyApps”**. Przekierowanie działa tak samo,
a w FusionLine ta aplikacja pojawi się jako włączona.

Główny przełącznik **Dźwięk aplikacji** działa jak wyłącznik master: po jego
wyłączeniu wszystkie przekierowane programy wracają na swoje zwykłe wyjście,
a wyjście `BindyApps` znika.

Warto wiedzieć:

- głośność przekierowanej aplikacji u rozmówców regulujesz suwakiem
  **Głośność mikrofonu** w FusionLine albo głośnością tej aplikacji w systemie;
  odsłuch w słuchawkach nadal działa normalnie;
- jeśli aplikacja zostanie zamknięta i uruchomiona ponownie, jej strumień dostanie
  nowy numer i trzeba będzie ją przełączyć jeszcze raz (albo ustawić `BindyApps`
  jako jej wyjście w systemie, co zapamięta się na przyszłość — z wyjątkiem
  głosu rozmówców, który FusionLine zawsze odpina);
- Twój prawdziwy mikrofon nie wraca do słuchawek, więc nie powstaje pętla
  sprzężenia — mimo to w Discordzie warto wyłączyć Krisp, eliminację echa
  i AGC, żeby nie wycinał cichszych dźwięków ani muzyki.

## OpenDeck / Stream Deck

W OpenDeck utwórz akcję **Run Command** (plugin **OpenDeck Starter Pack**).
W polu **Key down** wpisz:

```bash
~/.local/bin/fusionline --play "nazwa-dzwieku"
```

- `nazwa-dzwieku` to nazwa pliku bez rozszerzenia (możesz też podać
  `folder/nazwa-dzwieku`, gdy w różnych folderach są pliki o tej samej nazwie);
  FusionLine przeszukuje główny folder, jego podfoldery i dodatkowe źródła,
  bez kopiowania plików. Dokładną listę wypisze `fusionline --list`.
- Ten sam klawisz ponownie naciśnięty zatrzymuje dźwięk; inny klawisz przełącza.
- Klawisz **STOP** może wywoływać `~/.local/bin/fusionline --stop`.

FusionLine współpracuje też ze starą instalacją Bindy (`~/.local/bin/bindy-play`),
jeśli ją masz — nie nadpisuje jej plików. Możesz stopniowo przepinać bindy na
`fusionline --play`.

## Polecenia

```bash
fusionline                         # okno aplikacji
fusionline --play "sus-violin"     # odtwórz dźwięk (albo zatrzymaj ten sam)
fusionline --stop                  # zatrzymaj odtwarzanie
fusionline --list                  # lista dźwięków z biblioteki
fusionline --apply-audio           # (re)uruchom wirtualny mikrofon z konfiguracji
fusionline --enable-autostart      # włącz autostart audio po zalogowaniu
fusionline --disable-autostart     # wyłącz autostart audio
fusionline --version
```

Przydatne, gdy chcesz przeładować routing bez otwierania okna (np. po zmianie
słuchawek):

```bash
fusionline --apply-audio
```

## Konfiguracja

Plik: `~/.config/fusionline/config.json`

| Pole | Znaczenie |
|---|---|
| `sounds_dir` | główny folder z biblioteką dźwięków (skanowany z podfolderami) |
| `sounds_dirs` | dodatkowe foldery źródłowe z bindami (bez kopiowania plików) |
| `mic_source` | nazwa źródła mikrofonu; `""` = automatycznie |
| `output_sink` | nazwa wyjścia do lokalnego odsłuchu; `""` = automatycznie |
| `bind_volume` | głośność bindów, 0–150% |
| `mic_volume` | głośność całego miksu dla rozmówców, 0–150% |
| `audio_enabled` | czy przy otwarciu okna automatycznie włączyć mikrofon |
| `apps_audio` | czy udostępniać wyjście `BindyApps` dla wybranych aplikacji |

Większość ustawień zmienisz w samym oknie aplikacji. Plik jest zwykłym JSON-em,
więc możesz go też edytować ręcznie (po zamknięciu okna), a potem uruchomić
`fusionline --apply-audio`.

Autostart zapisuje się w `~/.config/autostart/fusionline-audio.desktop` i wywołuje
`~/.local/bin/fusionline --apply-audio`. Instalator automatycznie przenosi
konfigurację z `~/.config/bindymix/config.json` (jeśli ją masz) i usuwa stary
wpis autostartu `bindy-audio.desktop`.

## Zmiany w systemie audio

FusionLine tworzy moduły PipeWire/PulseAudio tylko na czas działania wirtualnego
mikrofonu i sprząta je po wyłączeniu:

- `module-null-sink` → `Bindy`,
- `module-null-sink` → `BindyMix`,
- opcjonalnie `module-null-sink` → `BindyApps` (gdy **Dźwięk aplikacji** jest włączony),
- `module-remap-source` → `BindyMic`,
- `module-loopback` → mikrofon do `BindyMix`, `Bindy` do `BindyMix` i do wybranego
  wyjścia (odsłuch) oraz, przy włączonych aplikacjach, `BindyApps` do `BindyMix`
  i do wybranego wyjścia.

Gdy wyłączysz wirtualny mikrofon (albo odinstalujesz program), moduły są usuwane,
a domyślne wejście systemowe wraca do mikrofonu, który był ustawiony wcześniej.

## Rozwiązywanie problemów

- **Rozmówcy nie słyszą bindów, a ja tak** — sprawdź, czy w oknie świeci się
  „Wirtualny mikrofon włączony”, czy `pactl get-default-source` zwraca `BindyMic`
  i czy Discord ma wejście `Default`/`BindyMic`. Wyłącz w Discordzie Krisp, AGC
  i redukcję echa. Jeśli przez chwilę nie ma dźwięku, uruchom
  `fusionline --apply-audio` i połącz rozmowę ponownie.
- **Znajomi słyszą siebie albo dźwięki aplikacji, których nie włączyłem** —
  wyłącz i włącz ponownie **Dźwięk aplikacji** (lub uruchom
  `fusionline --apply-audio`): `BindyApps` zostaje wyczyszczony, a głos
  Discorda/WebRTC i nie wybrane strumienie są z niego odpinane. Upewnij się
  też, że domyślne wyjście systemowe to Twoje słuchawki, a nie `BindyApps`.
- **Słychać tylko bindy, nie mnie** — przy starcie nie znaleziono mikrofonu.
  Sprawdź `pactl list short sources` i wybierz mikrofon ręcznie w zakładce
  **Mikser** (albo zostaw „Automatycznie” i uruchom `fusionline --apply-audio`).
- **Bindy są zbyt ciche / obcięte** — zwiększ suwak **Głośność bindów** w Mikserze
  lub `pactl set-sink-volume Bindy 120%`. Sprawdź też, czy w Discordzie wyłączone
  jest automatyczne wzmocnienie.
- **Dźwięk jest, ale cichy dla mnie** — odpowiada za to ten sam suwak bindów
  (lokalny odsłuch idzie z `Bindy`), a nie suwak mikrofonu.
- **Po zmianie słuchawek/mikrofonu dźwięk idzie w złe miejsce** — uruchom
  `fusionline --apply-audio` albo wybierz urządzenie w Mikserze i przełącz
  wirtualny mikrofon. Aktywna zmiana urządzenia od razu przełącza routing.
- **Brak urządzeń po restarcie PipeWire** — otwórz FusionLine; aplikacja wykryje brak
  wirtualnego mikrofonu i spróbuje go odtworzyć. Możesz też użyć
  `fusionline --apply-audio`.
- **Nie ma dźwięków na liście** — sprawdź główny folder i dodatkowe źródła
  w **Ustawieniach** oraz czy pliki mają jedno z rozszerzeń: `.mp3`, `.ogg`,
  `.oga`, `.wav`, `.flac`, `.opus`, `.m4a`, `.aac`. Podfoldery są przeszukiwane,
  a ukryte katalogi (zaczynające się od kropki) są pomijane.
- **Brak okna / błąd GTK** — sprawdź zależności z tabeli powyżej i uruchom
  `fusionline` w terminalu, żeby zobaczyć komunikat błędu.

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

Kod FusionLine jest udostępniany na licencji MIT (zobacz [LICENSE](LICENSE)).
Projekt nie zawiera żadnych plików dźwiękowych — bibliotekę dodajesz sam.
Nie jest powiązany z Logitechiem ani OpenDeckiem; „Mixline” to nazwa używana
wyłącznie na zasadzie porównania funkcji.
