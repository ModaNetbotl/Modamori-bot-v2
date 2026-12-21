import os
import requests
import yfinance as yf
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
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

ZONE_TOL = 0.12
ZONE_WIDTH = 0.08

def log(msg):
    print(msg, flush=True)

def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        log("No token/chat - cannot send")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}, timeout=15)
        log("Telegram send: " + str(r.status_code))
    except Exception as e:
        log("Telegram error: " + str(e))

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
        is_high = high > h1 and high > h2
        is_high2 = high > h3 and high > h4
        if is_low and is_low2:
            zones.append({"type": "SUPPORT", "price": low})
        if is_high and is_high2:
            zones.append({"type": "RESISTANCE", "price": high})
    return zones

def build_zones(symbol):
    all_z = []
    jobs = [("1d", "3mo"), ("1h", "1mo"), ("15m", "5d")]
    for interval, period in jobs:
        df = get_data(symbol, interval, period)
        zs = find_zones(df)
        for z in zs:
            all_z.append(z)
    if not all_z:
        return []
    conf = []
    used = [False] * len(all_z)
    for i in range(len(all_z)):
        if used[i]:
            continue
        group = [all_z[i]]
        used[i] = True
        for j in range(i+1, len(all_z)):
            if used[j]:
                continue
            p1 = all_z[i]["price"]
            p2 = all_z[j]["price"]
            diff = abs(p1 - p2) / p1 * 100
            if diff < 0.15:
                group.append(all_z[j])
                used[j] = True
        if len(group) >= 2:
            total = 0
            for g in group:
                total = total + g["price"]
            avg = total / len(group)
            types = [g["type"] for g in group]
            ztype = max(set(types), key=types.count)
            conf.append({"type": ztype, "price": avg, "touches": len(group)})
    conf = sorted(conf, key=lambda x: x["price"])
    out = []
    for z in conf:
        if not out:
            out.append(z)
        else:
            last_p = out[-1]["price"]
            d = abs(z["price"] - last_p) / z["price"] * 100
            if d > 0.12:
                out.append(z)
    return out

def check_m1(symbol, zone_type):
    df = get_data(symbol, "1m", "1d")
    if df is None or len(df) < 3:
        return False, "No M1 data"
    last = df.iloc[-1]
    o = float(last["Open"])
    c = float(last["Close"])
    if zone_type == "SUPPORT":
        if c > o:
            return True, "M1 bullish close"
        return False, "M1 not bullish yet"
    else:
        if c < o:
            return True, "M1 bearish close"
        return False, "M1 not bearish yet"

def check_pair(pair_name, symbol):
    df15 = get_data(symbol, "15m", "5d")
    if df15 is None or df15.empty:
        log(pair_name + " no M15 data - skip")
        return
    price = float(df15["Close"].iloc[-1])
    zones = build_zones(symbol)
    if not zones:
        log(pair_name + " no confluence zone - skip")
        return
    nearest = min(zones, key=lambda z: abs(z["price"] - price))
    zp = nearest["price"]
    zt = nearest["type"]
    zlo = zp * (1 - ZONE_WIDTH / 100)
    zhi = zp * (1 + ZONE_WIDTH / 100)
    dist = abs(price - zp) / price * 100
    log(pair_name + " price=" + str(round(price, 5)))
    log(pair_name + " nearest=" + zt + " " + str(round(zlo, 5)) + " - " + str(round(zhi, 5)) + " dist=" + str(round(dist, 3)) + "%")
    if dist > ZONE_TOL:
        log(pair_name + " too far, skip")
        return
    sweep = False
    sdir = ""
    stime = ""
    sprice = price
    for i in range(1, 4):
        if len(df15) < i:
            break
        candle = df15.iloc[-i]
        clow = float(candle["Low"])
        chigh = float(candle["High"])
        cclose = float(candle["Close"])
        if zt == "SUPPORT":
            if clow < zlo and cclose > zlo:
                sweep = True
                sdir = "BUY SWEEP"
                stime = str(df15.index[-i])
                sprice = clow
                break
        else:
            if chigh > zhi and cclose < zhi:
                sweep = True
                sdir = "SELL SWEEP"
                stime = str(df15.index[-i])
                sprice = chigh
                break
    if not sweep:
        log(pair_name + " zone hit but NO sweep - skip")
        return
    log(pair_name + " SWEEP FOUND: " + sdir)
    ok, cmsg = check_m1(symbol, zt)
    log(pair_name + " M1: " + cmsg)
    if not ok:
        msg = "⚠️ <b>GET READY - " + pair_name + "</b>\n\n"
        msg = msg + "Zone: " + zt + " " + str(round(zlo, 5)) + " - " + str(round(zhi, 5)) + "\n"
        msg = msg + "Price: " + str(round(price, 5)) + "\n"
        msg = msg + "Sweep: " + sdir + "\n"
        msg = msg + "M1: " + cmsg + "\n\n"
        msg = msg + "Waiting for M1 confirmation."
        send_telegram(msg)
        return
    direction = "BUY"
    if zt != "SUPPORT":
        direction = "SELL"
    if direction == "BUY":
        sl = zlo * 0.999
        tp1 = price + (price - sl) * 1.5
        tp2 = price + (price - sl) * 2.5
    else:
        sl = zhi * 1.001
        tp1 = price - (sl - price) * 1.5
        tp2 = price - (sl - price) * 2.5
    msg = "🚀 <b>GO TRADE - " + pair_name + " " + direction + "</b>\n\n"
    msg = msg + "Zone: " + zt + " " + str(round(zlo, 5)) + " - " + str(round(zhi, 5)) + "\n"
    msg = msg + "Entry: ~" + str(round(price, 5)) + "\n"
    msg = msg + "Sweep: " + sdir + "\n"
    msg = msg + "M1: " + cmsg + "\n"
    msg = msg + "SL: " + str(round(sl, 5)) + "\n"
    msg = msg + "TP1: " + str(round(tp1, 5)) + "\n"
    msg = msg + "TP2: " + str(round(tp2, 5)) + "\n\n"
    msg = msg + "Manage risk. 1% max."
    send_telegram(msg)
    return

def main():
    now = datetime.now(LAGOS)
    log("Run at " + now.strftime("%Y-%m-%d %H:%M:%S"))
    log("S/R Zones + Liquidity Sweep + M1 Confirmation")
    log("TOKEN found: " + str(bool(TOKEN)) + " CHAT_ID found: " + str(bool(CHAT_ID)))
    if now.hour < WINDOW_START or now.hour >= WINDOW_END:
        log("Outside window 8:00-22:00 Lagos. Skipping")
        return
    log("Inside window - scanning pairs...")
    for name, sym in PAIRS.items():
        try:
            check_pair(name, sym)
        except Exception as e:
            log(name + " error: " + str(e))
    log("Done.")

if __name__ == "__main__":
    main()
