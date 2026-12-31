         import io
import json
import os
import re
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
TIMEZONE = ZoneInfo("Africa/Lagos")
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
    "XAU/USD": "GC=F",
}

def now_lagos():
    return datetime.now(TIMEZONE)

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
            data={"chat_id": CHAT_ID, "text": msg}, timeout=20)
        print("Telegram message:", r.status_code)
    except Exception as e:
        print("Telegram error:", e)

def send_voice(text):
    if gTTS is None:
        return
    try:
        clean = re.sub(r"[^A-Za-z0-9 /:.\-]", " ", text)
        clean = re.sub(r"\s+", " ", clean).strip()[:300]
        buf = io.BytesIO()
        gTTS(text=clean, lang="en").write_to_fp(buf)
        buf.seek(0)
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendVoice",
            data={"chat_id": CHAT_ID},
            files={"voice": ("voice.mp3", buf, "audio/mpeg")}, timeout=30)
    except Exception as e:
        print("Voice error:", e)

def make_chart(df, pair, price, zone_lo, zone_hi):
    d = df.tail(40).copy().reset_index(drop=True)
    buf = io.BytesIO()
    try:
        fig, ax = plt.subplots(figsize=(10, 5))
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")
        ax.axhspan(zone_lo, zone_hi, color="orange", alpha=0.35, zorder=0)
        ax.axhline(zone_lo, color="darkorange", linewidth=1)
        ax.axhline(zone_hi, color="darkorange", linewidth=1)
        for i, row in d.iterrows():
            o, c = float(row["Open"]), float(row["Close"])
            h, l = float(row["High"]), float(row["Low"])
            color = "green" if c >= o else "red"
            ax.plot([i, i], [l, h], color=color, linewidth=1, zorder=2)
            bottom = min(o, c)
            height = max(abs(c - o), price * 0.00002)
            ax.add_patch(plt.Rectangle((i - 0.4, bottom), 0.8, height,
                                       facecolor=color, edgecolor=color, zorder=3))
        ax.axhline(price, color="blue", linestyle=":", linewidth=1)
        lo = min(float(d["Low"].min()), price)
        hi = max(float(d["High"].max()), price)
        pad = (hi - lo) * 0.15 if hi > lo else price * 0.001
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_title(f"{pair} M1 {now_lagos().strftime('%H:%M')}", fontsize=11)
        ax.tick_params(labelsize=8)
        ax.grid(True, alpha=0.25)
        ax.set_xlim(-1, len(d))
        plt.tight_layout()
        plt.savefig(buf, format="png", dpi=120, facecolor="white")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        print("chart error:", e)
        return None

def send_chart(df_m1, pair, price, zone_lo, zone_hi, caption, voice_text=None):
    buf = make_chart(df_m1, pair, price, zone_lo, zone_hi)
    if buf is None:
        send_telegram(caption)
    else:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto",
                data={"chat_id": CHAT_ID, "caption": caption[:1024]},
                files={"photo": ("chart.png", buf, "image/png")}, timeout=30)
            print("Telegram photo:", r.status_code)
        except Exception as e:
            print("Photo error:", e)
            send_telegram(caption)
    if voice_text:
        send_voice(voice_text)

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
    df.index = df.index.tz_convert(TIMEZONE)
    return df

def swing_levels(df, tf_name):
    levels = []
    d = df.tail(300)
    lows, highs = d["Low"].values, d["High"].values
    w = 5
    for i in range(w, len(d) - w):
        if lows[i] == min(lows[i - w:i + w + 1]):
            levels.append((float(lows[i]), "SUPPORT", tf_name))
        if highs[i] == max(highs[i - w:i + w + 1]):
            levels.append((float(highs[i]), "RESISTANCE", tf_name))
    return levels

def make_zone(group, zone_type):
    order = ["M30", "M15", "M5", "M1"]
    tfs = [t for t in order if t in {g[2] for g in group}]
    return {"type": zone_type, "lo": min(g[0] for g in group),
            "hi": max(g[0] for g in group), "tfs": tfs, "count": len(group)}

def build_zones(all_levels):
    zones = []
    for zone_type in ("SUPPORT", "RESISTANCE"):
        lv = sorted([x for x in all_levels if x[1] == zone_type])
        group = []
        for item in lv:
            # FIX: compare to FIRST level in group, not previous,
            # so zones cannot chain across the whole chart
            if not group or abs(item[0] - group[0][0]) / item[0] <= 0.0015:
                group.append(item)
            else:
                zones.append(make_zone(group, zone_type))
                group = [item]
        if group:
            zones.append(make_zone(group, zone_type))
    return [z for z in zones if len(z["tfs"]) >= 2]

def nearest_zone(zones, price):
    best, best_dist = None, None
    for z in zones:
        if z["lo"] <= price <= z["hi"]:
            dist = 0.0
        else:
            dist = min(abs(price - z["lo"]), abs(price - z["hi"])) / price * 100
        if best_dist is None or dist < best_dist:
            best, best_dist = z, dist
    return best, best_dist

def check_m5_sweep(df_m5, zone):
    for _, row in df_m5.tail(4).iloc[:-1].iterrows():
        if zone["type"] == "SUPPORT":
            if row["Low"] < zone["lo"] and row["Close"] > zone["lo"]:
                return True
        else:
            if row["High"] > zone["hi"] and row["Close"] < zone["hi"]:
                return True
    return False

def check_m1_pattern(df_m1, zone):
    if len(df_m1) < 5:
        return None
    for idx in range(len(df_m1) - 2, len(df_m1) - 5, -1):
        prev, cur = df_m1.iloc[idx - 1], df_m1.iloc[idx]
        o, c = float(cur["Open"]), float(cur["Close"])
        h, l = float(cur["High"]), float(cur["Low"])
        body = abs(c - o)
        if body == 0:
            continue
        upper = h - max(o, c)
        lower = min(o, c) - l
        if zone["type"] == "SUPPORT":
            if c > o and prev["Close"] < prev["Open"] and c >= prev["Open"] and o <= prev["Close"]:
                return "Bullish Engulfing"
            if lower >= body * 2 and upper <= body * 0.5:
                return "Hammer"
        else:
            if c < o and prev["Close"] > prev["Open"] and c <= prev["Open"] and o >= prev["Close"]:
                return "Bearish Engulfing"
            if upper >= body * 2 and lower <= body * 0.5:
                return "Shooting Star"
    return None

def decimals(symbol):
    return 3 if "JPY" in symbol else 2 if symbol == "XAU/USD" else 5

def check_pending(state):
    pending, still = state.get("_pending", []), []
    for trade in pending:
        expiry = datetime.fromisoformat(trade["expiry"])
        if now_lagos() < expiry:
            still.append(trade)
            continue
        ticker = trade.get("ticker") or SYMBOLS.get(trade.get("symbol"))
        if not ticker:
            continue
        df = fetch(ticker, "1d", "1m")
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
            levels = (swing_levels(df_m30, "M30") + swing_levels(df_m15, "M15")
                      + swing_levels(df_m5, "M5") + swing_levels(df_m1, "M1"))
            zone, dist = nearest_zone(build_zones(levels), price)
            if zone is None:
                print(symbol, "no confluence zone")
                continue
            dec = decimals(symbol)
            zone_lo, zone_hi = zone["lo"], zone["hi"]
            direction = "CALL" if zone["type"] == "SUPPORT" else "PUT"
            dot = "🟢" if direction == "CALL" else "🔴"
            conf = "+".join(zone["tfs"])
            sweep = check_m5_sweep(df_m5, zone)
            pattern = check_m1_pattern(df_m1, zone)
            print(f"{symbol} price={price:.{dec}f} nearest {zone['type']} "
                  f"{zone_lo:.{dec}f}-{zone_hi:.{dec}f} [{conf} x{zone['count']}] "
                  f"dist={dist:.3f}% m5_sweep={sweep} pattern={pattern}")
            if dist > 0.08 or not sweep:
                continue
            zone_text = f"{zone['type']} {zone_lo:.{dec}f} - {zone_hi:.{dec}f} [{conf} x{zone['count']}]"
            if pattern:
                key = f"go-{symbol}-{today}-{now_lagos().hour}-{bucket}"
                if state.get(key):
                    continue
                state[key] = True
                expiry = now_lagos() + timedelta(minutes=5)
                state.setdefault("_pending", []).append({
                    "symbol": symbol, "ticker": ticker, "direction": direction,
                    "entry": price, "expiry": expiry.isoformat(), "dec": dec})
                msg = (f"{dot} GO {direction} {symbol}\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\nM5 Sweep: YES\nM1: {pattern}\n"
                       f"Expiry: 5 minutes ({expiry.strftime('%H:%M')})\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                send_chart(df_m1, symbol, price, zone_lo, zone_hi, msg,
                           voice_text=f"Go {direction} {symbol}. {pattern}. Expiry 5 minutes.")
            else:
                key = f"sweep-{symbol}-{today}-{now_lagos().hour}-{bucket}"
                if state.get(key):
                    continue
                state[key] = True
                msg = (f"{dot} SWEEP {symbol} ({direction} setup)\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\nM5 Sweep: YES\n"
                       f"Watch M1 Engulfing / Hammer / Shooting Star\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                send_chart(df_m1, symbol, price, zone_lo, zone_hi, msg)
        except Exception as e:
            print(symbol, "error:", e)
    save_state(state)
    print("Done.")

if __name__ == "__main__":
    run_once()   
