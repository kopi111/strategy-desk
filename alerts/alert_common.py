"""Helpers shared by the Python alert scripts: Jamaica clock, Telegram sending, and the list of alerts already sent."""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
DERIV_ADDRESS = "wss://api.derivws.com/trading/v1/options/ws/public?app_id=1089"
KEEP_SENT_SECONDS = 7 * 24 * 60 * 60
SENT_FILE = Path(os.environ.get("SENT_FILE", HERE / ".sent-trades.json"))
CREDENTIALS_FILE = Path.home() / ".credentials" / "all-projects.env"
TOKEN_KEY = "STRATEGY_DESK_TELEGRAM_BOT_TOKEN"
CHAT_ID_KEY = "STRATEGY_DESK_TELEGRAM_CHAT_ID"
JAMAICA = ZoneInfo("America/Jamaica")


def clock(epoch):
    """This function shows a time in Jamaica time, like 'Dec 4, 2:35 PM'."""
    return datetime.fromtimestamp(epoch, JAMAICA).strftime("%b %-d, %-I:%M %p")


def send_telegram(message, extra_chats_key=None):
    """This function sends one message to kopi's chat, and to any extra chats listed under extra_chats_key."""
    token, chat_id = telegram_credentials()
    post_message(token, chat_id, message)
    for extra in extra_chat_ids(extra_chats_key):
        try:
            post_message(token, extra, message)
        except RuntimeError as error:
            print(f"extra chat ...{extra[-4:]}: {error}")  # One friend's chat failing never stops kopi's alerts.


def post_message(token, chat_id, message):
    """This function posts one message to one chat; the token never appears in errors."""
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30).read()
    except Exception as error:
        raise RuntimeError(f"Telegram refused the message ({type(error).__name__})") from None


def extra_chat_ids(key):
    """This function reads a comma-separated list of extra chat ids from the environment or the credentials file."""
    if not key:
        return []
    return [chat.strip() for chat in credential_values().get(key, "").split(",") if chat.strip()]


def telegram_credentials():
    """This function reads the bot token and chat id from the environment, or else the credentials file."""
    values = credential_values()
    return values[TOKEN_KEY], values[CHAT_ID_KEY]


def credential_values():
    """This function gives the environment's values, topped up from the credentials file when the token is missing."""
    values = dict(os.environ)
    if TOKEN_KEY not in values and CREDENTIALS_FILE.exists():
        lines = (line.split("=", 1) for line in CREDENTIALS_FILE.read_text().splitlines() if "=" in line)
        values.update({key.strip(): value.strip().strip('"') for key, value in lines})
    return values


def load_sent():
    """This function reads the list of alerts already sent."""
    return json.loads(SENT_FILE.read_text()) if SENT_FILE.exists() else {}


def save_sent(sent):
    """This function saves the sent list, dropping entries older than a week."""
    cutoff = time.time() - KEEP_SENT_SECONDS
    SENT_FILE.write_text(json.dumps({k: v for k, v in sent.items() if v > cutoff}, indent=2))
