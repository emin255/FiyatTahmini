"""
Walk-forward stratejiyle ETH fiyat tahmini yapar.

Her test günü için Claude'a şunlar gönderilir:
  - Son 14 günlük kapanış fiyatı
  - O günkü RSI(14)
  - Son 3 günlük MACD (line, signal, hist)
  - O günkü Fear & Greed endeksi

10 snapshot tek bir Claude API çağrısında gönderilir.
Sonuçlar data/predictions.json'a kaydedilir.
"""

import json
import os
import re

import anthropic
from dotenv import load_dotenv

load_dotenv()

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
PRICES_FILE = os.path.join(DATA_DIR, "eth_prices.json")
OUTPUT_FILE = os.path.join(DATA_DIR, "predictions.json")

CONTEXT_DAYS = 335  # Tahmin öncesi bilinen gün sayısı
PREDICT_DAYS = 30   # Tahmin edilecek gün sayısı
PRICE_WINDOW = 14   # Her snapshot'a eklenecek fiyat geçmişi
MACD_WINDOW = 3     # Her snapshot'a eklenecek MACD gün sayısı


def build_snapshots(all_entries: list) -> tuple[list, list]:
    """Walk-forward snapshot'ları oluşturur.
    Returns: (snapshots, actual_entries)
    """
    actual_entries = all_entries[CONTEXT_DAYS:CONTEXT_DAYS + PREDICT_DAYS]
    snapshots = []

    for i in range(PREDICT_DAYS):
        # Bu snapshot için bilinen son index (tahmin hedefinden bir gün önce)
        last_known_idx = CONTEXT_DAYS - 1 + i

        # Son 14 günlük fiyat
        price_start = max(0, last_known_idx - PRICE_WINDOW + 1)
        price_window = [
            {"date": e["date"], "price": e["price"]}
            for e in all_entries[price_start:last_known_idx + 1]
        ]

        # Son 3 günlük MACD
        macd_start = max(0, last_known_idx - MACD_WINDOW + 1)
        macd_window = [
            {
                "date": e["date"],
                "macd_line": e["macd_line"],
                "macd_signal": e["macd_signal"],
                "macd_hist": e["macd_hist"],
            }
            for e in all_entries[macd_start:last_known_idx + 1]
        ]

        last = all_entries[last_known_idx]
        target_date = actual_entries[i]["date"]

        snapshots.append({
            "snapshot_id": i + 1,
            "predict_date": target_date,
            "last_known_date": last["date"],
            "last_14_closing_prices": price_window,
            "rsi_14": last["rsi_14"],
            "last_3_macd": macd_window,
            "fear_greed_value": last["fear_greed_value"],
            "fear_greed_label": last["fear_greed_label"],
        })

    return snapshots, actual_entries


def build_prompt(snapshots: list) -> str:
    snapshots_json = json.dumps(snapshots, indent=2)
    placeholder_lines = "\n    ".join(
        f'{{"snapshot_id": {i+1}, "date": "YYYY-MM-DD", "predicted_price": 0.00}}{"," if i < len(snapshots)-1 else ""}'
        for i in range(len(snapshots))
    )
    return f"""You are a cryptocurrency price analyst. You will receive {len(snapshots)} Ethereum (ETH/USD) market snapshots. Each snapshot contains indicators known BEFORE the `predict_date`. Predict the closing price for each `predict_date`.

Indicator guide:
- RSI(14): >70 overbought, <30 oversold, 50 = neutral
- MACD line vs signal: line above signal = bullish momentum
- MACD histogram: positive = growing bullish momentum, negative = bearish
- Fear & Greed (0-100): 0-24 Extreme Fear, 25-44 Fear, 45-55 Neutral, 56-74 Greed, 75-100 Extreme Greed

Market snapshots:
{snapshots_json}

Respond ONLY with valid JSON, no explanation, no markdown fences:
{{
  "predictions": [
    {placeholder_lines}
  ]
}}"""


def parse_predictions(text: str) -> list:
    text = text.strip()
    # Markdown kod bloğunu temizle
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    match = re.search(r'\{[\s\S]*\}', text)
    if not match:
        raise ValueError(f"JSON bulunamadı. Claude yanıtı:\n{text}")
    return json.loads(match.group())["predictions"]


def main():
    if not os.path.exists(PRICES_FILE):
        print(f"Hata: {PRICES_FILE} bulunamadı. Önce fetch_data.py çalıştırın.")
        return

    with open(PRICES_FILE) as f:
        all_entries = json.load(f)

    if len(all_entries) < CONTEXT_DAYS + PREDICT_DAYS:
        print(f"Hata: En az {CONTEXT_DAYS + PREDICT_DAYS} günlük veriye ihtiyaç var.")
        return

    snapshots, actual_entries = build_snapshots(all_entries)
    actual_map = {e["date"]: e["price"] for e in actual_entries}

    print(f"{PREDICT_DAYS} snapshot oluşturuldu. Claude'a gönderiliyor...")
    print(f"Strateji: walk-forward | RSI + MACD + Fear&Greed + {PRICE_WINDOW} günlük fiyat\n")

    prompt = build_prompt(snapshots)
    client = anthropic.Anthropic()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    response_text = message.content[0].text
    predictions = parse_predictions(response_text)

    # Gerçek fiyatları ekle
    for p in predictions:
        p["actual_price"] = actual_map.get(p["date"])

    output = {
        "model": "claude-sonnet-4-6",
        "strategy": "walk_forward_with_indicators",
        "context_days": CONTEXT_DAYS,
        "predict_days": PREDICT_DAYS,
        "indicators_used": ["rsi_14", "macd_12_26_9", "fear_greed"],
        "predictions": predictions,
    }

    with open(OUTPUT_FILE, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Tahminler kaydedildi -> {OUTPUT_FILE}\n")
    print(f"{'Tarih':<12} {'Tahmin':>12} {'Gerçek':>12} {'Fark %':>8}")
    print("-" * 48)
    for p in predictions:
        actual = p.get("actual_price")
        if actual:
            diff_pct = (p["predicted_price"] - actual) / actual * 100
            print(f"{p['date']:<12} ${p['predicted_price']:>10.2f} ${actual:>10.2f} {diff_pct:>+7.1f}%")
        else:
            print(f"{p['date']:<12} ${p['predicted_price']:>10.2f} {'N/A':>12}")


if __name__ == "__main__":
    main()
