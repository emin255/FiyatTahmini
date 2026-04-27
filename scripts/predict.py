"""
Walk-forward stratejiyle ETH fiyat yönü tahmini yapar.

Her test günü için Claude'a şunlar gönderilir:
  - Son 14 günlük kapanış fiyatı
  - O günkü RSI(14)
  - Son 3 günlük MACD (line, signal, hist)
  - O günkü Fear & Greed endeksi

Claude'dan fiyat değil, bir sonraki günün fiyatı bugünkünden
yüksek mi (UP) yoksa düşük mü (DOWN) olacağı istenir.
10 snapshot tek bir Claude API çağrısında gönderilir.
Sonuçlar data/predictions.json'a kaydedilir.
"""

import argparse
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

        # Tarihleri gizle: Claude'un eğitim verisiyle eşleştirmesini engellemek için
        # gerçek tarihler yerine göreceli etiketler kullanılır.
        anon_prices = [
            {"gun": f"gun_{j+1}", "price": e["price"]}
            for j, e in enumerate(price_window)
        ]
        anon_macd = [
            {
                "gun": f"gun_{PRICE_WINDOW - MACD_WINDOW + j + 1}",
                "macd_line": e["macd_line"],
                "macd_signal": e["macd_signal"],
                "macd_hist": e["macd_hist"],
            }
            for j, e in enumerate(macd_window)
        ]

        snapshots.append({
            "snapshot_id": i + 1,
            "last_known_price": last["price"],
            "last_14_closing_prices": anon_prices,
            "rsi_14": last["rsi_14"],
            "last_3_macd": anon_macd,
            "fear_greed_value": last["fear_greed_value"],
            "fear_greed_label": last["fear_greed_label"],
            # Gerçek tarihler sadece sonuç eşleştirme için saklanır, Claude'a gönderilmez
            "_predict_date": target_date,
            "_last_known_date": last["date"],
        })

    return snapshots, actual_entries


def build_prompt(snapshots: list) -> str:
    # _predict_date ve _last_known_date alanlarını Claude'a göndermeden çıkar
    clean_snapshots = [
        {k: v for k, v in s.items() if not k.startswith("_")}
        for s in snapshots
    ]
    snapshots_json = json.dumps(clean_snapshots, indent=2)
    placeholder_lines = "\n    ".join(
        f'{{"snapshot_id": {i+1}, "direction": "UP"}}{"," if i < len(snapshots)-1 else ""}'
        for i in range(len(snapshots))
    )
    return f"""You are a cryptocurrency price analyst. You will receive {len(snapshots)} Ethereum (ETH/USD) market snapshots. Each snapshot contains only technical indicators and recent price history — no dates are provided. Your task: based solely on the indicators and price pattern, predict whether the NEXT day's closing price will be HIGHER or LOWER than `last_known_price`.

Indicator guide:
- RSI(14): >70 overbought, <30 oversold, 50 = neutral
- MACD line vs signal: line above signal = bullish momentum
- MACD histogram: positive = growing bullish momentum, negative = bearish
- Fear & Greed (0-100): 0-24 Extreme Fear, 25-44 Fear, 45-55 Neutral, 56-74 Greed, 75-100 Extreme Greed

Respond with "UP" if the next day's price will be higher than `last_known_price`, or "DOWN" if it will be lower.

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
    preds = json.loads(match.group())["predictions"]
    # direction değerini büyük harfe normalize et
    for p in preds:
        p["direction"] = p.get("direction", "").upper()
        if p["direction"] not in ("UP", "DOWN"):
            raise ValueError(f"Geçersiz direction değeri: {p['direction']}")
    return preds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prices", default=PRICES_FILE, help="Fiyat veri dosyası")
    parser.add_argument("--output", default=OUTPUT_FILE, help="Çıktı dosyası")
    args = parser.parse_args()

    prices_file = args.prices
    output_file = args.output

    if not os.path.exists(prices_file):
        print(f"Hata: {prices_file} bulunamadı.")
        return

    with open(prices_file) as f:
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

    # snapshot_id üzerinden gerçek tarih ve fiyat eşleştir
    sid_to_snapshot = {s["snapshot_id"]: s for s in snapshots}
    for p in predictions:
        snap = sid_to_snapshot.get(p["snapshot_id"])
        predict_date     = snap["_predict_date"]     if snap else None
        last_known_price = snap["last_known_price"]  if snap else None
        actual_price     = actual_map.get(predict_date)

        p["date"]             = predict_date
        p["last_known_price"] = last_known_price
        p["actual_price"]     = actual_price
        if actual_price is not None and last_known_price is not None:
            p["actual_direction"] = "UP" if actual_price > last_known_price else "DOWN"
            p["correct"] = p["direction"] == p["actual_direction"]
        else:
            p["actual_direction"] = None
            p["correct"] = None

    output = {
        "model": "claude-sonnet-4-6",
        "strategy": "walk_forward_direction",
        "context_days": CONTEXT_DAYS,
        "predict_days": PREDICT_DAYS,
        "indicators_used": ["rsi_14", "macd_12_26_9", "fear_greed"],
        "predictions": predictions,
    }

    with open(output_file, "w") as f:
        json.dump(output, f, indent=2)

    correct_count = sum(1 for p in predictions if p.get("correct") is True)
    total = sum(1 for p in predictions if p.get("correct") is not None)

    print(f"Tahminler kaydedildi -> {output_file}\n")
    print(f"{'Tarih':<12} {'Önceki Fiyat':>14} {'Tahmin':>8} {'Gerçek':>8} {'Sonuç':>8}")
    print("-" * 54)
    for p in predictions:
        actual_dir = p.get("actual_direction") or "N/A"
        sonuc = ("DOGRU" if p.get("correct") else "YANLIS") if p.get("correct") is not None else "N/A"
        print(f"{p['date']:<12} ${p['last_known_price']:>12.2f} {p['direction']:>8} {actual_dir:>8} {sonuc:>8}")

    if total:
        print(f"\nDogruluk: {correct_count}/{total} = %{correct_count/total*100:.1f}")


if __name__ == "__main__":
    main()
