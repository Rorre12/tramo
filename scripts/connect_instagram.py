"""Keep the key with which Tramo reads the posts of Civil Protection on Instagram.

Meta gives the key to a person, who copies it and runs this (CONECTAR-INSTAGRAM.bat). It is never shown: it goes from the
clipboard to .env and to Railway, and the clipboard is emptied. The key of the page is kept, because it has no date of
expiry if it comes from a long-lived one, and it works for less than the key of the person.
"""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from tramo import instagram  # noqa: E402
from tramo.config import setting, spoken_time  # noqa: E402

KEY = re.compile(r"EA[A-Za-z0-9]{60,}")
DAY = 86400
LASTS = 7 * DAY  # a key that lasts less is the one of a test, and would leave Tramo blind tomorrow


class Refused(Exception):
    """What is wrong and what to do about it, in Spanish."""


def clipboard(text=None):
    """What is copied or, with a text, copy it."""
    if text is None:
        return subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True).stdout.strip()
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"], check=False)


def until(key, ask=instagram.ask):
    """(when the key ends, when its access to the data ends, the pages it was given). 0 is never."""
    data = ask(f"debug_token?input_token={key}", key)["data"]
    pages = [page for scope in data.get("granular_scopes") or [] if scope["scope"].startswith("pages_") for page in scope.get("target_ids") or []]
    return data.get("expires_at") or 0, data.get("data_access_expires_at") or 0, pages


def choose(key, now, ask=instagram.ask):
    """(number of the account, best key, its last posts, when it ends, when its data ends)"""
    if not KEY.fullmatch(key):
        raise Refused("Lo que está copiado no es una llave de Meta. Cópiala otra vez, completa, y vuelve a abrir este archivo.")
    ends, _, given = until(key, ask)
    if ends and ends - now < LASTS:
        raise Refused(f"Esa llave es la de prueba y vence el {spoken_time(ends)}. En la página de Meta pulsa «Extender token de acceso» y copia la nueva.")
    listed = [page["id"] for page in ask("me/accounts?fields=id", key).get("data", [])]
    for page in dict.fromkeys(filter(None, (setting("INSTAGRAM_PAGE"), *listed, *given))):
        found = ask(f"{page}?fields=access_token,instagram_business_account", key)
        mine = (found.get("instagram_business_account") or {}).get("id")
        for best in filter(None, (found.get("access_token"), key)) if mine else ():
            try:
                posts = instagram.parse(ask(instagram.query(mine), best))
            except (OSError, instagram.KeyRefused, instagram.SourceChanged):
                continue
            return mine, best, posts, *until(best, ask)[:2]
    raise Refused("La llave funciona, pero no encontré una página con su Instagram que pueda leer a Protección Civil.")


def keep(values, path=ROOT / ".env"):
    """Write some settings in .env without touching the others."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    lines = [line for line in lines if line.partition("=")[0].strip() not in values]
    path.write_text("\n".join([*lines, *(f"{name}={value}" for name, value in values.items())]) + "\n", encoding="utf-8")


def send(values):
    """The same settings for the Tramo that lives on Railway. It does not start them: that is done by the next `railway up`."""
    npx = shutil.which("npx")
    return bool(npx) and all(subprocess.run([npx, "--yes", "@railway/cli", "variable", "set", name, "--stdin", "--service", "tramo", "--skip-deploys"],
                                            input=value, text=True, capture_output=True, cwd=ROOT).returncode == 0 for name, value in values.items())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    now = time.time()
    try:
        mine, key, posts, ends, data_ends = choose(clipboard(), now)
    except Refused as reason:
        raise SystemExit(f"\n{reason}\n")
    except (OSError, instagram.KeyRefused) as error:
        raise SystemExit(f"\nMeta no aceptó la llave: {error}\n")
    values = {"INSTAGRAM_ID": mine, "INSTAGRAM_TOKEN": key}
    keep(values)
    print("\nListo: Tramo ya puede leer a Protección Civil en Instagram.")
    print(f"Su última publicación con texto es del {spoken_time(max(p['at'] for p in posts))}." if posts else "Ahora mismo no tiene publicaciones con texto.")
    print(f"La llave {f'vence el {spoken_time(ends)}' if ends else 'no tiene fecha de vencimiento'}.")
    if data_ends:
        print(f"El acceso a los datos vence el {spoken_time(data_ends)}: antes de ese día hay que repetir esto.")
    print("Quedó guardada en esta computadora" + (" y en Railway." if send(values) else ", pero NO en Railway: avísale a Claude."))
    clipboard("")
    print("Ya la borré del portapapeles.\n")


if __name__ == "__main__":
    main()
