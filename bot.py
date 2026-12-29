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
