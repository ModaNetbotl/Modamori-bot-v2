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
NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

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

def candle_strips(df):
    strips = []
    d = df.tail(200)
    lows, highs = d["Low"].values, d["High"].values
    w = 3
    for i in range(w, len(d) - w):
        row = d.iloc[i]
        o, c = float(row["Open"]), float(row["Close"])
        if lows[i] == min(lows[i - w:i + w + 1]):
            lo = float(row["Low"])
            hi = c if c > lo else o
            if hi > lo:
                strips.append({"type": "SUPPORT", "lo": lo, "hi": hi})
        if highs[i] == max(highs[i - w:i + w + 1]):
            hi = float(row["High"])
            lo = c if c < hi else o
            if hi > lo:
                strips.append({"type": "RESISTANCE", "lo": lo, "hi": hi})
    return strips

def confluence_zones(df_m30, df_m15, df_m5, df_m1):
    tf_strips = {"M15": candle_strips(df_m15),
                 "M5": candle_strips(df_m5),
                 "M1": candle_strips(df_m1)}
    zones = []
    for base in candle_strips(df_m30):
        lo, hi = base["lo"], base["hi"]
        tfs = ["M30"]
        for tf in ("M15", "M5", "M1"):
            best = None
            best_overlap = 0
            for s in tf_strips[tf]:
                if s["type"] != base["type"]:
                    continue
                o_lo = max(lo, s["lo"])
                o_hi = min(hi, s["hi"])
                if o_hi > o_lo and (o_hi - o_lo) > best_overlap:
                    best = (o_lo, o_hi)
                    best_overlap = o_hi - o_lo
            if best is not None:
                lo, hi = best
                tfs.append(tf)
        if "M5" in tfs and len(tfs) >= 3 and hi > lo:
            zones.append({"type": base["type"], "lo": lo, "hi": hi, "tfs": tfs})
    return zones

def nearest_zone(zones, price):
    best, best_dist = None, None
    for z in zones:
        width = z["hi"] - z["lo"]
        if z["type"] == "SUPPORT" and price < z["lo"] - width:
            continue
        if z["type"] == "RESISTANCE" and price > z["hi"] + width:
            continue
        if z["lo"] <= price <= z["hi"]:
            dist = 0.0
        else:
            dist = min(abs(price - z["lo"]), abs(price - z["hi"]))
        if best_dist is None or dist < best_dist:
            best, best_dist = z, dist
    return best, best_dist

def trend_of(df):
    # Swing structure only: HH+HL = UP, LH+LL = DOWN
    d = df.tail(120)
    lows, highs = d["Low"].values, d["High"].values
    swing_highs, swing_lows = [], []
    w = 3
    for i in range(w, len(d) - w):
        if highs[i] == max(highs[i - w:i + w + 1]):
            swing_highs.append(float(highs[i]))
        if lows[i] == min(lows[i - w:i + w + 1]):
            swing_lows.append(float(lows[i]))
    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return "FLAT"
    if swing_highs[-1] > swing_highs[-2] and swing_lows[-1] > swing_lows[-2]:
        return "UP"
    if swing_highs[-1] < swing_highs[-2] and swing_lows[-1] < swing_lows[-2]:
        return "DOWN"
    return "FLAT"

def find_fvgs(df, direction):
    # Bullish FVG: candle1 high < candle3 low, gap between them
    # Bearish FVG: candle1 low > candle3 high
    # Unfilled: price has not traded through the far edge since
    fvgs = []
    d = df.tail(200).reset_index(drop=True)
    for i in range(2, len(d)):
        if direction == "CALL":
            lo = float(d["High"].iloc[i - 2])
            hi = float(d["Low"].iloc[i])
            if hi > lo:
                after = d["Low"].iloc[i + 1:]
                if after.empty or float(after.min()) > lo:
                    fvgs.append({"lo": lo, "hi": hi, "idx": i})
        else:
            lo = float(d["High"].iloc[i])
            hi = float(d["Low"].iloc[i - 2])
            if hi > lo:
                after = d["High"].iloc[i + 1:]
                if after.empty or float(after.max()) < hi:
                    fvgs.append({"lo": lo, "hi": hi, "idx": i})
    return fvgs

def fvg_overlaps_zone(fvgs, zone):
    for f in fvgs:
        if max(f["lo"], zone["lo"]) < min(f["hi"], zone["hi"]):
            return f
    return None

def liquidity_pool(df_m15, zone):
    # Equal swing lows at support / equal swing highs at resistance
    d = df_m15.tail(200)
    lows, highs = d["Low"].values, d["High"].values
    width = zone["hi"] - zone["lo"]
    points = []
    w = 3
    for i in range(w, len(d) - w):
        if zone["type"] == "SUPPORT" and lows[i] == min(lows[i - w:i + w + 1]):
            if abs(float(lows[i]) - zone["lo"]) <= width:
                points.append(float(lows[i]))
        if zone["type"] == "RESISTANCE" and highs[i] == max(highs[i - w:i + w + 1]):
            if abs(float(highs[i]) - zone["hi"]) <= width:
                points.append(float(highs[i]))
    return len(points) >= 2

def check_sweep_m5(df_m5, zone):
    # Returns the sweep candle row, or None
    if len(df_m5) < 6:
        return None
    width = zone["hi"] - zone["lo"]
    for _, row in df_m5.tail(4).iloc[:-1].iterrows():
        if zone["type"] == "SUPPORT":
            if row["Low"] < zone["lo"] and row["Close"] > zone["lo"] \
                    and row["Low"] >= zone["lo"] - width * 2:
                return row
        else:
            if row["High"] > zone["hi"] and row["Close"] < zone["hi"] \
                    and row["High"] <= zone["hi"] + width * 2:
                return row
    return None

def sweep_into_fvg(sweep_row, fvgs, zone):
    if sweep_row is None:
        return None
    for f in fvgs:
        overlaps_zone = max(f["lo"], zone["lo"]) < min(f["hi"], zone["hi"])
        sweep_touched = float(sweep_row["Low"]) <= f["hi"] \
            and float(sweep_row["High"]) >= f["lo"]
        if overlaps_zone and sweep_touched:
            return f
    return None

def m1_micro_fvg(df_m1, direction):
    # Recent unfilled M1 FVG in trade direction, near current price
    d = df_m1.tail(12).reset_index(drop=True)
    price = float(d["Close"].iloc[-1])
    for i in range(len(d) - 1, 1, -1):
        if direction == "CALL":
            lo = float(d["High"].iloc[i - 2])
            hi = float(d["Low"].iloc[i])
            if hi > lo and lo <= price:
                return {"lo": lo, "hi": hi}
        else:
            lo = float(d["High"].iloc[i])
            hi = float(d["Low"].iloc[i - 2])
            if hi > lo and hi >= price:
                return {"lo": lo, "hi": hi}
    return None

def check_pattern(df_m1, zone_type):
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
            if cl0 < o0 and cl1 > o1 and cl1 >= o0 and o1 <= cl0 \
                    and cl2 > o2 and cl2 > cl1:
                return "Three Outside Up"
            if cl1 < o1 and body1 >= avg_body * 0.8 \
                    and o2 < float(c1["Low"]) \
                    and cl2 > o2 and cl2 > (o1 + cl1) / 2 and cl2 < o1:
                return "Piercing Line"
            if body2 > 0 and lower2 >= body2 * 2 and upper2 <= body2 * 0.5 \
                    and lower2 >= avg_body * 0.8:
                return "Hammer"
            if body1 <= avg_body * 0.7 and cl2 > o2 \
                    and body2 >= avg_body * 0.8 \
                    and cl2 >= o1 and o2 <= cl1:
                return "Bullish Engulfing after Base"
        else:
            if cl0 > o0 and cl1 < o1 and cl1 <= o0 and o1 >= cl0 \
                    and cl2 < o2 and cl2 < cl1:
                return "Three Outside Down"
            if cl1 > o1 and body1 >= avg_body * 0.8 \
                    and o2 > float(c1["High"]) \
                    and cl2 < o2 and cl2 < (o1 + cl1) / 2 and cl2 > o1:
                return "Dark Cloud Cover"
            if body2 > 0 and upper2 >= body2 * 2 and lower2 <= body2 * 0.5 \
                    and upper2 >= avg_body * 0.8:
                return "Gravestone Doji"
            if body1 <= avg_body * 0.7 and cl2 < o2 \
                    and body2 >= avg_body * 0.8 \
                    and cl2 <= o1 and o2 >= cl1:
                return "Bearish Engulfing after Base"
    return None

def fetch_news():
    try:
        r = requests.get(NEWS_URL, timeout=20,
                         headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200:
            events = r.json()
            print("News events loaded:", len(events))
            return events
        print("News fetch status:", r.status_code)
    except Exception as e:
        print("News fetch error:", e)
    return []

def news_block(events, symbol):
    # High impact only, 30 min before to 30 min after,
    # for either currency in the pair
    currencies = symbol.split("/")
    now = now_lagos()
    for ev in events:
        if ev.get("impact") != "High":
            continue
        if ev.get("country") not in currencies:
            continue
        try:
            when = datetime.fromisoformat(ev["date"]).astimezone(TZ)
        except Exception:
            continue
        if abs((when - now).total_seconds()) <= 30 * 60:
            return f"{ev.get('country')} {ev.get('title')} {when.strftime('%H:%M')}"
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
    events = fetch_news()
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
            zones = confluence_zones(df_m30, df_m15, df_m5, df_m1)
            zone, dist = nearest_zone(zones, price)
            if zone is None:
                print(symbol, "no aligned M30/M15/M5/M1 zone near price")
                continue
            dec = decimals(symbol)
            zone_lo, zone_hi = zone["lo"], zone["hi"]
            width = zone_hi - zone_lo
            direction = "CALL" if zone["type"] == "SUPPORT" else "PUT"
            dot = "🟢" if direction == "CALL" else "🔴"
            conf = "+".join(zone["tfs"])
            inside = zone_lo - width <= price <= zone_hi + width

            trend30 = trend_of(df_m30)
            trend15 = trend_of(df_m15)
            trend_ok = (direction == "CALL" and trend30 != "DOWN" and trend15 != "DOWN") or \
                       (direction == "PUT" and trend30 != "UP" and trend15 != "UP")

            m15_fvg = fvg_overlaps_zone(find_fvgs(df_m15, direction), zone)
            pool = liquidity_pool(df_m15, zone)
            m15_ok = m15_fvg is not None or pool

            sweep_row = check_sweep_m5(df_m5, zone)
            m5_fvg = sweep_into_fvg(sweep_row, find_fvgs(df_m5, direction), zone)

            pattern = check_pattern(df_m1, zone["type"])
            m1_fvg = m1_micro_fvg(df_m1, direction)
            blocked = news_block(events, symbol)

            print(f"{symbol} price={price:.{dec}f} {zone['type']} "
                  f"{zone_lo:.{dec}f}-{zone_hi:.{dec}f} [{conf}] "
                  f"trend={trend30}/{trend15} m15_fvg={bool(m15_fvg)} pool={pool} "
                  f"inside={inside} m5_sweep={sweep_row is not None} "
                  f"m5_fvg={bool(m5_fvg)} pattern={pattern} "
                  f"m1_fvg={bool(m1_fvg)} news={blocked}")
            zone_text = f"{zone['type']} {zone_lo:.{dec}f} - {zone_hi:.{dec}f} [{conf}]"

            if trend_ok and m15_ok and sweep_row is not None and m5_fvg \
                    and pattern and m1_fvg and inside:
                if blocked:
                    print(symbol, "GO blocked by news:", blocked)
                    continue
                key = f"go-{symbol}-{today}-{now_lagos().hour}-{bucket}"
                if state.get(key):
                    continue
                expiry = now_lagos() + timedelta(minutes=5)
                m15_text = "M15 FVG" if m15_fvg else "Liquidity pool"
                msg = (f"{dot} GO {direction} {symbol}\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\nTrend: M30 {trend30} / M15 {trend15}\n"
                       f"{m15_text}: {zone_lo:.{dec}f} - {zone_hi:.{dec}f}\n"
                       f"Sweep: M5 into FVG {m5_fvg['lo']:.{dec}f} - {m5_fvg['hi']:.{dec}f}\n"
                       f"Pattern: {pattern}\n"
                       f"M1 FVG: {m1_fvg['lo']:.{dec}f} - {m1_fvg['hi']:.{dec}f}\n"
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

            if trend_ok and m15_ok and sweep_row is not None and m5_fvg and inside:
                key = f"sweep-{symbol}-{hour}"
                if state.get(key):
                    continue
                msg = (f"{dot} SWEEP {symbol} ({direction} setup)\nPrice: {price:.{dec}f}\n"
                       f"Zone: {zone_text}\n"
                       f"M5 sweep into FVG confirmed, watch M1 pattern + micro FVG\n"
                       f"Time: {now_lagos().strftime('%H:%M')}")
                if send_chart(symbol, df_m1, zone_lo, zone_hi, msg):
                    state[key] = True
                continue
        except Exception as e:
            print(symbol, "error:", e)
    save_state(state)
    print("Done.")

if __name__ == "__main__":
    run_once()
