import os
import io
import requests
import yfinance as yf
import pandas as pd
import numpy as np
import mplfinance as mpf
from datetime import datetime
import pytz

TOKEN = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TOKEN") or os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOTTOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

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
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        requests.post(url, data={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=20)
    except Exception as e:
        print("send_text error", e)

def send_photo(buf, caption):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    try:
        requests.post(url, data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"}, files={"photo": ("chart.png", buf, "image/png")}, timeout=30)
    except Exception as e:
        print("send_photo error", e)

def get_data(symbol, interval, period):
    df = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=False)
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna()
    return df

def find_fvg(df):
    fvgs = []
    for i in range(1, len(df)-1):
        if df["Low"].iloc[i+1] > df["High"].iloc[i-1]:
            fvgs.append((float(df["High"].iloc[i-1]), float(df["Low"].iloc[i+1]), "BULL"))
        if df["High"].iloc[i+1] < df["Low"].iloc[i-1]:
            fvgs.append((float(df["Low"].iloc[i-1]), float(df["High"].iloc[i+1]), "BEAR"))
    return fvgs[-3:] if fvgs else []

def find_sr(df):
    high = float(df["High"].tail(50).max())
    low = float(df["Low"].tail(50).min())
    return low, high

def make_chart(df, pair, zone_text):
    d = df.tail(60).copy()
    buf = io.BytesIO()
    try:
        mpf.plot(d, type="candle", style="charles", title=f"{pair} M15 - {zone_text}", ylabel="Price", savefig=dict(fname=buf, dpi=100, bbox_inches="tight"))
        buf.seek(0)
    except Exception as e:
        print("chart error", e)
        return None
    return buf

def main():
    tz = pytz.timezone("Africa/Lagos")
    now = datetime.now(tz)
    print(f"Run at {now} - READY will also send chart")
    print(f"TOKEN found: {bool(TOKEN)} CHAT_ID found: {bool(CHAT_ID)}")

    for pair, symbol in PAIRS.items():
        try:
            df15 = get_data(symbol, "15m", "5d")
            if df15 is None or len(df15) < 50:
                print(f"{pair} no M15 data")
                continue
            price = float(df15["Close"].iloc[-1])
            fvgs = find_fvg(df15)
            sup, res = find_sr(df15)
            nearest = None
            nearest_dist = 999999
            zone_text = ""
            for lo, hi, direction in fvgs:
                mid = (lo + hi) / 2
                dist = abs(price - mid) / price * 100
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest = (lo, hi, direction)
                    zone_text = f"FVG {direction} {lo:.5f} - {hi:.5f}"
            for level, name in [(sup, "SUPPORT"), (res, "RESISTANCE")]:
                dist = abs(price - level) / price * 100
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest = (level, level, name)
                    zone_text = f"{name} {level:.5f}"
            print(f"{pair} price={price:.5f} nearest={zone_text} dist={nearest_dist:.3f}%")
            if nearest_dist > 0.30:
                print(f"{pair} too far, skip")
                continue
            sweep = False
            sweep_dir = ""
            if nearest:
                lo, hi, direction = nearest
                last = df15.iloc[-1]
                if float(last["Low"]) < lo and float(last["Close"]) > lo:
                    sweep = True
                    sweep_dir = "BUY SWEEP"
                if float(last["High"]) > hi and float(last["Close"]) < hi:
                    sweep = True
                    sweep_dir = "SELL SWEEP"
            confirmed = False
            confirm_dir = ""
            if sweep:
                df1 = get_data(symbol, "1m", "1d")
                if df1 is not None and len(df1) >= 3:
                    c1 = float(df1["Close"].iloc[-1])
                    c3 = float(df1["Close"].iloc[-3])
                    if "BUY" in sweep_dir and c1 > c3:
                        confirmed = True
                        confirm_dir = "BUY"
                    if "SELL" in sweep_dir and c1 < c3:
                        confirmed = True
                        confirm_dir = "SELL"
            buf = make_chart(df15, pair, zone_text)
            if sweep and confirmed:
                stage = "GO"
                if confirm_dir == "BUY":
                    msg = f"🚀 <b>GO TRADE - {pair}</b>\n\nDirection: <b>BUY 🟢</b>\nPrice: {price:.5f}\nZone: {zone_text}\nSweep: YES ✅\nM1 Confirmation: YES ✅\n\nSL: Below sweep low\nTP: Next FVG / Resistance"
                else:
                    msg = f"🚀 <b>GO TRADE - {pair}</b>\n\nDirection: <b>SELL 🔴</b>\nPrice: {price:.5f}\nZone: {zone_text}\nSweep: YES ✅\nM1 Confirmation: YES ✅\n\nSL: Above sweep high\nTP: Next FVG / Support"
            elif sweep:
                stage = "SWEEP"
                msg = f"⚡ <b>SWEEP ALERT - {pair}</b>\n\nDirection: {sweep_dir}\nPrice: {price:.5f}\nZone: {zone_text}\n\nWaiting for M1 confirmation..."
            else:
                stage = "READY"
                if "SUPPORT" in zone_text or "BULL" in zone_text:
                    dir_txt = "Watch for BUY 🟢"
                elif "RESISTANCE" in zone_text or "BEAR" in zone_text:
                    dir_txt = "Watch for SELL 🔴"
                else:
                    dir_txt = "Watch price"
                msg = f"🟡 <b>GET READY - {pair}</b>\n\n{dir_txt}\nPrice: {price:.5f}\nZone: {zone_text}\nDistance: {nearest_dist:.3f}%\n\nWaiting for Sweep + M1 confirmation..."
            print(f"{pair} {stage}")
            if stage in ("GO", "READY"):
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
            else:
                send_text(msg)
        except Exception as e:
            print(f"{pair} error: {e}")
            continue
    print("Done")

if __name__ == "__main__":
    main()
