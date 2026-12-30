import io
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import pandas as pd
import yfinance as yf

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:
    from gtts import gTTS
except ImportError:
    gTTS = None

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

TZ = ZoneInfo("Africa/Lagos")
STATE_FILE = "bot_state.json"

SYMBOLS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "USDCAD=X",
    "USD/CHF": "USDCHF=X",
    "NZD/USD": "NZDUSD=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "XAU/USD": "GC=F",
    "BTC/USD": "BTC-USD",
    "ETH/USD": "ETH-USD",
}

def now_lagos():
    return datetime.now(TZ)

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

def send_telegram(msg):
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": msg},
            timeout=20,
        )
        print("Telegram message response:", r.status_code, r.text[:300])
    except Exception as e:
        print("Telegram error:", e)

def send_voice(text):
    if gTTS is None:
        print("gTTS not installed, voice skipped")
        return
    try:
        clean = re.sub(r"[^A-Za-z0-9 /:.\-]", " ", text)
        clean = re.sub(r"\s+", " ", clean).strip()[:300]
        buf = io.BytesIO()
        gTTS(text=clean, lang="en").write_to_fp(buf)
        buf.seek(0)
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendVoice",
            data={"chat_id": CHAT_ID},
            files={"voice": ("voice.mp3", buf, "audio/mpeg")},
            timeout=30,
        )
        print("Telegram voice response:", r.status_code, r.text[:300])
    except Exception as e:
        print("Voice error:", e)

def send_chart(symbol, df, zone_lo, zone_hi, caption, voice_text=None):
    try:
        d = df.tail(60).copy()
        fig, ax = plt.subplots(figsize=(10, 5))

        for i, (t, row) in enumerate(d.iterrows()):
            color = "green" if row["Close"] >= row["Open"] else "red"
            ax.plot([i, i], [row["Low"], row["High"]], color=color, linewidth=1)
            ax.plot([i, i], [row["Open"], row["Close"]], color=color, linewidth=4)

        ax.axhspan(zone_lo, zone_hi, color="orange", alpha=0.25)
        ax.axhline(zone_lo, color="orange", linestyle="--", linewidth=1)
        ax.axhline(zone_hi, color="orange", linestyle="--", linewidth=1)
        ax.set_title(f"{symbol} M1  {now_lagos().strftime('%H:%M')}")
        ax.grid(alpha=0.2)
        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format="png", dpi=120)
        plt.close(fig)
        buf.seek(0)

        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto",
            data={"chat_id": CHAT_ID, "caption": caption[:1024]},
            files={"photo": ("chart.png", buf, "image/png")},
            timeout=30,
        )
        print("Telegram photo response:", r.status_code, r.text[:300])
    except Exception as e:
        print("Chart error:", e)
        send_telegram(caption)

    if voice_text:
        send_voice(voice_text)

def fetch(ticker, period, interval):
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        progress=False,
        auto_adjust=False,
        threads=False,
    )
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(TZ)
    return df

def atr(df, period=14):
    high_low = df["High"] - df["Low"]
    high_close = (df["High"] - df["Close"].shift()).abs()
    low_close = (df["Low"] - df["Close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return float(tr.tail(period).mean())

def find_z
