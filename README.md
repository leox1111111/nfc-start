# NFC Start

Przykładasz telefon do chipa NFC, a komputer z Ubuntu uruchamia zestaw aplikacji (setup): np. „Praca” – Firefox z wybraną stroną, VS Code, Discord, Terminal.

- **Telefon (Android)**: tworzysz setupy, zapisujesz je na chipach NFC, parujesz telefon z komputerem kodem QR. Aplikacja nie musi być otwarta – Android sam ją wybudza po przyłożeniu chipa.
- **Komputer (Ubuntu)**: agent odbiera polecenie i pokazuje ekran konfiguracji z odliczaniem 5 s, przyciskami „Uruchom teraz” i „Anuluj”, a potem po kolei uruchamia aplikacje. Gdy nikt nie jest zalogowany, polecenie czeka i ekran pojawia się zaraz po zalogowaniu.

Interfejs w stylu cyberpunk: ciemne tło, neonowy cyjan, magenta i żółty, czcionka monospace.

```
android/   aplikacja na telefon (Kotlin, Jetpack Compose)
agent/     agent na Ubuntu (Python 3, GTK4, aiohttp)
docs/      protokół komunikacji
.github/   automatyczne budowanie APK i testy agenta
```

## 1. Instalacja agenta na Ubuntu

Wymagania: Ubuntu 22.04 lub nowsze (GTK4), konto zwykłego użytkownika z `sudo`.

```bash
git clone https://github.com/leox1111111/nfc-start.git
cd nfc-start/agent && ./install.sh
```

Skrypt:

- instaluje pakiety: `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-4.0`, `python3-aiohttp`, `python3-qrcode`, `wmctrl`, `git`, `pulseaudio-utils`, `brightnessctl`, `libnotify-bin`,
- kopiuje agenta do `~/.local/share/nfc-start` i tworzy polecenie `~/.local/bin/nfc-start`,
- tworzy usługę `systemctl --user` `nfc-start.service` (serwer na porcie 8765),
- włącza `loginctl enable-linger`, żeby usługa działała także przed zalogowaniem,
- dodaje wpis autostartu, który po zalogowaniu pokazuje ekran konfiguracji,
- otwiera port w `ufw` tylko dla sieci lokalnych (jeśli `ufw` jest włączony),
- włącza automatyczną aktualizację z GitHuba (3 min po starcie komputera i co 6 h),
- na końcu pokazuje kod QR do sparowania.

Inny port: `NFC_START_PORT=9000 ./install.sh`.

Sprawdzenie:

```bash
systemctl --user status nfc-start      # usługa działa
nfc-start status                        # sesja, kolejka, liczba setupów
tail -f ~/.local/state/nfc-start/agent.log
```

Odinstalowanie: `./uninstall.sh` (z `--keep-config` zostawia token i setupy).

### Aktualizacje

**Agent aktualizuje się sam**, bez Twojego udziału:

- co godzinę (i 2 minuty po starcie komputera) sprawdza GitHuba; ręcznie: `nfc-start update`,
- przed podmianą sprawdza, czy nowa wersja się uruchamia; jeśli po aktualizacji usługa nie wstanie – **sam wraca do poprzedniej wersji**,
- odświeża usługi, autostart, menu plików i dopisuje `~/.local/bin` do PATH w zsh,
- nowe pakiety systemowe doinstalowuje pomocnik `nfc-start-deps` (root). Nie uruchamia on kodu z GitHuba – czyta tylko listę nazw pakietów z `agent/packages.txt` i instaluje je z repozytoriów Ubuntu,
- po aktualizacji pokazuje powiadomienie z numerem wersji,
- okno setupu przeładowuje się samo, setupy i token zostają bez zmian.

Stan: `nfc-start status` (wersja, commit, ostatnie sprawdzenie). Log: `~/.local/state/nfc-start/agent.log`.

Wersje 0.1.0 nie mają aktualizatora – zainstaluj raz ponownie (komenda z punktu 1). Instalacje od 0.2.0 przejdą na nowy mechanizm same; pomocnik pakietów pojawi się dopiero po jednorazowym `install.sh`.

**Aplikacja na telefonie** sprawdza Releases na GitHubie i pokazuje baner „AKTUALIZACJA” z przyciskiem POBIERZ. Każdy build ma ten sam podpis, więc instaluje się na starą wersję bez utraty danych.

## 2. Instalacja aplikacji na telefonie

1. Pobierz `nfc-start-v0.1.0.apk` z zakładki [Releases](https://github.com/leox1111111/nfc-start/releases) (albo najnowszy build z zakładki Actions → Android → Artifacts).
2. Otwórz plik na telefonie i zezwól na instalację z tego źródła.
3. Wymagany Android 8.0 lub nowszy i telefon z NFC.

## 3. Parowanie telefonu z komputerem

1. Na komputerze: `nfc-start pair` (albo z menu aplikacji „NFC Start - parowanie telefonu”). Pojawi się kod QR w terminalu i w oknie.
2. Na telefonie: zakładka **Komputer** → **Sparuj: skanuj kod QR**.
3. Status zmieni się na **ONLINE**. Jeśli na komputerze były już setupy, a telefon nie ma żadnych – zostaną pobrane.

Kod zawiera IP, port, token i adres MAC. Gdy skaner nie działa, użyj **Wklej kod parowania ręcznie** (adres `nfcstart://pair?...` wypisany w terminalu). Nowy token (np. po zgubieniu telefonu): `nfc-start pair --new-token`.

## 4. Setupy

Zakładka **Setupy** → **DODAJ SETUP**:

- nazwa, np. „Praca”,
- **Dodaj aplikację** – lista pobrana z komputera (pliki `.desktop`),
- dla każdego kroku: argument (np. `https://github.com`) i opóźnienie w sekundach,
- kolejność zmieniasz, przeciągając za znak `≡`,
- **Akcja** – kroki inne niż aplikacje (tabela niżej),
- **Zapisz i uruchom** albo przycisk **RUN** na liście – uruchomienie bez NFC,
- **KONIEC** na liście – koniec pracy: komputer pokazuje okno z odliczaniem i zamyka aplikacje oraz muzykę z setupu (w odwrotnej kolejności). Z komputera: `nfc-start stop <id>`.

| Akcja | Wartość | Jak działa na komputerze |
|---|---|---|
| Muzyka (Leox Player) | playlista z listy, opcja „Losowo” | `leox-player --playlist "Nazwa"` |
| Otwórz folder | np. `~/Projekty` | domyślny menedżer plików |
| Otwórz plik | np. `~/Dokumenty/plan.pdf` | domyślna aplikacja dla pliku |
| Głośność | 0–100% | `pactl` (PipeWire/PulseAudio) |
| Wycisz / Włącz dźwięk | – | `pactl set-sink-mute` |
| Wyjście audio | z listy (głośniki, słuchawki BT, HDMI) | zmienia domyślne wyjście i przenosi to, co gra |
| Jasność ekranu | 0–100% | `brightnessctl`, zapasowo GNOME; tylko wbudowany ekran laptopa |
| Tapeta | np. `~/Obrazy/tlo.jpg` | `gsettings`, jasny i ciemny wariant |
| Motyw | ciemny / jasny | `gsettings` color-scheme + Yaru / Yaru-dark |
| Zablokuj ekran | – | `loginctl lock-session` |
| Uśpij / Wyłącz / Uruchom ponownie | – | `systemctl suspend` / `poweroff` / `reboot` |

### Zablokowany ekran komputera

Każdy setup ma opcję **Gdy ekran komputera jest zablokowany**:

| Opcja | Co się dzieje | Bezpieczeństwo |
|---|---|---|
| Czekaj (domyślnie) | setup rusza po odblokowaniu hasłem | komputer zablokowany |
| W tle | aplikacje i akcje działają za ekranem blokady, bez okna | komputer cały czas zablokowany – zalecane |
| Odblokuj | komputer odblokowuje się, pokazuje ekran setupu, po zakończeniu i 5 s blokuje się z powrotem | w tym czasie każdy przy komputerze ma dostęp do konta |

Działa tylko, gdy jesteś zalogowany (ekran zablokowany, nie wylogowany). Ekranu logowania po włączeniu komputera nie da się ominąć – i dobrze. Czas do ponownej blokady: `relock_seconds` w `~/.config/nfc-start/config.json`.

Agent nie wykonuje żadnych poleceń powłoki z telefonu – każda akcja to z góry ustalone polecenie, telefon podaje tylko wartość.

Muzyka wymaga [Leox Player](https://github.com/leox1111111/leox-player) zainstalowanego na komputerze (jego `ubuntu/install.sh`). Lista playlist jest czytana z jego bazy.

Zmiany są zapisywane w telefonie i od razu wysyłane do komputera.

## 5. Wysyłanie plików na komputer

- Z dowolnej aplikacji (galeria, menedżer plików, przeglądarka): **Udostępnij** → **NFC Start** (Wyślij na komputer). Można zaznaczyć wiele plików naraz.
- Albo w aplikacji: **WYŚLIJ PLIKI NA KOMPUTER** na ekranie Setupy.

Pliki trafiają do `~/Pobrane/NFC Start` (folder Pobrane wg ustawień systemu), a na komputerze pojawia się powiadomienie. Wysyłka idzie w tle z paskiem postępu w powiadomieniu; gdy komputer jest chwilowo niedostępny, telefon ponawia próbę (do 10 razy). Plik o tej samej nazwie nie jest nadpisywany – dostaje dopisek ` (1)`. Limit: 4 GB na plik. Inny folder: pole `upload_dir` w `~/.config/nfc-start/config.json`.

Wymaga agenta 0.3.0 lub nowszego (aktualizuje się sam albo `~/.local/bin/nfc-start update`).

## 6. Pliki z komputera na telefon

- W menedżerze plików: prawy klik na plikach → **Skrypty** → **Wyślij na telefon (NFC Start)**.
- Albo w terminalu: `nfc-start send plik1 plik2`.

Telefon pobiera je do **Pobrane/NFC Start** po otwarciu aplikacji albo w tle co 15 minut (przez Wi-Fi) i pokazuje powiadomienie. Do tego czasu pliki czekają na komputerze.

## 7. Pilot

Zakładka **Pilot**:
- **touchpad**: przesuwanie = mysz, stuknięcie = klik, dwa stuknięcia = podwójny klik, przytrzymanie = prawy klik, pasek po prawej = przewijanie,
- **muzyka**: poprzedni / pauza / następny (odtwarzacze z MPRIS: Spotify, Firefox, VLC…), głośność i wyciszenie,
- **klawiatura**: wpisywanie tekstu (także polskie znaki w układzie „polski programisty”), Enter, strzałki, skróty Alt+Tab, Ctrl+C/V/Z, Alt+F4,
- **zrzut ekranu** komputera na telefon (z zapisem w Obrazy/NFC Start); przy pierwszym razie GNOME może zapytać o zgodę,
- **zablokuj, uśpij, restart, wyłącz** (z potwierdzeniem).

Mysz i klawiatura działają przez wirtualne urządzenie `/dev/uinput`; `install.sh` daje do niego dostęp tylko osobie zalogowanej przy komputerze (reguła udev `uaccess`). Wymaga ponownego uruchomienia `install.sh` (agent 0.5.0) i ponownego zalogowania.

### Podgląd, aplikacje i pliki komputera (zakładka Pilot)

- **PODGLĄD** – ekran komputera odświeżany co 2–10 s (każda klatka to zrzut ekranu; GNOME może przy tym mignąć).
- **APLIKACJE** – lista otwartych aplikacji z przyciskiem ZAMKNIJ oraz szybkie uruchamianie dowolnej aplikacji (bez okna z odliczaniem).
- **PLIKI** – przeglądanie katalogu domowego komputera (tylko odczyt) i pobieranie plików do Pobrane/NFC Start.

## 8. Kafelek, widżet, historia

- **Kafelek w szybkich ustawieniach**: rozwiń szybkie ustawienia → ołówek → przeciągnij **NFC Start**. Uruchamia setup wybrany w edycji setupu przyciskiem **Ustaw na kafelek** (domyślnie pierwszy).
- **Widżet**: przytrzymaj ekran główny → Widżety → NFC Start. Przyciski pierwszych 4 setupów.
- **Historia**: zakładka Komputer → **HISTORIA URUCHOMIEŃ** – kiedy, skąd (chip, aplikacja, kafelek, widżet) i z jakim wynikiem.
- **Statystyki**: zakładka Komputer → **STATYSTYKI** – ile razy i jak długo (od startu do KONIEC) działał każdy setup: dziś, 7 i 30 dni.
- **Stan komputera**: zakładka Komputer – procesor, pamięć, wolne miejsce, bateria, temperatura, czas pracy.

### Ustawienia (zakładka Komputer → USTAWIENIA)

- **Motyw**: Cyberpunk, Matrix, Synthwave.
- **Kopia zapasowa**: eksport setupów do pliku JSON i import (podmienia setupy o tym samym id).
- **Automatyczne uruchamianie**: wybrany setup po połączeniu słuchawek Bluetooth (najwyżej co 10 min) i po powrocie do domu – gdy telefon połączy się z Wi-Fi, w którym odpowiada komputer (najwyżej raz na 4 h; bez sprawdzania nazwy sieci, więc bez dostępu do lokalizacji).
- **Powiadomienia z telefonu na komputerze**: wybrane aplikacje (np. Discord, SMS) pokazują powiadomienia na pulpicie. Wymaga zgody Androida „Dostęp do powiadomień”.

### Okna: jedna aplikacja na wierzchu, reszta zminimalizowana

- **W setupie**: „Na wierzchu po uruchomieniu” – wybierz aplikację z kroków. Po starcie setupu ona zostaje na ekranie, wszystkie inne okna się minimalizują (agent próbuje przez ~15 s, bo np. Firefox otwiera okno z opóźnieniem).
- **W Pilocie**: **OKNA NA PULPICIE** – lista okien z przyciskami TYLKO TO (pokaż, resztę zminimalizuj), POKAŻ i MINIMALIZUJ.

Na Waylandzie (domyślnym w Ubuntu) GNOME nie pozwala programom ruszać cudzych okien, dlatego agent instaluje małe rozszerzenie GNOME Shell **„NFC Start – okna”** (GNOME 42–50; instaluje się samo razem z aktualizacją). **Po pierwszej instalacji wyloguj się i zaloguj ponownie** – GNOME wczytuje nowe rozszerzenia przy logowaniu. Na X11 działa przez `wmctrl` i `xdotool`. Inne środowiska (np. niri, KDE) nie są obsługiwane.

### Kilka stron w jednym kroku

W kroku z przeglądarką wpisz kilka adresów, każdy w nowej linii – otworzą się jako karty jednego okna. Pusta nowa karta: `about:newtab`.

## Zakładka Dziecko (tryb dziecka na innym komputerze)

Sterowanie [trybem dziecka](child-mode/README.md) z telefonu: na laptopie dziecka uruchom `sudo bash tryb-dziecka.sh` (pokaże kod QR na końcu; ponownie: `sudo child-mode pair`), w aplikacji **Dziecko → POŁĄCZ**. Potem z telefonu:

- stan: ile dziś, ile zostało, czy siedzi przy komputerze, ostatnie 7 dni, które aplikacje są teraz zablokowane,
- dodatkowy czas dziś (+15/+30/+60, −15),
- **zablokuj do godziny** (albo na 30 min / 1 h / 2 h) – wylogowanie w ciągu minuty, logowanie niemożliwe do tej godziny; **odblokuj**,
- wyloguj teraz, wstrzymaj / włącz cały tryb dziecka,
- ustawienia: limit dzienny, godziny korzystania (pn–pt, sob, nd), aplikacje (zawsze / zablokowana / w godzinach), filtr rodzinny i lista stron.

Połączenie tylko w sieci lokalnej, z tokenem; token jest dostępny tylko dla administratora laptopa (plik root 600), więc konto dziecka nie może się podłączyć ani zmienić ustawień.

## 9. Zapis chipa NFC

**Chip nie działa?** Zakładka Komputer → **SPRAWDŹ CHIP NFC** i przyłóż chip: aplikacja pokaże typ chipa, zawartość i co zrobić. Najczęstsza przyczyna: chip MIFARE Classic – wiele telefonów (np. Samsung serii A) go nie obsługuje; działają NTAG213/215/216. W Samsungach antena NFC jest na środku pleców.

1. Otwórz setup → **Zapisz ten setup na chipie NFC**.
2. Przyłóż chip do tyłu telefonu i przytrzymaj, aż pojawi się „Zapisano chip”.
3. Gotowe: przyłożenie tego chipa przy odblokowanym telefonie wysyła polecenie (krótka wibracja i komunikat), bez otwierania aplikacji.

Na chipie zapisywany jest adres `nfcstart://run/<id_setupu>` (rekord NDEF URI) i rekord aplikacji. Pasują typowe naklejki NTAG213/215/216.

Test bez chipa (z komputera, przez adb): `adb shell am start -a android.intent.action.VIEW -d nfcstart://run/<id>`. Test bez telefonu: `nfc-start run <id>`.

## 10. Wake-on-LAN (opcjonalnie)

Zakładka **Komputer** → wpisz adres MAC (wypełnia się z kodu QR) → **Budź komputer przed poleceniem**. Gdy komputer nie odpowiada, telefon wysyła pakiet budzący i ponawia polecenie co 10, 20, 30... sekund (do 10 prób). WoL trzeba włączyć w BIOS/UEFI i zwykle działa tylko po kablu Ethernet.

## Ograniczenia

- NFC działa tylko przy **włączonym i odblokowanym ekranie** telefonu (ograniczenie Androida).
- Telefon i komputer muszą być w **tej samej sieci Wi-Fi/LAN**. Agent odrzuca żądania spoza adresów prywatnych.
- Połączenie to zwykłe HTTP w sieci lokalnej: token chroni przed obcymi urządzeniami, ale nie przed podsłuchem w tej samej sieci. Nie używaj w sieciach publicznych.
- Agent uruchamia wyłącznie aplikacje z plików `.desktop` – telefon nie może wysłać dowolnego polecenia powłoki.
- Na **Waylandzie** (domyślnie w Ubuntu) GTK4 nie pozwala aplikacji ustawić okna „zawsze na wierzchu” ani na środku; GNOME zwykle pokazuje nowe okno na wierzchu, czasem jako powiadomienie „gotowe”. Na X11 okno jest ustawiane na wierzchu przez `wmctrl`. Wyśrodkowanie w GNOME: `gsettings set org.gnome.mutter center-new-windows true`.
- Gdy ekran komputera jest zablokowany, okno pojawi się po odblokowaniu.
- Polecenie czekające na zalogowanie wygasa po 12 h.
- APK jest podpisany kluczem `android/app/nfcstart.keystore`, który jest w publicznym repozytorium – dzięki temu aktualizacje instalują się na starą wersję. Skutek: ktoś mógłby podpisać tym kluczem własną, zmodyfikowaną wersję; instaluj APK tylko z Releases tego repozytorium. **Przejście z 0.1.0 na 0.2.0 wymaga jednorazowego odinstalowania** (inny klucz) – setupy wrócą z komputera po ponownym sparowaniu.
- Koniec pracy zamyka programy sygnałem SIGTERM (jak zwykłe zamknięcie). Program, który działa w kilku oknach, zamyka się w całości, np. wszystkie okna Firefoksa.
- Jasność działa dla wbudowanego ekranu laptopa; zewnętrzne monitory jej nie obsługują.

## Rozwój

```bash
# agent
cd agent && pip install aiohttp qrcode pytest ruff && ruff check . && pytest -q

# Android (JDK 17+, Android SDK)
cd android && ./gradlew testDebugUnitTest assembleDebug
```

Wydanie: podnieś `versionName` (i `versionCode`) w `android/app/build.gradle.kts` i wypchnij na `main` – GitHub Actions zbuduje APK i sam utworzy tag `v<wersja>` z Release. Działa też ręczny tag: `git tag v0.1.1 && git push origin v0.1.1`.

Protokół: [docs/protokol.md](docs/protokol.md).
