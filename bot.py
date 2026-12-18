import os, io, requests, yfinance as yf, pandas as pd, numpy as np
import mplfinance as mpf
from datetime import datetime, timezone

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

PAIRS = {
    "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
    "USD/CHF": "USDCHF=X", "AUD/USD": "AUDUSD=X", "NZD/USD": "NZDUSD=X",
    "USD/CAD": "USDCAD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
}

def send_text(msg):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"}, timeout=20)

def send_photo(buf, caption):
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    files = {"photo": ("chart.png", buf)}
    requests.post(url, files=files, data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "Markdown"}, timeout=30)

def get_news_warning():
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=15)
        now = datetime.now(timezone.utc)
        warns = []
        for e in r.json():
            if e.get("impact") != "High":
                continue
            try:
                t = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            except:
                continue
            if 0 <= (t - now).total_seconds() <= 7200:
                warns.append(f"{e.get('currency')} {e.get('title')} at {t.strftime('%H:%M UTC')}")
        return warns
    except Exception as ex:
        print("News err:", ex)
        return []

def clean(df):
    if df is None or len(df) < 50:
        return None
    if hasattr(df.columns, "get_level_values"):
        try: df.columns = df.columns.get_level_values(0)
        except: pass
    return df

def find_fvg(df):
    fvgs = []
    for i in range(len(df)-2):
        h1, l1 = float(df["High"].iloc[i]), float(df["Low"].iloc[i])
        h3, l3 = float(df["High"].iloc[i+2]), float(df["Low"].iloc[i+2])
        if l3 > h1:
            fvgs.append(("BULL", h1, l3))
        if h3 < l1:
            fvgs.append(("BEAR", h3, l1))
    return fvgs[-3:] if fvgs else []

def sr_levels(df):
    hi = float(df["High"].tail(50).max())
    lo = float(df["Low"].tail(50).min())
    mid = (hi + lo) / 2
    return hi, mid, lo

def check_sweep(df2m):
    if len(df2m) < 5: return None
    prev_hi = float(df2m["High"].iloc[-3:-1].max())
    prev_lo = float(df2m["Low"].iloc[-3:-1].min())
    last = df2m.iloc[-2]
    if float(last["High"]) > prev_hi and float(last["Close"]) < prev_hi:
        return "BEAR_SWEEP"
    if float(last["Low"]) < prev_lo and float(last["Close"]) > prev_lo:
        return "BULL_SWEEP"
    return None

def m1_confirm(df1m):
    if len(df1m) < 3: return None
    c = df1m.iloc[-2]
    p = df1m.iloc[-3]
    o,h,l,cl = float(c["Open"]), float(c["High"]), float(c["Low"]), float(c["Close"])
    po, pcl = float(p["Open"]), float(p["Close"])
    body = abs(cl-o)
    if pcl < po and cl > o and cl > po and o < pcl: return "BULL"
    if pcl > po and cl < o and cl < po and o > pcl: return "BEAR"
    if body < (h-l)*0.3 and (h-cl) > body*2: return "BEAR"
    if body < (h-l)*0.3 and (cl-l) > body*2: return "BULL"
    return None

def analyze(name, ticker):
    m30 = clean(yf.download(ticker, period="2d", interval="30m", progress=False, auto_adjust=True))
    m15 = clean(yf.download(ticker, period="2d", interval="15m", progress=False, auto_adjust=True))
    m5 = clean(yf.download(ticker, period="1d", interval="5m", progress=False, auto_adjust=True))
    m2 = clean(yf.download(ticker, period="1d", interval="2m", progress=False, auto_adjust=True))
    m1 = clean(yf.download(ticker, period="1d", interval="1m", progress=False, auto_adjust=True))
    if m5 is None or m1 is None: return None

    price = float(m5["Close"].iloc[-1])
    e30 = float(m30["Close"].ewm(span=20).mean().iloc[-1])
    e15 = float(m15["Close"].ewm(span=20).mean().iloc[-1])
    trend = "BULLISH" if price > e30 and price > e15 else "BEARISH" if price < e30 and price < e15 else "MIXED"

    fvgs = find_fvg(m5)
    hi, mid, lo = sr_levels(m30)
    sweep = check_sweep(m2)
    confirm = m1_confirm(m1)

    zones = [hi, mid, lo] + [z[1] for z in fvgs] + [z[2] for z in fvgs]
    dist = min(abs(price - z) / price * 100 for z in zones) if zones else 99

    buf = io.BytesIO()
    mpf.plot(m5.tail(60), type="candle", style="charles", title=f"{name} M5", volume=False,
             savefig=dict(fname=buf, dpi=100, bbox_inches="tight"))
    buf.seek(0)

    if sweep and confirm == "BULL" and trend in ("BULLISH", "MIXED"):
        return ("GO", f"🟢 *GO TRADE - {name} CALL* ⬆️\nPrice: {price:.5f} | Trend: {trend}\nM2 Sweep: BULL SWEEP ✅\nM1 Confirm: Bullish ✅\nZone: FVG / Support\nExpiry: *5 Minutes* | M1 Price Action", buf)
    if sweep and confirm == "BEAR" and trend in ("BEARISH", "MIXED"):
        return ("GO", f"🔴 *GO TRADE - {name} PUT* ⬇️\nPrice: {price:.5f} | Trend: {trend}\nM2 Sweep: BEAR SWEEP ✅\nM1 Confirm: Bearish ✅\nZone: FVG / Resistance\nExpiry: *5 Minutes* | M1 Price Action", buf)
    if sweep:
        return ("SWEEP", f"🟠 *SWEEP ALERT - {name}*\nPrice: {price:.5f} | Trend: {trend}\nM2 Sweep: {sweep}\nWaiting for M1 confirmation...\nDo NOT enter yet.", buf)
    if dist < 0.08:
        return ("READY", f"🟡 *GET READY - {name}*\nPrice: {price:.5f} | Trend: {trend}\nPrice approaching FVG / S/R Zone\nFVGs: {len(fvgs)} | S/R: {hi:.5f} / {mid:.5f} / {lo:.5f}\nWait for Sweep.", buf)
    return None

def main():
    # TIMING: Only 9:00 - 17:00 Nigeria time, Mon-Fri
    # Nigeria = UTC+1, so 9-17 WAT = 8-16 UTC
    now_utc = datetime.now(timezone.utc)
    nigeria_hour = now_utc.hour + 1
    weekday = now_utc.weekday()  # 0=Mon, 6=Sun
    if weekday >= 5:
        print("Weekend - no trading")
        return
    if not (9 <= nigeria_hour < 17):
        print(f"Outside trading hours - Nigeria time {nigeria_hour}:00")
        return

    news = get_news_warning()
    if news:
        send_text("⚠️ *NEWS ALERT - High Impact in next 2h:*\n" + "\n".join(news) + "\nAvoid trading those currencies.")
    for name, ticker in PAIRS.items():
        try:
            res = analyze(name, ticker)
            if res:
                stage, msg, buf = res
                if stage == "GO":
                    send_photo(buf, msg)
                else:
                    send_text(msg)
                print(name, stage)
        except Exception as e:
            print(name, "error:", e)
    print("Done")

if __name__ == "__main__":
    main()
