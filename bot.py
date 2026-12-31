 import io
import json
import os
import re
import time
from datetime import datetime, timedelta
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
    "NZD/USD": "NZDUSD=X",
    "EUR/GBP": "EURGBP=X",
    "USD/CAD": "USDCAD=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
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

def telegram_post(method, data, files=None):
    for attempt in range(3):
        try:
            if files:
                for f in files.values():
                    if hasattr(f[1], "seek"):
                        f[1].seek(0)
            r = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}",
                data=data, files=files, timeout=30)
            print(method, r.status_code)
            if r.status_code == 200:
                return True
        except Exception as e:
            print(method, "error", attempt + 1, e)
        time.sleep(3)
    return False

def send_telegram(msg):
    return telegram_post("sendMessage", {"chat_id": CHAT_ID, "text": msg})

def send_voice(text):
    if gTTS is None:
        return
    try:
        clean = re.sub(r"[^A-Za-z0-9 /:.\-]", " ", text)
        clean = re.sub(r"\s+", " ", clean).strip()[:300]
        buf = io.BytesIO()
        gTTS(text=clean, lang="en").write_to_fp(buf)
        buf.seek(0)
        telegram_post("sendVoice", {"chat_id": CHAT_ID},
                      files={"voice": ("voice.mp3", buf, "audio/mpeg")})
    except Exception as e:
        print("Voice error:", e)

def send_chart(symbol, df, zone_lo, zone_hi, caption, voice_text=None):
    ok = False
    try:
        d = df.tail(50).copy().reset_index(drop=True)
        fig, ax = plt.subplots(figsize=(10, 5))
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")
        ax.axhspan(zone_lo, zone_hi, color="orange", alpha=0.45, zorder=0)
        ax.axhline(zone_lo, color="darkorange", linewidth=1.2)
        ax.axhline(zone_hi, color="darkorange", linewidth=1.2)
        for i, row in d.iterrows():
            o, c = float(row["Open"]), float(row["Close"])
            h, l = float(row["High"]), float(row["Low"])
            color = "green" if c >= o else "red"
            ax.plot([i, i], [l, h], color=color, linewidth=1, zorder=2)
            bottom = min(o, c)
            height = max(abs(c - o), c * 0.00002)
            ax.add_patch(plt.Rectangle((i - 0.4, bottom), 0.8, height,
                                       facecolor=color, edgecolor=color, zorder=3))
        lo = min(float(d["Low"].min()), zone_lo)
        hi = max(float(d["High"].max()), zone_hi)
        pad = (hi - lo) * 0.12 if hi > lo else zone_hi * 0.001
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlim(-1, len(d))
        ax.set_title(f"{symbol} M1 {now_lagos().strftime('%H:%M')}", fontsize=11)
        ax.tick_params(labelsize=8)
        ax.grid(True, alpha=0.25)
        plt.tight_layout()
        buf = io.BytesIO()
        plt.savefig(buf, format="png", dpi=120, facecolor="white")
        plt.close(fig)
        buf.seek(0)
        ok = telegram_post("sendPhoto",
                           {"chat_id": CHAT_ID, "caption": caption[:1024]},
                           files={"photo": ("chart.png", buf, "image/png")})
    except Exception as e:
        print("Chart error:", e)
    if not ok:
        ok = send_telegram(caption)
    if voice_text and ok:
        send_voice(voice_text)
    return ok

def fetch(ticker, period, interval):
    df = yf.download(ticker, period=period, interval=interval,
                     progress=False, auto_adjust=False, threads=False)
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(TZ)
    return df

def swing_points(df):
    points = []
    d = df.tail(200)
    lows, highs = d["Low"].values, d["High"].values
    closes = d["Close"].values
    w = 3
    for i in range(w, len(d) - w):
        if lows[i] == min(lows[i - w:i + w + 1]):
            points.append(float(lows[i]))
            points.append(float(closes[i]))
        if highs[i] == max(highs[i - w:i + w + 1]):
            points.append(float(highs[i]))
            points.append(float(closes[i]))
    return points

def m30_zones(df_m30):
    # Hand-drawn method: M30 swing wick to M30 candle close
    zones = []
    d = df_m30.tail(120)
    lows, highs = d["Low"].values, d["High"].values
    w = 3
    for i in range(w, len(d) - w):
        row = d.iloc[i]
        o, c = float(row["Open"]), float(row["Close"])
        if lows[i] == min(lows[i - w:i + w + 1]):
            lo = float(row["Low"])
            hi = c if c > lo else o
            if hi > lo:
                zones.append({"type": "SUPPORT", "lo": lo, "hi": hi})
        if highs[i] == max(highs[i - w:i + w + 1]):
            hi = float(row["High"])
            lo = c if c < hi else o
            if hi > lo:
                zones.append({"type": "RESISTANCE", "lo": lo, "hi": hi})
    return zones

def add_confluence(zone, tf_points):
    # Other timeframes confirm inside the M30 strip, they do not widen it
    width = zone["hi"] - zone["lo"]
    tol = max(width * 0.5, zone["lo"] * 0.0002)
    tfs = ["M30"]
    for tf in ("M15", "M5", "M1"):
        for p in tf_points.get(tf, []):
            if zone["lo"] - tol <= p <= zone["hi"] + tol:
                tfs.append(tf)
                break
    zone["tfs"] = tfs
    return zone

def nearest_zone(zones, price):
    best, best_dist = None, None
    for z in zones:
        if z["type"] == "SUPPORT" and price < z["lo"] - (z["hi"] - z["lo"]):
            continue
        if z["type"] == "RESISTANCE" and price > z["hi"] + (z["hi"] - z["lo"]):
            continue
        if z["lo"] <= price <= z["hi"]:
            dist = 0.0
        else:
            dist = min(abs(price - z["lo"]), abs(price - z["hi"]))
        if best_dist is None or dist < best_dist:
            best, best_dist = z, dist
    return best, best_dist

def check_sweep_m5(df_m5, zone):
    if len(df_m5) < 6:
        return False
    width = zone["hi"] - zone["lo"]
    for _, row in df_m5.tail(4).iloc[:-1].iterrows():
        if zone["type"] == "SUPPORT":
            if row["Low"] < zone["lo"] and row["Close"] > zone["lo"] \
                    and row["Low"] >= zone["lo"] - width * 2:
                return True
        else:
            if row["High"] > zone["hi"] and row["Close"] < zone["hi"] \
                    and row["High"] <= zone["hi"] + width * 2:
                return True
    return False

def check_pattern(df_m1, zone_type):
    # Best 3 M1 confirmations + Base strong Engulfing
    if len(df_m1) < 20:
        return None
    avg_body = float((df_m1["Close"] - df_m1["Open"]).abs().tail(10).mean())
    if avg_body <= 0:
        return None
    for idx in range(len(df_m1) - 2, len(df_m1) - 9, -1):
        age = (now_lagos() - df_m1.index[idx].to_pydatetime()).total_seconds() / 60
        if age > 7:
            continue
        c0 = df_m1.iloc[idx - 2]
        c1 = df_m1.iloc[idx - 1]
        c2 = df_m1.iloc[idx]
        o0, cl0 = float(c0["Open"]), float(c0["Close"])
        o1, cl1 = float(c1["Open"]), float(c1["Close"])
        o2, cl2 = float(c2["Open"]), float(c2["Close"])
        h2, l2 = float(c2["High"]), float(c2["Low"])
        body1 = abs(cl1 - o1)
        body2 = abs(cl2 - o2)
        upper2 = h2 - max(o2, cl2)
        lower2 = min(o2, cl2) - l2
        if zone_type == "SUPPORT":
            # 1. Three Outside Up
            if cl0 < o0 and cl1 > o1 and cl1 >= o0 and o1 <= cl0 \
                    and cl2 > o2 and cl2 > cl1:
                return "Three Outside Up"
            # 2. Piercing Line
            if cl1 < o1 and body1 >= avg_body * 0.8 \
                    and o2 < float(c1["Low"]) \
                    and cl2 > o2 and cl2 > (o1 + cl1) / 2 and cl2 < o1:
                return "Piercing Line"
            # 3. Hammer
            if body2 > 0 and lower2 >= body2 * 2 and upper2 <= body2 * 0.5 \
                    and lower2 >= avg_body * 0.8:
                return "Hammer"
            # Base + strong Engulfing
            if body1 <= avg_body * 0.7 and cl2 > o2 \
                    and body2 >= avg_body * 0.8 \
                    and cl2 >= o1 and o2 <= cl1:
                return "Bullish Engulfing after Base"
        else:
            # 1. Three Outside Down
            if cl0 > o0 and cl1 < o1 and cl1 <= o0 and o1 >= cl0 \
                    and cl2 < o2 and cl2 < cl1:
                return "Three Outside Down"
            # 2. Dark Cloud Cover
            if cl1 > o1 and body1 >= avg_body * 0.8 \
                    and o2 > float(c1["High"]) \
                    and cl2 < o2 and cl2 < (o1 + cl1) / 2 and cl2 > o1:
                return "Dark Cloud Cover"
            # 3. Gravestone Doji
            if body2 > 0 and upper2 >= body2 * 2 and lower2 <= body2 * 0.5 \
                    and upper2 >= avg_body * 0.8:
                return "Gravestone Doji"
            # Base + strong Engulfing
            if body1 <= avg_body * 0.7 and cl2 < o2 \
                    and body2 >= avg_body * 0.8 \
                    and cl2 <= o1 and o2 >= cl1:
                return "Bearish Engulfing after Base"
    return None

def decimals(symbol):
    return 3 if "JPY" in symbol else 5

def check_pending(state):
    pending, still = state.get("_pending", []), []
    for trade in pending:
        expiry = datetime.fromisoformat(trade["expiry"])
        if now_lagos() < expiry:
            still.append(trade)
            continue
        df = fetch(trade["ticker"], "1d", "1m")
        if df is None:
            still.append(trade)
            continue
        after = df[df.index >= expiry]
        if after.empty:
            still.append(trade)
            continue
        exit_price = float(after["Close"].iloc[0])
        entry, dec = float(trade["entry"]), int(trade["dec"])
        direction, symbol = trade["direction"], trade["symbol"]
        dot = "🟢" if direction == "CALL" else "🔴"
        win = exit_price > entry if direction == "CALL" else exit_price < entry
        head = "✅ CONFIRMED WIN" if win else "❌ LOSS"
        send_telegram(f"{head}\n{dot} GO {direction} {symbol}\n"
                      f"Entry: {entry:.{dec}f}\nExit: {exit_price:.{dec}f}\n"
                      f"Expiry: {expiry.strftime('%H:%M')}")
    state["_pending"] = still

def run_once():
    print("TOKEN:", bool(TELEGRAM_TOKEN), "CHAT_ID:", bool(CHAT_ID))
    print("Time:", now_lagos().strftime("%H:%M"))
    if not (8 <= now_lagos().hour < 22):
        print("Outside 08:00-22:00 - skip")
        return
    state = load_state()
    check_pending(state)
    today = now_lagos().strftime("%Y-%m-%d")
    hour = now_lagos().strftime("%Y-%m-%d %H")
    bucket = now_lagos().minute // 10

    for symbol, ticker in SYMBOLS.items():
        try:
            df_m30 = fetch(ticker, "1mo", "30m")
            df_m15 = fetch(ticker, "5d", "15m")
            df_m5 = fetch(ticker, "5d", "5m")
            df_m1 = fetch(ticker, "1d", "1m")
            if df_m30 is None or df_m15 is None or df_m5 is None or df_m1 is None:
                print(symbol, "missing data")
                continue
            price = float(df_m1["Close"].iloc[-1])
            tf_points = {"M15": swing_points(df_m15),
                         "M5": swing_points(df_m5),
                         "M1": swing_points(df_m1)}
            zones = [add_confluence(z, tf_points) for z in m30_zones(df_m30)]
            zones = [z for z in zones if len(z["tfs"]) >= 2]
            zone, dist = nearest_zone(zones, price)
            if zone is None:
                print(symbol, "no M30 confluence zone near price")
                continue
            dec = decimals(symbol)
            zone_lo, zone_hi = zone["lo"], zone["hi"]
            width = zone_hi - zone_lo
            direction = "CALL" if zone["type"] == "SUPPORT" else "PUT"
            dot = "🟢" if direction == "CALL" else "🔴"
            conf = "+".join(zone["tfs"])
            inside = zone_lo - width <= price <= zone_hi + width
            approaching = dist <= width * 3
            sweep = check_sweep_m5(df_m5, zone)
            pattern = check_pattern(df_m1, zone["type"])
            print(f"{symbol} price={price:.{dec}f} {zone['type']} "
                  f"{zone_lo:.{dec}f}-{zone_hi:.{dec}f} [{conf}] "
                  f"inside={inside} m5_sweep={sweep} pattern={pattern}")
            zone_text = f"{zone['type']} {zone_lo:.{dec}f} - {zone_hi:.{dec}f} [{conf}]"

            if sweep and pattern and inside:
                key = f"go-{symbol}-{today}-{now_lagos().hour}-{bucket}"
                if state.get(key):
                    continue
                expiry = now_lagos() + timedelta(minutes=5)
                msg = (f"{dot} GO {direction} {symbol}\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\nPattern: {pattern}\n"
                       f"Sweep: M5 confirmed\n"
                       f"Expiry: 5 minutes ({expiry.strftime('%H:%M')})\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                ok = send_chart(symbol, df_m1, zone_lo, zone_hi, msg,
                                voice_text=f"Go {direction} {symbol}. {pattern}. Expiry 5 minutes.")
                if ok:
                    state[key] = True
                    state.setdefault("_pending", []).append({
                        "symbol": symbol, "ticker": ticker, "direction": direction,
                        "entry": price, "expiry": expiry.isoformat(), "dec": dec})
                continue

            if sweep and inside:
                key = f"sweep-{symbol}-{hour}"
                if state.get(key):
                    continue
                msg = (f"{dot} SWEEP {symbol} ({direction} setup)\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\n"
                       f"M5 sweep confirmed, watch M1 confirmation\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                if send_chart(symbol, df_m1, zone_lo, zone_hi, msg):
                    state[key] = True
                continue

            if approaching:
                key = f"approach-{symbol}-{hour}"
                if state.get(key):
                    continue
                msg = (f"{dot} APPROACHING {symbol} ({direction} setup)\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\n"
                       f"Open M1 and watch for M5 sweep + reclaim\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                if send_chart(symbol, df_m1, zone_lo, zone_hi, msg):
                    state[key] = True
        except Exception as e:
            print(symbol, "error:", e)
    save_state(state)
    print("Done.")

if __name__ == "__main__":
    run_once()
