import builtins
import copy
import html
import json
import logging
import os
import re
import socket
import threading
import time
from datetime import datetime

import streamlit as st
from flask import Flask, jsonify, request

import push_over_lib as po

try:
    import pygame
    PYGAME_AVAILABLE = True
except Exception:
    pygame = None
    PYGAME_AVAILABLE = False


# ==========================================
# KONFIGURACJA POCZĄTKOWA I PLIKI
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "konfiguracja")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(CONFIG_DIR, exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)

CONFIG_FILE = os.path.join(CONFIG_DIR, "config_ctrader.json")
LEGACY_CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
HISTORY_FILE = os.path.join(LOGS_DIR, "alert_history_ctrader.txt")
TECH_HISTORY_FILE = os.path.join(LOGS_DIR, "tech_history_ctrader.txt")
SYMBOL_MAP_FILE = os.path.join(BASE_DIR, "symbol_map.json")
SOUNDS_DIR = os.path.join(BASE_DIR, "sounds")
PORT_FLASK = 8765

def get_local_ip():
    """Zwraca lokalny IP (address family IPv4)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

LOCAL_IP = get_local_ip()
ALERT_ORDER = ["BLUE_MAIN", "RED_MAIN", "BLUE_GHOST", "RED_GHOST", "CROSS"]
SUPPORTED_INTERVALS = ["1m", "2m", "3m", "4m", "5m", "10m", "15m", "20m", "30m", "45m", "1h", "2h", "3h", "4h", "6h", "8h", "12h", "1d", "1w", "1mo"]
DEFAULT_UI_INTERVALS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]

def get_default_assets():
    """Zwraca domyślne aktywa — mogą być nadpisane z configu."""
    return ["GER40_P", "BTCUSDT_P", "UK100_P", "US30_P", "US500_P", "US100_P"]

ALERT_META = {
    "BLUE_MAIN": {
        "title": "🔵 Niebieska",
        "label": "Dotknięcie Niebieskiej",
        "short": "NIEBIESKA",
        "accent": "#64B5F6",
        "soft": "rgba(100, 181, 246, 0.14)",
        "border": "rgba(100, 181, 246, 0.40)",
    },
    "RED_MAIN": {
        "title": "🔴 Czerwona",
        "label": "Dotknięcie Czerwonej",
        "short": "CZERWONA",
        "accent": "#EF5350",
        "soft": "rgba(239, 83, 80, 0.14)",
        "border": "rgba(239, 83, 80, 0.40)",
    },
    "BLUE_GHOST": {
        "title": "🔹 Cień Niebieskiej",
        "label": "Cień Niebieskiej",
        "short": "CIEŃ NIEBIESKIEJ",
        "accent": "#42A5F5",
        "soft": "rgba(66, 165, 245, 0.12)",
        "border": "rgba(66, 165, 245, 0.36)",
    },
    "RED_GHOST": {
        "title": "🔸 Cień Czerwonej",
        "label": "Cień Czerwonej",
        "short": "CIEŃ CZERWONEJ",
        "accent": "#FF7043",
        "soft": "rgba(255, 112, 67, 0.12)",
        "border": "rgba(255, 112, 67, 0.36)",
    },
    "CROSS": {
        "title": "Cross",
        "label": "Cross wsteg",
        "short": "CROSS",
        "accent": "#F7D154",
        "soft": "rgba(247, 209, 84, 0.12)",
        "border": "rgba(247, 209, 84, 0.34)",
    },
}

PUSHOVER_SOUNDS = [
    "pushover", "bike", "bugle", "cashregister", "classical", "cosmic",
    "falling", "gamelan", "incoming", "intermission", "magic", "mechanical",
    "pianobar", "siren", "spacealarm", "tugboat"
]

ASSET_COLORS = {
    "GER40_P": "#4FC3F7",
    "BTCUSDT_P": "#F7931A",
    "UK100_P": "#7E57C2",
    "US30_P": "#66BB6A",
}

DEFAULT_SYMBOL_ALIASES = {
    "GER40_P": "GER40_P",
    "GER40": "GER40_P",
    "DE40": "GER40_P",
    "DE40.": "GER40_P",
    "GER30": "GER40_P",

    "BTCUSDT_P": "BTCUSDT_P",
    "BTCUSDT": "BTCUSDT_P",
    "BTCUSD": "BTCUSDT_P",
    "BTCUSD_P": "BTCUSDT_P",
    "XBTUSD": "BTCUSDT_P",

    "UK100_P": "UK100_P",
    "UK100": "UK100_P",
    "FTSE100": "UK100_P",
    "UK100.": "UK100_P",

    "US30_P": "US30_P",
    "US30": "US30_P",
    "DJ30": "US30_P",
    "WS30": "US30_P",
}

TEXT_ALERT_REGEX = re.compile(
    r"^HTS_(BLUE_MAIN|RED_MAIN|BLUE_GHOST|RED_GHOST|CROSS|HEARTBEAT)(?:_TOUCH)?\|([^|]+)(?:\|TF:([^|]+))?\|Price:([-+]?\d+(?:[\.,]\d+)?)$",
    re.IGNORECASE,
)

log_lock = threading.Lock()
audio_lock = threading.Lock()
AUDIO_READY = False


def get_runtime_store():
    if not hasattr(builtins, "_ctrader_runtime_store"):
        builtins._ctrader_runtime_store = {
            "lock": threading.Lock(),
            "state": {
                "last_alert_time": {},
                "last_pushover_time": {},
                "last_heartbeat_time": {},
            },
        }
    return builtins._ctrader_runtime_store


_runtime_store = get_runtime_store()
runtime_lock = _runtime_store["lock"]
RUNTIME_STATE = _runtime_store["state"]


# ==========================================
# AUDIO
# ==========================================
def init_audio_if_possible():
    global AUDIO_READY
    if not PYGAME_AVAILABLE:
        AUDIO_READY = False
        return

    if AUDIO_READY:
        return

    try:
        pygame.mixer.init()
        AUDIO_READY = True
    except Exception:
        AUDIO_READY = False


# ==========================================
# DOMYŚLNA KONFIGURACJA
# ==========================================
def default_alert_config():
    return {
        "enabled": False,
        "cooldown_minutes": 15,
        "local_sound": "Brak",
        "pushover_enabled": False,
        "pushover_sound": "pushover",
        "pushover_cooldown_minutes": 60,
        "last_alert_time": 0,
        "last_pushover_time": 0,
    }


INTERVALS = SUPPORTED_INTERVALS

def default_asset_config():
    return {
        "enabled": True,
        "ctrader_symbol": "",
        "intervals": {
            interval: {
                "enabled": True,
                "alerts": {
                    alert_type: default_alert_config()
                    for alert_type in ALERT_ORDER
                }
            }
            for interval in INTERVALS
        }
    }


def default_config():
    return {
        "global_master_switch": True,
        "global_timer_until": None,
        "global_timer_duration_minutes": 240,
        "sound_master_active": True,
        "sound_master_expires_at": None,
        "pushover_master_active": False,
        "pushover_master_expires_at": None,
        "ui_theme": "dark",
        "selected_intervals": DEFAULT_UI_INTERVALS.copy(),
        "heartbeat_expected_minutes": 15,
        "assets": {
            asset: default_asset_config()
            for asset in get_default_assets()
        }
    }


def get_assets_from_config(config):
    """Zwraca listę aktywów z configu, w kolejności kluczy."""
    return list(config.get("assets", {}).keys())


# ==========================================
# STREAMLIT CONFIG
# ==========================================
st.set_page_config(
    page_title="Trading Algo Dashboard | cTrader",
    layout="wide",
    page_icon="📈"
)

# Inicjalizacja session_state - MUSI być na początkU (zaraz po set_page_config)
if "selected_interval" not in st.session_state:
    st.session_state.selected_interval = "1m"

if "selected_theme" not in st.session_state:
    st.session_state.selected_theme = "dark"

if "setup_wizard_done" not in st.session_state:
    st.session_state.setup_wizard_done = False

# Wczytaj theme z config gdy już config istnieje
if os.path.exists(CONFIG_FILE):
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            _temp_cfg = json.load(f)
            _saved_theme = _temp_cfg.get("ui_theme", "dark")
            st.session_state.selected_theme = _saved_theme
    except Exception:
        pass


# ==========================================
# FUNKCJE POMOCNICZE
# ==========================================
def save_config(config):
    import tempfile
    _dir = os.path.dirname(CONFIG_FILE)
    with tempfile.NamedTemporaryFile("w", dir=_dir, delete=False,
                                     suffix=".tmp", encoding="utf-8") as _tf:
        json.dump(config, _tf, indent=4, ensure_ascii=False)
        _tf_path = _tf.name
    os.replace(_tf_path, CONFIG_FILE)



def migrate_from_legacy_if_needed():
    cfg = default_config()

    if not os.path.exists(LEGACY_CONFIG_FILE):
        return cfg

    try:
        with open(LEGACY_CONFIG_FILE, "r", encoding="utf-8") as f:
            legacy = json.load(f)
    except Exception:
        return cfg

    cfg["global_master_switch"] = legacy.get("global_master_switch", True)
    cfg["global_timer_until"] = legacy.get("global_timer_until")
    cfg["global_timer_duration_minutes"] = legacy.get("global_timer_duration_minutes", 240)

    legacy_assets = legacy.get("assets", {})

    for asset in ASSETS:
        old_asset = legacy_assets.get(asset, {})
        if not isinstance(old_asset, dict):
            continue

        first_interval_cfg = None
        for interval_name in ["1m", "5m", "15m", "30m", "1h", "4h"]:
            candidate = old_asset.get(interval_name)
            if isinstance(candidate, dict):
                first_interval_cfg = candidate
                break

        if first_interval_cfg is None:
            for value in old_asset.values():
                if isinstance(value, dict):
                    first_interval_cfg = value
                    break

        if first_interval_cfg is None:
            first_interval_cfg = {}

        asset_enabled = any(
            isinstance(v, dict) and v.get("enabled", False)
            for v in old_asset.values()
        )

        cfg["assets"][asset]["enabled"] = asset_enabled

        for alert_type in ALERT_ORDER:
            cfg["assets"][asset]["alerts"][alert_type].update({
                "enabled": first_interval_cfg.get("enabled", False),
                "cooldown_minutes": int(first_interval_cfg.get("cooldown_minutes", 15)),
                "local_sound": first_interval_cfg.get("local_sound", "Brak"),
                "pushover_enabled": first_interval_cfg.get("pushover_enabled", False),
                "pushover_sound": first_interval_cfg.get("pushover_sound", "pushover"),
                "last_alert_time": 0,
            })

    return cfg



def normalize_config(config):
    selected_intervals_raw = config.get("selected_intervals", DEFAULT_UI_INTERVALS)
    if not isinstance(selected_intervals_raw, list):
        selected_intervals_raw = DEFAULT_UI_INTERVALS
    selected_intervals = [iv for iv in selected_intervals_raw if iv in SUPPORTED_INTERVALS]
    if not selected_intervals:
        selected_intervals = DEFAULT_UI_INTERVALS.copy()

    normalized = {
        "global_master_switch": config.get("global_master_switch", True),
        "global_timer_until": config.get("global_timer_until"),
        "global_timer_duration_minutes": int(config.get("global_timer_duration_minutes", 240)),
        "sound_master_active": config.get("sound_master_active", True),
        "sound_master_expires_at": config.get("sound_master_expires_at"),
        "pushover_master_active": config.get("pushover_master_active", False),
        "pushover_master_expires_at": config.get("pushover_master_expires_at"),
        "ui_theme": config.get("ui_theme", "dark"),
        "selected_intervals": selected_intervals,
        "heartbeat_expected_minutes": int(config.get("heartbeat_expected_minutes", 15)),
        "assets": {},
    }

    assets_block = config.get("assets", {})
    if not isinstance(assets_block, dict):
        assets_block = {}

    if not assets_block:
        assets_block = default_config()["assets"]

    for asset, raw_asset in assets_block.items():
        asset_name = str(asset).upper()
        if not isinstance(raw_asset, dict):
            raw_asset = {}

        normalized["assets"][asset_name] = {
            "enabled": raw_asset.get("enabled", True),
            "ctrader_symbol": str(raw_asset.get("ctrader_symbol", asset_name)).strip().upper(),
            "intervals": {},
        }

        raw_intervals = raw_asset.get("intervals", {})
        raw_alerts_old = raw_asset.get("alerts", {})  # dla backcompat

        # Jeśli jest stara struktura bez "intervals" - konwertuj alerts na wszystkie interwały
        if raw_alerts_old and not raw_intervals:
            for interval in INTERVALS:
                raw_intervals[interval] = {"alerts": raw_alerts_old}

        if not isinstance(raw_intervals, dict):
            raw_intervals = {}

        for interval in INTERVALS:
            raw_interval = raw_intervals.get(interval, {})
            if not isinstance(raw_interval, dict):
                raw_interval = {}

            normalized["assets"][asset_name]["intervals"][interval] = {
                "enabled": raw_interval.get("enabled", True),
                "alerts": {}
            }

            raw_alerts = raw_interval.get("alerts", {})
            if not isinstance(raw_alerts, dict):
                raw_alerts = {}

            for alert_type in ALERT_ORDER:
                raw_alert = raw_alerts.get(alert_type, {})
                if not isinstance(raw_alert, dict):
                    raw_alert = {}

                merged = default_alert_config()
                merged.update({
                    "enabled": raw_alert.get("enabled", False),
                    "cooldown_minutes": int(raw_alert.get("cooldown_minutes", 15)),
                    "local_sound": raw_alert.get("local_sound", "Brak"),
                    "pushover_enabled": raw_alert.get("pushover_enabled", False),
                    "pushover_sound": raw_alert.get("pushover_sound", "pushover"),
                    "pushover_cooldown_minutes": int(raw_alert.get("pushover_cooldown_minutes", 60)),
                    "last_alert_time": raw_alert.get("last_alert_time", 0),
                    "last_pushover_time": raw_alert.get("last_pushover_time", 0),
                })
                normalized["assets"][asset_name]["intervals"][interval]["alerts"][alert_type] = merged

    return normalized



def load_config():
    if not os.path.exists(CONFIG_FILE):
        cfg = migrate_from_legacy_if_needed()
        cfg = normalize_config(cfg)
        save_config(cfg)
        return cfg

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        raw_config = json.load(f)

    normalized = normalize_config(raw_config)
    if normalized != raw_config:
        save_config(normalized)
    return normalized



def get_visible_assets(config):
    assets = config.get("assets", {})
    if not isinstance(assets, dict):
        return []
    return list(assets.keys())


def load_symbol_map():
    merged = dict(DEFAULT_SYMBOL_ALIASES)

    if os.path.exists(SYMBOL_MAP_FILE):
        try:
            with open(SYMBOL_MAP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    merged[str(k).upper()] = str(v).upper()
        except Exception:
            pass

    return merged


def load_pushover_credentials():
    po_cfg_path = os.path.join(CONFIG_DIR, "pushover.json")
    try:
        with open(po_cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {
            "api_token": str(data.get("api_token", "")).strip(),
            "user_key": str(data.get("user_key", "")).strip(),
        }
    except Exception:
        return {"api_token": "", "user_key": ""}


def save_pushover_credentials(api_token: str, user_key: str):
    po_cfg_path = os.path.join(CONFIG_DIR, "pushover.json")
    with open(po_cfg_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "api_token": str(api_token).strip(),
                "user_key": str(user_key).strip(),
            },
            f,
            indent=2,
            ensure_ascii=False,
        )


def guess_primary_ctrader_symbol(asset_name: str, symbol_map: dict) -> str:
    asset_upper = str(asset_name).strip().upper()
    candidates = [
        str(alias).strip().upper()
        for alias, target in symbol_map.items()
        if str(target).strip().upper() == asset_upper and str(alias).strip().upper() != asset_upper
    ]
    if not candidates:
        return asset_upper

    preferred = sorted(
        candidates,
        key=lambda alias: (
            0 if alias.endswith("_P") else 1,
            0 if asset_upper.replace("USDT", "USD") in alias else 1,
            len(alias),
            alias,
        ),
    )
    return preferred[0]


def build_asset_registry_rows(config: dict, symbol_map: dict) -> list[dict]:
    rows = []
    for asset_name in get_visible_assets(config):
        asset_cfg = config.get("assets", {}).get(asset_name, {})
        saved_ctrader_symbol = str(asset_cfg.get("ctrader_symbol", "") or "").strip().upper()
        rows.append(
            {
                "_source_asset": asset_name,
                "cTrader symbol": saved_ctrader_symbol or guess_primary_ctrader_symbol(asset_name, symbol_map),
                "Nazwa w programie": asset_name,
            }
        )
    return rows


def get_selected_intervals(config: dict) -> list[str]:
    raw = config.get("selected_intervals", DEFAULT_UI_INTERVALS)
    if not isinstance(raw, list):
        raw = DEFAULT_UI_INTERVALS
    selected = [iv for iv in raw if iv in SUPPORTED_INTERVALS]
    return selected or DEFAULT_UI_INTERVALS.copy()


def make_runtime_alert_key(asset: str, interval: str, alert_type: str) -> str:
    return f"{str(asset).upper()}|{str(interval).lower()}|{str(alert_type).upper()}"


def make_runtime_interval_key(asset: str, interval: str) -> str:
    return f"{str(asset).upper()}|{str(interval).lower()}"


def get_runtime_last_alert_time(asset: str, interval: str, alert_type: str, fallback: float = 0.0) -> float:
    with runtime_lock:
        return float(RUNTIME_STATE["last_alert_time"].get(make_runtime_alert_key(asset, interval, alert_type), fallback))


def set_runtime_last_alert_time(asset: str, interval: str, alert_type: str, value: float) -> None:
    with runtime_lock:
        RUNTIME_STATE["last_alert_time"][make_runtime_alert_key(asset, interval, alert_type)] = float(value)


def get_runtime_last_pushover_time(asset: str, interval: str, alert_type: str, fallback: float = 0.0) -> float:
    with runtime_lock:
        return float(RUNTIME_STATE["last_pushover_time"].get(make_runtime_alert_key(asset, interval, alert_type), fallback))


def set_runtime_last_pushover_time(asset: str, interval: str, alert_type: str, value: float) -> None:
    with runtime_lock:
        RUNTIME_STATE["last_pushover_time"][make_runtime_alert_key(asset, interval, alert_type)] = float(value)


def get_runtime_last_heartbeat(asset: str, interval: str) -> float:
    with runtime_lock:
        return float(RUNTIME_STATE["last_heartbeat_time"].get(make_runtime_interval_key(asset, interval), 0.0))


def set_runtime_last_heartbeat(asset: str, interval: str, value: float) -> None:
    with runtime_lock:
        RUNTIME_STATE["last_heartbeat_time"][make_runtime_interval_key(asset, interval)] = float(value)



def write_log_line_to_file(filename, message):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_line = f"[{timestamp}] {message}\n"

    with log_lock:
        with open(filename, "a", encoding="utf-8") as f:
            f.write(log_line)
            f.flush()



def write_log_line(message):
    write_log_line_to_file(HISTORY_FILE, message)



def log_alert(message):
    write_log_line(message)



def log_webhook(raw_symbol, mapped_symbol, interval, alert_type, cena, payload):
    try:
        payload_short = json.dumps(payload, ensure_ascii=False)
    except Exception:
        payload_short = str(payload)

    write_log_line(
        f"📩 WEBHOOK IN | raw={raw_symbol} | mapped={mapped_symbol} | interval={interval} | type={alert_type} | cena={cena} | payload={payload_short}"
    )



def log_decision(message):
    write_log_line(f"🧠 DECYZJA | {message}")



def log_tech(message):
    write_log_line_to_file(TECH_HISTORY_FILE, f"⚙️ TECH | {message}")



def read_history_lines(limit=100):
    if not os.path.exists(HISTORY_FILE):
        return ["Brak historii alertów."]
    with log_lock:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
    return list(reversed(lines[-limit:]))



def read_tech_history_lines(limit=100):
    if not os.path.exists(TECH_HISTORY_FILE):
        return ["Brak logów technicznych."]
    with log_lock:
        with open(TECH_HISTORY_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
    return list(reversed(lines[-limit:]))



def get_local_sounds():
    if not os.path.exists(SOUNDS_DIR):
        os.makedirs(SOUNDS_DIR)
    sounds = ["Brak"] + [f for f in os.listdir(SOUNDS_DIR) if f.lower().endswith((".mp3", ".wav"))]
    sounds = sorted(set(sounds), key=lambda x: (x != "Brak", x.lower()))
    return sounds



def play_local_sound(sound_filename):
    if sound_filename == "Brak":
        return

    init_audio_if_possible()

    if not AUDIO_READY:
        raise RuntimeError("Audio nie jest dostępne (pygame mixer nie został uruchomiony).")

    path = os.path.join(SOUNDS_DIR, sound_filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Nie znaleziono pliku dźwięku: {path}")

    with audio_lock:
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()



def get_line_color(line: str):
    upper_line = line.upper()

    if "TECH" in upper_line:
        return "#90CAF9"
    if "WEBHOOK IN" in upper_line:
        return "#81C784"
    if "DECYZJA" in upper_line:
        return "#4DD0E1"
    if "NIEBIESK" in upper_line:
        return "#64B5F6"
    if "CZERWON" in upper_line:
        return "#EF5350"
    if "COOLDOWN_ACTIVE" in upper_line or "FROZEN" in upper_line:
        return "#FFCA28"
    if "ZABLOKOWANO" in upper_line:
        return "#EF5350"
    if "NIEZNANY SYMBOL" in upper_line or "NIEZNANY TYP ALERTU" in upper_line:
        return "#FFA726"
    if "BŁĄD" in upper_line or "BLAD" in upper_line:
        return "#FF8A65"
    if "OK" in upper_line or "SUCCESS" in upper_line:
        return "#66BB6A"
    if "POMINIĘTY" in upper_line or "POMINIETY" in upper_line:
        return "#BDBDBD"

    for asset, color in ASSET_COLORS.items():
        if asset in upper_line:
            return color

    return "#26A69A"



def build_console_html(lines):
    html_lines = []

    for raw_line in lines:
        clean_line = raw_line.rstrip("\n")
        escaped_line = html.escape(clean_line)
        color = get_line_color(clean_line)
        html_lines.append(
            f'<div class="console-line" style="color:{color};">{escaped_line}</div>'
        )

    return "".join(html_lines)



def format_seconds_to_mmss(seconds):
    seconds = max(0, int(seconds))
    minutes = seconds // 60
    secs = seconds % 60
    return f"{minutes:02d}:{secs:02d}"


def format_minutes_age(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "<1m"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    rem_minutes = minutes % 60
    if rem_minutes:
        return f"{hours}h {rem_minutes}m"
    return f"{hours}h"


def get_heartbeat_status(config, asset, interval):
    last_seen = get_runtime_last_heartbeat(asset, interval)
    expected_minutes = max(1, int(config.get("heartbeat_expected_minutes", 15)))
    if last_seen <= 0:
        return {
            "state": "missing",
            "label": "!! brak",
            "age": None,
            "stale": True,
        }

    age_seconds = max(0, int(time.time() - last_seen))
    stale = age_seconds > expected_minutes * 60
    return {
        "state": "stale" if stale else "ok",
        "label": f'{"!! opozniony" if stale else "OK"} {format_minutes_age(age_seconds)}',
        "age": age_seconds,
        "stale": stale,
    }



def get_alert_cfg(config, asset, alert_type, interval=None):
    """Zwraca config alertu dla danego aktywa, alert_type, i opcjonalnie interwału."""
    if interval is None:
        interval = st.session_state.get("selected_interval", "1m")

    try:
        return config["assets"][asset]["intervals"][interval]["alerts"][alert_type]
    except (KeyError, TypeError):
        # fallback dla starej struktury
        try:
            return config["assets"][asset]["alerts"][alert_type]
        except (KeyError, TypeError):
            return default_alert_config()


def get_interval_cfg(config, asset, interval):
    try:
        return config["assets"][asset]["intervals"][interval]
    except (KeyError, TypeError):
        return {"enabled": True, "alerts": {}}


def set_alert_cfg(config, asset, alert_type, alert_data, interval=None):
    """Ustawia config alertu dla danego aktywa, alert_type, i interwału."""
    if interval is None:
        interval = st.session_state.get("selected_interval", "1m")

    if asset not in config["assets"]:
        config["assets"][asset] = default_asset_config()

    if "intervals" not in config["assets"][asset]:
        config["assets"][asset]["intervals"] = {}

    if interval not in config["assets"][asset]["intervals"]:
        config["assets"][asset]["intervals"][interval] = {"enabled": True, "alerts": {}}

    if "alerts" not in config["assets"][asset]["intervals"][interval]:
        config["assets"][asset]["intervals"][interval]["alerts"] = {}

    config["assets"][asset]["intervals"][interval]["alerts"][alert_type] = alert_data


def set_interval_enabled(config, asset, interval, enabled):
    if asset not in config["assets"]:
        config["assets"][asset] = default_asset_config()
    if "intervals" not in config["assets"][asset]:
        config["assets"][asset]["intervals"] = {}
    if interval not in config["assets"][asset]["intervals"]:
        config["assets"][asset]["intervals"][interval] = {"enabled": True, "alerts": {}}
    config["assets"][asset]["intervals"][interval]["enabled"] = bool(enabled)


def get_alert_freeze_remaining_seconds(alert_cfg, asset=None, interval=None, alert_type=None):
    current_time = time.time()
    last_time = alert_cfg.get("last_alert_time", 0)
    if asset is not None and interval is not None and alert_type is not None:
        last_time = get_runtime_last_alert_time(asset, interval, alert_type, last_time)
    cooldown_seconds = int(alert_cfg.get("cooldown_minutes", 15) * 60)
    remaining = int((last_time + cooldown_seconds) - current_time)
    return max(0, remaining)



def apply_global_timer_expiration_if_needed(config):
    _now = time.time()
    _changed = False
    timer_until = config.get("global_timer_until")
    if timer_until and _now > timer_until:
        config["global_master_switch"] = False
        config["global_timer_until"] = None
        log_decision("Timer globalny wygasł -> ustawiono MASTER OFF")
        _changed = True
    sm_expires = config.get("sound_master_expires_at")
    if sm_expires is not None and _now > sm_expires:
        config["sound_master_active"] = False
        config["sound_master_expires_at"] = None
        log_decision("Timer Sound MP3 wygasł -> dźwięki wyłączone")
        _changed = True
    po_expires = config.get("pushover_master_expires_at")
    if po_expires is not None and _now > po_expires:
        config["pushover_master_active"] = False
        config["pushover_master_expires_at"] = None
        log_decision("Timer Pushover wygasł -> Pushover wyłączony")
        _changed = True
    if _changed:
        save_config(config)




def normalize_interval(raw_interval):
    if raw_interval is None:
        return "UNKNOWN"

    interval = str(raw_interval).strip().lower()

    mapping = {
        "1": "1m",
        "1m": "1m",
        "m1": "1m",
        "minute": "1m",
        "minute1": "1m",
        "5": "5m",
        "5m": "5m",
        "m5": "5m",
        "minute5": "5m",
        "15": "15m",
        "15m": "15m",
        "m15": "15m",
        "minute15": "15m",
        "30": "30m",
        "30m": "30m",
        "m30": "30m",
        "minute30": "30m",
        "60": "1h",
        "60m": "1h",
        "1h": "1h",
        "h1": "1h",
        "hour": "1h",
        "hour1": "1h",
        "240": "4h",
        "240m": "4h",
        "4h": "4h",
        "h4": "4h",
        "hour4": "4h",
        "120": "2h",
        "120m": "2h",
        "2h": "2h",
        "h2": "2h",
        "180": "3h",
        "180m": "3h",
        "3h": "3h",
        "h3": "3h",
        "360": "6h",
        "360m": "6h",
        "6h": "6h",
        "h6": "6h",
        "480": "8h",
        "480m": "8h",
        "8h": "8h",
        "h8": "8h",
        "720": "12h",
        "720m": "12h",
        "12h": "12h",
        "h12": "12h",
        "2": "2m",
        "2m": "2m",
        "m2": "2m",
        "3": "3m",
        "3m": "3m",
        "m3": "3m",
        "4": "4m",
        "4m": "4m",
        "m4": "4m",
        "10": "10m",
        "10m": "10m",
        "m10": "10m",
        "20": "20m",
        "20m": "20m",
        "m20": "20m",
        "45": "45m",
        "45m": "45m",
        "m45": "45m",
        "1d": "1d",
        "daily": "1d",
        "d1": "1d",
        "1w": "1w",
        "weekly": "1w",
        "w1": "1w",
        "1mo": "1mo",
        "monthly": "1mo",
        "mo1": "1mo",
    }

    return mapping.get(interval, str(raw_interval).strip())


def normalize_asset(raw_symbol):
    symbol_map = load_symbol_map()
    if raw_symbol is None:
        return "UNKNOWN"
    raw_upper = str(raw_symbol).strip().upper()
    return symbol_map.get(raw_upper, raw_upper)



def normalize_alert_type(raw_alert_type):
    if raw_alert_type is None:
        return "UNKNOWN"

    text = str(raw_alert_type).strip().upper()
    text = text.replace("_ENTER", "")
    text = text.replace("_TOUCH", "")

    aliases = {
        "BLUE_MAIN": "BLUE_MAIN",
        "RED_MAIN": "RED_MAIN",
        "BLUE_GHOST": "BLUE_GHOST",
        "RED_GHOST": "RED_GHOST",
        "CROSS": "CROSS",
        "HEARTBEAT": "HEARTBEAT",
        "DOTKNIECIE_NIEBIESKIEJ": "BLUE_MAIN",
        "DOTKNIĘCIE_NIEBIESKIEJ": "BLUE_MAIN",
        "DOTKNIECIE_CZERWONEJ": "RED_MAIN",
        "DOTKNIĘCIE_CZERWONEJ": "RED_MAIN",
        "CIEN_NIEBIESKIEJ": "BLUE_GHOST",
        "CIEŃ_NIEBIESKIEJ": "BLUE_GHOST",
        "CIEN_CZERWONEJ": "RED_GHOST",
        "CIEŃ_CZERWONEJ": "RED_GHOST",
    }

    return aliases.get(text, text)



def parse_ctrader_payload(data):
    # Format z cTradera:
    # {"text":"HTS_BLUE_MAIN_TOUCH|UK100_P|TF:1m|Price:10541,56"}
    text_value = data.get("text")
    if isinstance(text_value, str):
        match = TEXT_ALERT_REGEX.match(text_value.strip())
        if match:
            alert_type = normalize_alert_type(match.group(1))
            symbol = match.group(2).strip()
            interval = normalize_interval(match.group(3)) if match.group(3) else "UNKNOWN"
            price_text = match.group(4).replace(",", ".")
            price = float(price_text)
            return {
                "raw_symbol": symbol,
                "mapped_symbol": normalize_asset(symbol),
                "interval": interval,
                "alert_type": alert_type,
                "akcja": ALERT_META.get(alert_type, {}).get("label", alert_type),
                "cena": price,
                "transport": "ctrader_text",
            }

    symbol = data.get("symbol", data.get("asset", data.get("instrument", "UNKNOWN")))
    interval = normalize_interval(data.get("interval", data.get("timeframe", data.get("tf", "UNKNOWN"))))
    alert_type = normalize_alert_type(
        data.get("alert_type", data.get("type", data.get("akcja_typ", data.get("akcja", "UNKNOWN"))))
    )
    price = data.get("cena", data.get("price", "Brak"))
    if isinstance(price, str):
        price = price.replace(",", ".")

    return {
        "raw_symbol": symbol,
        "mapped_symbol": normalize_asset(symbol),
        "interval": interval,
        "alert_type": alert_type,
        "akcja": ALERT_META.get(alert_type, {}).get("label", str(data.get("akcja", alert_type))),
        "cena": price,
        "transport": "structured_json",
    }


# ==========================================
# SERWER FLASK (WEBHOOKS) W TLE
# ==========================================
app = Flask(__name__)


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "healthy", "time": time.time(), "port": PORT_FLASK}), 200


@app.route('/webhook', methods=['POST'])
def webhook_receiver():
    data = request.json or {}
    parsed = parse_ctrader_payload(data)

    raw_symbol = parsed["raw_symbol"]
    mapped_symbol = parsed["mapped_symbol"]
    interval = parsed.get("interval", "UNKNOWN")
    alert_type = parsed["alert_type"]
    akcja = parsed["akcja"]
    cena = parsed["cena"]

    log_webhook(raw_symbol, mapped_symbol, interval, alert_type, cena, data)

    config = load_config()
    apply_global_timer_expiration_if_needed(config)

    if not config["global_master_switch"]:
        log_decision(f"ZABLOKOWANO | Master OFF | raw={raw_symbol} | mapped={mapped_symbol} | interval={interval} | type={alert_type} | cena={cena}")
        return jsonify({"status": "blocked_by_master"}), 200

    if mapped_symbol not in config["assets"]:
        log_decision(f"NIEZNANY SYMBOL | raw={raw_symbol} | mapped={mapped_symbol} | interval={interval} | type={alert_type}")
        return jsonify({"status": "unknown_symbol"}), 200

    asset_cfg = config["assets"][mapped_symbol]

    if not asset_cfg.get("enabled", True):
        log_decision(f"ZABLOKOWANO | asset={mapped_symbol} | interval={interval} | reason=asset_disabled | type={alert_type}")
        return jsonify({"status": "asset_disabled"}), 200

    interval_cfg = get_interval_cfg(config, mapped_symbol, interval)
    if not interval_cfg.get("enabled", True):
        log_decision(f"ZABLOKOWANO | asset={mapped_symbol} | interval={interval} | reason=interval_disabled | type={alert_type}")
        return jsonify({"status": "interval_disabled"}), 200

    if alert_type == "HEARTBEAT":
        set_runtime_last_heartbeat(mapped_symbol, interval, time.time())
        log_tech(f"HEARTBEAT OK | asset={mapped_symbol} | interval={interval} | cena={cena}")
        return jsonify({"status": "heartbeat_ok"}), 200

    if alert_type not in ALERT_ORDER:
        log_decision(f"NIEZNANY TYP ALERTU | asset={mapped_symbol} | interval={interval} | type={alert_type}")
        return jsonify({"status": "unknown_alert_type"}), 200

    alert_cfg = get_alert_cfg(config, mapped_symbol, alert_type, interval=interval)

    if not alert_cfg["enabled"]:
        log_decision(f"ZABLOKOWANO | asset={mapped_symbol} | interval={interval} | type={alert_type} | reason=alert_disabled")
        return jsonify({"status": "alert_disabled"}), 200

    current_time = time.time()
    last_time = get_runtime_last_alert_time(mapped_symbol, interval, alert_type, alert_cfg.get("last_alert_time", 0))
    cooldown_seconds = int(alert_cfg["cooldown_minutes"] * 60)

    if current_time - last_time < cooldown_seconds:
        remain = int(cooldown_seconds - (current_time - last_time))
        log_decision(f"COOLDOWN_ACTIVE | asset={mapped_symbol} | interval={interval} | type={alert_type} | pozostało={remain}s")
        return jsonify({"status": "cooldown_active"}), 200

    set_runtime_last_alert_time(mapped_symbol, interval, alert_type, current_time)
    set_runtime_last_heartbeat(mapped_symbol, interval, current_time)

    sound_master_on = config.get("sound_master_active", True)
    if alert_cfg["local_sound"] != "Brak" and sound_master_on:
        try:
            play_local_sound(alert_cfg["local_sound"])
            log_tech(
                f"Dźwięk lokalny OK | asset={mapped_symbol} | type={alert_type} | plik={alert_cfg['local_sound']}"
            )
        except Exception as e:
            log_tech(
                f"Dźwięk lokalny BŁĄD | asset={mapped_symbol} | type={alert_type} | plik={alert_cfg['local_sound']} | error={e}"
            )
    elif not sound_master_on:
        log_tech(f"Dźwięk lokalny POMINIĘTY | asset={mapped_symbol} | type={alert_type} | reason=sound_master_off")
    else:
        log_tech(f"Dźwięk lokalny POMINIĘTY | asset={mapped_symbol} | type={alert_type} | plik=Brak")

    pushover_master_on = config.get("pushover_master_active", False)
    if alert_cfg["pushover_enabled"] and pushover_master_on:
        po_cd_secs = int(alert_cfg.get("pushover_cooldown_minutes", 0)) * 60
        last_po_time = get_runtime_last_pushover_time(mapped_symbol, interval, alert_type, float(alert_cfg.get("last_pushover_time", 0)))
        if po_cd_secs > 0 and current_time - last_po_time < po_cd_secs:
            po_remain = int(po_cd_secs - (current_time - last_po_time))
            log_tech(f"Pushover COOLDOWN | asset={mapped_symbol} | type={alert_type} | pozostało={po_remain}s")
        else:
            try:
                msg = f"🔥 {mapped_symbol} [{interval}] - {akcja} | Cena: {cena}"
                po.send_alert_to_tomek(text=msg, sound=alert_cfg["pushover_sound"], priority=0)
                set_runtime_last_pushover_time(mapped_symbol, interval, alert_type, current_time)
                log_tech(
                    f"Pushover OK | asset={mapped_symbol} | type={alert_type} | sound={alert_cfg['pushover_sound']} | text={msg}"
                )
            except Exception as e:
                log_tech(f"Pushover BŁĄD | asset={mapped_symbol} | type={alert_type} | error={e}")
    elif not pushover_master_on:
        log_tech(f"Pushover POMINIĘTY | asset={mapped_symbol} | type={alert_type} | reason=pushover_master_off")
    else:
        log_tech(f"Pushover POMINIĘTY | asset={mapped_symbol} | type={alert_type} | reason=disabled")

    log_alert(
        f"✅ ALERT HTS | {mapped_symbol} | interval={interval} | type={alert_type} | akcja={akcja} | cena={cena} | raw={raw_symbol}"
    )

    return jsonify({"status": "success"}), 200



def run_flask():
    log = logging.getLogger("werkzeug")
    log.setLevel(logging.ERROR)
    app.run(host="0.0.0.0", port=PORT_FLASK, use_reloader=False, threaded=True)


if "flask_thread_started_ctrader" not in st.session_state:
    threading.Thread(target=run_flask, daemon=True).start()
    st.session_state.flask_thread_started_ctrader = True


# ==========================================
# THEMES - CSS
# ==========================================
THEMES = {
    "dark": {
        "bg_main": "#131722",
        "bg_card": "#1e222d",
        "text": "#d1d4dc",
        "accent": "#2962ff",
        "border": "#2a2e39",
        "name": "🌙 Dark (Domyślny)"
    },
    "light": {
        "bg_main": "#f5f5f5",
        "bg_card": "#ffffff",
        "text": "#1a1a1a",
        "accent": "#1e53e5",
        "border": "#e0e0e0",
        "name": "☀️ Light"
    },
    "neon": {
        "bg_main": "#0a0e1a",
        "bg_card": "#1a1f2e",
        "text": "#00ff88",
        "accent": "#00ffff",
        "border": "#00ff88",
        "name": "⚡ Neon"
    },
    "ocean": {
        "bg_main": "#001f3f",
        "bg_card": "#003d5c",
        "text": "#b3e5fc",
        "accent": "#00bcd4",
        "border": "#0097a7",
        "name": "🌊 Ocean"
    },
    "forest": {
        "bg_main": "#0d2d1d",
        "bg_card": "#1a3a2a",
        "text": "#a8d5ba",
        "accent": "#2ecc71",
        "border": "#27ae60",
        "name": "🌲 Forest"
    }
}

def get_current_theme():
    return THEMES.get(st.session_state.selected_theme, THEMES["dark"])

# ==========================================
# STYL
# ==========================================
current_theme = get_current_theme()

st.markdown("""
    <style>
    .stApp {
        background-color: __BG_MAIN__;
        color: __TEXT_MAIN__;
    }

    #MainMenu {{ visibility: hidden; }}
    footer {{ visibility: hidden; }}
    header {{ visibility: hidden; }}

    div[data-testid="stForm"] {{
        background-color: {current_theme['bg_card']};
        border: 1px solid {current_theme['border']};
        border-radius: 12px;
        padding: 10px 10px 8px 10px;
        box-shadow: 0 8px 16px rgba(0,0,0,0.4);
        min-height: 0 !important;
    }

    div[data-testid="stForm"]:hover {{
        border-color: {current_theme['accent']};
    }}

    div[data-testid="stFormSubmitButton"] {{
        margin-top: 0 !important;
        margin-bottom: 0 !important;
    }}

    div[data-testid="stFormSubmitButton"] > button {{
        background: linear-gradient(90deg, {current_theme['accent']} 0%, {current_theme['accent']} 100%);
        color: white;
        border: none;
        border-radius: 8px;
        font-weight: 700;
        width: 100%;
        min-height: 22px !important;
        height: 22px !important;
        padding: 0 8px !important;
        font-size: 11px !important;
        line-height: 1 !important;
    }}

    div[data-testid="stButton"] > button {{
        min-height: 22px !important;
        height: 22px !important;
        padding: 0 8px !important;
        font-size: 11px !important;
        line-height: 1 !important;
    }}

    div[data-testid="stToggle"] {{
        transform: scale(0.86);
        transform-origin: left center;
        margin-top: -2px !important;
        margin-bottom: -8px !important;
    }}

    .console-box {{
        background-color: {current_theme['bg_card']};
        padding: 16px;
        border-radius: 10px;
        font-family: 'Courier New', Courier, monospace;
        height: 500px;
        overflow-y: auto;
        border: 1px solid {current_theme['accent']};
        box-shadow: inset 0 0 15px rgba(38, 166, 154, 0.15);
        white-space: normal;
    }}

    .console-line {{
        font-size: 14px;
        line-height: 1.5;
        white-space: pre-wrap;
        word-break: break-word;
        border-top: 1px solid {current_theme['border']};
        padding: 4px 0;
    }}

    h1, h2, h3 {{
        color: {current_theme['text']} !important;
        font-weight: 700 !important;
    }}

    .top-panel {{
        background-color: {current_theme['bg_card']};
        border: 1px solid {current_theme['border']};
        border-radius: 12px;
        padding: 14px 18px;
        margin-bottom: 16px;
        box-shadow: 0 8px 16px rgba(0,0,0,0.25);
    }

    .asset-row {
        padding: 0;
        margin-bottom: 14px;
    }

    .asset-header-wide {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-bottom: 6px;
    }

    .asset-top-cell {
        background: #171b26;
        border: 1px solid #2a2e39;
        border-radius: 14px;
        padding: 8px 10px 10px 10px;
        min-height: 88px;
        box-shadow: 0 8px 16px rgba(0,0,0,0.18);
    }

    .asset-top-spacer {
        min-height: 88px;
    }

    .asset-divider {
        height: 1px;
        background: rgba(255,255,255,0.08);
        margin: 6px 0 8px 0;
        width: 100%;
    }

    .alert-card {
        border-radius: 14px;
        padding: 8px 10px 10px 10px;
        margin-bottom: 4px;
        min-height: 0 !important;
    }

    .alert-topline {
        height: 4px;
        border-radius: 999px;
        margin-bottom: 6px;
    }

    .alert-header-line {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        margin-bottom: 6px;
        min-height: 20px;
    }

    .alert-title {
        font-weight: 800;
        font-size: 23px;
        line-height: 1.08;
        margin: 0;
        white-space: nowrap;
    }

    .asset-inline-name {
        font-weight: 700;
        font-size: 18px;
        margin-left: 6px;
        opacity: 0.95;
    }

    .inline-mini-label {
        color: #9aa4b2;
        font-size: 11px;
        font-weight: 600;
        margin-bottom: 2px;
        line-height: 1;
    }

    .alert-status {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 13px;
        font-weight: 800;
        white-space: nowrap;
        line-height: 1.1;
    }

    .asset-badge {
        display: inline-block;
        padding: 8px 14px;
        border-radius: 999px;
        font-weight: 700;
        font-size: 14px;
        margin-bottom: 0;
    }

    .field-label {
        color: #9aa4b2;
        font-size: 12px;
        font-weight: 600;
        margin-bottom: 2px;
    }

    .inline-control-label {
        color: #9aa4b2;
        font-size: 11px;
        font-weight: 700;
        line-height: 1.1;
        white-space: nowrap;
        padding-top: 6px;
    }

    .status-chip {
        display: inline-block;
        padding: 3px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 700;
        margin-top: 0;
        margin-bottom: 0;
        white-space: nowrap;
        line-height: 1.1;
    }

    .chip-active {
        background: rgba(102, 187, 106, 0.15);
        color: #66BB6A;
        border: 1px solid rgba(102, 187, 106, 0.35);
    }

    .chip-frozen {
        background: rgba(255, 202, 40, 0.15);
        color: #FFCA28;
        border: 1px solid rgba(255, 202, 40, 0.35);
    }

    .chip-disabled {
        background: rgba(239, 83, 80, 0.15);
        color: #EF5350;
        border: 1px solid rgba(239, 83, 80, 0.35);
    }

    .chip-master {
        background: rgba(79, 195, 247, 0.15);
        color: #4FC3F7;
        border: 1px solid rgba(79, 195, 247, 0.35);
    }

    .small-note {
        color: #9aa4b2;
        font-size: 12px;
        margin-top: -8px;
        margin-bottom: 8px;
    }

    .hero-shell {
        position: relative;
        overflow: hidden;
        padding: 26px 28px;
        border-radius: 28px;
        margin: 6px 0 22px 0;
        border: 1px solid rgba(255,255,255,0.10);
        background:
            radial-gradient(circle at top left, rgba(41,98,255,0.35), transparent 34%),
            radial-gradient(circle at bottom right, rgba(0,188,212,0.22), transparent 28%),
            linear-gradient(135deg, rgba(12,18,34,0.94), rgba(20,28,48,0.86));
        box-shadow: 0 24px 80px rgba(0,0,0,0.38);
    }

    .hero-kicker {
        color: #8fd3ff;
        font-size: 12px;
        font-weight: 800;
        letter-spacing: 0.18em;
        text-transform: uppercase;
        margin-bottom: 10px;
    }

    .hero-title {
        font-size: 34px;
        line-height: 1.02;
        font-weight: 900;
        color: #ffffff;
        margin-bottom: 10px;
        max-width: 760px;
    }

    .hero-subtitle {
        font-size: 15px;
        line-height: 1.55;
        color: rgba(235,243,255,0.82);
        max-width: 760px;
    }

    .glass-panel {
        border-radius: 24px;
        padding: 18px 18px 16px 18px;
        background: linear-gradient(180deg, rgba(255,255,255,0.08), rgba(255,255,255,0.04));
        border: 1px solid rgba(255,255,255,0.08);
        box-shadow: 0 18px 50px rgba(0,0,0,0.22);
        backdrop-filter: blur(14px);
    }

    .section-title {
        font-size: 18px;
        font-weight: 800;
        color: #f4f8ff;
        margin-bottom: 4px;
    }

    .section-note {
        color: rgba(222,232,245,0.72);
        font-size: 13px;
        margin-bottom: 12px;
    }

    .stat-tile {
        border-radius: 18px;
        padding: 16px 16px 14px 16px;
        background: linear-gradient(180deg, rgba(255,255,255,0.10), rgba(255,255,255,0.04));
        border: 1px solid rgba(255,255,255,0.08);
        min-height: 96px;
    }

    .stat-label {
        font-size: 12px;
        text-transform: uppercase;
        letter-spacing: 0.12em;
        color: rgba(214,228,242,0.66);
        margin-bottom: 10px;
    }

    .stat-value {
        font-size: 28px;
        font-weight: 900;
        color: #ffffff;
        line-height: 1;
        margin-bottom: 6px;
    }

    .stat-copy {
        font-size: 13px;
        color: rgba(230,239,248,0.76);
    }

    .pill-note {
        display: inline-block;
        padding: 7px 12px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 700;
        color: #d9eeff;
        background: rgba(255,255,255,0.08);
        border: 1px solid rgba(255,255,255,0.08);
        margin-top: 8px;
    }
    </style>
""".replace("__BG_MAIN__", current_theme["bg_main"]).replace("__TEXT_MAIN__", current_theme["text"]), unsafe_allow_html=True)


# ==========================================
# DANE
# ==========================================
init_audio_if_possible()
config = load_config()
apply_global_timer_expiration_if_needed(config)
config = load_config()
local_sounds = get_local_sounds()
st.session_state.setup_wizard_done = True


def render_public_trader_workspace():
    visible_assets = get_visible_assets(config)
    selected_intervals = get_selected_intervals(config)
    theme_keys = list(THEMES.keys())
    theme_labels = {key: THEMES[key]["name"] for key in theme_keys}
    saved_theme = config.get("ui_theme", st.session_state.get("selected_theme", "dark"))
    pushover_cfg = load_pushover_credentials()
    live_symbol_map = load_symbol_map()

    if "ct_theme_selector" not in st.session_state:
        st.session_state["ct_theme_selector"] = saved_theme
    if "cfg_po_api_token" not in st.session_state:
        st.session_state["cfg_po_api_token"] = pushover_cfg["api_token"]
    if "cfg_po_user_key" not in st.session_state:
        st.session_state["cfg_po_user_key"] = pushover_cfg["user_key"]
    current_registry_seed = build_asset_registry_rows(config, live_symbol_map)
    if "cfg_asset_registry_seed" not in st.session_state:
        st.session_state["cfg_asset_registry_seed"] = current_registry_seed
    elif "cfg_asset_registry_editor_live" not in st.session_state:
        st.session_state["cfg_asset_registry_seed"] = current_registry_seed

    st.markdown(
        """
        <style>
        .stTabs [data-baseweb="tab-list"] {
            gap: 12px;
            background: rgba(255,255,255,0.03);
            border: 1px solid rgba(255,255,255,0.06);
            border-radius: 18px;
            padding: 8px;
            margin-bottom: 18px;
        }
        .stTabs [data-baseweb="tab"] {
            background: rgba(255,255,255,0.03);
            border-radius: 12px;
            padding: 10px 16px;
            border: 1px solid transparent;
            color: #cbd7e6;
            font-weight: 700;
        }
        .stTabs [aria-selected="true"] {
            background: linear-gradient(135deg, rgba(30,212,122,0.16), rgba(41,98,255,0.18));
            border-color: rgba(30,212,122,0.28);
            color: #ffffff !important;
        }
        .trade-band {
            display: grid;
            grid-template-columns: 1.8fr 1fr;
            gap: 18px;
            align-items: stretch;
            margin: 10px 0 24px 0;
        }
        .trade-hero {
            position: relative;
            overflow: hidden;
            min-height: 280px;
            border-radius: 30px;
            padding: 28px 30px;
            border: 1px solid rgba(255,255,255,0.08);
            background:
                linear-gradient(135deg, rgba(6,12,24,0.96), rgba(14,20,36,0.92)),
                radial-gradient(circle at top left, rgba(30,212,122,0.18), transparent 30%);
            box-shadow: 0 30px 100px rgba(0,0,0,0.42);
        }
        .trade-hero::before {
            content: "";
            position: absolute;
            inset: 0;
            background-image:
                linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px),
                linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px);
            background-size: 28px 28px;
            opacity: 0.22;
            pointer-events: none;
        }
        .trade-kicker {
            position: relative;
            z-index: 1;
            color: #7ee7b7;
            font-size: 12px;
            letter-spacing: 0.2em;
            text-transform: uppercase;
            font-weight: 900;
            margin-bottom: 12px;
        }
        .trade-title {
            position: relative;
            z-index: 1;
            color: #f7fbff;
            font-size: 38px;
            line-height: 1.02;
            font-weight: 900;
            max-width: 720px;
            margin-bottom: 12px;
        }
        .trade-sub {
            position: relative;
            z-index: 1;
            color: rgba(232,241,250,0.78);
            font-size: 15px;
            line-height: 1.6;
            max-width: 720px;
        }
        .trade-chip-row {
            position: relative;
            z-index: 1;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            margin-top: 16px;
        }
        .trade-chip {
            padding: 8px 12px;
            border-radius: 999px;
            font-size: 12px;
            font-weight: 800;
            color: #dff7eb;
            background: rgba(255,255,255,0.06);
            border: 1px solid rgba(255,255,255,0.08);
        }
        .trade-sidecard {
            border-radius: 30px;
            padding: 22px;
            border: 1px solid rgba(255,255,255,0.08);
            background: linear-gradient(180deg, rgba(18,24,38,0.94), rgba(9,14,24,0.96));
            box-shadow: 0 30px 100px rgba(0,0,0,0.38);
        }
        .trade-mini-title {
            color: #f4f8ff;
            font-size: 14px;
            font-weight: 800;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            margin-bottom: 14px;
        }
        .trade-ladder {
            display: grid;
            gap: 10px;
        }
        .trade-ladder-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-radius: 14px;
            padding: 10px 12px;
            background: rgba(255,255,255,0.04);
            border: 1px solid rgba(255,255,255,0.06);
            color: #d9e4ef;
            font-size: 13px;
            font-weight: 700;
        }
        .trade-ladder-row b {
            color: #ffffff;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="trade-band">
            <div class="trade-hero">
                <div class="trade-kicker">HTS TRADING DESK</div>
                <div class="trade-title">cTrader alert</div>
                <div class="trade-sub">
                    Jedno miejsce do zarzadzania alertami, konfiguracja aktywow i biezaca diagnostyka systemu.
                </div>
                <div class="trade-chip-row">
                    <div class="trade-chip">Aktywa: {len(visible_assets)}</div>
                    <div class="trade-chip">TF: {", ".join(selected_intervals)}</div>
                    <div class="trade-chip">Pushover: {"READY" if pushover_cfg["api_token"] and pushover_cfg["user_key"] else "SETUP"}</div>
                    <div class="trade-chip">Engine: {"LIVE" if config.get("global_master_switch", True) else "PAUSED"}</div>
                </div>
                <svg viewBox="0 0 780 180" style="position:absolute;right:-10px;bottom:-8px;width:68%;opacity:0.95;z-index:0;">
                    <defs>
                        <linearGradient id="g1" x1="0" x2="1">
                            <stop offset="0%" stop-color="#1ed47a"/>
                            <stop offset="100%" stop-color="#4fc3f7"/>
                        </linearGradient>
                    </defs>
                    <path d="M0 145 L70 132 L120 138 L180 110 L230 116 L290 74 L350 90 L420 44 L500 58 L560 28 L640 54 L700 20 L780 34" fill="none" stroke="url(#g1)" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
                    <path d="M0 160 L70 151 L120 153 L180 129 L230 137 L290 94 L350 106 L420 66 L500 79 L560 47 L640 74 L700 38 L780 52" fill="none" stroke="rgba(255,255,255,0.18)" stroke-width="2"/>
                    <g fill="#1ed47a">
                        <circle cx="180" cy="110" r="5"/><circle cx="290" cy="74" r="5"/><circle cx="420" cy="44" r="5"/><circle cx="560" cy="28" r="5"/><circle cx="700" cy="20" r="5"/>
                    </g>
                </svg>
            </div>
            <div class="trade-sidecard">
                <div class="trade-mini-title">Desk Snapshot</div>
                <div class="trade-ladder">
                    <div class="trade-ladder-row"><span>System</span><b>{"ONLINE" if config.get("global_master_switch", True) else "PAUSED"}</b></div>
                    <div class="trade-ladder-row"><span>Heartbeat</span><b>{int(config.get("heartbeat_expected_minutes", 15))}m SLA</b></div>
                    <div class="trade-ladder-row"><span>Sound</span><b>{"ON" if config.get("sound_master_active", True) else "OFF"}</b></div>
                    <div class="trade-ladder-row"><span>Pushover</span><b>{"ON" if config.get("pushover_master_active", False) else "OFF"}</b></div>
                    <div class="trade-ladder-row"><span>Theme</span><b>{theme_labels.get(st.session_state["ct_theme_selector"], "Dark")}</b></div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_alerts, tab_config, tab_logs = st.tabs(["🎯 Alerty", "⚙️ Konfiguracja", "🖥️ Logi"])

    with tab_alerts:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Alerty</div><div class="section-note">Tutaj zostaja tylko ustawienia alertow. Nie ma juz gornego wyboru interwalow z poprzedniej wersji.</div>', unsafe_allow_html=True)

        if not visible_assets:
            st.info("Brak aktywow w configu. Dodaj je w zakladce Konfiguracja.")
        else:
            save_col, info_col = st.columns([1.2, 2.8])
            if save_col.button("💾 Zapisz alerty", key="public_save_all_top", type="primary", use_container_width=True):
                for asset in visible_assets:
                    for interval in selected_intervals:
                        for alert_type in ALERT_ORDER:
                            current_alert_cfg = get_alert_cfg(config, asset, alert_type, interval=interval)
                            new_alert_cfg = {
                                "enabled": bool(st.session_state.get(f"public_enabled_{interval}_{asset}_{alert_type}", current_alert_cfg["enabled"])),
                                "cooldown_minutes": int(st.session_state.get(f"public_cooldown_{interval}_{asset}_{alert_type}", current_alert_cfg["cooldown_minutes"])),
                                "local_sound": st.session_state.get(f"public_loc_{interval}_{asset}_{alert_type}", current_alert_cfg["local_sound"]),
                                "pushover_enabled": bool(st.session_state.get(f"public_push_enabled_{interval}_{asset}_{alert_type}", current_alert_cfg["pushover_enabled"])),
                                "pushover_sound": st.session_state.get(f"public_push_{interval}_{asset}_{alert_type}", current_alert_cfg["pushover_sound"]),
                                "pushover_cooldown_minutes": int(st.session_state.get(f"public_push_cd_{interval}_{asset}_{alert_type}", current_alert_cfg.get("pushover_cooldown_minutes", 60))),
                                "last_alert_time": current_alert_cfg.get("last_alert_time", 0),
                                "last_pushover_time": current_alert_cfg.get("last_pushover_time", 0),
                            }
                            set_alert_cfg(config, asset, alert_type, new_alert_cfg, interval=interval)
                save_config(config)
                st.toast("Zapisano alerty.")
                st.rerun()
            info_col.caption("Alerty sa edytowane per interwal wewnatrz kart ponizej, ale bez starego globalnego paska u gory.")

            interval_tabs = st.tabs([f"⏱ {interval}" for interval in selected_intervals])
            for tab_idx, interval in enumerate(selected_intervals):
                with interval_tabs[tab_idx]:
                    for asset in visible_assets:
                        asset_cfg = config["assets"][asset]
                        badge_color = ASSET_COLORS.get(asset, "#26A69A")
                        row_cols = st.columns(len(ALERT_ORDER))
                        for idx, alert_type in enumerate(ALERT_ORDER):
                            alert_cfg = get_alert_cfg(config, asset, alert_type, interval=interval)
                            meta = ALERT_META[alert_type]
                            remaining = get_alert_freeze_remaining_seconds(alert_cfg, asset, interval, alert_type)
                            enabled_key = f"public_enabled_{interval}_{asset}_{alert_type}"
                            cooldown_key = f"public_cooldown_{interval}_{asset}_{alert_type}"
                            loc_key = f"public_loc_{interval}_{asset}_{alert_type}"
                            push_enabled_key = f"public_push_enabled_{interval}_{asset}_{alert_type}"
                            push_key = f"public_push_{interval}_{asset}_{alert_type}"
                            push_cd_key = f"public_push_cd_{interval}_{asset}_{alert_type}"

                            if enabled_key not in st.session_state:
                                st.session_state[enabled_key] = alert_cfg["enabled"]
                            if cooldown_key not in st.session_state:
                                st.session_state[cooldown_key] = int(alert_cfg["cooldown_minutes"])
                            if loc_key not in st.session_state:
                                st.session_state[loc_key] = alert_cfg["local_sound"] if alert_cfg["local_sound"] in local_sounds else local_sounds[0]
                            if push_enabled_key not in st.session_state:
                                st.session_state[push_enabled_key] = alert_cfg["pushover_enabled"]
                            if push_key not in st.session_state:
                                st.session_state[push_key] = alert_cfg["pushover_sound"] if alert_cfg["pushover_sound"] in PUSHOVER_SOUNDS else PUSHOVER_SOUNDS[0]
                            if push_cd_key not in st.session_state:
                                st.session_state[push_cd_key] = int(alert_cfg.get("pushover_cooldown_minutes", 60))

                            with row_cols[idx]:
                                interval_cfg = get_interval_cfg(config, asset, interval)
                                if not asset_cfg.get("enabled", True):
                                    status_html = '<span class="alert-status chip-disabled">⛔ Aktywo OFF</span>'
                                elif not interval_cfg.get("enabled", True):
                                    status_html = '<span class="alert-status chip-disabled">⏸ TF OFF</span>'
                                elif not st.session_state[enabled_key]:
                                    status_html = '<span class="alert-status chip-disabled">⚫ OFF</span>'
                                elif remaining > 0:
                                    status_html = f'<span class="alert-status chip-frozen">⏳ Frozen: {format_seconds_to_mmss(remaining)}</span>'
                                else:
                                    status_html = '<span class="alert-status chip-active">✅ Gotowy</span>'

                                title_html = meta["title"]
                                if idx == 0:
                                    title_html = f'{meta["title"]}<span class="asset-inline-name" style="color:{badge_color};">{asset}</span>'

                                st.markdown(
                                    f'<div class="alert-card" style="background:{meta["soft"]}; border:1px solid {meta["border"]};">'
                                    f'<div class="alert-topline" style="background:{meta["accent"]};"></div>',
                                    unsafe_allow_html=True,
                                )
                                st.markdown(
                                    f'<div class="alert-header-line"><div class="alert-title" style="color:{meta["accent"]};">{title_html}</div>{status_html}</div>',
                                    unsafe_allow_html=True,
                                )
                                st.markdown('<div class="field-label">Alert aktywny</div>', unsafe_allow_html=True)
                                st.toggle("Alert aktywny", key=enabled_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Frozen (min)</div>', unsafe_allow_html=True)
                                st.number_input("Frozen (min)", min_value=1, max_value=1440, key=cooldown_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Sound</div>', unsafe_allow_html=True)
                                st.selectbox("Sound", local_sounds, key=loc_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Pushover</div>', unsafe_allow_html=True)
                                st.toggle("Pushover", key=push_enabled_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Dzwiek Pushover</div>', unsafe_allow_html=True)
                                st.selectbox("Dzwiek Pushover", PUSHOVER_SOUNDS, key=push_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">PO frozen (min)</div>', unsafe_allow_html=True)
                                st.number_input("PO frozen (min)", min_value=0, max_value=1440, key=push_cd_key, label_visibility="collapsed")
                                st.markdown("</div>", unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_config:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Konfiguracja</div><div class="section-note">Ustawienia systemowe, aktywa, mapowanie nazw i integracje powiadomien.</div>', unsafe_allow_html=True)

        cfg_col1, cfg_col2 = st.columns([1.1, 1.9])
        with cfg_col1:
            st.selectbox("Motyw aplikacji", theme_keys, format_func=lambda key: theme_labels[key], key="ct_theme_selector")
            st.toggle("Glowny wlacznik", value=config["global_master_switch"], key="cfg_global_master_switch")
            st.number_input("Auto OFF za (min)", min_value=1, max_value=10080, value=int(config.get("global_timer_duration_minutes", 240)), step=1, key="cfg_global_timer_minutes")
            st.toggle("Dzwiek MP3 aktywny", value=bool(config.get("sound_master_active", True)), key="cfg_sound_master_active")
            st.toggle("Pushover aktywny", value=bool(config.get("pushover_master_active", False)), key="cfg_pushover_master_active")
            st.multiselect("Timeframey w aplikacji", SUPPORTED_INTERVALS, default=selected_intervals, key="cfg_selected_intervals")
        with cfg_col2:
            st.number_input("Heartbeat alarm po (min)", min_value=1, max_value=240, value=int(config.get("heartbeat_expected_minutes", 15)), step=1, key="cfg_heartbeat_expected_minutes")
            st.text_input("Pushover API Token", key="cfg_po_api_token", type="password")
            st.text_input("Pushover User Key", key="cfg_po_user_key", type="password")
            st.caption("Po zapisie program pamieta dane Pushover w `konfiguracja/pushover.json`.")

        st.markdown("---")
        st.markdown("**Matryca aktywacji aktywow i interwalow**")
        st.caption("W jednym miejscu mozesz wylaczyc cale aktywo albo konkretny interwal dla danego aktywa. Wylaczony interwal blokuje wszystkie alerty dla tego symbolu i TF. Brak heartbeat od razu pokazuje, ze wykres nie wysyla danych.")
        if visible_assets:
            header_cols = st.columns([1.8, 0.6] + [0.75] * len(selected_intervals))
            header_cols[0].markdown("**Aktywo**")
            header_cols[1].markdown("**ALL**")
            for idx, interval in enumerate(selected_intervals):
                header_cols[idx + 2].markdown(f"**{interval}**")

            for asset in visible_assets:
                asset_cfg = config["assets"][asset]
                badge_color = ASSET_COLORS.get(asset, "#26A69A")
                asset_enabled_key = f"public_asset_enabled_{asset}"
                if asset_enabled_key not in st.session_state:
                    st.session_state[asset_enabled_key] = asset_cfg.get("enabled", True)

                asset_has_issue = False
                for interval in selected_intervals:
                    interval_cfg = get_interval_cfg(config, asset, interval)
                    if interval_cfg.get("enabled", True) and get_heartbeat_status(config, asset, interval)["stale"]:
                        asset_has_issue = True
                        break

                row_cols = st.columns([1.8, 0.6] + [0.75] * len(selected_intervals))
                asset_prefix = "!! " if asset_has_issue else ""
                asset_suffix = "  HB?" if asset_has_issue else ""
                row_cols[0].markdown(
                    f'<div style="color:{badge_color};font-weight:800;font-size:13px;padding-top:8px;">{asset_prefix}{asset}{asset_suffix}</div>',
                    unsafe_allow_html=True,
                )
                with row_cols[1]:
                    st.toggle("ALL", key=asset_enabled_key, label_visibility="collapsed")

                for idx, interval in enumerate(selected_intervals):
                    interval_key = f"public_interval_enabled_{asset}_{interval}"
                    interval_cfg = get_interval_cfg(config, asset, interval)
                    if interval_key not in st.session_state:
                        st.session_state[interval_key] = interval_cfg.get("enabled", True)
                    heartbeat_status = get_heartbeat_status(config, asset, interval)
                    with row_cols[idx + 2]:
                        st.toggle(interval, key=interval_key, label_visibility="collapsed")
                        if st.session_state.get(interval_key, interval_cfg.get("enabled", True)):
                            if heartbeat_status["state"] == "ok":
                                st.caption(f"OK {heartbeat_status['label'].split(' ', 1)[-1]}")
                            else:
                                st.caption(f":red[{heartbeat_status['label']}]")
                        else:
                            st.caption("OFF")
        else:
            st.info("Brak aktywow.")

        with st.expander("Edytor aktywow i nazw", expanded=True):
            asset_registry_editor = st.data_editor(
                st.session_state["cfg_asset_registry_seed"],
                num_rows="dynamic",
                use_container_width=True,
                key="cfg_asset_registry_editor_live",
                hide_index=True,
                column_config={
                    "_source_asset": None,
                    "cTrader symbol": st.column_config.TextColumn("cTrader symbol", help="Nazwa symbolu przychodzacego z cTrader."),
                    "Nazwa w programie": st.column_config.TextColumn("Nazwa w programie", help="Wewnetrzna nazwa aktywa widoczna w aplikacji."),
                },
            )
            st.caption("Tutaj dodajesz nowe aktywa i edytujesz istniejace wpisy. Kazdy wiersz ma dwie nazwy: z cTrader oraz w programie.")

        cfg_save_col, cfg_info_col = st.columns([1.2, 2.8])
        if cfg_save_col.button("💾 Zapisz konfiguracje", key="save_public_config_live", type="primary", use_container_width=True):
            config["ui_theme"] = st.session_state.get("ct_theme_selector", saved_theme)
            config["global_master_switch"] = bool(st.session_state.get("cfg_global_master_switch", config["global_master_switch"]))
            config["global_timer_duration_minutes"] = int(st.session_state.get("cfg_global_timer_minutes", config.get("global_timer_duration_minutes", 240)))
            config["sound_master_active"] = bool(st.session_state.get("cfg_sound_master_active", config.get("sound_master_active", True)))
            config["pushover_master_active"] = bool(st.session_state.get("cfg_pushover_master_active", config.get("pushover_master_active", False)))
            selected_intervals_value = st.session_state.get("cfg_selected_intervals", selected_intervals)
            config["selected_intervals"] = [iv for iv in selected_intervals_value if iv in SUPPORTED_INTERVALS] or DEFAULT_UI_INTERVALS.copy()
            config["heartbeat_expected_minutes"] = int(st.session_state.get("cfg_heartbeat_expected_minutes", config.get("heartbeat_expected_minutes", 15)))
            st.session_state.selected_theme = config["ui_theme"]

            for asset in get_visible_assets(config):
                asset_enabled_key = f"public_asset_enabled_{asset}"
                config["assets"][asset]["enabled"] = bool(st.session_state.get(asset_enabled_key, config["assets"][asset].get("enabled", True)))
                for interval in SUPPORTED_INTERVALS:
                    interval_key = f"public_interval_enabled_{asset}_{interval}"
                    set_interval_enabled(
                        config,
                        asset,
                        interval,
                        st.session_state.get(interval_key, get_interval_cfg(config, asset, interval).get("enabled", True)),
                    )

            save_pushover_credentials(st.session_state.get("cfg_po_api_token", ""), st.session_state.get("cfg_po_user_key", ""))

            edited_rows = asset_registry_editor.to_dict("records") if hasattr(asset_registry_editor, "to_dict") else list(asset_registry_editor)
            existing_assets = copy.deepcopy(config["assets"])
            renamed_assets = {}
            new_assets = {}
            primary_pairs = []

            for row in edited_rows:
                source_asset = str(row.get("_source_asset", "") or "").strip().upper()
                ctrader_symbol = str(row.get("cTrader symbol", "") or "").strip().upper()
                program_name = str(row.get("Nazwa w programie", "") or "").strip().upper()

                if not ctrader_symbol or not program_name:
                    continue
                if program_name in new_assets:
                    continue

                base_cfg = copy.deepcopy(existing_assets.get(source_asset) or existing_assets.get(program_name) or default_asset_config())
                base_cfg["ctrader_symbol"] = ctrader_symbol
                new_assets[program_name] = base_cfg
                if source_asset:
                    renamed_assets[source_asset] = program_name
                primary_pairs.append((ctrader_symbol, program_name))

            if not new_assets:
                st.warning("Musisz zostawic przynajmniej jedno poprawne aktywo.")
                st.stop()

            config["assets"] = new_assets

            new_map = {}
            for alias, target in live_symbol_map.items():
                alias_upper = str(alias).strip().upper()
                target_upper = str(target).strip().upper()
                mapped_target = renamed_assets.get(target_upper, target_upper)
                if mapped_target in new_assets:
                    new_map[alias_upper] = mapped_target

            for ctrader_symbol, program_name in primary_pairs:
                new_map[ctrader_symbol] = program_name
                new_map[program_name] = program_name

            with open(SYMBOL_MAP_FILE, "w", encoding="utf-8") as smf:
                json.dump(new_map, smf, indent=4, ensure_ascii=False)
            st.session_state["cfg_asset_registry_seed"] = build_asset_registry_rows(config, new_map)
            if "cfg_asset_registry_editor_live" in st.session_state:
                del st.session_state["cfg_asset_registry_editor_live"]

            save_config(config)
            st.toast("Konfiguracja zapisana i zapamietana.")
            st.rerun()
        cfg_info_col.caption("Ten zapis obejmuje theme, aktywa, Pushover i mapowanie symboli.")
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_logs:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Logi</div><div class="section-note">Czysta diagnostyka systemu i historii webhookow.</div>', unsafe_allow_html=True)
        history_lines = read_history_lines(limit=100)
        history_html = build_console_html(history_lines)
        st.markdown(f'<div class="console-box">{history_html}</div>', unsafe_allow_html=True)
        st.markdown("---")
        tech_lines = read_tech_history_lines(limit=100)
        tech_html = build_console_html(tech_lines)
        st.markdown(f'<div class="console-box">{tech_html}</div>', unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)


render_public_trader_workspace()
st.stop()


# ==========================================
# SETUP WIZARD (pierwszy raz)
# ==========================================
def show_setup_wizard():
    st.markdown("## 🚀 Konfiguracja pierwszego uruchomienia")
    st.info(
        "Witaj! Ta aplikacja potrzebuje kilku wstępnych konfiguracji. "
        "Poniżej możesz je uzupełnić (możesz też zmienić później w UI)."
    )

    with st.form("setup_form", clear_on_submit=False):
        st.markdown("### 1. Pushover (opcjonalnie)")
        st.caption("Jeśli nie masz konta Pushover - zostawiaj puste i wyłącz Pushover w UI.")
        pushover_api = st.text_input("API Token aplikacji Pushover", value="", type="password")
        pushover_user = st.text_input("User Key Pushover", value="", type="password")

        st.markdown("### 2. Symbole cTrader")
        st.caption("Mapowanie symboli z cTrader na wewnętrzne ID. Przykład: US100 → US100_P")
        st.write("Domyślne mapowanie:")
        st.code("""
US100 / NAS100 → US100_P
US500 → US500_P
UK100 → UK100_P
GER40 → GER40_P
BTCUSDT → BTCUSDT_P
        """)

        st.markdown("### 3. Dźwięki")
        st.caption("Wrzuć pliki MP3/WAV do folderu `sounds/`. Będą dostępne w dropdown'ach dla każdego alertu.")

        if st.form_submit_button("✅ Zapisz konfigurację i przejdź do dashboardu"):
            config_changed = False
            if pushover_api or pushover_user:
                po_cfg_path = os.path.join(CONFIG_DIR, "pushover.json")
                try:
                    with open(po_cfg_path, "w", encoding="utf-8") as f:
                        json.dump({
                            "api_token": pushover_api,
                            "user_key": pushover_user
                        }, f, indent=2)
                    st.success(f"✅ Pushover config zapisany do `konfiguracja/pushover.json`")
                    config_changed = True
                except Exception as e:
                    st.error(f"Błąd zapisu: {e}")

            if config_changed or True:
                st.session_state.setup_wizard_done = True
                st.rerun()


if not st.session_state.setup_wizard_done:
    is_first_run = not os.path.exists(CONFIG_FILE) or not os.path.exists(os.path.join(CONFIG_DIR, "pushover.json"))
    if is_first_run:
        show_setup_wizard()
        st.stop()
    else:
        st.session_state.setup_wizard_done = True


# ==========================================
# HEADER
# ==========================================
if os.path.exists(os.path.join(BASE_DIR, "logo.png")):
    st.image(os.path.join(BASE_DIR, "logo.png"), width=200)

st.title("⚡ Trading System Dashboard | cTrader")
st.markdown(f"**Nasłuchuję Webhooków na:** `{LOCAL_IP}:{PORT_FLASK}` | **UI działa przez Streamlit**")
st.code(
    f"cTrader Webhook URL: http://{LOCAL_IP}:{PORT_FLASK}/webhook",
    language="text"
)
st.caption(
    "Format preferowany z cTradera: {'text':'HTS_BLUE_MAIN_TOUCH|UK100_P|TF:1m|Price:10541,56'}"
)

st.markdown("---")

# ==========================================
# TABBED INTERFACE: cTrader | Config
# ==========================================
tab_ctrader, tab_config = st.tabs(["📊 cTrader Dashboard", "⚙️ Konfiguracja"])

with tab_ctrader:
    st.markdown(f"## 📊 cTrader Dashboard - Interwał: **{st.session_state.selected_interval}**")

    # ==========================================
    # SELECTOR INTERWAŁÓW - z highlight'em
    # ==========================================
    st.markdown("### 🕐 Wybierz Interwał")
    interval_cols = st.columns(7)
    for idx, iv in enumerate(INTERVALS):
        with interval_cols[idx]:
            is_selected = (iv == st.session_state.selected_interval)
            btn_label = f"✅ {iv}" if is_selected else iv
            if st.button(btn_label, key=f"iv_btn_{iv}", use_container_width=True):
                st.session_state.selected_interval = iv
                st.rerun()

    st.markdown("---")

# ==========================================
# PANEL GÓRNY
# ==========================================
st.markdown('<div class="top-panel">', unsafe_allow_html=True)

top_cols = st.columns([1.1, 1.2, 1.0, 1.0, 1.4])

with top_cols[0]:
    master_on = st.toggle(
        "GŁÓWNY WŁĄCZNIK",
        value=config["global_master_switch"],
        key="master_switch_top"
    )
    if master_on != config["global_master_switch"]:
        config["global_master_switch"] = master_on
        save_config(config)
        log_decision(f"Zmiana MASTER SWITCH -> {master_on}")
        st.rerun()

with top_cols[1]:
    timer_minutes = st.number_input(
        "Auto OFF za (min)",
        min_value=1,
        max_value=10080,
        value=int(config.get("global_timer_duration_minutes", 240)),
        step=1,
        key="global_timer_minutes"
    )
    if timer_minutes != config.get("global_timer_duration_minutes", 240):
        config["global_timer_duration_minutes"] = int(timer_minutes)
        save_config(config)

with top_cols[2]:
    if st.button("Uruchom timer", use_container_width=True):
        config["global_master_switch"] = True
        config["global_timer_until"] = time.time() + (int(config["global_timer_duration_minutes"]) * 60)
        save_config(config)
        log_decision(f"Uruchomiono timer globalny na {config['global_timer_duration_minutes']} min")
        st.rerun()

with top_cols[3]:
    if st.button("Resetuj timer", use_container_width=True):
        config["global_timer_until"] = None
        save_config(config)
        log_decision("Zresetowano timer globalny")
        st.rerun()

with top_cols[4]:
    timer_until = config.get("global_timer_until")
    if timer_until:
        remaining = int(timer_until - time.time())
        if remaining > 0:
            st.warning(f"Master OFF za: {format_seconds_to_mmss(remaining)}")
        else:
            st.info("Timer wygasł")
    else:
        st.info("Timer: nieaktywny")

st.markdown("</div>", unsafe_allow_html=True)


# ==========================================
# MASTER SWITCHES: DŹWIĘK MP3 + PUSHOVER
# ==========================================
_sw_col_snd, _sw_col_po = st.columns(2)

def _master_switch_panel(container, label: str, cfg_key_active: str, cfg_key_expires: str,
                         default_active: bool, btn_prefix: str):
    """Reusable master switch panel with timer for Sound/Pushover."""
    _now = time.time()
    _active = config.get(cfg_key_active, default_active)
    _expires = config.get(cfg_key_expires)
    _has_timer = _expires is not None and _now < _expires

    with container:
        st.markdown(f"**{label}**")
        if _active and _has_timer:
            _exp_label = datetime.fromtimestamp(_expires).strftime("%H:%M")
            _rem = _expires - _now
            _h = int(_rem // 3600)
            _m = int((_rem % 3600) // 60)
            st.markdown(
                f'<div style="background:#0d2b0d;border:1px solid #4ade80;border-radius:8px;'
                f'padding:6px 10px;text-align:center">'
                f'<span style="color:#4ade80;font-weight:800">● AKTYWNY (timer)</span><br>'
                f'<span style="color:#86efac;font-size:0.82rem">wygasa {_exp_label} (~{_h}h {_m:02d}m)</span>'
                f'</div>', unsafe_allow_html=True)
            if st.button(f"■ Wyłącz", key=f"{btn_prefix}_cancel", use_container_width=True):
                config[cfg_key_active] = False
                config[cfg_key_expires] = None
                save_config(config)
                st.rerun()
        elif _active:
            st.markdown(
                '<div style="background:#0d2b0d;border:1px solid #4ade80;border-radius:8px;'
                'padding:6px 10px;text-align:center">'
                '<span style="color:#4ade80;font-weight:800">● WŁĄCZONY</span></div>',
                unsafe_allow_html=True)
            if st.button("■ Wyłącz", key=f"{btn_prefix}_off", use_container_width=True):
                config[cfg_key_active] = False
                config[cfg_key_expires] = None
                save_config(config)
                st.rerun()
        else:
            if _expires is not None:
                config[cfg_key_expires] = None
                save_config(config)
            st.markdown(
                '<div style="background:#1a1a2a;border:1px solid #444;border-radius:8px;'
                'padding:6px 10px;text-align:center">'
                '<span style="color:#888">○ WYŁĄCZONY</span></div>',
                unsafe_allow_html=True)
            if st.button("▶ Włącz stałe", key=f"{btn_prefix}_on", use_container_width=True):
                config[cfg_key_active] = True
                config[cfg_key_expires] = None
                save_config(config)
                st.rerun()

        st.caption("Włącz na czas:")
        _th, _tm = st.columns(2)
        _inp_h = _th.number_input("h", min_value=0, max_value=23, value=1, step=1,
                                   key=f"{btn_prefix}_h", label_visibility="collapsed")
        _inp_m = _tm.number_input("m", min_value=0, max_value=59, value=0, step=5,
                                   key=f"{btn_prefix}_m", label_visibility="collapsed")
        if st.button("▶ NA CZAS", key=f"{btn_prefix}_timed", use_container_width=True):
            _mins = int(_inp_h) * 60 + int(_inp_m)
            if _mins > 0:
                config[cfg_key_active] = True
                config[cfg_key_expires] = _now + _mins * 60
                save_config(config)
                st.rerun()
            else:
                st.warning("Ustaw > 0 minut.")

_master_switch_panel(_sw_col_snd, "🔊 Dźwięk MP3",
                     "sound_master_active", "sound_master_expires_at",
                     default_active=True, btn_prefix="ct_snd")
_master_switch_panel(_sw_col_po, "🔔 Pushover",
                     "pushover_master_active", "pushover_master_expires_at",
                     default_active=False, btn_prefix="ct_po")

# ==========================================
# GRAFIKA
# ==========================================
st.markdown("---")
if os.path.exists(os.path.join(BASE_DIR, "algo.png")):
    st.image(os.path.join(BASE_DIR, "algo.png"), use_container_width=True)


def render_public_alert_dashboard():
    visible_assets = get_visible_assets(config)
    theme_keys = list(THEMES.keys())
    theme_labels = {key: THEMES[key]["name"] for key in theme_keys}
    saved_theme = config.get("ui_theme", st.session_state.get("selected_theme", "dark"))
    pushover_cfg = load_pushover_credentials()
    live_symbol_map = load_symbol_map()

    if "ct_theme_selector" not in st.session_state:
        st.session_state["ct_theme_selector"] = saved_theme
    if "cfg_po_api_token" not in st.session_state:
        st.session_state["cfg_po_api_token"] = pushover_cfg["api_token"]
    if "cfg_po_user_key" not in st.session_state:
        st.session_state["cfg_po_user_key"] = pushover_cfg["user_key"]
    if "cfg_symbol_map_editor_seed" not in st.session_state:
        st.session_state["cfg_symbol_map_editor_seed"] = [
            {"cTrader symbol": k, "Wewnetrzna nazwa": v}
            for k, v in sorted(live_symbol_map.items())
        ]

    st.markdown(
        f"""
        <div class="hero-shell">
            <div class="hero-kicker">HTS PUBLIC EDITION</div>
            <div class="hero-title">Czystsza konfiguracja, mocniejszy wyglad, szybsza obsluga alertow.</div>
            <div class="hero-subtitle">
                Publiczna wersja startuje od razu na stronie alertow, a ustawienia systemowe sa oddzielone od kart alertowych.
                To ma wygladac jak produkt, nie jak surowy panel developerski.
            </div>
            <div class="pill-note">Webhook: http://{LOCAL_IP}:{PORT_FLASK}/webhook</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    stat_col1, stat_col2, stat_col3 = st.columns(3)
    stat_col1.markdown(
        f'<div class="stat-tile"><div class="stat-label">Aktywa</div><div class="stat-value">{len(visible_assets)}</div><div class="stat-copy">Gotowe do routingu alertow w publicznym dashboardzie.</div></div>',
        unsafe_allow_html=True,
    )
    stat_col2.markdown(
        f'<div class="stat-tile"><div class="stat-label">Motyw</div><div class="stat-value">{theme_labels.get(st.session_state["ct_theme_selector"], "Theme")}</div><div class="stat-copy">Wybrany motyw zapisuje sie razem z konfiguracja.</div></div>',
        unsafe_allow_html=True,
    )
    stat_col3.markdown(
        f'<div class="stat-tile"><div class="stat-label">Pushover</div><div class="stat-value">{"ON" if st.session_state.get("cfg_po_api_token") and st.session_state.get("cfg_po_user_key") else "OFF"}</div><div class="stat-copy">Token i user key sa zapamietywane po zapisie.</div></div>',
        unsafe_allow_html=True,
    )

    tab_alerts, tab_config, tab_logs = st.tabs(["🎯 Alerty", "⚙️ Konfiguracja", "🖥️ Logi"])

    with tab_alerts:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Panel alertow</div><div class="section-note">Tutaj zostaja tylko ustawienia alertow. Osobna konfiguracja systemowa jest w zakladce Konfiguracja.</div>', unsafe_allow_html=True)

        if not visible_assets:
            st.info("Brak aktywow w configu. Dodaj je w zakladce Konfiguracja.")
        else:
            save_col, info_col = st.columns([1.2, 2.8])
            if save_col.button("💾 Zapisz alerty", key="public_save_all", type="primary", use_container_width=True):
                for asset in visible_assets:
                    for interval in INTERVALS:
                        for alert_type in ALERT_ORDER:
                            current_alert_cfg = get_alert_cfg(config, asset, alert_type, interval=interval)
                            new_alert_cfg = {
                                "enabled": bool(st.session_state.get(f"public_enabled_{interval}_{asset}_{alert_type}", current_alert_cfg["enabled"])),
                                "cooldown_minutes": int(st.session_state.get(f"public_cooldown_{interval}_{asset}_{alert_type}", current_alert_cfg["cooldown_minutes"])),
                                "local_sound": st.session_state.get(f"public_loc_{interval}_{asset}_{alert_type}", current_alert_cfg["local_sound"]),
                                "pushover_enabled": bool(st.session_state.get(f"public_push_enabled_{interval}_{asset}_{alert_type}", current_alert_cfg["pushover_enabled"])),
                                "pushover_sound": st.session_state.get(f"public_push_{interval}_{asset}_{alert_type}", current_alert_cfg["pushover_sound"]),
                                "pushover_cooldown_minutes": int(st.session_state.get(f"public_push_cd_{interval}_{asset}_{alert_type}", current_alert_cfg.get("pushover_cooldown_minutes", 60))),
                                "last_alert_time": current_alert_cfg.get("last_alert_time", 0),
                                "last_pushover_time": current_alert_cfg.get("last_pushover_time", 0),
                            }
                            set_alert_cfg(config, asset, alert_type, new_alert_cfg, interval=interval)

                save_config(config)
                log_decision("Zapisano ustawienia alertow w publicznym dashboardzie cTrader.")
                st.toast("Zapisano alerty.")
                st.rerun()
            info_col.caption("Ta sekcja zapisuje tylko alerty. Konfiguracja glowna i Pushover sa obok, w osobnej zakladce.")

            interval_tabs = st.tabs([f"⏱ {interval}" for interval in INTERVALS])
            for tab_idx, interval in enumerate(INTERVALS):
                with interval_tabs[tab_idx]:
                    for asset in visible_assets:
                        asset_cfg = config["assets"][asset]
                        badge_color = ASSET_COLORS.get(asset, "#26A69A")
                        row_cols = st.columns(4)

                        for idx, alert_type in enumerate(ALERT_ORDER):
                            alert_cfg = get_alert_cfg(config, asset, alert_type, interval=interval)
                            meta = ALERT_META[alert_type]
                            remaining = get_alert_freeze_remaining_seconds(alert_cfg)

                            enabled_key = f"public_enabled_{interval}_{asset}_{alert_type}"
                            cooldown_key = f"public_cooldown_{interval}_{asset}_{alert_type}"
                            loc_key = f"public_loc_{interval}_{asset}_{alert_type}"
                            push_enabled_key = f"public_push_enabled_{interval}_{asset}_{alert_type}"
                            push_key = f"public_push_{interval}_{asset}_{alert_type}"
                            push_cd_key = f"public_push_cd_{interval}_{asset}_{alert_type}"

                            if enabled_key not in st.session_state:
                                st.session_state[enabled_key] = alert_cfg["enabled"]
                            if cooldown_key not in st.session_state:
                                st.session_state[cooldown_key] = int(alert_cfg["cooldown_minutes"])
                            if loc_key not in st.session_state:
                                st.session_state[loc_key] = alert_cfg["local_sound"] if alert_cfg["local_sound"] in local_sounds else local_sounds[0]
                            if push_enabled_key not in st.session_state:
                                st.session_state[push_enabled_key] = alert_cfg["pushover_enabled"]
                            if push_key not in st.session_state:
                                st.session_state[push_key] = alert_cfg["pushover_sound"] if alert_cfg["pushover_sound"] in PUSHOVER_SOUNDS else PUSHOVER_SOUNDS[0]
                            if push_cd_key not in st.session_state:
                                st.session_state[push_cd_key] = int(alert_cfg.get("pushover_cooldown_minutes", 60))

                            with row_cols[idx]:
                                if not asset_cfg.get("enabled", True):
                                    status_html = '<span class="alert-status chip-disabled">⛔ Aktywo OFF</span>'
                                elif not st.session_state[enabled_key]:
                                    status_html = '<span class="alert-status chip-disabled">⚫ OFF</span>'
                                elif remaining > 0:
                                    status_html = f'<span class="alert-status chip-frozen">⏳ Frozen: {format_seconds_to_mmss(remaining)}</span>'
                                else:
                                    status_html = '<span class="alert-status chip-active">✅ Gotowy</span>'

                                title_html = meta["title"]
                                if idx == 0:
                                    title_html = f'{meta["title"]}<span class="asset-inline-name" style="color:{badge_color};">{asset}</span>'

                                st.markdown(
                                    f'<div class="alert-card" style="background:{meta["soft"]}; border:1px solid {meta["border"]};">'
                                    f'<div class="alert-topline" style="background:{meta["accent"]};"></div>',
                                    unsafe_allow_html=True,
                                )
                                st.markdown(
                                    f'<div class="alert-header-line"><div class="alert-title" style="color:{meta["accent"]};">{title_html}</div>{status_html}</div>',
                                    unsafe_allow_html=True,
                                )
                                st.markdown('<div class="field-label">Alert aktywny</div>', unsafe_allow_html=True)
                                st.toggle("Alert aktywny", key=enabled_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Frozen (min)</div>', unsafe_allow_html=True)
                                st.number_input("Frozen (min)", min_value=1, max_value=1440, key=cooldown_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Sound</div>', unsafe_allow_html=True)
                                st.selectbox("Sound", local_sounds, key=loc_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Pushover</div>', unsafe_allow_html=True)
                                st.toggle("Pushover", key=push_enabled_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">Dzwiek Pushover</div>', unsafe_allow_html=True)
                                st.selectbox("Dzwiek Pushover", PUSHOVER_SOUNDS, key=push_key, label_visibility="collapsed")
                                st.markdown('<div class="field-label">PO frozen (min)</div>', unsafe_allow_html=True)
                                st.number_input("PO frozen (min)", min_value=0, max_value=1440, key=push_cd_key, label_visibility="collapsed")
                                st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('</div>', unsafe_allow_html=True)

    with tab_config:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Konfiguracja systemu</div><div class="section-note">Ta zakladka trzyma tylko konfiguracje glowne, theme, Pushover i liste aktywow. Bez kart alertowych.</div>', unsafe_allow_html=True)

        cfg_col1, cfg_col2 = st.columns([1.15, 1.85])
        with cfg_col1:
            st.selectbox(
                "Motyw aplikacji",
                theme_keys,
                format_func=lambda key: theme_labels[key],
                key="ct_theme_selector",
            )
            st.toggle("Glowny wlacznik", value=config["global_master_switch"], key="cfg_global_master_switch")
            st.number_input(
                "Auto OFF za (min)",
                min_value=1,
                max_value=10080,
                value=int(config.get("global_timer_duration_minutes", 240)),
                step=1,
                key="cfg_global_timer_minutes",
            )
            st.toggle("Dzwiek MP3 aktywny", value=bool(config.get("sound_master_active", True)), key="cfg_sound_master_active")
            st.toggle("Pushover aktywny", value=bool(config.get("pushover_master_active", False)), key="cfg_pushover_master_active")

        with cfg_col2:
            st.text_input("Pushover API Token", key="cfg_po_api_token", type="password")
            st.text_input("Pushover User Key", key="cfg_po_user_key", type="password")
            st.caption("Po kliknieciu zapisz dane trafiaja do `konfiguracja/pushover.json` i beda pamietane po restarcie aplikacji.")

        st.markdown("---")
        st.markdown("**Aktywne aktywa w projekcie**")
        asset_cols = st.columns(max(1, len(visible_assets) if visible_assets else 1))
        if visible_assets:
            for idx, asset in enumerate(visible_assets):
                asset_cfg = config["assets"][asset]
                badge_color = ASSET_COLORS.get(asset, "#26A69A")
                asset_enabled_key = f"public_asset_enabled_{asset}"
                if asset_enabled_key not in st.session_state:
                    st.session_state[asset_enabled_key] = asset_cfg.get("enabled", True)
                with asset_cols[idx]:
                    st.markdown(
                        f'<div style="color:{badge_color};font-weight:700;font-size:13px;margin-bottom:2px;">{asset}</div>',
                        unsafe_allow_html=True,
                    )
                    st.toggle("Aktywne aktywo", key=asset_enabled_key, label_visibility="collapsed")
        else:
            asset_cols[0].info("Brak aktywow.")

        st.markdown("---")
        with st.expander("Mapowanie symboli cTrader", expanded=False):
            symbol_map_editor = st.data_editor(
                st.session_state["cfg_symbol_map_editor_seed"],
                num_rows="dynamic",
                use_container_width=True,
                key="cfg_symbol_map_editor",
            )
            st.caption("Tu mapujesz symbol przychodzacy z cTrader na wewnetrzna nazwe aktywa.")

        with st.expander("Zarzadzaj aktywami", expanded=False):
            assets_to_remove = []
            for asset in list(config["assets"].keys()):
                name_col, btn_col = st.columns([5, 1])
                name_col.markdown(
                    f'<span style="color:{ASSET_COLORS.get(asset, "#26A69A")};font-weight:700">{asset}</span>',
                    unsafe_allow_html=True,
                )
                if btn_col.button("🗑", key=f"public_rm_asset_{asset}", help=f"Usun {asset} z konfiguracji"):
                    assets_to_remove.append(asset)
            if assets_to_remove:
                for asset in assets_to_remove:
                    del config["assets"][asset]
                save_config(config)
                st.rerun()

            add_col_inp, add_col_btn = st.columns([4, 1])
            new_asset_name = add_col_inp.text_input(
                "Nazwa aktywa (np. EURUSD_P)", key="public_new_asset_name", label_visibility="collapsed"
            )
            if add_col_btn.button("➕ Dodaj", key="public_add_asset_btn"):
                normalized = str(new_asset_name).strip().upper()
                if normalized:
                    if normalized in config["assets"]:
                        st.warning(f"Aktywo '{normalized}' juz istnieje w konfiguracji.")
                    else:
                        config["assets"][normalized] = default_asset_config()
                        save_config(config)
                        st.success(f"Dodano aktywo: {normalized}")
                        st.rerun()
                else:
                    st.warning("Wpisz nazwe aktywa.")

        cfg_save_col, cfg_info_col = st.columns([1.2, 2.8])
        if cfg_save_col.button("💾 Zapisz konfiguracje", key="save_public_config", type="primary", use_container_width=True):
            config["ui_theme"] = st.session_state.get("ct_theme_selector", saved_theme)
            config["global_master_switch"] = bool(st.session_state.get("cfg_global_master_switch", config["global_master_switch"]))
            config["global_timer_duration_minutes"] = int(st.session_state.get("cfg_global_timer_minutes", config.get("global_timer_duration_minutes", 240)))
            config["sound_master_active"] = bool(st.session_state.get("cfg_sound_master_active", config.get("sound_master_active", True)))
            config["pushover_master_active"] = bool(st.session_state.get("cfg_pushover_master_active", config.get("pushover_master_active", False)))
            st.session_state.selected_theme = config["ui_theme"]

            for asset in get_visible_assets(config):
                asset_enabled_key = f"public_asset_enabled_{asset}"
                config["assets"][asset]["enabled"] = bool(
                    st.session_state.get(asset_enabled_key, config["assets"][asset].get("enabled", True))
                )

            save_pushover_credentials(
                st.session_state.get("cfg_po_api_token", ""),
                st.session_state.get("cfg_po_user_key", ""),
            )

            edited_rows = symbol_map_editor.to_dict("records") if hasattr(symbol_map_editor, "to_dict") else list(symbol_map_editor)
            new_map = {}
            for row in edited_rows:
                src = str(row.get("cTrader symbol", "") or "").strip().upper()
                dst = str(row.get("Wewnetrzna nazwa", "") or "").strip().upper()
                if src and dst:
                    new_map[src] = dst
            with open(SYMBOL_MAP_FILE, "w", encoding="utf-8") as smf:
                json.dump(new_map, smf, indent=4, ensure_ascii=False)
            st.session_state["cfg_symbol_map_editor_seed"] = [
                {"cTrader symbol": k, "Wewnetrzna nazwa": v}
                for k, v in sorted(new_map.items())
            ]

            save_config(config)
            log_decision("Zapisano konfiguracje glowne, motyw, Pushover i mapowanie symboli.")
            st.toast("Konfiguracja zapisana i zapamietana.")
            st.rerun()
        cfg_info_col.caption("Ten zapis obejmuje konfiguracje glowne, pola Pushover, motyw i mapowanie symboli.")

        st.markdown('</div>', unsafe_allow_html=True)

    with tab_logs:
        st.markdown('<div class="glass-panel">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Logi i diagnostyka</div><div class="section-note">Tutaj zostaja wyłącznie logi ruchu webhookow i diagnostyka systemu.</div>', unsafe_allow_html=True)
        st.subheader("🖥️ Konsola zdarzen")
        history_lines = read_history_lines(limit=100)
        history_html = build_console_html(history_lines)
        st.markdown(f'<div class="console-box">{history_html}</div>', unsafe_allow_html=True)

        st.markdown("---")
        st.subheader("🛠️ Logi techniczne")
        tech_lines = read_tech_history_lines(limit=100)
        tech_html = build_console_html(tech_lines)
        st.markdown(f'<div class="console-box">{tech_html}</div>', unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)


render_public_alert_dashboard()
st.stop()



# ==========================================
# KONFIGURACJA AKTYWÓW
# ==========================================
st.subheader("🎛️ Konfiguracja Aktywów i typów alertów")

visible_assets = get_visible_assets(config)

if not visible_assets:
    st.info("Brak aktywów w configu. Dodaj aktywa do config_ctrader.json, aby pojawiły się w widoku.")

for asset in visible_assets:
    asset_cfg = config["assets"][asset]
    badge_color = ASSET_COLORS.get(asset, "#26A69A")

    # wrapper asset-row usunięty wizualnie, aby nie tworzyć pustego podwójnego boxu

    asset_enabled_key = f"asset_enabled_{asset}"
    if asset_enabled_key not in st.session_state:
        st.session_state[asset_enabled_key] = asset_cfg.get("enabled", True)

    row_cols = st.columns(4)

    for idx, alert_type in enumerate(ALERT_ORDER):
        alert_cfg = get_alert_cfg(config, asset, alert_type)
        meta = ALERT_META[alert_type]
        remaining = get_alert_freeze_remaining_seconds(alert_cfg)

        with row_cols[idx]:
            if not asset_cfg.get("enabled", True):
                status_html = '<span class="alert-status chip-disabled">⛔ Aktywne OFF</span>'
            elif not alert_cfg["enabled"]:
                status_html = '<span class="alert-status chip-disabled">⚫ OFF</span>'
            elif remaining > 0:
                status_html = f'<span class="alert-status chip-frozen">⏳ Frozen: {format_seconds_to_mmss(remaining)}</span>'
            else:
                status_html = '<span class="alert-status chip-active">✅ Gotowy</span>'

            title_html = meta["title"]
            if idx == 0:
                title_html = f'{meta["title"]}<span class="asset-inline-name" style="color:{badge_color};">{asset}</span>'

            st.markdown(
                f'<div class="alert-card" style="background:{meta["soft"]}; border:1px solid {meta["border"]};">'
                f'<div class="alert-topline" style="background:{meta["accent"]};"></div>',
                unsafe_allow_html=True
            )

            if idx == 0:
                hdr_cols = st.columns([0.40, 0.16, 0.08, 0.12, 0.24])
                with hdr_cols[0]:
                    st.markdown(
                        f'<div class="alert-title" style="color:{meta["accent"]};">{title_html}</div>',
                        unsafe_allow_html=True
                    )
                with hdr_cols[1]:
                    st.markdown('<div class="inline-control-label">Aktywne aktywo</div>', unsafe_allow_html=True)
                with hdr_cols[2]:
                    st.toggle(
                        "Aktywne aktywo",
                        value=st.session_state[asset_enabled_key],
                        key=asset_enabled_key,
                        label_visibility="collapsed"
                    )
                with hdr_cols[3]:
                    if st.button("Save", key=f"save_asset_{asset}", use_container_width=True):
                        config["assets"][asset]["enabled"] = st.session_state[asset_enabled_key]
                        save_config(config)
                        log_decision(f"Zapisano ustawienia aktywa {asset} | enabled={st.session_state[asset_enabled_key]}")
                        st.toast(f"Zapisano aktywo {asset}")
                        st.rerun()
                with hdr_cols[4]:
                    st.markdown(status_html, unsafe_allow_html=True)
            else:
                st.markdown(
                    f'<div class="alert-header-line"><div class="alert-title" style="color:{meta["accent"]};">{title_html}</div>{status_html}</div>',
                    unsafe_allow_html=True
                )

            with st.form(key=f"form_{asset}_{alert_type}"):
                lbl_top_left, lbl_top_right = st.columns([0.58, 0.42])
                with lbl_top_left:
                    st.markdown('<div class="field-label">Alert aktywny</div>', unsafe_allow_html=True)
                with lbl_top_right:
                    st.markdown('<div class="field-label">Frozen (min)</div>', unsafe_allow_html=True)

                row_top_left, row_top_right = st.columns([0.58, 0.42])
                with row_top_left:
                    enabled = st.toggle(
                        "Alert aktywny",
                        value=alert_cfg["enabled"],
                        key=f"enabled_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )
                with row_top_right:
                    cooldown = st.number_input(
                        "Frozen (min)",
                        min_value=1,
                        max_value=1440,
                        value=int(alert_cfg["cooldown_minutes"]),
                        key=f"cooldown_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )

                lbl_mid_left, lbl_mid_right = st.columns([0.68, 0.32])
                with lbl_mid_left:
                    st.markdown('<div class="field-label">Sound</div>', unsafe_allow_html=True)
                with lbl_mid_right:
                    st.markdown('<div class="field-label">Pushover</div>', unsafe_allow_html=True)

                row_mid_left, row_mid_right = st.columns([0.68, 0.32])
                with row_mid_left:
                    loc_sound_idx = local_sounds.index(alert_cfg["local_sound"]) if alert_cfg["local_sound"] in local_sounds else 0
                    loc_sound = st.selectbox(
                        "Sound",
                        local_sounds,
                        index=loc_sound_idx,
                        key=f"loc_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )
                with row_mid_right:
                    push_enabled = st.toggle(
                        "Pushover",
                        value=alert_cfg["pushover_enabled"],
                        key=f"push_enabled_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )

                lbl_po_snd, lbl_po_cd = st.columns([0.60, 0.40])
                with lbl_po_snd:
                    st.markdown('<div class="field-label">Dźwięk Pushover</div>', unsafe_allow_html=True)
                with lbl_po_cd:
                    st.markdown('<div class="field-label">PO frozen (min)</div>', unsafe_allow_html=True)

                row_po_snd, row_po_cd = st.columns([0.60, 0.40])
                with row_po_snd:
                    push_sound_idx = PUSHOVER_SOUNDS.index(alert_cfg["pushover_sound"]) if alert_cfg["pushover_sound"] in PUSHOVER_SOUNDS else 0
                    push_sound = st.selectbox(
                        "Dźwięk Pushover",
                        PUSHOVER_SOUNDS,
                        index=push_sound_idx,
                        key=f"push_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )
                with row_po_cd:
                    push_cooldown = st.number_input(
                        "PO frozen (min)",
                        min_value=0,
                        max_value=1440,
                        value=int(alert_cfg.get("pushover_cooldown_minutes", 60)),
                        key=f"push_cd_{asset}_{alert_type}",
                        label_visibility="collapsed"
                    )

                submitted = st.form_submit_button("Save", use_container_width=True)

                if submitted:
                    interval = st.session_state.selected_interval
                    new_alert_cfg = {
                        "enabled": enabled,
                        "cooldown_minutes": int(cooldown),
                        "local_sound": loc_sound,
                        "pushover_enabled": push_enabled,
                        "pushover_sound": push_sound,
                        "pushover_cooldown_minutes": int(push_cooldown),
                        "last_alert_time": alert_cfg.get("last_alert_time", 0),
                        "last_pushover_time": alert_cfg.get("last_pushover_time", 0),
                    }
                    set_alert_cfg(config, asset, alert_type, new_alert_cfg, interval)
                    save_config(config)
                    log_decision(f"Zapisano {asset} | {alert_type} | interwał={interval}")
                    st.toast(f"Zapisano {asset} | {meta['short']} | {interval}")
                    st.rerun()

            st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('</div>', unsafe_allow_html=True)



# ==========================================
# ZARZĄDZANIE AKTYWAMI
# ==========================================
st.markdown("---")
with st.expander("➕ Zarządzaj aktywami (dodaj / usuń)", expanded=False):
    st.caption("Aktywa widoczne w konfiguracji:")
    _assets_to_remove = []
    for _a in list(config["assets"].keys()):
        _col_name, _col_btn = st.columns([5, 1])
        _col_name.markdown(
            f'<span style="color:{ASSET_COLORS.get(_a, "#26A69A")};font-weight:700">{_a}</span>',
            unsafe_allow_html=True,
        )
        if _col_btn.button("🗑", key=f"rm_asset_{_a}", help=f"Usuń {_a} z konfiguracji"):
            _assets_to_remove.append(_a)
    if _assets_to_remove:
        for _a in _assets_to_remove:
            del config["assets"][_a]
        save_config(config)
        st.rerun()

    st.markdown("---")
    st.caption("Dodaj nowe aktywo:")
    _add_col_inp, _add_col_btn = st.columns([4, 1])
    _new_asset_name = _add_col_inp.text_input(
        "Nazwa aktywa (np. EURUSD_P)", key="ct_new_asset_name", label_visibility="collapsed"
    )
    if _add_col_btn.button("➕ Dodaj", key="ct_add_asset_btn"):
        _normalized = str(_new_asset_name).strip().upper()
        if _normalized:
            if _normalized in config["assets"]:
                st.warning(f"Aktywo '{_normalized}' już istnieje w konfiguracji.")
            else:
                config["assets"][_normalized] = default_asset_config()
                save_config(config)
                st.success(f"Dodano aktywo: {_normalized}")
                st.rerun()
        else:
            st.warning("Wpisz nazwę aktywa.")

# ==========================================
# KONSOLA GŁÓWNA
# ==========================================
st.markdown("---")
if os.path.exists(os.path.join(BASE_DIR, "console.png")):
    st.image(os.path.join(BASE_DIR, "console.png"), width=300)

st.subheader("🖥️ Konsola Zdarzeń")

def render_console_plain():
    history_lines = read_history_lines(limit=100)
    console_html = build_console_html(history_lines)
    st.markdown(
        f'<div class="console-box">{console_html}</div>',
        unsafe_allow_html=True
    )

render_console_plain()


# ==========================================
# KONSOLA TECHNICZNA
# ==========================================
st.markdown("---")
st.subheader("🛠️ Logi Techniczne")

def render_tech_console_plain():
    tech_lines = read_tech_history_lines(limit=100)
    tech_html = build_console_html(tech_lines)
    st.markdown(
        f'<div class="console-box">{tech_html}</div>',
        unsafe_allow_html=True
    )

render_tech_console_plain()
