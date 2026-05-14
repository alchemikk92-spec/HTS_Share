"""
Lekka biblioteka do wysyłki powiadomień Pushover (https://pushover.net/).

Klucze (API token + user key) wczytywane są z pliku
    konfiguracja/pushover.json
względem folderu, w którym znajduje się ten plik.

Format pliku konfiguracja/pushover.json:
{
    "api_token": "TWOJ_API_TOKEN_APLIKACJI",
    "user_key":  "TWOJ_USER_KEY"
}

Jeżeli plik nie istnieje lub klucze są puste, wywołania `send_alert_to_tomek`
nic nie zrobią (poza logiem w konsoli) - aplikacja nadal działa.
"""

import http.client
import json
import os
import threading
import time
import urllib.parse


_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_PUSHOVER_CONFIG = os.path.join(_BASE_DIR, "konfiguracja", "pushover.json")


def _load_credentials():
    try:
        with open(_PUSHOVER_CONFIG, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("api_token", "").strip(), data.get("user_key", "").strip()
    except Exception:
        return "", ""


def send_notification(user_key, text, sound="pushover", repeat=1, sender_nickname="", priority=0, api_token=None):
    token = api_token if api_token else _load_credentials()[0]
    if not token or not user_key:
        print("[Pushover] Brak skonfigurowanych kluczy (konfiguracja/pushover.json) - pomijam wysyłkę.")
        return

    for _ in range(repeat):
        try:
            message = f"{text} -|| {sender_nickname}" if sender_nickname else str(text)
            data = urllib.parse.urlencode({
                "token": token,
                "user": user_key,
                "message": message,
                "sound": sound,
                "priority": int(priority),
            })
            headers = {"Content-type": "application/x-www-form-urlencoded"}
            conn = http.client.HTTPSConnection("api.pushover.net:443")
            conn.request("POST", "/1/messages.json", data, headers)
            response = conn.getresponse()
            print(f"[Pushover] Wysłano: {message} | Status: {response.status} {response.reason}")
            time.sleep(30 if int(priority) == 1 else 1)
        except Exception as e:
            print(f"[Pushover] Błąd: {e}")


def send_alert_to_tomek(text, sound="pushover", repeat=1, sender_nickname="", priority=0):
    """Wysyła powiadomienie do user_key z konfiguracja/pushover.json (asynchronicznie)."""
    token, user_key = _load_credentials()
    if not token or not user_key:
        print("[Pushover] Brak skonfigurowanych kluczy - powiadomienie pominięte.")
        return
    threading.Thread(
        target=send_notification,
        args=(user_key, text, sound, repeat, sender_nickname, priority, token),
        daemon=True,
    ).start()
