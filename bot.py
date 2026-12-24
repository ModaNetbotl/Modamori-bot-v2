import os
import requests
from datetime import datetime
from zoneinfo import ZoneInfo

# --- CONFIG ---
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
API_KEY = os.environ["TWELVEDATA_API_KEY"]

LAGOS = ZoneInfo("Africa/Lagos")

PAIRS = [
    "EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CAD",
    "NZD/USD", "EUR/GBP", "EUR/JPY", "GBP/JPY", "XAU/USD"
]

def now_lagos():
    return datetime.now(LAGOS)

def send_telegram(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, json={
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "disable_notification": False
    }, timeout=20)

def send_voice(text):
    # Uses Telegram voice via gTTS if available, otherwise skips safely
    try:
        from gtts import gTTS
        tts = gTTS(text=text, lang="en")
        tts.save("/tmp/voice.mp3")
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendVoice"
        with open("/tmp/voice.mp3", "rb") as f:
            requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID},
                          files={"voice": f}, timeout=30)
    except Exception as e:
        print(f"Voice skipped: {e}")

def get_candles(symbol, interval, outputsize=100):
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": API_KEY
    }
    r = requests.get(url, params=params, timeout=20)
    data = r.json()
    if "values" not in data:
        print(symbol, interval, data)
        return []
    # oldest -> newest
    return list(reversed(data["values"]))

def find_zones(candles):
    # Simple swing support / resistance from recent highs and lows
    highs = [float(c["high"]) for c in candles[-50:]]
    lows = [float(c["low"]) for c in candles[-50:]]
    resistance = max(highs)
    support = min(lows)
    return support, resistance

def check_pair(pair):
    now = now_lagos()
    is_top_of_hour = now.minute < 15

    m30 = get_candles(pair, "30min")
    m15 = get_candles(pair, "15min")
    m5 = get_candles(pair, "5min")
    m1 = get_candles(pair, "1min")

    if not (m30 and m15 and m5 and m1):
        return

    price = float(m1[-1]["close"])

    zones = []
    for candles in [m30, m15, m5]:
        s, r = find_zones(candles)
        zones.append(("SUPPORT", s))
        zones.append(("RESISTANCE", r))

    # Confluence: 2+ zones within 0.10% of each other
    for zone_type, level in zones:
        confluence = sum(
            1 for t, l in zones
            if t == zone_type and abs(l - level) / level < 0.001
        )
        if confluence < 2:
            continue

        distance_pct = abs(price - level) / level * 100

        # --- GET READY: only top of hour ---
        if distance_pct <= 0.20 and is_top_of_hour:
            send_telegram(
                f"🟡 GET READY - {pair}\n"
                f"⏰ Time: {now.strftime('%I:%M:%S %p WAT')}\n"
                f"📅 {now.strftime('%a, %d %b %Y')}\n"
                f"{zone_type} Zone: {level:.5f}\n"
                f"Price: {price:.5f}\n"
                f"Confluence: {confluence} timeframes\n"
                f"Watch for sweep + M1 confirmation."
            )
            print(f"READY sent {pair}")
            return

        # --- SWEEP + GO TRADE ---
        last_m1 = m1[-1]
        prev_m1 = m1[-2]
        m1_open = float(last_m1["open"])
        m1_close = float(last_m1["close"])
        m1_low = float(last_m1["low"])
        m1_high = float(last_m1["high"])

        direction = None
        sweep_level = None

        if zone_type == "SUPPORT":
            # Swept below support, closed back above, bullish M1
            if m1_low < level and m1_close > level and m1_close > m1_open:
                direction = "BUY"
                sweep_level = m1_low

        if zone_type == "RESISTANCE":
            # Swept above resistance, closed back below, bearish M1
            if m1_high > level and m1_close < level and m1_close < m1_open:
                direction = "SELL"
                sweep_level = m1_high

        if direction:
            entry = price
            if direction == "BUY":
                sl = sweep_level
                risk = entry - sl
                tp1 = entry + risk * 1.5
                tp2 = entry + risk * 2.5
            else:
                sl = sweep_level
                risk = sl - entry
                tp1 = entry - risk * 1.5
                tp2 = entry - risk * 2.5

            if risk <= 0:
                continue

            trigger_time = now_lagos()

            msg = (
                f"🚀 GO TRADE - {pair}\n"
                f"⏰ Triggered: {trigger_time.strftime('%I:%M:%S %p WAT')}\n"
                f"📅 {trigger_time.strftime('%a, %d %b %Y')}\n"
                f"Direction: {direction}\n"
                f"Entry: {entry:.5f}\n"
                f"SL: {sl:.5f}\n"
                f"TP1 (1.5R): {tp1:.5f}\n"
                f"TP2 (2.5R): {tp2:.5f}\n"
                f"Zone: {zone_type} {level:.5f}\n"
                f"Confluence: {confluence} timeframes\n"
                f"Risk: 1% max"
            )

            send_telegram(msg)
            send_voice(f"GO TRADE, {pair.replace('/', ' ')}, {direction}")
            print(f"GO sent {pair} {direction} at {trigger_time}")
            return

def main():
    now = now_lagos()
    print(f"Run started: {now.strftime('%a %d %b %Y %I:%M:%S %p WAT')}")

    # Monday=0 to Friday=4, 8am - 10pm Lagos
    if now.weekday() > 4:
        print("Weekend, skipping")
        return
    if not (8 <= now.hour < 22):
        print("Outside trading hours, skipping")
        return

    for pair in PAIRS:
        try:
            check_pair(pair)
        except Exception as e:
            print(f"Error {pair}: {e}")

    print("Run finished")

if __name__ == "__main__":
    main()
