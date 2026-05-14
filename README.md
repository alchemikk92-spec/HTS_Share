# HTS cTrader Alert Dashboard

Lekka, samodzielna aplikacja Streamlit + Flask, która odbiera webhooki z platformy
**cTrader** (cBot / Indykator HTS) i odgrywa lokalne dźwięki alertów oraz
opcjonalnie wysyła powiadomienia push przez [Pushover](https://pushover.net/).

> Aplikacja nie wymaga żadnego serwera w chmurze ani bota Telegram/Discord.
> Wszystko działa lokalnie na Twoim komputerze.

---

## ✨ Funkcje

- **Webhook cTrader** – odbiera alerty na `http://{LOCAL_IP}:8765/webhook` (IP dynamiczne)
- **Dynamiczne aktywa** – dodaj/usuń aktywa w UI, pojawią się na panelu
- **Cztery typy alertów** na każdym aktywie: `BLUE_MAIN`, `RED_MAIN`, `BLUE_GHOST`, `RED_GHOST` (+ `CROSS`)
- **Wsparcie interwałów** – `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d` (selector na górze UI)
- **Per-alert konfiguacja**: własny dźwięk MP3, cooldown, włącz/wyłącz, Pushover on/off
- **Master switche** (globalny, dźwięk, Pushover) + timery automatycznego wyłączenia
- **Konsola alertów** + **konsola techniczna** (logi w `logs/`)
- **Mapowanie symboli** cTrader → wewnętrzne ID w `symbol_map.json`
- **Szablony graficzne** – 5 themes (Dark/Light/Neon/Ocean/Forest) – selector na górze UI

---

## 📦 Zawartość paczki

```
CTrader_HTS_Share/
├── trading_view_ctrader.py        # Główna aplikacja Streamlit + Flask
├── push_over_lib.py               # Klient Pushover (klucze z konfiguracja/pushover.json)
├── symbol_map.json                # Mapowanie symboli cTrader → ID wewnętrzne
├── requirements.txt               # Zależności Python
├── START.bat                      # Uruchamiacz dla Windows (tworzy venv przy 1. uruchomieniu)
├── konfiguracja/
│   └── pushover.example.json      # Szablon konfiguracji Pushover
├── sounds/                        # Tu wrzucasz własne pliki .mp3 / .wav
├── logs/                          # Logi tworzone automatycznie
└── ctrader_scripts/
    ├── HTS_Wstegi_Overlay.cs      # Indykator cTrader (wstęgi HTS)
    └── HTS_Wstegi_Webhook_cBot.cs # cBot wysyłający webhooki do tej aplikacji
```

---

## 🚀 Szybki start (Windows)

1. Zainstaluj **Python 3.10+** (zaznacz "Add Python to PATH").
2. Sklonuj/pobierz repo, otwórz folder `CTrader_HTS_Share`.
3. Uruchom `START.bat` – pierwszy raz utworzy się `.venv` i zainstalują zależności.
   **Przy pierwszym starcie aplikacja wyświetli formularz konfiguracyjny** – możesz tam wpisać:
   - Klucze Pushover (jeśli masz konto)
   - Mapowanie symboli cTrader (domyślnie jest już gotowe)
4. Przeglądarka otworzy się na `http://localhost:8501`.
5. W folderze `sounds/` już są gotowe dźwięki – możesz dodać własne MP3/WAV, będą dostępne w dropdown'ach.

### Ręczne uruchomienie (Linux / macOS / bez .bat)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run trading_view_ctrader.py
```

### Po uruchomieniu

1. Przeglądarka otworzy się na `http://localhost:8501`.
2. **U góry dashboardu** zobaczysz:
   - Przyciski interwałów (`1m | 5m | 15m | 30m | 1h | 4h | 1d`)
   - Przyciski motywów graficznych (🌙 Dark | ☀️ Light | ⚡ Neon | 🌊 Ocean | 🌲 Forest)
   - Metryki (liczba aktywów, liczba dźwięków)
3. **Master panel** – włączniki i timery globalnego sterowania
4. **Konfiguracja aktywów** – dla każdego aktywa po 4 alerty + dźwięki
5. **Expander zarządzania** – dodaj/usuń aktywa w locie

---

## 📊 Źródła alertów

Aplikacja **aktualnie odbiera alerty TYLKO z cTrader'a** poprzez webhook na porcie `8765`.

Nie pobiera ona żadnych danych:
- ❌ Brak pobierania cen BTC / kryptowalut
- ❌ Brak API TradingView, API cryptowalutowych itp.
- ❌ Brak bota Telegram / Discord
- ✅ Czysty webhook z cTrader + lokalne dźwięki + opcjonalnie Pushover

Możesz łatwo rozszerzyć o inne źródła (np. TradingView webhook) — webhook jest generycznym endpointem
Flask'a na porcie 8765 i można go zmodyfikować w funkcji `webhook_receiver()` w głównym pliku Python.

---

## 🔌 Integracja z cTrader

W folderze `ctrader_scripts/` znajdziesz dwa pliki C# do wklejenia w cTrader:

| Plik | Co to jest | Gdzie wkleić w cTrader |
|------|------------|------------------------|
| `HTS_Wstegi_Overlay.cs` | Indykator wstęg HTS (EMA Blue/Red + Ghost) | Indicators → New → wklej kod |
| `HTS_Wstegi_Webhook_cBot.cs` | cBot wysyłający webhook na lokalny port 8765 | cBots → New → wklej kod |

W cBocie domyślny URL webhooka to:
```
http://127.0.0.1:8765/webhook?token=HTS_ALCHEMIK
```
Tak długo jak Streamlit + Flask są uruchomione, alerty z cBota trafią do dashboardu.

### Format payloadu, który aplikacja rozumie

```json
{ "text": "HTS_BLUE_MAIN_TOUCH|UK100_P|TF:1m|Price:10541,56" }
```

Składniki:
- `HTS_<TYP>_TOUCH` – typ alertu (`BLUE_MAIN`, `RED_MAIN`, `BLUE_GHOST`, `RED_GHOST`, `CROSS`)
- `UK100_P` – symbol cTrader (mapowany przez `symbol_map.json`)
- `TF:1m` – interwał
- `Price:...` – cena (przecinek lub kropka)

---

## 🔊 Dźwięki

- Folder `sounds/` zawiera gotowe dźwięki z oryginalnego projektu.
- Możesz dodać własne MP3/WAV do `sounds/`.
- W UI każdego alertu wybierz plik z listy.
- Pole "Brak" = bez dźwięku.
- Paczka na GitHub zawiera tylko domyślne dźwięki; `.gitignore` nie ignoruje `.mp3`, więc trafiają do repo.
  Jeśli chcesz zmniejszyć rozmiar repo – usuń zbędne pliki ze `sounds/` przed pushem.

---

## 🔐 Pushover (opcjonalnie)

Plik `konfiguracja/pushover.json` jest **w .gitignore** – nie zostanie wrzucony na GitHuba.
Klucze ładowane są runtime z tego pliku. Jeśli go nie ma lub klucze są puste,
aplikacja po prostu pomija wysyłkę push (lokalne dźwięki dalej działają).

---

## 🛠 FAQ

**Q: Dlaczego port 8765?**
A: Tak jest domyślnie w cBocie. Jeśli kolizja portu – zmień `PORT_FLASK` w `trading_view_ctrader.py` oraz URL webhooka w cBocie.

**Q: Nie słyszę dźwięków.**
A: Sprawdź czy `pygame` zainstalowane, czy są pliki w `sounds/`, czy globalny dźwięk włączony w UI, czy alert ma przypisany plik.

**Q: cBot nie wysyła nic.**
A: Sprawdź czy Streamlit działa (`http://localhost:8501` otwiera się), czy zapora Windowsa nie blokuje portu 8765, oraz logi techniczne w `logs/tech_history_ctrader.txt`.

---

## 📄 Licencja

Wybierz licencję wedle uznania (np. MIT). Pamiętaj że biblioteki (Streamlit, Flask, pygame, requests) mają własne licencje.
