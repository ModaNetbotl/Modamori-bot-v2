import os
import requests

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

print(f"TOKEN len: {len(TOKEN)}")
print(f"TOKEN starts: {TOKEN[:5]}")
print(f"CHAT_ID: {CHAT_ID}")

url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
data = {"chat_id": CHAT_ID, "text": "✅ Modamori-bot-v2 is working! New clean start."}
r = requests.post(url, data=data)
print(f"Telegram: {r.status_code} {r.text[:200]}")
