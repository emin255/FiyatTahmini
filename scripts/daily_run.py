"""
Günlük otomatik ETH yön tahmini scripti.

Her gün çalıştırılır:
  1. Güncel fiyat verisini çeker (fetch_data.py mantığı)
  2. Bekleyen tahminin sonucunu kontrol eder (dün doğru muydu?)
  3. Yarın için yeni tahmin üretir
  4. Her şeyi data/predictions_log.json dosyasına kaydeder

Cron örneği (her gün 23:30'da):
  30 23 * * * cd /home/muhammmeteminkaragoz/fiyatTahmini && python3 scripts/daily_run.py >> logs/daily.log 2>&1
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import anthropic
import requests
from dotenv import load_dotenv


def wait_for_internet(timeout_minutes: int = 10, interval: int = 15):
    """İnternet bağlantısı gelene kadar bekler. timeout_minutes sonra vazgeçer."""
    deadline = time.time() + timeout_minutes * 60
    attempt = 0
    while time.time() < deadline:
        try:
            requests.get("https://api.alternative.me", timeout=5)
            if attempt > 0:
                print(f"  Internet baglantisi saglandi.")
            return True
        except Exception:
            attempt += 1
            print(f"  Internet yok, {interval}s sonra tekrar denenecek... ({attempt}. deneme)")
            time.sleep(interval)
    print(f"  {timeout_minutes} dakika beklendi, internet baglantisi saglanamadi. Cikiliyor.")
    return False

load_dotenv()

BASE_DIR    = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR    = os.path.join(BASE_DIR, "data")
LOG_DIR     = os.path.join(BASE_DIR, "logs")
PRICES_FILE = os.path.join(DATA_DIR, "eth_prices.json")
LOG_FILE    = os.path.join(DATA_DIR, "predictions_log.json")

PRICE_WINDOW = 14
MACD_WINDOW  = 3

os.makedirs(LOG_DIR, exist_ok=True)


# ── Fiyat verisi çekme ───────────────────────────────────────────────────────

def fetch_prices() -> list:
    """fetch_data.py'deki mantığı inline çalıştırır."""
    sys.path.insert(0, os.path.dirname(__file__))
    from fetch_data import calculate_rsi, calculate_macd

    url = ("https://api.coingecko.com/api/v3/coins/ethereum/market_chart"
           "?vs_currency=usd&days=365&interval=daily")
    fg_url = "https://api.alternative.me/fng/?limit=400"

    print("[1/3] Fiyat verisi çekiliyor...")
    for attempt in range(3):
        try:
            resp = requests.get(url, timeout=20)
            if resp.status_code == 429:
                print("  Rate limit, 60s bekleniyor...")
                time.sleep(60)
                continue
            resp.raise_for_status()
            break
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(15)

    raw = resp.json()
    seen = {}
    for ts_ms, price in raw["prices"]:
        d = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        seen[d] = round(price, 2)
    entries = [{"date": d, "price": p} for d, p in sorted(seen.items())]

    try:
        fg_resp = requests.get(fg_url, timeout=20)
        fg_resp.raise_for_status()
        fg_map = {}
        for item in fg_resp.json().get("data", []):
            d = datetime.fromtimestamp(int(item["timestamp"]), tz=timezone.utc).strftime("%Y-%m-%d")
            fg_map[d] = {"value": int(item["value"]), "label": item["value_classification"]}
    except Exception:
        fg_map = {}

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

    with open(PRICES_FILE, "w") as f:
        json.dump(entries, f, indent=2)

    print(f"  Son gün: {entries[-1]['date']}  ${entries[-1]['price']}")
    return entries


# ── Log yönetimi ─────────────────────────────────────────────────────────────

def load_log() -> list:
    if not os.path.exists(LOG_FILE):
        return []
    with open(LOG_FILE) as f:
        return json.load(f)


def save_log(log: list):
    with open(LOG_FILE, "w") as f:
        json.dump(log, f, indent=2)


# ── Bekleyen tahmini güncelle ────────────────────────────────────────────────

def resolve_pending(log: list, entries: list):
    """Log'daki en son girişin actual_direction'ı null ise günceller."""
    if not log:
        return

    last = log[-1]
    if last.get("actual_direction") is not None:
        return  # Zaten çözülmüş

    predict_date = last["predict_date"]
    price_map = {e["date"]: e["price"] for e in entries}

    if predict_date not in price_map:
        print(f"[2/3] {predict_date} fiyatı henüz mevcut değil, sonuç bekliyor.")
        return

    actual_price  = price_map[predict_date]
    ref_price     = last["last_known_price"]
    actual_dir    = "UP" if actual_price > ref_price else "DOWN"
    correct       = last["direction"] == actual_dir

    last["actual_price"]     = actual_price
    last["actual_direction"] = actual_dir
    last["correct"]          = correct
    last["resolved_at"]      = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    sonuc = "DOGRU" if correct else "YANLIS"
    print(f"[2/3] {predict_date} sonucu: tahmin={last['direction']}  "
          f"gercek={actual_dir}  ${ref_price:.2f} -> ${actual_price:.2f}  [{sonuc}]")


# ── Yarın için tahmin ────────────────────────────────────────────────────────

def build_snapshot(entries: list) -> dict:
    last = entries[-1]
    price_window = [
        {"gun": f"gun_{i+1}", "price": e["price"]}
        for i, e in enumerate(entries[-PRICE_WINDOW:])
    ]
    macd_window = [
        {
            "gun": f"gun_{PRICE_WINDOW - MACD_WINDOW + i + 1}",
            "macd_line":   e["macd_line"],
            "macd_signal": e["macd_signal"],
            "macd_hist":   e["macd_hist"],
        }
        for i, e in enumerate(entries[-MACD_WINDOW:])
    ]
    return {
        "last_known_price":       last["price"],
        "last_14_closing_prices": price_window,
        "rsi_14":                 last["rsi_14"],
        "last_3_macd":            macd_window,
        "fear_greed_value":       last["fear_greed_value"],
        "fear_greed_label":       last["fear_greed_label"],
        "_last_known_date": last["date"],
        "_predict_date": (
            datetime.strptime(last["date"], "%Y-%m-%d") + timedelta(days=1)
        ).strftime("%Y-%m-%d"),
    }


def predict(snapshot: dict) -> str:
    clean = {k: v for k, v in snapshot.items() if not k.startswith("_")}
    prompt = f"""You are a cryptocurrency price analyst. Below is one Ethereum (ETH/USD) market snapshot containing only technical indicators and recent price history — no dates are provided. Based solely on these indicators and price pattern, predict whether the NEXT day's closing price will be HIGHER or LOWER than `last_known_price`.

Indicator guide:
- RSI(14): >70 overbought, <30 oversold, 50 = neutral
- MACD line vs signal: line above signal = bullish momentum
- MACD histogram: positive = growing bullish momentum, negative = bearish
- Fear & Greed (0-100): 0-24 Extreme Fear, 25-44 Fear, 45-55 Neutral, 56-74 Greed, 75-100 Extreme Greed

Market snapshot:
{json.dumps(clean, indent=2)}

Respond ONLY with valid JSON, no explanation, no markdown fences:
{{"direction": "UP"}}"""

    client = anthropic.Anthropic()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=64,
        messages=[{"role": "user", "content": prompt}],
    )
    text = message.content[0].text.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    match = re.search(r'\{[\s\S]*\}', text)
    if not match:
        raise ValueError(f"JSON bulunamadı: {text}")
    direction = json.loads(match.group()).get("direction", "").upper()
    if direction not in ("UP", "DOWN"):
        raise ValueError(f"Geçersiz direction: {direction}")
    return direction


# ── Özet rapor ───────────────────────────────────────────────────────────────

def print_summary(log: list):
    resolved = [e for e in log if e.get("actual_direction") is not None]
    if not resolved:
        print("\nHenüz sonuçlanmış tahmin yok.")
        return
    correct = sum(1 for e in resolved if e["correct"])
    print(f"\n{'='*45}")
    print(f"GENEL DOGRULUK: {correct}/{len(resolved)} = %{correct/len(resolved)*100:.1f}")
    print(f"{'='*45}")
    print(f"{'Tarih':<12} {'Ref $':>9} {'Tahmin':>8} {'Gercek':>8} {'Sonuc':>8}")
    print("-" * 49)
    for e in resolved[-10:]:  # Son 10 sonuç
        s = "DOGRU" if e["correct"] else "YANLIS"
        print(f"{e['predict_date']:<12} ${e['last_known_price']:>7.2f} "
              f"{e['direction']:>8} {e['actual_direction']:>8} {s:>8}")
    pending = [e for e in log if e.get("actual_direction") is None]
    if pending:
        p = pending[-1]
        print(f"\nBEKLEYEN: {p['predict_date']} icin {p['direction']} tahmini var")


# ── Ana akış ─────────────────────────────────────────────────────────────────

def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"\n{'='*45}")
    print(f"ETH Gunluk Tahmin  |  {now}")
    print(f"{'='*45}")

    if not wait_for_internet():
        sys.exit(1)

    entries = fetch_prices()
    log = load_log()

    # Bekleyen tahmini güncelle
    resolve_pending(log, entries)

    # Bugün için zaten tahmin var mı?
    snapshot = build_snapshot(entries)
    predict_date = snapshot["_predict_date"]
    already_predicted = any(e["predict_date"] == predict_date for e in log)

    if already_predicted:
        print(f"[3/3] {predict_date} icin tahmin zaten mevcut, atlanıyor.")
    else:
        print(f"[3/3] {predict_date} icin tahmin uretiliyor...")
        direction = predict(snapshot)
        entry = {
            "predict_date":      predict_date,
            "last_known_date":   snapshot["_last_known_date"],
            "last_known_price":  snapshot["last_known_price"],
            "direction":         direction,
            "actual_price":      None,
            "actual_direction":  None,
            "correct":           None,
            "created_at":        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "resolved_at":       None,
            "indicators": {
                "rsi_14":           snapshot["rsi_14"],
                "macd_hist":        snapshot["last_3_macd"][-1]["macd_hist"],
                "fear_greed_value": snapshot["fear_greed_value"],
                "fear_greed_label": snapshot["fear_greed_label"],
            },
        }
        log.append(entry)
        arrow = "YUKARI (UP)" if direction == "UP" else "ASAGI (DOWN)"
        print(f"  TAHMiN: {predict_date} -> {arrow}  (ref: ${snapshot['last_known_price']:.2f})")

    save_log(log)
    print_summary(log)
    print(f"\nLog kaydedildi -> {LOG_FILE}")


if __name__ == "__main__":
    main()
