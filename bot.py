import os
import requests
import yfinance as yf
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
if not CHAT_ID:
    CHAT_ID = os.environ.get("CHAT_ID")

LAGOS = ZoneInfo("Africa/Lagos")
WINDOW_START = 8
WINDOW_END = 22

PAIRS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "USDCAD=X",
    "NZD/USD": "NZDUSD=X",
    "USD/CHF": "USDCHF=X",
    "EUR/GBP": "EURGBP=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "XAU/USD": "GC=F",
}

ZONE_TOL = 0.12
ZONE_WIDTH = 0.08

def log(msg):
    print(msg, flush=True)

def send_text(message):
    if not TOKEN or not CHAT_ID:
        log("No token/chat - cannot send")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}, timeout=15)
        log("Telegram text send: " + str(r.status_code))
    except Exception as e:
        log("Telegram text error: " + str(e))

def make_chart(pair_name, df15, zlo, zhi, zt, sprice):
    try:
        df = df15.tail(60).copy()
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.set_facecolor("#111111")
        fig.patch.set_facecolor("#111111")
        # Candles
        for idx, row in df.iterrows():
            o = float(row["Open"])
            c = float(row["Close"])
            h = float(row["High"])
            l = float(row["Low"])
            color = "#26a69a" if c >= o else "#ef5350"
            ax.plot([idx, idx], [l, h], color=color, linewidth=1)
            ax.plot([idx, idx], [o, c], color=color, linewidth=4)
        # Zone lines - 2 lines only
        ax.axhline(zlo, color="#FFD700", linestyle="--", linewidth=1.5, label="Zone Low")
        ax.axhline(zhi, color="#FFD700", linestyle="--", linewidth=1.5, label="Zone High")
        # Sweep marker
        if sprice:
            ax.axhline(sprice, color="#00BFFF", linestyle=":", linewidth=1, label="Sweep")
        ax.set_title(pair_name + " M15 - " + zt + " Zone", color="white", fontsize=12)
        ax.tick_params(colors="white", labelsize=8)
        ax.legend(loc="upper left", fontsize=8)
        ax.grid(True, alpha=0.2)
        fig.autofmt_xdate()
        path = "/tmp/chart_" + pair_name.replace("/", "_") + ".png"
        plt.tight_layout()
        plt.savefig(path, dpi=120, facecolor=fig.get_facecolor())
        plt.close(fig)
        return path
    except Exception as e:
        log("Chart error: " + str(e))
        return None

def send_with_chart(message, pair_name, df15, zlo, zhi, zt, sprice):
    # Safety net: if chart fails, send text only
    path = make_chart(pair_name, df15, zlo, zhi, zt, sprice)
    if not path:
        send_text(message)
        return
    if not TOKEN or not CHAT_ID:
        log("No token/chat - cannot send")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendPhoto"
    try:
        with open(path, "rb") as f:
            files = {"photo": f}
            data = {"chat_id": CHAT_ID, "caption": message, "parse_mode": "HTML"}
            r = requests.post(url, files=files, data=data, timeout=30)
            log("Telegram photo send: " + str(r.status_code))
            if r.status_code != 200:
                log("Photo failed, sending text fallback")
                send_text(message)
    except Exception as e:
        log("Photo error: " + str(e))
        send_text(message)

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
        log("Download error " + symbol + ": " + str(e))
        return None

def find_zones(df):
    zones = []
    if df is None or len(df) < 60:
        return zones
    df2 = df.tail(60)
    n = len(df2)
    for i in range(2, n - 2):
        low = float(df2["Low"].iloc[i])
        high = float(df2["High"].iloc[i])
        l1 = float(df2["Low"].iloc[i-1])
        l2 = float(df2["Low"].iloc[i-2])
        l3 = float(df2["Low"].iloc[i+1])
        l4 = float(df2["Low"].iloc[i+2])
        h1 = float(df2["High"].iloc[i-1])
        h2 = float(df2["High"].iloc[i-2])
        h3 = float(df2["High"].iloc[i+1])
        h4 = float(df2["High"].iloc[i+2])
        is_low = low < l1 and low < l2
        is_low2 = low < l3 and low < l4
        is_high = high > h1 and high >
