"""Send messages through the Telegram bot.

`python -m tramo.telegram` greets the last person who wrote to the bot.
"""
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from tramo.config import setting


class TelegramError(Exception):
    """Never includes the request address, because it contains the token."""

    code = None


def token():
    value = setting("TELEGRAM_BOT_TOKEN")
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
        try:
            reason = json.load(error).get("description", "")
        except ValueError:
            reason = "unreadable answer"
        failure = TelegramError(f"{method}: {error.code} {reason}")
        failure.code = error.code
        raise failure from None
    except (URLError, OSError, ValueError) as error:
        raise TelegramError(f"{method}: {type(error).__name__}") from None


def parts(text, limit=4096):
    """A long text as several messages, cut between paragraphs or, at least, between lines."""
    found = []
    while len(text) > limit:
        cut = next((at for at in (text.rfind("\n\n", 1, limit), text.rfind("\n", 1, limit)) if at > 0), limit)
        found.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return [*found, text]


def send(chat_id, text, **options):
    return call("sendMessage", chat_id=chat_id, text=text, **options)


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
