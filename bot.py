import os
import io
import json
import requests
import yfinance as yf
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytz
from datetime import datetime, timedelta

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("CHAT_ID")

TIMEZONE = pytz.timezone("Africa/Lagos")
START_HOUR = 8
END_HOUR = 22
STATE_FILE = "bot_state.json"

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

def send_text(msg):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    try:
        r = requests.post(url, data={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=20)
        print("Telegram text:", r.status_code)
    except Exception as e:
        print("send_text error:", e)

def send_voice_alert(text):
    try:
        from gtts import gTTS
        tts = gTTS(text=text, lang='en', slow=False)
        tts.save("alert.mp3")
        url = "https://api.telegram.org/bot" + TOKEN + "/sendVoice"
        with open("alert.mp3", "rb") as audio:
            requests.post(url, data={"chat_id": CHAT_ID}, files={"voice": audio}, timeout=30)
        os.remove("alert.mp3")
        print("Voice sent:", text)
    except Exception as e:
        print("Voice failed:", e)

def send_photo(buf, caption):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = "https://api.telegram.org/bot" + TOKEN + "/sendPhoto"
    try:
        r = requests.post(url, data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"},
                          files={"photo": ("chart.png", buf, "image/png")}, timeout=30)
        print("Telegram photo:", r.status_code)
        if r.status_code != 200:
            send_text(caption)
    except Exception as e:
        print("send_photo error:", e)
        send_text(caption)

def get_data(symbol, interval, period):
    try:
        df = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df.dropna()
    except Exception as e:
        print("Data error", symbol, interval, e)
        return None

def get_sr_levels(df, lookback=60):
    if df is None or len(df) < lookback:
        return []
    d = df.tail(lookback)
    levels = []
    for i in range(2, len(d) - 2):
        low = float(d["Low"].iloc[i])
        high = float(d["High"].iloc[i])
        if low < min(float(d["Low"].iloc[i-1]), float(d["Low"].iloc[i-2]),
                     float(d["Low"].iloc[i+1]), float(d["Low"].iloc[i+2])):
            levels.append((low, "SUPPORT"))
        if high > max(float(d["High"].iloc[i-1]), float(d["High"].iloc[i-2]),
                      float(d["High"].iloc[i+1]), float(d["High"].iloc[i+2])):
            levels.append((high, "RESISTANCE"))
    return levels

def find_confluence(all_levels, tol_pct=0.15):
    zones = []
    used = set()
    for i in range(len(all_levels)):
        if i in used:
            continue
        p1, t1, tf1 = all_levels[i]
        group = [all_levels[i]]
        for j in range(len(all_levels)):
            if j <= i or j in used:
                continue
            p2, t2, tf2 = all_levels[j]
            if tf2 == tf1 or t2 != t1:
                continue
            if abs(p2 - p1) / p1 * 100 <= tol_pct:
                group.append(all_levels[j])
                used.add(j)
        if len(group) >= 2:
            prices = [g[0] for g in group]
            tfs = []
            for g in group:
                if g[2] not in tfs:
                    tfs.append(g[2])
            zones.append((min(prices), max(prices), t1, "+".join(tfs), len(group)))
            used.add(i)
    return zones

def make_chart(df, pair, zone_text, price, zone_lo, zone_hi):
    d = df.tail(60).copy().reset_index(drop=True)
    buf = io.BytesIO()
    try:
        fig, ax = plt.subplots(figsize=(10, 5))
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        # Orange confluence zone
        ax.axhspan(zone_lo, zone_hi, color="orange", alpha=0.35, zorder=0)
        ax.axhline(zone_lo, color="darkorange", linewidth=1)
        ax.axhline(zone_hi, color="darkorange", linewidth=1)

        for i, row in d.iterrows():
            o, c = float(row["Open"]), float(row["Close"])
            h, l = float(row["High"]), float(row["Low"])
            color = "green" if c >= o else "red"
            ax.plot([i, i], [l, h], color=color, linewidth=1, zorder=2)
            bottom = min(o, c)
            height = max(abs(c - o), (zone_hi - zone_lo) * 0.02)
            ax.add_patch(plt.Rectangle((i - 0.3, bottom), 0.6, height,
                                       facecolor=color, edgecolor=color, zorder=3))

        ax.axhline(price, color="blue", linestyle=":", linewidth=1)

        now_txt = datetime.now(TIMEZONE).strftime("%H:%M")
        ax.set_title(f"{pair} M1 {now_txt}", color="black", fontsize=11)
        ax.tick_params(colors="black", labelsize=8)
        ax.grid(True, alpha=0.25)
        ax.set_xlim(-1, len(d))
        plt.tight_layout()
        plt.savefig(buf, format="png", dpi=120, facecolor="white")
        plt.close(fig)
        buf.seek(0)
    except Exception as e:
        print("chart error:", e)
        return None
    return buf

def candle(df, idx):
    r = df.iloc[idx]
    return {
        "o": float(r["Open"]), "h": float(r["High"]),
        "l": float(r["Low"]), "c": float(r["Close"]),
    }

def body(x):
    return abs(x["c"] - x["o"])

def m1_confirmation(df_m1, zone_type, zone_lo, zone_hi):
    if df_m1 is None or len(df_m1) < 20:
        return None

    # Direction, as in original
    c1 = float(df_m1["Close"].iloc[-1])
    c3 = float(df_m1["Close"].iloc[-3])
    if zone_type == "SUPPORT" and not (c1 > c3):
        return None
    if zone_type == "RESISTANCE" and not (c1 < c3):
        return None

    avg_body = (df_m1["Close"] - df_m1["Open"]).abs().tail(10).mean()
    zone_width = max(zone_hi - zone_lo, zone_lo * 0.0005)
    n = len(df_m1)

    # Check patterns ending on the last few M1 candles, fresh only
    for end in range(n - 1, n - 5, -1):
        if end < 3:
            continue
        a = candle(df_m1, end - 2)
        b = candle(df_m1, end - 1)
        c = candle(df_m1, end)

        if zone_type == "SUPPORT":
            in_zone = zone_lo - zone_width <= min(a["l"], b["l"], c["l"]) <= zone_hi + zone_width
            if not in_zone:
                continue

            # 1) Three Outside Up: red, bullish engulfing, bullish confirmation
            if (a["c"] < a["o"] and b["c"] > b["o"]
                    and b["o"] <= a["c"] and b["c"] >= a["o"]
                    and body(b) > avg_body
                    and c["c"] > c["o"] and c["c"] > b["c"]):
                return "Three Outside Up"

            # 2) Piercing Line: red, then bullish closing past midpoint
            mid_a = (a["o"] + a["c"]) / 2
            if (b["c"] < b["o"] and body(b) > avg_body * 0.7
                    and c["c"] > c["o"] and body(c) > avg_body * 0.7
                    and c["o"] <= b["c"] and c["c"] > (b["o"] + b["c"]) / 2
                    and c["c"] < b["o"]):
                return "Piercing Line"

            # 3) Hammer: long lower wick into zone, small body at top
            lower_wick = min(c["o"], c["c"]) - c["l"]
            upper_wick = c["h"] - max(c["o"], c["c"])
            if (zone_lo - zone_width <= c["l"] <= zone_hi + zone_width
                    and lower_wick >= max(body(c) * 2, avg_body)
                    and upper_wick <= max(body(c), avg_body * 0.5)
                    and c["c"] >= c["o"]):
                return "Hammer"

            # Original: Base + strong Engulfing
            if (body(b) <= avg_body * 0.7 and body(c) > avg_body
                    and c["c"] > c["o"] and c["c"] >= b["o"] and c["o"] <= b["c"]):
                return "Bullish Engulfing after Base"

        else:  # RESISTANCE
            in_zone = zone_lo - zone_width <= max(a["h"], b["h"], c["h"]) <= zone_hi + zone_width
            if not in_zone:
                continue

            # 1) Three Outside Down
            if (a["c"] > a["o"] and b["c"] < b["o"]
                    and b["o"] >= a["c"] and b["c"] <= a["o"]
                    and body(b) > avg_body
                    and c["c"] < c["o"] and c["c"] < b["c"]):
                return "Three Outside Down"

            # 2) Dark Cloud Cover
            if (b["c"] > b["o"] and body(b) > avg_body * 0.7
                    and c["c"] < c["o"] and body(c) > avg_body * 0.7
                    and c["o"] >= b["c"] and c["c"] < (b["o"] + b["c"]) / 2
                    and c["c"] > b["o"]):
                return "Dark Cloud Cover"

            # 3) Gravestone Doji: long upper wick into zone, small body at bottom
            upper_wick = c["h"] - max(c["o"], c["c"])
            lower_wick = min(c["o"], c["c"]) - c["l"]
            if (zone_lo - zone_width <= c["h"] <= zone_hi + zone_width
                    and upper_wick >= max(body(c) * 2, avg_body)
                    and lower_wick <= max(body(c), avg_body * 0.5)
                    and c["c"] <= c["o"]):
                return "Gravestone Doji"

            # Original: Base + strong Engulfing
            if (body(b) <= avg_body * 0.7 and body(c) > avg_body
                    and c["c"] < c["o"] and c["c"] <= b["o"] and c["o"] >= b["c"]):
                return "Bearish Engulfing after Base"

    return None

def decimals(pair):
    if "JPY" in pair:
        return 3
    if pair == "XAU/USD":
        return 2
    return 5

def check_pending_results(state):
    pending = state.get("_pending", [])
    still = []
    now = datetime.now(TIMEZONE)
    for trade in pending:
        try:
            expiry = datetime.fromisoformat(trade["expiry"])
            if now < expiry:
                still.append(trade)
                continue
            df = get_data(trade["symbol"], "1m", "1d")
            if df is None:
                still.append(trade)
                continue
            if df.index.tz is None:
                df.index = df.index.tz_localize("UTC")
            df.index = df.index.tz_convert(TIMEZONE)
            after = df[df.index >= expiry]
            if after.empty:
                still.append(trade)
                continue
            exit_price = float(after["Close"].iloc[0])
            entry = float(trade["entry"])
            direction, pair, dec = trade["direction"], trade["pair"], int(trade["dec"])
            dot = "🟢" if direction == "CALL" else "🔴"
            win = exit_price > entry if direction == "CALL" else exit_price < entry
            if win:
                msg = (f"✅ <b>CONFIRMED WIN</b>\n{dot} GO {direction} {pair} ✔️\n"
                       f"Entry: {entry:.{dec}f}\nExit: {exit_price:.{dec}f}\n"
                       f"Expiry: {expiry.strftime('%H:%M')}")
            else:
                msg = (f"❌ <b>LOSS</b>\n{dot} GO {direction} {pair}\n"
                       f"Entry: {entry:.{dec}f}\nExit: {exit_price:.{dec}f}\n"
                       f"Expiry: {expiry.strftime('%H:%M')}")
            send_text(msg)
        except Exception as e:
            print("Pending result error:", e)
            still.append(trade)
    state["_pending"] = still

def main():
    now = datetime.now(TIMEZONE)
    print("Run at", now)
    print("TOKEN:", bool(TOKEN))
    print("CHAT_ID:", bool(CHAT_ID))

    state = load_state()
    check_pending_results(state)

    if now.weekday() >= 5:
        print("Weekend - skip")
        save_state(state)
        return
    if now.hour < START_HOUR or now.hour >= END_HOUR:
        print("Outside 08:00-22:00 - skip")
        save_state(state)
        return

    today = now.strftime("%Y-%m-%d")
    hour_key = now.strftime("%Y-%m-%d %H")
    ten_min_bucket = now.minute // 10

    for pair, symbol in PAIRS.items():
        try:
            print("Analysing", pair)
            df_m30 = get_data(symbol, "30m", "60d")
            df_m15 = get_data(symbol, "15m", "60d")
            df_m5 = get_data(symbol, "5m", "5d")
            df_m1 = get_data(symbol, "1m", "1d")
            if df_m15 is None or len(df_m15) < 50 or df_m5 is None or df_m1 is None:
                print(pair, "missing data")
                continue

            price = float(df_m1["Close"].iloc[-1])
            dec = decimals(pair)

            all_levels = []
            for df, tf in [(df_m30, "M30"), (df_m15, "M15"), (df_m5, "M5"), (df_m1, "M1")]:
                if df is None:
                    continue
                for lvl, typ in get_sr_levels(df, 60):
                    all_levels.append((lvl, typ, tf))

            zones = find_confluence(all_levels, tol_pct=0.15)
            if not zones:
                print(pair, "no confluence")
                continue

            nearest, nearest_dist, zone_text = None, 999999, ""
            for z in zones:
                zone_lo, zone_hi, typ, tfs, count = z
                mid = (zone_lo + zone_hi) / 2
                dist = abs(price - mid) / price * 100
                if dist < nearest_dist:
                    nearest_dist, nearest = dist, z
                    zone_text = f"{typ} {zone_lo:.{dec}f} - {zone_hi:.{dec}f} [{tfs} x{count}]"

            print(pair, "price", f"{price:.{dec}f}", "nearest", zone_text,
                  "dist", f"{nearest_dist:.3f}%")
            if nearest_dist > 0.20:
                print(pair, "too far")
                continue

            zone_lo, zone_hi, zone_type, tfs, count = nearest
            direction = "CALL" if zone_type == "SUPPORT" else "PUT"
            dot = "🟢" if direction == "CALL" else "🔴"

            # SWEEP ON M5
            sweep = False
            for k in range(1, 4):
                candle_m5 = df_m5.iloc[-k]
                clow = float(candle_m5["Low"])
                chigh = float(candle_m5["High"])
                cclose = float(candle_m5["Close"])
                if zone_type == "SUPPORT" and clow < zone_lo and cclose > zone_lo:
                    sweep = True
                    break
                if zone_type == "RESISTANCE" and chigh > zone_hi and cclose < zone_hi:
                    sweep = True
                    break

            pattern = m1_confirmation(df_m1, zone_type, zone_lo, zone_hi) if sweep else None
            print(pair, "m5_sweep:", sweep, "m1_pattern:", pattern)

            if sweep and pattern:
                key = f"go-{pair}-{zone_type}-{today}-{now.hour}-{ten_min_bucket}"
                if state.get(key):
                    continue
                state[key] = True
                expiry = now + timedelta(minutes=5)
                pending = state.get("_pending", [])
                pending.append({
                    "pair": pair, "symbol": symbol, "direction": direction,
                    "entry": price, "expiry": expiry.isoformat(), "dec": dec,
                })
                state["_pending"] = pending

                time_txt = now.strftime("%I:%M:%S %p WAT - %a, %d %b %Y")
                msg = (f"🚀 <b>{dot} GO TRADE - {pair} {direction}</b>\n"
                       f"⏰ <b>Triggered: {time_txt}</b>\n\n"
                       f"Price: {price:.{dec}f}\nZone: {zone_text}\n"
                       f"Confluence: {tfs}\n"
                       f"M5 Sweep: YES ✅\nM1: {pattern} ✅\n"
                       f"Expiry: 5 minutes ({expiry.strftime('%H:%M')})")
                buf = make_chart(df_m15, pair, zone_text, price, zone_lo, zone_hi)
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
                send_voice_alert(f"GO TRADE, {pair}, {direction}")
                continue

            if sweep:
                key = f"sweep-{pair}-{zone_type}-{hour_key}"
                if state.get(key):
                    continue
                state[key] = True
                msg = (f"⚡ <b>{dot} SWEEP - {pair} ({direction} setup)</b>\n\n"
                       f"Price: {price:.{dec}f}\nZone: {zone_text}\n"
                       f"Confluence: {tfs}\n"
                       f"M5 Sweep: YES ✅\n"
                       f"Waiting for M1 direction + strong pattern...")
                buf = make_chart(df_m15, pair, zone_text, price, zone_lo, zone_hi)
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
                continue

        except Exception as e:
            print(pair, "error:", e)
            continue

    save_state(state)
    print("Done.")

if __name__ == "__main__":
    main()
