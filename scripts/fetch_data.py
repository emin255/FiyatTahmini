"""
CoinGecko API'den son 90 günlük ETH/USD kapanış fiyatlarını çeker.
RSI(14), MACD(12,26,9) hesaplar ve Fear & Greed endeksini ekler.
Sonucu data/eth_prices.json dosyasına kaydeder.
"""

import json
import os
import requests
from datetime import datetime, timezone

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
OUTPUT_FILE = os.path.join(DATA_DIR, "eth_prices.json")

COINGECKO_URL = (
    "https://api.coingecko.com/api/v3/coins/ethereum/market_chart"
    "?vs_currency=usd&days=365&interval=daily"
)
FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=400"


# ── İndikatör Hesaplamaları ─────────────────────────────────────────────────

def calculate_rsi(prices: list, period: int = 14) -> list:
    """Wilder'ın yumuşatma yöntemiyle RSI hesaplar.
    İlk `period` eleman None döner.
    """
    n = len(prices)
    rsi = [None] * n
    if n <= period:
        return rsi

    gains, losses = [], []
    for i in range(1, period + 1):
        diff = prices[i] - prices[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _rsi_from_avg(ag, al):
        if al == 0:
            return 100.0
        return round(100.0 - (100.0 / (1.0 + ag / al)), 4)

    rsi[period] = _rsi_from_avg(avg_gain, avg_loss)

    for i in range(period + 1, n):
        diff = prices[i] - prices[i - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        rsi[i] = _rsi_from_avg(avg_gain, avg_loss)

    return rsi


def calculate_ema(prices: list, period: int) -> list:
    """Standart EMA (alpha = 2/(period+1)). İlk period-1 eleman None."""
    n = len(prices)
    if n < period:
        return [None] * n

    alpha = 2.0 / (period + 1)
    result = [None] * (period - 1)
    seed = sum(prices[:period]) / period
    result.append(seed)

    for price in prices[period:]:
        result.append(result[-1] * (1 - alpha) + price * alpha)

    return result


def calculate_macd(prices: list, fast: int = 12, slow: int = 26, signal: int = 9):
    """MACD(12,26,9) hesaplar.
    Returns: (macd_line, macd_signal, macd_hist) - her biri prices ile aynı uzunlukta list.
    MACD line -> ilk geçerli index: slow-1 (25)
    Signal    -> ilk geçerli index: slow-1 + signal-1 (33)
    """
    ema_fast = calculate_ema(prices, fast)
    ema_slow = calculate_ema(prices, slow)

    n = len(prices)
    macd_line = [None] * n
    for i in range(slow - 1, n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line[i] = round(ema_fast[i] - ema_slow[i], 4)

    # Signal = EMA(9) hesabı yalnızca geçerli MACD değerleri üzerinden
    valid_macd = [v for v in macd_line if v is not None]
    ema_signal_vals = calculate_ema(valid_macd, signal)

    macd_signal = [None] * n
    macd_hist = [None] * n
    offset = slow - 1  # macd_line'ın ilk geçerli olduğu index
    for j, sig in enumerate(ema_signal_vals):
        orig_i = offset + j
        macd_signal[orig_i] = round(sig, 4) if sig is not None else None
        if sig is not None and macd_line[orig_i] is not None:
            macd_hist[orig_i] = round(macd_line[orig_i] - sig, 4)

    return macd_line, macd_signal, macd_hist


# ── Veri Çekme ──────────────────────────────────────────────────────────────

def fetch_eth_prices() -> list:
    print("CoinGecko API'den ETH fiyat verisi çekiliyor...")
    response = requests.get(COINGECKO_URL, timeout=15)
    response.raise_for_status()

    raw = response.json()
    prices_raw = raw["prices"]  # [[timestamp_ms, price], ...]

    seen = {}
    for ts_ms, price in prices_raw:
        date_str = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        seen[date_str] = round(price, 2)

    entries = [{"date": d, "price": p} for d, p in sorted(seen.items())]
    print(f"  {len(entries)} günlük fiyat verisi alındı.")
    return entries


def fetch_fear_greed() -> dict:
    """alternative.me API'den F&G endeksini çeker.
    Returns: {date_str: {"value": int, "label": str}}
    """
    print("Fear & Greed endeksi çekiliyor...")
    try:
        response = requests.get(FEAR_GREED_URL, timeout=15)
        response.raise_for_status()
        raw = response.json()
    except Exception as e:
        print(f"  Uyarı: Fear & Greed verisi alınamadı ({e}). None olarak devam ediliyor.")
        return {}

    result = {}
    for item in raw.get("data", []):
        ts = int(item["timestamp"])
        date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        result[date_str] = {
            "value": int(item["value"]),
            "label": item["value_classification"],
        }
    print(f"  {len(result)} günlük F&G verisi alındı.")
    return result


# ── Ana Akış ────────────────────────────────────────────────────────────────

def main():
    os.makedirs(DATA_DIR, exist_ok=True)

    entries = fetch_eth_prices()
    fg_map = fetch_fear_greed()

    # İndikatörleri hesapla
    prices_list = [e["price"] for e in entries]
    rsi_values = calculate_rsi(prices_list)
    macd_line, macd_signal, macd_hist = calculate_macd(prices_list)

    # Her girişi zenginleştir
    for i, entry in enumerate(entries):
        entry["rsi_14"] = rsi_values[i]
        entry["macd_line"] = macd_line[i]
        entry["macd_signal"] = macd_signal[i]
        entry["macd_hist"] = macd_hist[i]
        fg = fg_map.get(entry["date"])
        entry["fear_greed_value"] = fg["value"] if fg else None
        entry["fear_greed_label"] = fg["label"] if fg else None

    with open(OUTPUT_FILE, "w") as f:
        json.dump(entries, f, indent=2)

    print(f"\nZenginleştirilmiş veri kaydedildi -> {OUTPUT_FILE}")
    print(f"İlk gün : {entries[0]['date']}  ${entries[0]['price']}")
    print(f"Son gün : {entries[-1]['date']}  ${entries[-1]['price']}")
    print(f"\nÖrnek (son gün göstergeleri):")
    last = entries[-1]
    print(f"  RSI(14)     : {last['rsi_14']}")
    print(f"  MACD Line   : {last['macd_line']}")
    print(f"  MACD Signal : {last['macd_signal']}")
    print(f"  MACD Hist   : {last['macd_hist']}")
    print(f"  Fear & Greed: {last['fear_greed_value']} ({last['fear_greed_label']})")


if __name__ == "__main__":
    main()
