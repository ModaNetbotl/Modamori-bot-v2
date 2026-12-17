import os
import requests
from datetime import datetime

# Get token from either name - works with both
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN or CHAT_ID")
        return False
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": CHAT_ID, "text": message}, timeout=20)
    print("Telegram:", r.status_code, r.text[:200])
    return r.status_code == 200

def main():
    # Get BTC price from CoinGecko - works everywhere, no API key needed
    try:
        r = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd", timeout=15)
        price = float(r.json()["bitcoin"]["usd"])
    except Exception as e:
        print("Price fetch failed:", e)
        price = 0

    now = datetime.now().strftime("%Y-%m-%d %H:%M UTC")
    msg = f"📊 Private Liquidity Signal Bot\n\nTime: {now}\nBTC/USDT: ${price:,.2f}\n\nBot is live and running ✅\nNext check in 30 mins."
    ok = send_telegram(msg)
    print("ok:", ok)

if __name__ == "__main__":
    main()
