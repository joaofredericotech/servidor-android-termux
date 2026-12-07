import os
import re, time, urllib.request, urllib.parse
from pathlib import Path

MEU_CHAT_ID = os.getenv("VIGIA_CHAT_ID", "")
env = dict(l.strip().split("=", 1) for l in Path.home().joinpath("bot-ofertas-telegram/.env").read_text().splitlines() if "=" in l and not l.startswith("#"))
token = env.get("TELEGRAM_BOT_TOKEN", "").strip('"\' ')
ultimo_link = ""

while True:
    logs = "".join(p.read_text(errors="ignore") for p in Path.home().glob(".pm2/logs/tunel-dashboard*.log"))
    links = re.findall(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", logs)
    if links and links[-1] != ultimo_link:
        ultimo_link = links[-1]
        if token:
            msg = f"🌐 Novo link do Dashboard:\n{ultimo_link}"
            url = "https://" + "api.telegram.org" + f"/bot{token}/sendMessage?chat_id={MEU_CHAT_ID}&text={urllib.parse.quote(msg)}"
            try: urllib.request.urlopen(url, timeout=10)
            except Exception: pass
    time.sleep(15)
