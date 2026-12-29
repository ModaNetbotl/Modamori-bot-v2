import os
#fix
import io
import requests
import yfinance as yf
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytz
from datetime import datetime, timedelta

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
if not CHAT_ID:
    CHAT_ID = os.environ.get("CHAT_ID")

TIMEZONE = pytz.timezone("Africa/Lagos")
START_HOUR = 8
END_HOUR = 22

PAIRS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "USDCAD=X",
    "NZD/USD": "NZDUSD=X",
    "EUR/GBP": "EURGBP=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "XAU/USD": "GC=F",
}

def send_text(msg):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    try:
        r = requests.post(url, data={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=20)
        print("Telegram text:", r.status_code)
    except Exception as e:
        print("send_text error:", e)

def send_voice_alert(text):
    try:
        from gtts import gTTS
        tts = gTTS(text=text, lang='en', slow=False)
        tts.save("alert.mp3")
        url = "https://api.telegram.org/bot" + TOKEN + "/sendVoice"
        with open("alert.mp3", "rb") as audio:
            requests.post(url, data={"chat_id": CHAT_ID}, files={"voice": audio}, timeout=30)
        os.remove("alert.mp3")
        print("Voice sent:", text)
    except Exception as e:
        print("Voice failed:", e)

def send_photo(buf, caption):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendPhoto"
    try:
        r = requests.post(url, data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"}, files={"photo": ("chart.png", buf, "image/png")}, timeout=30)
        print("Telegram photo:", r.status_code)
        if r.status_code != 200:
            send_text(caption)
    except Exception as e:
        print("send_photo error:", e)
        send_text(caption)

def get_data(symbol, interval, period):
    try:
        df = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
        return df
    except Exception as e:
        print("Data error", symbol, interval, e)
        return None

def get_sr_levels(df, lookback=60):
    if df is None or len(df) < lookback:
        return []
    d = df.tail(lookback)
    levels = []
    n = len(d)
    for i in range(2, n - 2):
        low = float(d["Low"].iloc[i])
        high = float(d["High"].iloc[i])
        l1 = float(d["Low"].iloc[i - 1])
        l2 = float(d["Low"].iloc[i - 2])
        l3 = float(d["Low"].iloc[i + 1])
        l4 = float(d["Low"].iloc[i + 2])
        h1 = float(d["High"].iloc[i - 1])
        h2 = float(d["High"].iloc[i - 2])
        h3 = float(d["High"].iloc[i + 1])
        h4 = float(d["High"].iloc[i + 2])
        is_low = low < min(l1, l2, l3, l4)
        is_high = high > max(h1, h2, h3, h4)
        if is_low:
            levels.append((low, "SUPPORT"))
        if is_high:
            levels.append((high, "RESISTANCE"))
    return levels

def find_confluence(all_levels, tol_pct=0.15):
    zones = []
    used = set()
    for i in range(len(all_levels)):
        if i in used:
            continue
        p1 = all_levels[i][0]
        t1 = all_levels[i][1]
        tf1 = all_levels[i][2]
        group = [all_levels[i]]
        for j in range(len(all_levels)):
            if j <= i or j in used:
                continue
            p2 = all_levels[j][0]
            t2 = all_levels[j][1]
            tf2 = all_levels[j][2]
            if tf2 == tf1 or t2 != t1:
                continue
            diff = abs(p2 - p1) / p1 * 100
            if diff <= tol_pct:
                group.append(all_levels[j])
                used.add(j)
        if len(group) >= 2:
            prices = [g[0] for g in group]
            zone_lo = min(prices)
            zone_hi = max(prices)
            tfs = []
            for g in group:
                if g[2] not in tfs:
                    tfs.append(g[2])
            tfs_txt = "+".join(tfs)
            zones.append((zone_lo, zone_hi, t1, tfs_txt, len(group)))
            used.add(i)
    return zones

def candle_parts(row):
    o = float(row["Open"])
    c = float(row["Close"])
    h = float(row["High"])
    l = float(row["Low"])
    body = abs(c - o)
    rng = h - l
    return o, c, h, l, body, rng

def detect_candle_confirmation(df, direction):
    if df is None or len(df) < 5:
        return None
    o5, c5, h5, l5, b5, r5 = candle_parts(df.iloc[-5])
    o4, c4, h4, l4, b4, r4 = candle_parts(df.iloc[-4])
    o3, c3, h3, l3, b3, r3 = candle_parts(df.iloc[-3])
    o2, c2, h2, l2, b2, r2 = candle_parts(df.iloc[-2])
    o1, c1, h1, l1, b1, r1 = candle_parts(df.iloc[-1])
    if direction == "BUY":
        if c4 < o4 and r3 > 0 and b3 <= r3 * 0.10 and c2 > o2 and c1 > o1:
            return "Morning Star Doji"
        if c3 < o3 and r2 > 0 and b2 <= r2 * 0.10 and c1 > o1 and c1 > (o3 + c3) / 2:
            return "Morning Star Doji"
        if c4 < o4 and b3 < b4 and b2 < b4 and c1 > o1 and c1 > max(o3, c3, o2, c2) and b1 > b3 and b1 > b2:
            return "Bullish Engulfing after Base"
        if c2 < o2 and c1 > o1 and o1 <= c2 and c1 >= o2:
            return "Bullish Engulfing"
    else:
        if c4 > o4 and r3 > 0 and b3 <= r3 * 0.10 and c2 < o2 and c1 < o1:
            return "Evening Star Doji"
        if c3 > o3 and r2 > 0 and b2 <= r2 * 0.10 and c1 < o1 and c1 < (o3 + c3) / 2:
            return "Evening Star Doji"
        if c4 > o4 and b3 < b4 and b2 < b4 and c1 < o1 and c1 < min(o3, c3, o2, c2) and b1 > b3 and b1 > b2:
            return "Bearish Engulfing after Base"
        if c2 > o2 and c1 < o1 and o1 >= c2 and c1 <= o2:
            return "Bearish Engulfing"
    return None

def detect_recent_confirmation(df, direction, max_age=2):
    if df is None or len(df) < 8:
        return None
    for age in range(0, max_age + 1):
        if age == 0:
            part = df
        else:
            part = df.iloc[:-age]
        pattern = detect_candle_confirmation(part, direction)
        if pattern:
            print("Pattern found", pattern, "age", age, "minutes")
            return pattern
    return None

def make_chart(df, pair, zone_text, price, zone_lo, zone_hi):
    d = df.tail(60).copy()
    buf = io.BytesIO()
    try:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.set_facecolor("#111111")
        fig.patch.set_facecolor("#111111")
        for idx, row in d.iterrows():
            o = float(row["Open"])
            c = float(row["Close"])
            h = float(row["High"])
            l = float(row["Low"])
            color = "#26a69a" if c >= o else "#ef5350"
            ax.plot([idx, idx], [l, h], color=color, linewidth=1)
            ax.plot([idx, idx], [o, c], color=color, linewidth=4)
        ax.axhline(zone_lo, color="#FFD700", linestyle="--", linewidth=1.5)
        ax.axhline(zone_hi, color="#FFD700", linestyle="--", linewidth=1.5)
        ax.axhline(price, color="#00BFFF", linestyle=":", linewidth=1)
        ax.set_title(pair + " M15 - " + zone_text, color="white", fontsize=12)
        ax.tick_params(colors="white", labelsize=8)
        ax.grid(True, alpha=0.2)
        fig.autofmt_xdate()
        plt.tight_layout()
        plt.savefig(buf, format="png", dpi=120, facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
    except Exception as e:
        print("chart error:", e)
        return None
    return buf

def main():
    now = datetime.now(TIMEZONE)
    print("Run at", now)
    print("TOKEN:", bool(TOKEN))
    print("CHAT_ID:", bool(CHAT_ID))
    if now.weekday() >= 5:
        print("Weekend - skip")
        return
    if now.hour < START_HOUR:
        print("Too early - skip")
        return
    if now.hour >= END_HOUR:
        print("Too late - skip")
        return
    is_quarter_hour = (now.minute % 15) < 5
    print("is_quarter_hour:", is_quarter_hour)
    for pair, symbol in PAIRS.items():
        try:
            print("Analysing", pair)
            df_m30 = get_data(symbol, "30m", "60d")
            df_m15 = get_data(symbol, "15m", "60d")
            df_m5 = get_data(symbol, "5m", "5d")
            df_m1 = get_data(symbol, "1m", "1d")
            if df_m15 is None or len(df_m15) < 50:
                print(pair, "no M15")
                continue
            if df_m5 is None or len(df_m5) < 10:
                print(pair, "no M5")
                continue
            price = float(df_m15["Close"].iloc[-1])
            all_levels = []
            for df, tf in [(df_m30, "M30"), (df_m15, "M15"), (df_m5, "M5"), (df_m1, "M1")]:
                if df is None:
                    continue
                for lvl, typ in get_sr_levels(df, 60):
                    all_levels.append((lvl, typ, tf))
            zones = find_confluence(all_levels, tol_pct=0.15)
            if not zones:
                print(pair, "no confluence")
                continue
            nearest = None
            nearest_dist = 999999
            zone_text = ""
            for z in zones:
                zone_lo, zone_hi, typ, tfs, count = z
                mid = (zone_lo + zone_hi) / 2
                dist = abs(price - mid) / price * 100
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest = z
                    zone_text = typ + " " + f"{zone_lo:.5f}" + " - " + f"{zone_hi:.5f}" + " [" + tfs + " x" + str(count) + "]"
            print(pair, "price", f"{price:.5f}", "nearest", zone_text, "dist", f"{nearest_dist:.3f}%")
            if nearest_dist > 0.20:
                print(pair, "too far")
                continue
            zone_lo = nearest[0]
            zone_hi = nearest[1]
            zone_type = nearest[2]
            sweep = False
            sweep_dir = ""
            for k in range(1, 4):
                candle = df_m5.iloc[-k]
                clow = float(candle["Low"])
                chigh = float(candle["High"])
                cclose = float(candle["Close"])
                if zone_type == "SUPPORT":
                    if clow < zone_lo and cclose > zone_lo:
                        sweep = True
                        sweep_dir = "BUY SWEEP"
                        break
                else:
                    if chigh > zone_hi and cclose < zone_hi:
                        sweep = True
                        sweep_dir = "SELL SWEEP"
                        break
            if not sweep:
                inside_zone = zone_lo <= price <= zone_hi
                moving_towards = False
                if df_m1 is not None and len(df_m1) >= 6:
                    price_5m_ago = float(df_m1["Close"].iloc[-6])
                    if zone_type == "SUPPORT" and price > zone_hi and price < price_5m_ago:
                        moving_towards = True
                    if zone_type == "RESISTANCE" and price < zone_lo and price > price_5m_ago:
                        moving_towards = True
                print(pair, "no sweep, dist", f"{nearest_dist:.3f}%", "inside", inside_zone, "moving_towards", moving_towards)
                if nearest_dist <= 0.05 and (moving_towards or inside_zone) and is_quarter_hour:
                    dir_txt = "Watch for BUY 🟢" if zone_type == "SUPPORT" else "Watch for SELL 🔴"
                    where_txt = "Price is INSIDE the zone." if inside_zone else "Price is moving towards the zone."
                    msg = "👀 <b>APPROACHING - " + pair + "</b>\n\n" + dir_txt + "\nPrice: " + f"{price:.5f}\nZone: " + zone_text + "\nDistance: " + f"{nearest_dist:.3f}%\n" + where_txt + "\n\n<b>DO NOT ENTER.</b> Open this pair, set $1 and 5 minutes, wait for SWEEP."
                    send_text(msg)
                    print(pair, "APPROACHING sent")
                continue
            confirm_dir = "BUY" if "BUY" in sweep_dir else "SELL"
            candle_pattern = detect_recent_confirmation(df_m1, confirm_dir, max_age=2)
            confirmed = candle_pattern is not None
            print(pair, "sweep", sweep, "M1 candle", candle_pattern)
            if confirmed:
                trigger_time = datetime.now(TIMEZONE)
                expiry_time = trigger_time + timedelta(minutes=5)
                time_txt = trigger_time.strftime("%I:%M:%S %p WAT - %a, %d %b %Y")
                expiry_txt = expiry_time.strftime("%I:%M %p")
                need_txt = "ABOVE" if confirm_dir == "BUY" else "BELOW"
                arrow = "🟢" if confirm_dir == "BUY" else "🔴"
                msg = "🚀 <b>GO TRADE - " + pair + " " + confirm_dir + " " + arrow + "</b>\n⏰ <b>Triggered: " + time_txt + "</b>\n\nEntry: NOW, skip if more than 1 minute late\nExpiry: 5 minutes, approx " + expiry_txt + " if you enter now\nStake: $1\nPayout: 75%, profit $0.75 if win\n\nPrice: " + f"{price:.5f}\nZone: " + zone_text + "\nSweep: YES ✅\nCandle M1: " + candle_pattern + " ✅\n\nYou need price " + need_txt + " your entry price at expiry.\nStop for today after 2 losses."
                buf = make_chart(df_m15, pair, zone_text, price, zone_lo, zone_hi)
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
                send_voice_alert(f"GO TRADE, {pair}, {confirm_dir}")
                print(pair, "GO")
            else:
                if not is_quarter_hour:
                    print(pair, "SWEEP repeat - skip, not quarter hour")
                    continue
                msg = "⚡ <b>SWEEP ALERT - " + pair + "</b>\n\nDirection: " + sweep_dir + "\nPrice: " + f"{price:.5f}\nZone: " + zone_text + "\n\nWaiting for M1 confirmation candle..."
                send_text(msg)
                print(pair, "SWEEP")
        except Exception as e:
            print(pair, "error:", e)
            continue
    print("Done.")

if __name__ == "__main__":
    main()
