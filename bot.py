import os
import io
import requests
import yfinance as yf
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytz
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
if not CHAT_ID:
    CHAT_ID = os.environ.get("CHAT_ID")

TIMEZONE = pytz.timezone("Africa/Lagos")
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
    url = (
        "https://api.telegram.org/bot"
        + TOKEN
        + "/sendMessage"
    )
    try:
        r = requests.post(
            url,
            data={
                "chat_id": CHAT_ID,
                "text": msg,
                "parse_mode": "HTML",
            },
            timeout=20,
        )
        print("Telegram text:", r.status_code)
    except Exception as e:
        print("send_text error:", e)

def send_photo(buf, caption):
    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return
    url = (
        "https://api.telegram.org/bot"
        + TOKEN
        + "/sendPhoto"
    )
    try:
        r = requests.post(
            url,
            data={
                "chat_id": CHAT_ID,
                "caption": caption,
                "parse_mode": "HTML",
            },
            files={
                "photo": (
                    "chart.png",
                    buf,
                    "image/png",
                )
            },
            timeout=30,
        )
        print("Telegram photo:", r.status_code)
        if r.status_code != 200:
            send_text(caption)
    except Exception as e:
        print("send_photo error:", e)
        send_text(caption)

def get_data(symbol, interval, period):
    try:
        df = yf.download(
            symbol,
            interval=interval,
            period=period,
            progress=False,
            auto_adjust=True,
        )
        if df is None:
            return None
        if df.empty:
            return None
        if isinstance(
            df.columns, pd.MultiIndex
        ):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
        return df
    except Exception as e:
        print(
            "Data error",
            symbol,
            interval,
            e,
        )
        return None

def get_sr_levels(df, lookback=60):
    if df is None:
        return []
    if len(df) < lookback:
        return []
    d = df.tail(lookback)
    levels = []
    n = len(d)
    for i in range(2, n - 2):
        low = float(d["Low"].iloc[i])
        high = float(d["High"].iloc[i])
        l1 = float(d["Low"].iloc[i - 1])
        l2 = float(d["Low"].iloc[i - 2])
        l3 = float(d["Low"].iloc[i + 1])
        l4 = float(d["Low"].iloc[i + 2])
        h1 = float(d["High"].iloc[i - 1])
        h2 = float(d["High"].iloc[i - 2])
        h3 = float(d["High"].iloc[i + 1])
        h4 = float(d["High"].iloc[i + 2])
        is_low = low < min(l1, l2, l3, l4)
        is_high = high > max(h1, h2, h3, h4)
        if is_low:
            levels.append((low, "SUPPORT"))
        if is_high:
            levels.append((high, "RESISTANCE"))
    return levels

def find_confluence(all_levels, tol_pct=0.15):
    zones = []
    used = set()
    for i in range(len(all_levels)):
        if i in used:
            continue
        p1 = all_levels[i][0]
        t1 = all_levels[i][1]
        tf1 = all_levels[i][2]
        group = [all_levels[i]]
        for j in range(len(all_levels)):
            if j <= i:
                continue
            if j in used:
                continue
            p2 = all_levels[j][0]
            t2 = all_levels[j][1]
            tf2 = all_levels[j][2]
            if tf2 == tf1:
                continue
            if t2 != t1:
                continue
            diff = abs(p2 - p1) / p1 * 100
            if diff <= tol_pct:
                group.append(all_levels[j])
                used.add(j)
        if len(group) >= 2:
            prices = []
            for g in group:
                prices.append(g[0])
            zone_lo = min(prices)
            zone_hi = max(prices)
            tfs = []
            for g in group:
                if g[2] not in tfs:
                    tfs.append(g[2])
            tfs_txt = "+".join(tfs)
            zones.append(
                (
                    zone_lo,
                    zone_hi,
                    t1,
                    tfs_txt,
                    len(group),
                )
            )
            used.add(i)
    return zones

def make_chart(
    df,
    pair,
    zone_text,
    price,
    zone_lo,
    zone_hi,
):
    d = df.tail(60).copy()
    buf = io.BytesIO()
    try:
        fig, ax = plt.subplots(
            figsize=(10, 5)
        )
        ax.set_facecolor("#111111")
        fig.patch.set_facecolor("#111111")
        for idx, row in d.iterrows():
            o = float(row["Open"])
            c = float(row["Close"])
            h = float(row["High"])
            l = float(row["Low"])
            color = "#26a69a"
            if c < o:
                color = "#ef5350"
            ax.plot(
                [idx, idx],
                [l, h],
                color=color,
                linewidth=1,
            )
            ax.plot(
                [idx, idx],
                [o, c],
                color=color,
                linewidth=4,
            )
        ax.axhline(
            zone_lo,
            color="#FFD700",
            linestyle="--",
            linewidth=1.5,
        )
        ax.axhline(
            zone_hi,
            color="#FFD700",
            linestyle="--",
            linewidth=1.5,
        )
        ax.axhline(
            price,
            color="#00BFFF",
            linestyle=":",
            linewidth=1,
        )
        ax.set_title(
            pair + " M15 - " + zone_text,
            color="white",
            fontsize=12,
        )
        ax.tick_params(
            colors="white",
            labelsize=8,
        )
        ax.grid(True, alpha=0.2)
        fig.autofmt_xdate()
        plt.tight_layout()
        plt.savefig(
            buf,
            format="png",
            dpi=120,
            facecolor=fig.get_facecolor(),
        )
        plt.close(fig)
        buf.seek(0)
    except Exception as e:
        print("chart error:", e)
        return None
    return buf

def main():
    now = datetime.now(TIMEZONE)
    print("Run at", now)
    print("TOKEN:", bool(TOKEN))
    print("CHAT_ID:", bool(CHAT_ID))
    if now.weekday() >= 5:
        print("Weekend - skip")
        return
    if now.hour < START_HOUR:
        print("Too early - skip")
        return
    if now.hour >= END_HOUR:
        print("Too late - skip")
        return
    for pair, symbol in PAIRS.items():
        try:
            print("Analysing", pair)
            df_m30 = get_data(symbol, "30m", "60d")
            df_m15 = get_data(symbol, "15m", "60d")
            df_m5 = get_data(symbol, "5m", "5d")
            df_m1 = get_data(symbol, "1m", "1d")
            if df_m15 is None:
                print(pair, "no M15")
                continue
            if len(df_m15) < 50:
                print(pair, "no M15")
                continue
            price = float(
                df_m15["Close"].iloc[-1]
            )
            all_levels = []
            for df, tf in [
                (df_m30, "M30"),
                (df_m15, "M15"),
                (df_m5, "M5"),
                (df_m1, "M1"),
            ]:
                if df is None:
                    continue
                for lvl, typ in get_sr_levels(df, 60):
                    all_levels.append(
                        (lvl, typ, tf)
                    )
            zones = find_confluence(
                all_levels,
                tol_pct=0.15,
            )
            if not zones:
                print(pair, "no confluence")
                continue
            nearest = None
            nearest_dist = 999999
            zone_text = ""
            for z in zones:
                zone_lo = z[0]
                zone_hi = z[1]
                typ = z[2]
                tfs = z[3]
                count = z[4]
                mid = (zone_lo + zone_hi) / 2
                dist = abs(price - mid) / price * 100
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest = z
                    zone_text = (
                        typ
                        + " "
                        + f"{zone_lo:.5f}"
                        + " - "
                        + f"{zone_hi:.5f}"
                        + " ["
                        + tfs
                        + " x"
                        + str(count)
                        + "]"
                    )
            print(
                pair,
                "price",
                f"{price:.5f}",
                "nearest",
                zone_text,
                "dist",
                f"{nearest_dist:.3f}%",
            )
            if nearest_dist > 0.20:
                print(pair, "too far")
                continue
            zone_lo = nearest[0]
            zone_hi = nearest[1]
            zone_type = nearest[2]
            zone_tfs = nearest[3]
            sweep = False
            sweep_dir = ""
            sweep_price = price
            for k in range(1, 4):
                candle = df_m15.iloc[-k]
                clow = float(candle["Low"])
                chigh = float(candle["High"])
                cclose = float(candle["Close"])
                if zone_type == "SUPPORT":
                    if clow < zone_lo:
                        if cclose > zone_lo:
                            sweep = True
                            sweep_dir = "BUY SWEEP"
                            sweep_price = clow
                            break
                else:
                    if chigh > zone_hi:
                        if cclose < zone_hi:
                            sweep = True
                            sweep_dir = "SELL SWEEP"
                            sweep_price = chigh
                            break
            confirmed = False
            confirm_dir = ""
            if sweep:
                if df_m1 is not None:
                    if len(df_m1) >= 3:
                        c1 = float(
                            df_m1["Close"].iloc[-1]
                        )
                        c3 = float(
                            df_m1["Close"].iloc[-3]
                        )
                        if "BUY" in sweep_dir:
                            if c1 > c3:
                                confirmed = True
                                confirm_dir = "BUY"
                        if "SELL" in sweep_dir:
                            if c1 < c3:
                                confirmed = True
                                confirm_dir = "SELL"
            buf = make_chart(
                df_m15,
                pair,
                zone_text,
                price,
                zone_lo,
                zone_hi,
            )
            if sweep and confirmed:
                stage = "GO"
                if confirm_dir == "BUY":
                    sl = sweep_price * 0.999
                    risk = price - sl
                    tp1 = price + risk * 1.5
                    tp2 = price + risk * 2.5
                    msg = (
                        "🚀 <b>GO TRADE - "
                        + pair
                        + " BUY 🟢</b>\n\n"
                        + "Price: "
                        + f"{price:.5f}\n"
                        + "Zone: "
                        + zone_text
                        + "\nSweep: YES ✅\n"
                        + "M1: YES ✅\n"
                        + "SL: "
                        + f"{sl:.5f}\n"
                        + "TP1: "
                        + f"{tp1:.5f}\n"
                        + "TP2: "
                        + f"{tp2:.5f}\n\n"
                        + "Risk 1% max."
                    )
                else:
                    sl = sweep_price * 1.001
                    risk = sl - price
                    tp1 = price - risk * 1.5
                    tp2 = price - risk * 2.5
                    msg = (
                        "🚀 <b>GO TRADE - "
                        + pair
                        + " SELL 🔴</b>\n\n"
                        + "Price: "
                        + f"{price:.5f}\n"
                        + "Zone: "
                        + zone_text
                        + "\nSweep: YES ✅\n"
                        + "M1: YES ✅\n"
                        + "SL: "
                        + f"{sl:.5f}\n"
                        + "TP1: "
                        + f"{tp1:.5f}\n"
                        + "TP2: "
                        + f"{tp2:.5f}\n\n"
                        + "Risk 1% max."
                    )
            elif sweep:
                stage = "SWEEP"
                msg = (
                    "⚡ <b>SWEEP ALERT - "
                    + pair
                    + "</b>\n\n"
                    + "Direction: "
                    + sweep_dir
                    + "\nPrice: "
                    + f"{price:.5f}\n"
                    + "Zone: "
                    + zone_text
                    + "\n\nWaiting for M1..."
                )
            else:
                stage = "READY"
                if zone_type == "SUPPORT":
                    dir_txt = "Watch for BUY 🟢"
                else:
                    dir_txt = "Watch for SELL 🔴"
                msg = (
                    "🟡 <b>GET READY - "
                    + pair
                    + "</b>\n\n"
                    + dir_txt
                    + "\nPrice: "
                    + f"{price:.5f}\n"
                    + "Zone: "
                    + zone_text
                    + "\nDistance: "
                    + f"{nearest_dist:.3f}%\n\n"
                    + "Waiting for Sweep + M1..."
                )
            print(pair, stage)
            if stage in ("GO", "READY"):
                if buf is not None:
                    send_photo(buf, msg)
                else:
                    send_text(msg)
            else:
                send_text(msg)
        except Exception as e:
            print(pair, "error:", e)
            continue
    print("Done.")

if __name__ == "__main__":
    main()
