import os, re, time, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, quote
import requests

TOKEN = "9220352217:AAGjoyb5lmT8iPTjF5exgZbKCUFawdWGb_U"
API = f"https://api.telegram.org/bot{TOKEN}"
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "https://stream-search-bot.onrender.com")

MENU = {
    "keyboard": [[{"text": "🔍 Поиск"}]],
    "resize_keyboard": True,
    "is_persistent": True,
}


def get_updates(offset=None):
    try:
        r = requests.get(f"{API}/getUpdates", params={"timeout": 25, "offset": offset}, timeout=35)
        r.raise_for_status()
        return r.json().get("result", [])
    except Exception as e:
        print("getUpdates error:", e, flush=True)
        time.sleep(2)
        return []


def send(chat_id, text, reply_markup=None):
    try:
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        requests.post(f"{API}/sendMessage", json=payload, timeout=20)
    except Exception as e:
        print("send error:", e, flush=True)


def search_rutube(query):
    results = []
    try:
        r = requests.get(
            "https://rutube.ru/api/search/video/",
            params={"query": query, "limit": 8},
            timeout=20,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        for v in r.json().get("results", [])[:8]:
            vid = v.get("id")
            if not vid:
                continue
            results.append({
                "title": v.get("title") or "—",
                "url": f"https://rutube.ru/video/{vid}/",
                "embed": f"https://rutube.ru/play/embed/{vid}",
                "source": "Rutube",
            })
    except Exception as e:
        print("rutube error:", e, flush=True)
    return results


def search_archive(query):
    results = []
    try:
        r = requests.get(
            "https://archive.org/advancedsearch.php",
            params={
                "q": f"{query} AND mediatype:(movies)",
                "fl[]": ["identifier", "title"],
                "rows": 5,
                "output": "json",
            },
            timeout=20,
        )
        for d in r.json().get("response", {}).get("docs", []):
            ident = d.get("identifier")
            if not ident:
                continue
            results.append({
                "title": d.get("title") or ident,
                "url": f"https://archive.org/details/{ident}",
                "embed": f"https://archive.org/embed/{ident}",
                "source": "Archive.org",
            })
    except Exception as e:
        print("archive error:", e, flush=True)
    return results


def search_all(query):
    return (search_rutube(query) + search_archive(query))[:8]


def handle_search(chat_id, query):
    send(chat_id, f"🔎 <i>Ищу «{query}»...</i>")
    results = search_all(query)
    if not results:
        send(chat_id, "😔 Ничего не нашёл. Попробуй другое название.")
        return

    first = results[0]
    player_url = (
        f"{BASE_URL}/watch?url={quote(first['embed'], safe='')}"
        f"&source={quote(first['url'], safe='')}"
        f"&title={quote(first['title'], safe='')}"
    )

    keyboard = [[{"text": "▶️ Смотреть потоком", "url": player_url}]]
    for r in results[:5]:
        keyboard.append([{"text": f"↗ {r['source']}: {r['title'][:40]}", "url": r["url"]}])

    lines = [f"🔍 <b>Нашёл по «{query}»</b>\n"]
    for i, r in enumerate(results[:5], 1):
        lines.append(f"{i}. <b>{r['title']}</b>\n<i>{r['source']}</i>")
    lines.append("\n<i>Нажми «Смотреть потоком» — откроется плеер.</i>")

    send(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": keyboard})


def handle(message):
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()

    if text.startswith("/start") or text.startswith("/help") or text == "🔍 Поиск":
        send(
            chat_id,
            "👋 <b>Привет!</b>\n\n"
            "Напиши название фильма, сериала или видео — пришлю ссылку на потоковое воспроизведение.",
            reply_markup=MENU,
        )
        return

    if not text or text.startswith("/"):
        send(chat_id, "Напиши название фильма или сериала.")
        return

    handle_search(chat_id, text)


def bot_loop():
    offset = None
    print("Поиск-бот запущен", flush=True)
    while True:
        try:
            for u in get_updates(offset):
                offset = u["update_id"] + 1
                if "message" in u:
                    handle(u["message"])
        except Exception as e:
            print("loop error:", e, flush=True)
            time.sleep(2)


PLAYER_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Потоковое воспроизведение</title>
<style>
  body{margin:0;background:#070a12;color:#e8eefb;font-family:system-ui,sans-serif}
  .wrap{max-width:1100px;margin:0 auto;padding:16px}
  h1{font-size:18px;margin:0 0 12px}
  .box{position:relative;padding-bottom:56.25%;height:0;background:#000;border-radius:12px;overflow:hidden}
  iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
  a{color:#7cf0c4}
</style>
</head>
<body>
<div class="wrap">
  <h1 id="t">Видео</h1>
  <div class="box"><iframe id="f" allowfullscreen allow="autoplay; fullscreen"></iframe></div>
  <p><a id="src" target="_blank" rel="noopener">Открыть источник ↗</a></p>
</div>
<script>
  const p = new URLSearchParams(location.search);
  const embed = p.get("url") || "";
  const source = p.get("source") || embed;
  const title = p.get("title") || "Видео";
  document.getElementById("t").textContent = title;
  document.getElementById("f").src = embed;
  document.getElementById("src").href = source;
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/watch"):
            body = PLAYER_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        elif path == "/ok":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")

    def log_message(self, *args):
        pass


def main():
    if not TOKEN:
        print("Нет BOT_TOKEN")
        return

    threading.Thread(target=bot_loop, daemon=True).start()
    port = int(os.environ.get("PORT", "10000"))
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
