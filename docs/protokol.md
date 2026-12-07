# Protokół komunikacji telefon – komputer

Telefon łączy się z agentem przez HTTP w sieci lokalnej. Domyślny port: `8765`.

## Uwierzytelnienie

Każde żądanie musi mieć nagłówek:

```
Authorization: Bearer <token>
```

Token (32 losowe bajty, base64url) powstaje przy instalacji agenta i trafia do telefonu przez kod QR (`nfc-start pair`). Nowy token: `nfc-start pair --new-token` (stare parowanie przestaje działać).

Agent odrzuca:

| Sytuacja | Kod |
|---|---|
| adres spoza sieci lokalnej (inny niż prywatny, link-local, loopback) | 403 |
| brak lub zły token | 401 |
| więcej niż 60 żądań na minutę z jednego IP albo 10 błędnych tokenów w 10 min | 429 |
| błędny JSON albo setup | 400 |
| treść większa niż 512 KB | 413 |

Błędy mają postać `{"error": "opis"}`.

## Kod QR parowania

```
nfcstart://pair?h=<ip>&p=<port>&t=<token>&n=<nazwa_komputera>&m=<mac>
```

`m` (adres MAC) jest opcjonalny, służy do Wake-on-LAN.

## Chip NFC

Rekord NDEF typu URI:

```
nfcstart://run/<id_setupu>
```

plus rekord AAR (Android Application Record) z nazwą pakietu `io.github.leox1111111.nfcstart`, dzięki któremu Android otwiera właściwą aplikację. Id setupu: 1–64 znaki `A-Z a-z 0-9 _ -`.

## Format setupu

```json
{
  "id": "k3j9x0a1b2c4",
  "name": "Praca",
  "updated_at": 1796508780.3,
  "steps": [
    {"app_id": "firefox_firefox.desktop", "app_name": "Firefox", "arg": "https://github.com", "delay": 0},
    {"app_id": "code_code.desktop", "app_name": "VS Code", "arg": "", "delay": 2},
    {"app_id": "org.gnome.Terminal.desktop", "app_name": "Terminal", "arg": "", "delay": 0}
  ]
}
```

| Pole | Opis |
|---|---|
| `id` | identyfikator setupu, zapisywany na chipie |
| `name` | nazwa, do 100 znaków |
| `steps[].kind` | typ kroku: `app` (domyślny, gdy pola brak) albo akcja: `open_folder`, `open_file`, `volume`, `mute`, `unmute`, `brightness`, `wallpaper`, `theme`, `audio_output`, `music`, `lock`, `suspend`, `poweroff`, `reboot` |
| `steps[].app_id` | dla `app`: id pliku `.desktop` (np. `firefox_firefox.desktop`); dla akcji puste |
| `steps[].app_name` | nazwa do wyświetlenia |
| `steps[].arg` | `app`: opcjonalny adres lub plik, kilka – każdy w nowej linii (maks. 20) (tylko gdy `Exec` ma `%u/%U/%f/%F`, nigdy przez powłokę); `volume`/`brightness`: 0–100; `theme`: `dark`/`light`; foldery, pliki, tapeta: ścieżka (`~` dozwolone); `audio_output`: nazwa lub opis wyjścia; `music`: nazwa playlisty Leox Player |
| `steps[].shuffle` | tylko `music`: losowa kolejność |
| `focus` | id pliku `.desktop` aplikacji z kroków, która po uruchomieniu zostaje na wierzchu; pozostałe okna są minimalizowane (puste = bez zmian) |
| `locked` | gdy ekran jest zablokowany: `wait` (domyślnie, czeka na odblokowanie), `run` (w tle, bez odblokowania), `unlock` (odblokuj na czas setupu, potem zablokuj) |
| `steps[].delay` | opóźnienie przed tym krokiem, 0–600 s |

Limity: 30 kroków na setup, 200 setupów.

## Endpointy

### `GET /status`

```json
{"version": "0.1.0", "hostname": "laptop", "logged_in": true, "helper_running": true, "queued": 0}
```

- `logged_in` – jest aktywna lokalna sesja graficzna (X11/Wayland) użytkownika,
- `helper_running` – proces sesji (`nfc-start session`) działa i może pokazać okno,
- `queued` – polecenia czekające w kolejce.

### `GET /apps`

Lista aplikacji z plików `.desktop` (pomija `NoDisplay=true`, `Hidden=true`).

```json
{"apps": [{"id": "firefox_firefox.desktop", "name": "Firefox", "icon": "firefox", "accepts_arg": true}]}
```

### `POST /upload?name=<nazwa_pliku>`

Treść: surowe bajty pliku (`Content-Type: application/octet-stream`, z `Content-Length`). Nazwa jest oczyszczana (bez folderów, znaków sterujących i kropki na początku); istniejący plik nie jest nadpisywany (`nazwa (1).ext`). Zapis idzie do pliku `.part`, który po odebraniu całości zmienia nazwę. Limit 4 GB (413 powyżej).

```json
{"saved": "/home/leo/Pobrane/NFC Start/zdjecie.jpg", "name": "zdjecie.jpg", "size": 2483921}
```

### `POST /control` i `GET /control/ws` (pilot)

Jedno polecenie JSON (POST) albo wiele przez WebSocket (te same obiekty, odpowiedź tylko przy błędzie):

| Polecenie | Przykład |
|---|---|
| ruch myszy | `{"t":"move","dx":12,"dy":-4}` (maks. 400 px) |
| przewijanie | `{"t":"scroll","dy":-2}` |
| klik | `{"t":"click","b":"left","double":false}` (`left`/`right`/`middle`) |
| klawisz | `{"t":"key","k":"enter"}` (`enter`, `backspace`, `esc`, `tab`, strzałki…) |
| skrót | `{"t":"shortcut","k":"alt_tab"}` (`alt_tab`, `alt_f4`, `ctrl_c`, `ctrl_v`, `ctrl_z`, `super`…) |
| tekst | `{"t":"text","s":"Cześć"}` (maks. 500 znaków) |
| muzyka | `{"t":"media","c":"play-pause"}` (`next`, `previous`, `stop`) |
| głośność | `{"t":"volume","c":"up"}` (`down`, `mute`) |
| zasilanie | `{"t":"power","c":"suspend"}` (`lock`, `reboot`, `poweroff`) |

Odpowiedź POST: `{"ok": true, "message": "OK"}` (409 przy błędzie).

### `GET /screenshot`

PNG ekranu (robi go proces sesji przez xdg-desktop-portal). 409 – nikt nie jest zalogowany, 504 – brak odpowiedzi w 25 s.

### `GET /outbox`, `GET /outbox/<id>`, `DELETE /outbox/<id>`

Pliki czekające na telefon (`nfc-start send`). Lista: `{"files":[{"id":"…","name":"…","size":123,"time":…}]}`. Telefon pobiera plik i usuwa go ze skrzynki.

### `GET /history?limit=100`

`{"history":[{"id":"…","time":…,"setup":"Praca","action":"run","source":"nfc","state":"done","errors":0}]}`. `state`: `received` (w kolejce), `done`, `errors`, `cancelled`.

### `GET /system`

Stan komputera: `cpu_percent`, `memory` {total, used}, `disk` / `home_disk` {total, used, free}, `battery` {percent, status} albo null, `temperature` (°C), `uptime` (s), `load`.

### `GET /fs?path=<względna>&hidden=0|1`, `GET /fs/download?path=…`

Przeglądanie katalogu domowego (tylko odczyt). Ścieżka względem `~`; wyjście poza katalog domowy (także przez dowiązania) – 403. Lista: `{"path":"Dokumenty","entries":[{"name":"plan.pdf","dir":false,"size":123,"mtime":…}]}`.

### `GET /apps/running`, `POST /apps/<id>/close`, `POST /launch/<id>`

Otwarte aplikacje z menu (`{"apps":[{"id","name","icon","accepts_arg","processes"}]}`), zamknięcie aplikacji (SIGTERM) i szybkie uruchomienie (treść opcjonalna `{"arg":"youtube.com"}`) – bez okna z odliczaniem.

### `POST /notify`

`{"app":"Discord","title":"Ola","text":"hej"}` – powiadomienie z telefonu na pulpicie komputera.

### `GET /stats?days=7`

`{"days":7,"setups":[{"setup":"Gry","runs":3,"stops":2,"minutes":95}]}` – czas liczony od startu do Koniec pracy.

`GET /screenshot?width=1280` zwraca pomniejszony JPEG (podgląd na żywo; wymaga `python3-pil`).

### `GET /windows`, `POST /windows/<id>/only|focus|minimize`

Okna na pulpicie (GNOME: rozszerzenie „NFC Start – okna”, X11: wmctrl):

```json
{"windows":[{"id":2147483,"title":"YouTube","wm_class":"firefox","app_id":"firefox_firefox.desktop","minimized":false,"focused":true}]}
```

`only` – pokaż okno, wszystkie inne zminimalizuj; `focus` – pokaż; `minimize` – zminimalizuj. 409 z podpowiedzią, gdy rozszerzenie nie jest wczytane (trzeba się przelogować).

### `GET /audio-outputs`

```json
{"outputs": [{"name": "bluez_output.AA_BB.1", "description": "Słuchawki JBL"}]}
```

### `GET /music/playlists`

```json
{"installed": true, "playlists": ["Ulubione", "Miks na dziś", "Biblioteka", "Do pracy"]}
```

### `GET /setups`

```json
{"updated_at": 1796508780.3, "setups": [ ...setupy... ]}
```

### `PUT /setups`

Treść: `{"setups": [...]}`. Zastępuje całą listę (telefon jest źródłem prawdy). Zwraca zapisany dokument.

### `POST /run/<id>`

Treść (opcjonalna):

```json
{"source": "nfc", "setup": { ...pełny setup... }}
```

Jeśli `setup` jest podany, agent zapisuje go przed uruchomieniem (polecenie działa nawet bez wcześniejszej synchronizacji). Odpowiedź:

```json
{"status": "shown", "logged_in": true, "helper_running": true, "queued": 1, "version": "0.1.0", "hostname": "laptop"}
```

`status`: `shown` – okno pokaże się zaraz; `queued` – czeka na zalogowanie.

### `POST /stop/<id>`

Koniec pracy – ta sama treść i odpowiedź co `/run`. Komputer pokazuje okno z odliczaniem i zamyka aplikacje (`app`) oraz muzykę (`music`) z setupu, w odwrotnej kolejności.

`GET /status` od 0.2.0 zawiera też `"features": ["actions", "stop", "audio_outputs", "music", "upload", "locked", "control", "screenshot", "outbox", "history", "power"]`; starsze agenty nie mają tego pola.

## Kolejka

Polecenia (`action`: `run` albo `stop`) trafiają do `~/.local/state/nfc-start/queue.jsonl` (blokada `flock`). Proces sesji, uruchamiany z `~/.config/autostart/`, co sekundę odbiera polecenia i pokazuje ekran konfiguracji, gdy ekran nie jest zablokowany. Polecenia starsze niż 12 h (`queue_ttl_hours` w `~/.config/nfc-start/config.json`) są pomijane.

## Pliki agenta

| Ścieżka | Zawartość |
|---|---|
| `~/.config/nfc-start/config.json` | token, port, `countdown_seconds`, `queue_ttl_hours` (uprawnienia 600) |
| `~/.config/nfc-start/setups.json` | zsynchronizowane setupy |
| `~/.local/state/nfc-start/queue.jsonl` | kolejka poleceń |
| `~/.local/state/nfc-start/agent.log` | log (rotacja 1 MB x 3) |
