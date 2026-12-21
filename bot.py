import os
import requests
import yfinance as yf
import pandas as pd
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

# ============ CONFIG ============
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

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

# How close price must be to zone to count as "hit" (in %)
ZONE_TOLERANCE_PCT = 0.12
# Zone width
ZONE_WIDTH_PCT = 0.08

def log(msg):
    print(msg, flush=True)

def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        log(f"TOKEN found: {bool(TOKEN)} CHAT_ID found: {bool(CHAT_ID)} - cannot send")
        return
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}, timeout=15)
        log(f"Telegram send: {r.status_code}")
    except Exception as e:
        log(f"Telegram error: {e}")

def get_data(symbol, interval, period):
    try:
        df = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        # yfinance sometimes returns MultiIndex columns
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
        return df
    except Exception as e:
        log(f"Download error {symbol} {interval}: {e}")
        return None

def find_zones(df, lookback=60):
    """Find Support / Resistance zones from swing highs / lows."""
    if df is None or len(df) < lookback:
        return []
    zones = []
    df2 = df.tail(lookback)
    for i in range(2, len(df2) - 2):
        low = float(df2["Low"].iloc[i])
        high = float(df2["High"].iloc[i])
        # Swing Low = Support
        if low < float(df2["Low"].iloc[i-1]) and low < float(df2["Low"].iloc[i-2]) and low < float(df2["Low"].iloc[i+1]) and low < float(df2["Low"].iloc[i+2]):
            zones.append({"type": "SUPPORT", "price": low, "time": df2.index[i]})
        # Swing High = Resistance
        if high > float(df2
