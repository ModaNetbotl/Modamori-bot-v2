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

def find_zones(df_m5):
    a = atr(df_m5)
    if a <= 0:
        return [], a

    d = df_m5.tail(300)
    swing_lows = []
    swing_highs = []
    window = 5
    lows = d["Low"].values
    highs = d["High"].values

    for i in range(window, len(d) - window):
        if lows[i] == min(lows[i - window:i + window + 1]):
            swing_lows.append(float(lows[i]))
        if highs[i] == max(highs[i - window:i + window + 1]):
            swing_highs.append(float(highs[i]))

    zones = []

    def cluster(levels, zone_type):
        used = [False] * len(levels)
        for i, level in enumerate(levels):
            if used[i]:
                continue
            group = [level]
            used[i] = True
            for j in range(i + 1, len(levels)):
                if abs(levels[j] - level) <= a * 0.4:
                    group.append(levels[j])
                    used[j] = True
            if len(group) >= 2:
                centre = sum(group) / len(group)
                zones.append({
                    "type": zone_type,
                    "lo": centre - a * 0.18,
                    "hi": centre + a * 0.18,
                    "touches": len(group),
                })

    cluster(swing_lows, "support")
    cluster(swing_highs, "resistance")
    return zones, a

def nearest_zone(zones, price, a):
    candidates = []
    for z in zones:
        if z["type"] == "support" and price >= z["lo"] - a * 0.3:
            distance = max(0, price - z["hi"])
            candidates.append((distance, z))
        if z["type"] == "resistance" and price <= z["hi"] + a * 0.3:
            distance = max(0, z["lo"] - price)
            candidates.append((distance, z))
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1], candidates[0][0]

def check_sweep_m2(df_m1, zone, a):
    df_m2 = df_m1.resample("2min").agg({
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
    }).dropna()

    if len(df_m2) < 6:
        return False

    recent = df_m2.tail(5).iloc[:-1]
    width = zone["hi"] - zone["lo"]

    if zone["type"] == "support":
        sweep_level = zone["lo"] + width * 0.25
        for _, row in recent.iterrows():
            if (
                row["Low"] < sweep_level
                and row["Close"] > sweep_level
                and row["Low"] >= zone["lo"] - a * 0.6
            ):
                return True
    else:
        sweep_level = zone["hi"] - width * 0.25
        for _, row in recent.iterrows():
            if (
                row["High"] > sweep_level
                and row["Close"] < sweep_level
                and row["High"] <= zone["hi"] + a * 0.6
            ):
                return True

    return False

def check_pattern(df_m1, zone_type):
    if len(df_m1) < 20:
        return None

    avg_body = (df_m1["Close"] - df_m1["Open"]).abs().tail(10).mean()

    for idx in range(len(df_m1) - 2, len(df_m1) - 9, -1):
        base = df_m1.iloc[idx - 1]
        engulf = df_m1.iloc[idx]
        engulf_time = df_m1.index[idx]

        age_minutes = (now_lagos() - engulf_time.to_pydatetime()).total_seconds() / 60
        if age_minutes > 7:
            continue

        base_body = abs(base["Close"] - base["Open"])
        if base_body > avg_body * 0.7:
            continue

        if zone_type == "support":
            if (
                engulf["Close"] > engulf["Open"]
                and engulf["Close"] >= base["Open"]
                and engulf["Open"] <= base["Close"]
            ):
                return "Bullish Engulfing after Base"
        else:
            if (
                engulf["Close"] < engulf["Open"]
                and engulf["Close"] <= base["Open"]
                and engulf["Open"] >= base["Close"]
            ):
                return "Bearish Engulfing after Base"

    return None

def decimals(symbol):
    if "JPY" in symbol:
        return 3
    if symbol in ("XAU/USD", "BTC/USD", "ETH/USD"):
        return 2
    return 5

def check_pending_results(state):
    pending = state.get("_pending", [])
    still_pending = []

    for trade in pending:
        try:
            expiry = datetime.fromisoformat(trade["expiry"])
            if now_lagos() < expiry:
                still_pending.append(trade)
                continue

            df = fetch(trade["ticker"], "1d", "1m")
            if df is None:
                still_pending.append(trade)
                continue

            # Price at or just after expiry, not simply the latest price
            after = df[df.index >= expiry]
            if after.empty:
                still_pending.append(trade)
                continue

            exit_price = float(after["Close"].iloc[0])
            entry = float(trade["entry"])
            direction = trade["direction"]
            symbol = trade["symbol"]
            dec = int(trade["dec"])
            dot = "🟢" if direction == "CALL" else "🔴"

            if direction == "CALL":
                win = exit_price > entry
            else:
                win = exit_price < entry

            if win:
                msg = (
                    f"✅ CONFIRMED WIN\n"
                    f"{dot} GO {direction} {symbol} ✔️\n"
                    f"Entry: {entry:.{dec}f}\n"
                    f"Exit: {exit_price:.{dec}f}\n"
                    f"Expiry: {expiry.strftime('%H:%M')}"
                )
            else:
                msg = (
                    f"❌ LOSS\n"
                    f"{dot} GO {direction} {symbol}\n"
                    f"Entry: {entry:.{dec}f}\n"
                    f"Exit: {exit_price:.{dec}f}\n"
                    f"Expiry: {expiry.strftime('%H:%M')}"
                )
            send_telegram(msg)

        except Exception as e:
            print("Pending result error:", e)
            still_pending.append(trade)

    state["_pending"] = still_pending

def run_once():
    print("Token loaded:", bool(TELEGRAM_TOKEN))
    print("Chat ID loaded:", bool(CHAT_ID))

    state = load_state()
    check_pending_results(state)

    today = now_lagos().strftime("%Y-%m-%d")
    hour = now_lagos().strftime("%Y-%m-%d %H")
    ten_min_bucket = now_lagos().minute // 10

    for symbol, ticker in SYMBOLS.items():
        try:
            df_m5 = fetch(ticker, "5d", "5m")
            df_m1 = fetch(ticker, "1d", "1m")
            if df_m5 is None or df_m1 is None:
                continue

            price = float(df_m1["Close"].iloc[-1])
            zones, a = find_zones(df_m5)
            zone, distance = nearest_zone(zones, price, a)
            if zone is None:
                continue

            dec = decimals(symbol)
            zone_lo = zone["lo"]
            zone_hi = zone["hi"]
            direction = "CALL" if zone["type"] == "support" else "PUT"
            dot = "🟢" if direction == "CALL" else "🔴"

            inside = zone_lo - a * 0.3 <= price <= zone_hi + a * 0.3
            sweep = check_sweep_m2(df_m1, zone, a)
            pattern = check_pattern(df_m1, zone["type"])

            print(symbol, round(price, dec), zone["type"],
                  round(zone_lo, dec), round(zone_hi, dec),
                  "m2_sweep:", sweep, "pattern:", pattern)

            if sweep and pattern and inside:
                key = f"go-{symbol}-{zone['type']}-{today}-{now_lagos().hour}-{ten_min_bucket}"
                if state.get(key):
                    continue
                state[key] = True

                expiry = now_lagos() + timedelta(minutes=5)
                pending = state.get("_pending", [])
                pending.append({
                    "symbol": symbol,
                    "ticker": ticker,
                    "direction": direction,
                    "entry": price,
                    "expiry": expiry.isoformat(),
                    "dec": dec,
                })
                state["_pending"] = pending

                msg = (
                    f"{dot} GO {direction} {symbol}\n"
                    f"Price: {price:.{dec}f}\n"
                    f"Zone: {zone_lo:.{dec}f} - {zone_hi:.{dec}f}\n"
                    f"Pattern: {pattern}\n"
                    f"Sweep: M2 confirmed\n"
                    f"Expiry: 5 minutes ({expiry.strftime('%H:%M')})\n"
                    f"Time: {now_lagos().strftime('%H:%M')}"
                )
                send_chart(
                    symbol, df_m1, zone_lo, zone_hi, msg,
                    voice_text=f"Go {direction} {symbol}. {pattern}. Expiry 5 minutes."
                )
                continue

            if sweep and inside:
                key = f"sweep-{symbol}-{zone['type']}-{hour}"
                if not state.get(key):
                    state[key] = True
                    msg = (
                        f"{dot} SWEEP {symbol} ({direction} setup)\n"
                        f"Price: {price:.{dec}f}\n"
                        f"Zone: {zone_lo:.{dec}f} - {zone_hi:.{dec}f}\n"
                        f"M2 sweep confirmed, watch M1 for Base + Engulfing\n"
                        f"Time: {now_lagos().strftime('%H:%M')}"
                    )
                    send_chart(symbol, df_m1, zone_lo, zone_hi, msg)
                continue

        except Exception as e:
            print(symbol, "error:", e)

    save_state(state)

if __name__ == "__main__":
    run_once()
