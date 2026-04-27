"""
Belirli bir tarih aralığı için ETH/USD fiyatlarını ve indikatörleri çeker.

Kullanım:
  python fetch_historical.py --from 2023-08-01 --to 2024-07-30 --out data/eth_prices_summer2024.json

CoinGecko /market_chart/range endpointini kullanır.
"""

import argparse
import json
import os
import sys
import time
import requests
from datetime import datetime, timezone

# fetch_data.py'deki hesaplama fonksiyonlarını yeniden kullan
sys.path.insert(0, os.path.dirname(__file__))
from fetch_data import calculate_rsi, calculate_macd

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"
FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=0"


def fetch_eth_prices_range(from_date: str, to_date: str) -> list:
    """Binance ETHUSDT günlük kapanış fiyatlarını çeker (ücretsiz, auth gerektirmez)."""
    from_ms = int(datetime.strptime(from_date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
    to_ms   = int(datetime.strptime(to_date,   "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)

    print(f"Binance'dan {from_date} - {to_date} arası ETHUSDT verileri çekiliyor...")

    all_klines = []
    current_from = from_ms

    while current_from < to_ms:
        params = {
            "symbol": "ETHUSDT",
            "interval": "1d",
            "startTime": current_from,
            "endTime": to_ms,
            "limit": 1000,
        }
        for attempt in range(3):
            try:
                resp = requests.get(BINANCE_KLINES_URL, params=params, timeout=20)
                if resp.status_code == 429:
                    print("  Rate limit (429), 60s bekleniyor...")
                    time.sleep(60)
                    continue
                resp.raise_for_status()
                break
            except requests.RequestException as e:
                if attempt == 2:
                    raise
                print(f"  Hata: {e}, yeniden deneniyor...")
                time.sleep(10)

        batch = resp.json()
        if not batch:
            break
        all_klines.extend(batch)
        # Bir sonraki batch: son mumun kapanış zamanından +1ms
        current_from = batch[-1][6] + 1  # close_time + 1ms
        if len(batch) < 1000:
            break

    # Kline formatı: [open_time, open, high, low, close, volume, close_time, ...]
    seen = {}
    for k in all_klines:
        open_time_ms = k[0]
        close_price  = float(k[4])
        date_str = datetime.fromtimestamp(open_time_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        seen[date_str] = round(close_price, 2)

    entries = [{"date": d, "price": p} for d, p in sorted(seen.items())]
    # to_date dahil olmaması için son tarihi kontrol et
    entries = [e for e in entries if e["date"] <= to_date]
    print(f"  {len(entries)} günlük fiyat verisi alındı.")
    return entries


def fetch_fear_greed_all() -> dict:
    print("Fear & Greed endeksi (tüm geçmiş) çekiliyor...")
    try:
        resp = requests.get(FEAR_GREED_URL, timeout=20)
        resp.raise_for_status()
        raw = resp.json()
    except Exception as e:
        print(f"  Uyarı: F&G verisi alınamadı ({e}). None olarak devam ediliyor.")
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


def main():
    parser = argparse.ArgumentParser(description="Geçmiş ETH verilerini çek ve indikatörleri hesapla.")
    parser.add_argument("--from", dest="from_date", default="2023-08-01",
                        help="Başlangıç tarihi YYYY-MM-DD (varsayılan: 2023-08-01)")
    parser.add_argument("--to",   dest="to_date",   default="2024-07-30",
                        help="Bitiş tarihi YYYY-MM-DD (varsayılan: 2024-07-30)")
    parser.add_argument("--out", default=None,
                        help="Çıktı dosyası (varsayılan: data/eth_prices_<from>_<to>.json)")
    args = parser.parse_args()

    if args.out:
        out_file = args.out
    else:
        tag = f"{args.from_date}_{args.to_date}".replace("-", "")
        out_file = os.path.join(DATA_DIR, f"eth_prices_{tag}.json")

    os.makedirs(DATA_DIR, exist_ok=True)

    entries = fetch_eth_prices_range(args.from_date, args.to_date)
    fg_map  = fetch_fear_greed_all()

    prices_list = [e["price"] for e in entries]
    rsi_values  = calculate_rsi(prices_list)
    macd_line, macd_signal, macd_hist = calculate_macd(prices_list)

    for i, entry in enumerate(entries):
        entry["rsi_14"]       = rsi_values[i]
        entry["macd_line"]    = macd_line[i]
        entry["macd_signal"]  = macd_signal[i]
        entry["macd_hist"]    = macd_hist[i]
        fg = fg_map.get(entry["date"])
        entry["fear_greed_value"] = fg["value"] if fg else None
        entry["fear_greed_label"] = fg["label"] if fg else None

    with open(out_file, "w") as f:
        json.dump(entries, f, indent=2)

    print(f"\nVeri kaydedildi -> {out_file}")
    print(f"İlk gün : {entries[0]['date']}  ${entries[0]['price']}")
    print(f"Son gün : {entries[-1]['date']}  ${entries[-1]['price']}")
    print(f"Toplam  : {len(entries)} gün")


if __name__ == "__main__":
    main()
