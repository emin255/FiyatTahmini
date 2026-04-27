"""
Bir sonraki gün için ETH yön tahmini yapar.
Tarihleri gizleyerek (kör mod) Claude'a gönderir.
Sonucu data/predictions_next.json dosyasına kaydeder.
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone

import anthropic
from dotenv import load_dotenv

load_dotenv()

DATA_DIR    = os.path.join(os.path.dirname(__file__), "..", "data")
PRICES_FILE = os.path.join(DATA_DIR, "eth_prices.json")
OUTPUT_FILE = os.path.join(DATA_DIR, "predictions_next.json")

PRICE_WINDOW = 14
MACD_WINDOW  = 3


def build_snapshot(all_entries: list) -> dict:
    last = all_entries[-1]

    price_window = [
        {"gun": f"gun_{i+1}", "price": e["price"]}
        for i, e in enumerate(all_entries[-PRICE_WINDOW:])
    ]
    macd_window = [
        {
            "gun": f"gun_{PRICE_WINDOW - MACD_WINDOW + i + 1}",
            "macd_line":   e["macd_line"],
            "macd_signal": e["macd_signal"],
            "macd_hist":   e["macd_hist"],
        }
        for i, e in enumerate(all_entries[-MACD_WINDOW:])
    ]

    return {
        "snapshot_id": 1,
        "last_known_price": last["price"],
        "last_14_closing_prices": price_window,
        "rsi_14": last["rsi_14"],
        "last_3_macd": macd_window,
        "fear_greed_value": last["fear_greed_value"],
        "fear_greed_label": last["fear_greed_label"],
        # Metadata (Claude'a gönderilmez)
        "_last_known_date": last["date"],
        "_predict_date": (
            datetime.strptime(last["date"], "%Y-%m-%d") + timedelta(days=1)
        ).strftime("%Y-%m-%d"),
    }


def build_prompt(snapshot: dict) -> str:
    clean = {k: v for k, v in snapshot.items() if not k.startswith("_")}
    return f"""You are a cryptocurrency price analyst. Below is one Ethereum (ETH/USD) market snapshot containing only technical indicators and recent price history — no dates are provided. Based solely on these indicators and price pattern, predict whether the NEXT day's closing price will be HIGHER or LOWER than `last_known_price`.

Indicator guide:
- RSI(14): >70 overbought, <30 oversold, 50 = neutral
- MACD line vs signal: line above signal = bullish momentum
- MACD histogram: positive = growing bullish momentum, negative = bearish
- Fear & Greed (0-100): 0-24 Extreme Fear, 25-44 Fear, 45-55 Neutral, 56-74 Greed, 75-100 Extreme Greed

Market snapshot:
{json.dumps(clean, indent=2)}

Respond ONLY with valid JSON, no explanation, no markdown fences:
{{"direction": "UP"}}"""


def parse_direction(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    match = re.search(r'\{[\s\S]*\}', text)
    if not match:
        raise ValueError(f"JSON bulunamadı. Claude yanıtı:\n{text}")
    direction = json.loads(match.group()).get("direction", "").upper()
    if direction not in ("UP", "DOWN"):
        raise ValueError(f"Geçersiz direction: {direction}")
    return direction


def main():
    with open(PRICES_FILE) as f:
        all_entries = json.load(f)

    snapshot = build_snapshot(all_entries)
    last_known_date = snapshot["_last_known_date"]
    predict_date    = snapshot["_predict_date"]
    last_price      = snapshot["last_known_price"]

    print(f"Son bilinen gün : {last_known_date}  ${last_price}")
    print(f"Tahmin günü     : {predict_date}")
    print(f"RSI(14)         : {snapshot['rsi_14']}")
    print(f"MACD Hist       : {snapshot['last_3_macd'][-1]['macd_hist']}")
    print(f"Fear & Greed    : {snapshot['fear_greed_value']} ({snapshot['fear_greed_label']})")
    print("\nClaude'a gönderiliyor (tarihsiz/kör mod)...\n")

    client = anthropic.Anthropic()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=64,
        messages=[{"role": "user", "content": build_prompt(snapshot)}],
    )

    direction = parse_direction(message.content[0].text)

    result = {
        "model": "claude-sonnet-4-6",
        "mode": "blind_no_dates",
        "last_known_date": last_known_date,
        "last_known_price": last_price,
        "predict_date": predict_date,
        "direction": direction,
        "actual_direction": None,
        "correct": None,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    with open(OUTPUT_FILE, "w") as f:
        json.dump(result, f, indent=2)

    arrow = "⬆ YUKARI" if direction == "UP" else "⬇ ASAGI"
    print(f"TAHMİN: {predict_date} günü fiyat {arrow} olacak")
    print(f"(Referans fiyat: ${last_price})")
    print(f"\nKaydedildi -> {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
