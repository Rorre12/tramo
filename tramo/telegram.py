"""Send messages through the Telegram bot.

`python -m tramo.telegram` greets the last person who wrote to the bot.
"""
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class TelegramError(Exception):
    """Never includes the request address, because it contains the token."""


def token():
    value = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    env = Path(__file__).parent.parent / ".env"
    if not value and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, rest = line.partition("=")
            if name.strip() == "TELEGRAM_BOT_TOKEN":
                value = rest.strip()
    if not value:
        raise TelegramError("TELEGRAM_BOT_TOKEN is missing: see .env.example")
    return value


def call(method, **params):
    request = Request(f"https://api.telegram.org/bot{token()}/{method}",
                      json.dumps(params).encode(), {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)["result"]
    except HTTPError as error:
        reason = json.load(error).get("description", "")
        raise TelegramError(f"{method}: {error.code} {reason}") from None
    except URLError as error:
        raise TelegramError(f"{method}: {error.reason}") from None


def send(chat_id, text):
    return call("sendMessage", chat_id=chat_id, text=text)


def main():
    print("Bot: @" + call("getMe")["username"])
    chats = [u["message"]["chat"] for u in call("getUpdates") if "message" in u]
    if not chats:
        raise SystemExit("Nobody has written to the bot yet.")
    if len({chat["id"] for chat in chats}) > 1:
        print("Several people wrote; answering only the last one.")
    sent = send(chats[-1]["id"], "Hola, soy Tramo. Esto es una prueba: si lo lees, ya puedo "
                                 "avisarte cuando haya noticias de tu carretera.")
    print("Delivered to", chats[-1].get("first_name", "?"), "message", sent["message_id"])


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
