import json
import time
from pathlib import Path
from urllib.parse import quote

import requests

BASE = Path(__file__).resolve().parent
PHOTO_DIR = BASE / "photos"
PLAYERS_FILE = BASE / "players.json"
PHOTO_DIR.mkdir(exist_ok=True)

API = "https://en.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "GuessPlayerBotSetup/1.0 (personal educational project)"}


def find_thumbnail(title):
    params = {
        "action": "query",
        "format": "json",
        "prop": "pageimages",
        "piprop": "thumbnail",
        "pithumbsize": 900,
        "redirects": 1,
        "titles": title,
    }
    response = requests.get(API, params=params, headers=HEADERS, timeout=25)
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", {})
    for page in pages.values():
        thumb = page.get("thumbnail", {}).get("source")
        if thumb:
            return thumb
    return None


def main():
    with open(PLAYERS_FILE, encoding="utf-8") as f:
        players = json.load(f)

    ok, failed = 0, []
    session = requests.Session()
    session.headers.update(HEADERS)

    for index, player in enumerate(players, 1):
        path = PHOTO_DIR / player["image"]
        if path.exists() and path.stat().st_size > 5000:
            print(f"[{index}/{len(players)}] موجودة بالفعل: {player['name']}")
            ok += 1
            continue

        title = player.get("wiki", player["name"])
        try:
            url = find_thumbnail(title)
            if not url:
                failed.append((player["name"], "لم توجد صورة مصغرة بصفحة ويكيبيديا"))
                print(f"[{index}/{len(players)}] لا توجد صورة: {player['name']}")
                continue

            image_response = session.get(url, timeout=30)
            image_response.raise_for_status()
            content_type = image_response.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                failed.append((player["name"], "النتيجة ليست ملف صورة"))
                continue
            if len(image_response.content) < 5000:
                failed.append((player["name"], "ملف الصورة صغير جدًا"))
                continue

            path.write_bytes(image_response.content)
            ok += 1
            print(f"[{index}/{len(players)}] تم تنزيل: {player['name']}")
        except Exception as exc:
            failed.append((player["name"], str(exc)))
            print(f"[{index}/{len(players)}] فشل تنزيل {player['name']}: {exc}")
        time.sleep(0.3)

    print(f"\nاكتمل التحميل: {ok} من {len(players)}")
    if failed:
        print("\nاللاعبون الذين يحتاجون مراجعة:")
        for name, reason in failed:
            print(f"- {name}: {reason}")
    print("\nراجع الصور بنفسك للتأكد أنها للاعب الصحيح، ثم شغّل main.py.")


if __name__ == "__main__":
    main()
