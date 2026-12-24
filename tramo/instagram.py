"""The posts of Civil Protection on Instagram, minutes after they come out.

Its closures appear there at the same time as on Facebook, and here a program may read them: Meta answers what a
professional account published to whoever asks with the key of another one (Business Discovery). Tramo has its own
account and page for this, and asks for nothing else. Of a post it keeps what it says about a road and its link.

`python -m tramo.instagram` reads the last ones and prints what it understands. scripts/connect_instagram.py keeps the key.
"""
import json
import re
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tramo import claims
from tramo.config import local, setting
from tramo.press import marks
from tramo.sources import USER_AGENT, SourceChanged

GRAPH = "https://graph.facebook.com/v27.0/"
ACCOUNT = "pcivilchiapas"
OUTLET = "pc:instagram"  # Civil Protection again, but with the minute of each post: its page only gives the day
POSTS = 20               # in each reading: its busiest days have more, but not between two readings
EXPIRED = 190            # what Meta answers when it does not accept the key


class KeyRefused(Exception):
    """Meta does not accept the key any more: a person has to connect the account again."""


def ask(path, key, headers=lambda headers: None):
    """What Meta answers. The key goes in a header, so that no address that is written down has it."""
    try:
        with urlopen(Request(GRAPH + path, headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {key}"}), timeout=15) as response:
            headers(response.headers)
            return json.loads(response.read())
    except HTTPError as error:
        try:
            told = json.loads(error.read())["error"]
        except (ValueError, KeyError, TypeError):
            raise error from None
        said = re.sub(r"EA\w{20,}", "(the key)", str(told.get("message")))  # sometimes it repeats the key, and this is written down
        if told.get("code") == EXPIRED:
            raise KeyRefused(said) from None
        raise OSError(f"Meta: {told.get('code')} {said}") from None


def query(mine, posts=POSTS, after=""):
    """The address of the last posts, asked by the account whose number is `mine`."""
    return f"{mine}?fields=business_discovery.username({ACCOUNT}){{media.limit({posts}){f'.after({after})' if after else ''}{{caption,timestamp,permalink}}}}"


class Posts:
    """Asks for the last posts. `used` is how much of what Meta allows in an hour is already spent, from 0 to 100."""

    def __init__(self, mine, key):
        self.mine, self.key, self.used = mine, key, 0

    def __call__(self):
        return ask(query(self.mine), self.key, self._count)

    def _count(self, headers):
        try:
            self.used = max(json.loads(headers["X-App-Usage"]).values())
        except (KeyError, TypeError, ValueError):  # it only comes when there is something to count
            self.used = 0


def connected():
    """How to ask for the last posts, or None if nobody has connected an account."""
    mine, key = setting("INSTAGRAM_ID"), setting("INSTAGRAM_TOKEN")
    return Posts(mine, key) if mine and key else None


def parse(answer):
    """[{url, text, at}, ...]. A post without words says nothing that can be read."""
    try:
        return [{"url": post["permalink"], "text": post["caption"], "at": datetime.fromisoformat(post["timestamp"]).timestamp()}
                for post in answer["business_discovery"]["media"]["data"] if post.get("caption")]
    except (KeyError, TypeError, ValueError) as error:
        raise SourceChanged(f"unexpected answer of Instagram: {error!r}") from error


def understand(post, trips):
    """A post as one more article: what it says about each road, its first line and its link."""
    text = post["text"]
    found = [{**{k: v for k, v in claim.items() if k != "text"}, "marks": marks(claim["text"])} for claim in claims.read("", text, post["at"], trips)]
    title = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return {"key": post["url"], "outlet": OUTLET, "title": title[:200], "at": post["at"], "claims": found, "marks": marks(text, 3)}


def main():
    from tramo.trips import Trips
    read, trips = connected(), Trips()
    if not read:
        raise SystemExit("Nobody has connected an account: run scripts/connect_instagram.py")
    for post in parse(read()):
        article = understand(post, trips)
        print(f"\n{local(post['at']):%d %b %H:%M} {article['title'][:110]}\n    {post['url']}")
        for c in article["claims"]:
            print("   ", c["status"], c["how"], c["causes"], c["road"], c["kms"], c["sites"], c["codes"])


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
