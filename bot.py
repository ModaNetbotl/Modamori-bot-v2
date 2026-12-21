
import os
import io
import time
import requests
import yfinance as yf
import pandas as pd
import numpy as np
import mplfinance as mpf
import pytz
from datetime import datetime, timedelta


# ==========================================
# 1. TELEGRAM CONFIGURATION
# ==========================================

TOKEN = (
    os.environ.get("TELEGRAM_TOKEN")
    or os.environ.get("TOKEN")
    or os.environ.get("BOT_TOKEN")
    or os.environ.get("TELEGRAM_BOT_TOKEN")
    or os.environ.get("BOTTOKEN")
)

CHAT_ID = os.environ.get("CHAT_ID")


# ==========================================
# 2. CURRENCY PAIRS
# ==========================================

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


# ==========================================
# 3. AUTOMATIC SCHEDULER SETTINGS
# ==========================================

TIMEZONE = pytz.timezone("Africa/Lagos")

RUN_INTERVAL_MINUTES = 15

START_HOUR = 8
END_HOUR = 22

ALERT_COOLDOWN_MINUTES = 60

# Stores previously sent alerts while the
# Python process remains running.
LAST_ALERTS = {}


# ==========================================
# 4. TELEGRAM MESSAGE FUNCTIONS
# ==========================================

def send_text(msg):

    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    try:
        response = requests.post(
            url,
            data={
                "chat_id": CHAT_ID,
                "text": msg,
                "parse_mode": "HTML"
            },
            timeout=20
        )

        response.raise_for_status()

        print("Telegram text sent successfully")

    except Exception as e:
        print("send_text error:", e)


def send_photo(buf, caption):

    if not TOKEN or not CHAT_ID:
        print("Missing TOKEN/CHAT_ID")
        return

    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"

    try:
        response = requests.post(
            url,
            data={
                "chat_id": CHAT_ID,
                "caption": caption,
                "parse_mode": "HTML"
            },
            files={
                "photo": ("chart.png", buf, "image/png")
            },
            timeout=30
        )

        response.raise_for_status()

        print("Telegram chart sent successfully")

    except Exception as e:
        print("send_photo error:", e)


# ==========================================
# 5. DUPLICATE ALERT PROTECTION
# ==========================================

def should_send_alert(
    pair,
    stage,
    direction,
    zone_text
):

    now = datetime.now(TIMEZONE)

    alert_key = (
        pair,
        stage,
        direction,
        zone_text
    )

    previous_alert = LAST_ALERTS.get(alert_key)

    if previous_alert is not None:

        elapsed = (
            now - previous_alert
        ).total_seconds() / 60

        if elapsed < ALERT_COOLDOWN_MINUTES:

            print(
                f"{pair}: Duplicate {stage} suppressed. "
                f"{elapsed:.1f} minutes elapsed."
            )

            return False

    LAST_ALERTS[alert_key] = now

    return True


# ==========================================
# 6. MARKET DATA
# ==========================================

def get_data(symbol, interval, period):

    try:

        df = yf.download(
            symbol,
            interval=interval,
            period=period,
            progress=False,
            auto_adjust=False
        )

        if df is None or df.empty:
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df.dropna()

        return df

    except Exception as e:

        print(
            f"Data error {symbol} {interval}: {e}"
        )

        return None


# ==========================================
# 7. SUPPORT AND RESISTANCE
# ==========================================

def get_sr_levels(df, lookback=50):

    if df is None or len(df) < lookback:
        return []

    d = df.tail(lookback)

    low = float(d["Low"].min())

    high = float(d["High"].max())

    return [
        (low, "SUPPORT"),
        (high, "RESISTANCE")
    ]


# ==========================================
# 8. MULTI-TIMEFRAME CONFLUENCE
# ==========================================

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

            tfs = "+".join(
                sorted(
                    set(x[2] for x in group),
                    key=lambda x: [
                        "M30",
                        "M15",
                        "M5",
                        "M2",
                        "M1"
                    ].index(x)
                    if x in [
                        "M30",
                        "M15",
                        "M5",
                        "M2",
                        "M1"
                    ] else 99
                )
            )

            zones.append(
                (
                    zone_lo,
                    zone_hi,
                    group[0][1],
                    tfs,
                    len(group)
                )
            )

            used.add(i)

    return zones


# ==========================================
# 9. CHART GENERATION
# ==========================================

def make_chart(
    df,
    pair,
    zone_text,
    price,
    zone_lo,
    zone_hi
):

    d = df.tail(60).copy()

    buf = io.BytesIO()

    try:

        hlines = [
            zone_lo,
            zone_hi,
            price
        ]

        colors = [
            "#FFC300",
            "#FFC300",
            "black"
        ]

        styles = [
            "-",
            "-",
            ":"
        ]

        mpf.plot(
            d,
            type="candle",
            style="charles",
            title=f"{pair} M15 - {zone_text}",
            ylabel="Price",
            hlines=dict(
                hlines=hlines,
                colors=colors,
                linestyle=styles,
                linewidths=[2, 2, 1]
            ),
            savefig=dict(
                fname=buf,
                dpi=120,
                bbox_inches="tight"
            )
        )

        buf.seek(0)

    except Exception as e:

        print("chart error:", e)

        return None

    return buf


# ==========================================
# 10. MAIN FOREX ANALYSIS
# ==========================================

def main():

    now = datetime.now(TIMEZONE)

    print(
        f"\nRun at {now.strftime('%Y-%m-%d %H:%M:%S')}"
    )

    print(
        "S/R Confluence M30/M15/M5/M2/M1"
    )

    print(
        f"TOKEN found: {bool(TOKEN)} "
        f"CHAT_ID found: {bool(CHAT_ID)}"
    )

    for pair, symbol in PAIRS.items():

        try:

            print(f"\nAnalysing {pair}...")

            # Market data from Yahoo Finance

            df_m30 = get_data(
                symbol, "30m", "60d"
            )

            df_m15 = get_data(
                symbol, "15m", "60d"
            )

            df_m5 = get_data(
                symbol, "5m", "60d"
            )

            df_m2 = get_data(
                symbol, "2m", "60d"
            )

            df_m1 = get_data(
                symbol, "1m", "7d"
            )

            if df_m15 is None or len(df_m15) < 50:

                print(f"{pair} no M15 data")

                continue

            price = float(
                df_m15["Close"].iloc[-1]
            )

            # Collect timeframe levels

            all_levels = []

            for df, tf in [
                (df_m30, "M30"),
                (df_m15, "M15"),
                (df_m5, "M5"),
                (df_m2, "M2"),
                (df_m1, "M1")
            ]:

                if df is None:
                    continue

                for lvl, typ in get_sr_levels(df, 50):

                    all_levels.append(
                        (lvl, typ, tf)
                    )

            # Find confluence zones

            zones = find_confluence(
                all_levels,
                tol_pct=0.15
            )

            if not zones:

                print(
                    f"{pair} no confluence zone"
                )

                continue

            # Find nearest zone

            nearest = None

            nearest_dist = 999999

            zone_text = ""

            for (
                zone_lo,
                zone_hi,
                typ,
                tfs,
                count
            ) in zones:

                mid = (zone_lo + zone_hi) / 2

                dist = (
                    abs(price - mid) / price * 100
                )

                if dist < nearest_dist:

                    nearest_dist = dist

                    nearest = (
                        zone_lo,
                        zone_hi,
                        typ,
                        tfs,
                        count
                    )

                    zone_text = (
                        f"{typ} "
                        f"{zone_lo:.5f} - "
                        f"{zone_hi:.5f} "
                        f"[{tfs} x{count}]"
                    )

            print(
                f"{pair} price={price:.5f} "
                f"nearest={zone_text} "
                f"dist={nearest_dist:.3f}%"
            )

            if nearest_dist > 0.20:

                print(
                    f"{pair} too far, skip"
                )

                continue

            (
                zone_lo,
                zone_hi,
                zone_type,
                zone_tfs,
                zone_count
            ) = nearest

            # ==================================
            # LIQUIDITY SWEEP DETECTION
            # ==================================

            sweep = False

            sweep_dir = ""

            last = df_m15.iloc[-1]

            if zone_type == "SUPPORT":

                if (
                    float(last["Low"]) < zone_lo
                    and
                    float(last["Close"]) > zone_lo
                ):

                    sweep = True

                    sweep_dir = "BUY SWEEP"

            else:

                if (
                    float(last["High"]) > zone_hi
                    and
                    float(last["Close"]) < zone_hi
                ):

                    sweep = True

                    sweep_dir = "SELL SWEEP"

            # ==================================
            # M1 CONFIRMATION
            # ==================================

            confirmed = False

            confirm_dir = ""

            if sweep:

                if df_m1 is not None and len(df_m1) >= 3:

                    c1 = float(
                        df_m1["Close"].iloc[-1]
                    )

                    c3 = float(
                        df_m1["Close"].iloc[-3]
                    )

                    if (
                        "BUY" in sweep_dir
                        and c1 > c3
                    ):

                        confirmed = True

                        confirm_dir = "BUY"

                    if (
                        "SELL" in sweep_dir
                        and c1 < c3
                    ):

                        confirmed = True

                        confirm_dir = "SELL"

            # ==================================
            # GENERATE CHART
            # ==================================

            buf = make_chart(
                df_m15,
                pair,
                zone_text,
                price,
                zone_lo,
                zone_hi
            )

            # ==================================
            # ALERT STAGE
            # ==================================

            if sweep and confirmed:

                stage = "GO"

                if confirm_dir == "BUY":

                    msg = (
                        f"🚀 <b>GO TRADE - {pair}</b>\n\n"
                        f"Direction: <b>BUY 🟢</b>\n"
                        f"Price: {price:.5f}\n"
                        f"Zone: {zone_text}\n"
                        f"Sweep: YES ✅\n"
                        f"M1 Confirmation: YES ✅\n\n"
                        f"SL: Below sweep low\n"
                        f"TP: Next Resistance"
                    )

                else:

                    msg = (
                        f"🚀 <b>GO TRADE - {pair}</b>\n\n"
                        f"Direction: <b>SELL 🔴</b>\n"
                        f"Price: {price:.5f}\n"
                        f"Zone: {zone_text}\n"
                        f"Sweep: YES ✅\n"
                        f"M1 Confirmation: YES ✅\n\n"
                        f"SL: Above sweep high\n"
                        f"TP: Next Support"
                    )

            elif sweep:

                stage = "SWEEP"

                msg = (
                    f"⚡ <b>SWEEP ALERT - {pair}</b>\n\n"
                    f"Direction: {sweep_dir}\n"
                    f"Price: {price:.5f}\n"
                    f"Zone: {zone_text}\n\n"
                    f"Waiting for M1 confirmation..."
                )

            else:

                stage = "READY"

                if zone_type == "SUPPORT":

                    dir_txt = "Watch for BUY 🟢"

                else:

                    dir_txt = "Watch for SELL 🔴"

                msg = (
                    f"🟡 <b>GET READY - {pair}</b>\n\n"
                    f"{dir_txt}\n"
                    f"Price: {price:.5f}\n"
                    f"Zone: {zone_text}\n"
                    f"Distance: {nearest_dist:.3f}%\n\n"
                    f"Confluence: {zone_tfs}\n"
                    f"Waiting for Sweep + M1 confirmation..."
                )

            print(
                f"{pair} {stage}"
            )

            # ==================================
            # DUPLICATE ALERT CHECK
            # ==================================

            if stage == "GO":

                alert_direction = confirm_dir

            elif stage == "SWEEP":

                alert_direction = sweep_dir

            else:

                alert_direction = zone_type

            if should_send_alert(
                pair,
                stage,
                alert_direction,
                zone_text
            ):

                if stage in ("GO", "READY"):

                    if buf is not None:

                        send_photo(
                            buf,
                            msg
                        )

                    else:

                        send_text(msg)

                else:

                    send_text(msg)

        except Exception as e:

            print(
                f"{pair} error: {e}"
            )

            continue

    print("\nForex analysis completed.")


# ==========================================
# 11. NEXT EXECUTION TIME
# ==========================================

def get_next_run(now):

    # Monday to Friday

    if now.weekday() < 5:

        start = now.replace(
            hour=START_HOUR,
            minute=0,
            second=0,
            microsecond=0
        )

        end = now.replace(
            hour=END_HOUR,
            minute=0,
            second=0,
            microsecond=0
        )

        if now <= start:

            return start

        if now <= end:

            elapsed_minutes = int(
                (now - start).total_seconds() // 60
            )

            next_minutes = (
                (elapsed_minutes + RUN_INTERVAL_MINUTES - 1)
                // RUN_INTERVAL_MINUTES
            ) * RUN_INTERVAL_MINUTES

            candidate = start + timedelta(
                minutes=next_minutes
            )

            if candidate <= end:

                return candidate

    # Find next weekday at 08:00

    next_day = now + timedelta(days=1)

    while next_day.weekday() >= 5:

        next_day += timedelta(days=1)

    return next_day.replace(
        hour=START_HOUR,
        minute=0,
        second=0,
        microsecond=0
    )


# ==========================================
# 12. AUTOMATIC SCHEDULER
# ==========================================

def automatic_scheduler():

    print("\n================================")

    print("PRIVATE FOREX BOT STARTED")

    print("Frequency: Every 15 minutes")

    print("Days: Monday to Friday")

    print("Hours: 08:00 - 22:00")

    print("Timezone: Africa/Lagos")

    print("Duplicate protection: 60 minutes")

    print("================================\n")

    if not TOKEN or not CHAT_ID:

        print(
            "WARNING: Telegram TOKEN or CHAT_ID missing."
        )

    while True:

        try:

            now = datetime.now(TIMEZONE)

            next_run = get_next_run(now)

            print(
                f"Next execution: "
                f"{next_run.strftime('%A %d-%m-%Y %H:%M:%S')}"
            )

            wait_seconds = (
                next_run - now
            ).total_seconds()

            if wait_seconds > 0:

                time.sleep(wait_seconds)

            # Check operating day and hours

            execution_time = datetime.now(TIMEZONE)

            if execution_time.weekday() >= 5:

                continue

            if not (
                START_HOUR
                <= execution_time.hour
                <= END_HOUR
            ):

                continue

            print(
                "\nSTARTING SCHEDULED FOREX ANALYSIS..."
            )

            main()

            print(
                "\nSCHEDULED ANALYSIS FINISHED."
            )

            print(
                "================================\n"
            )

        except KeyboardInterrupt:

            print(
                "\nForex bot manually stopped."
            )

            break

        except Exception as e:

            print(
                "Scheduler error:",
                e
            )

            time.sleep(10)


# ==========================================
# 13. START BOT
# ==========================================

if __name__ == "__main__":

    automatic_scheduler()
