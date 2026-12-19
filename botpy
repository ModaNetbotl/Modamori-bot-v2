import os
import io
import time
import requests
import yfinance as yf
import pandas as pd
import numpy as np
import mplfinance as mpf
from datetime import datetime
import pytz

TOKEN = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TOKEN") or os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOTTOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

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

def get_sr_levels(df, lookback=50):
    if df is None or len(df) < lookback:
        return []
    d = df.tail(lookback)
    low = float(d["Low"].min())
    high = float(d["High"].max())
    return [(low, "SUPPORT"), (high, "RESISTANCE")]

def find_confluence(all_levels, tol_pct=0.15):
    zones = []
    used = set()
    for i, (p1, t1, tf1) in enumerate(all_levels):
        if i in used:
            continue
        group = [(p1, t1, tf1)]
        for j, (p2, t2, tf2) in enumerate(all_levels):
            if j <= i or j in used:
                continue
            if tf2 == tf1:
                continue
            if abs(p2 - p1) / p1 * 100 <= tol_pct and t2 == t1:
                group.append((p2, t2, tf2))
                used.add(j)
        if len(group) >= 2:
            prices = [x[0] for x in group]
            zone_lo = min(prices)
            zone_hi = max(prices)
            tfs = "+".join(sorted(set(x[2] for x in group), key=lambda x: ["M30","M15","M5","M2","M1"].index(x) if x in ["M30","M15","M5","M2","M1"] else 99))
            zones.append((zone_lo, zone_hi, group[0][1], tfs, len(group)))
            used.add(i)
    return zones

def make_chart(df, pair, zone_text, price, zone_lo, zone_hi, sweep_dir, sweep_time):
    d = df.tail(30).copy()
    buf = io.BytesIO()
    try:
        hlines = [zone_lo, zone_hi, price]
        colors = ["#FFC300", "#FFC300", "black"]
        styles = ["-", "-", ":"]
        title = f"{pair} M15 - {sweep_dir} - Sweep @ {sweep_time} - Price {price:.5f}"
        mpf.plot(d, type="candle", style="charles",
                 title=title,
                 ylabel="Price",
                 hlines=dict(hlines=hlines, colors=colors, linestyle=styles, linewidths=[2, 2, 1]),
                 vlines=dict(vlines=[d.index[-1]], colors=["white"], linewidths=[2], linestyle="--"),
                 savefig=dict(fname=buf, dpi=120, bbox_inches="tight"))
        buf.seek(0)
    except Exception as e:
        print("chart error", e)
        return None
    return buf

def main():
    tz = pytz.timezone("Africa/Lagos")
    now = datetime.now(tz)
    print(f"Run at {now} - S/R Confluence M30/M15/M5/M2/M1, M15 chart, 2 zone lines only")
    print(f"TOKEN found: {bool(TOKEN)} CHAT_ID found: {bool(CHAT_ID)}")

    if now.hour < START_HOUR or now.hour >= END_HOUR:
        print(f"Outside notification window ({START_HOUR}:00-{END_HOUR}:00 Lagos). Skipping - no Telegram message sent.")
        return

    for pair, symbol in PAIRS.items():
        try:
            df_m30 = get_data(symbol, "30m", "60d")
            df_m15 = get_data(symbol, "15m", "60d")
            df_m5 = get_data(symbol, "5m", "60d")
            df_m2 = get_data(symbol, "2m", "60d")
            df_m1 = get_data(symbol, "1m", "7d")
            if df_m15 is None or len(df_m15) < 50:
                print(f"{pair} no M15 data")
                continue
            price = float(df_m15["Close"].iloc[-1])

            all_levels = []
            for df, tf in [(df_m30, "M30"), (df_m15, "M15"), (df_m5, "M5"), (df_m2, "M2"), (df_m1, "M1")]:
                if df is None:
                    continue
                for lvl, typ in get_sr_levels(df, 50):
                    all_levels.append((lvl, typ, tf))

            zones = find_confluence(all_levels, tol_pct=0.15)
            if not zones:
                print(f"{pair} no confluence zone")
                continue

            nearest = None
            nearest_dist = 999999
            zone_text = ""
            for zone_lo, zone_hi, typ, tfs, count in zones:
                mid = (zone_lo + zone_hi) / 2
                dist = abs(price - mid) / price * 100
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest = (zone_lo, zone_hi, typ, tfs, count)
                    zone_text = f"{typ} {zone_lo:.5f} - {zone_hi:.5f} [{tfs} x{count}]"

            print(f"{pair} price={price:.5f} nearest={zone_text} dist={nearest_dist:.3f}%")
            if nearest_dist > 0.20:
                print(f"{pair} too far, skip")
                continue

            zone_lo, zone_hi, zone_type, zone_tfs, zone_count = nearest
            sweep = False
            sweep_dir = ""
            last = df_m15.iloc[-1]
            sweep_time = df_m15.index[-1].strftime("%H:%M")
            sweep_price = float(last["Low"]) if zone_type == "SUPPORT" else float(last["High"])
            if zone_type == "SUPPORT":
                if float(last["Low"]) < zone_lo and float(last["Close"]) > zone_lo:
                    sweep = True
                    sweep_dir = "BUY SWEEP"
            else:
                if float(last["High"]) > zone_hi and float(last["Close"]) < zone_hi:
                    sweep = True
                    sweep_dir = "SELL SWEEP"

            if not sweep:
                print(f"{pair} zone hit but NO sweep - skip, no message")
                continue

            confirmed = False
            confirm_dir = ""
            if df_m1 is not None and len(df_m1) >= 3:
                c1 = float(df_m1["Close"].iloc[-1])
                c3 = float(df_m1["Close"].iloc[-3])
                if "BUY" in sweep_dir and c1 > c3:
                    confirmed = True
                    confirm_dir = "BUY"
                if "SELL" in sweep_dir and c1 < c3:
                    confirmed = True
                    confirm_dir = "SELL"

            buf = make_chart(df_m15, pair, zone_text, price, zone_lo, zone_hi, sweep_dir, sweep_time)

            if confirmed:
                if confirm_dir == "BUY":
                    msg = f"🚀 <b>GO TRADE - {pair}</b>\n\nDirection: <b>BUY 🟢</b>\nPrice: {price:.5f}\nZone: {zone_text}\nSweep: YES ✅ @ {sweep_time} - Swept to {sweep_price:.5f}\nM1 Confirmation: YES ✅\n\nSL: Below sweep low\nTP: Next Resistance"
                else:
                    msg = f"🚀 <b>GO TRADE - {pair}</b>\n\nDirection: <b>SELL 🔴</b>\nPrice: {price:.5f}\nZone: {zone_text}\nSweep: YES ✅ @ {sweep_time} - Swept to {sweep_price:.5f}\nM1 Confirmation: YES ✅\n\nSL: Above sweep high\nTP: Next Support"
                print(f"{pair} GO - {confirm_dir}")
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
            else:
                if "BUY" in sweep_dir:
                    dir_txt = "Watch for BUY 🟢"
                else:
                    dir_txt = "Watch for SELL 🔴"
                msg = f"🟡 <b>GET READY - {pair}</b>\n\n{dir_txt}\nPrice: {price:.5f}\nZone: {zone_text}\nDistance: {nearest_dist:.3f}%\n\nLiquidity Sweep: YES ✅ @ {sweep_time} - Swept to {sweep_price:.5f}\nM1 Confirmation: Waiting...\nConfluence: {zone_tfs}\n\nSweep just happened - start watching for manual execution..."
                print(f"{pair} GET READY - Sweep YES @ {sweep_time}, waiting M1")
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
        except Exception as e:
            print(f"{pair} error: {e}")
            continue
    print("Done")

# === AUTO-RUN LOOP: Every 15 mins, Mon-Fri only ===
if __name__ == "__main__":
    tz = pytz.timezone("Africa/Lagos")
    print("Bot started - Auto mode: every 15 mins, Mon-Fri, 08:00-22:00 Lagos")
    while True:
        try:
            now = datetime.now(tz)
            # Monday=0 ... Friday=4, Saturday=5, Sunday=6
            if now.weekday() <= 4:
                main()
            else:
                print(f"{now} - Weekend, sleeping... Market closed")
            print("Sleeping 15 mins...")
            time.sleep(900)  # 15 minutes = 900 seconds
        except Exception as e:
            print(f"Loop error: {e} - retrying in 60s")
            time.sleep(60)
