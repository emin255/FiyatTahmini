"""
predictions.json dosyasını okuyarak tahmin doğruluğunu hesaplar.
MAE, RMSE, MAPE metriklerini yazdırır ve grafik kaydeder.
"""

import json
import os
import math

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
PREDICTIONS_FILE = os.path.join(DATA_DIR, "predictions.json")


def calc_metrics(predictions: list[dict]) -> dict:
    valid = [p for p in predictions if p.get("actual_price") is not None]
    if not valid:
        return {}

    n = len(valid)
    errors = [p["predicted_price"] - p["actual_price"] for p in valid]
    abs_errors = [abs(e) for e in errors]
    pct_errors = [abs(e) / p["actual_price"] * 100 for e, p in zip(errors, valid)]

    mae = sum(abs_errors) / n
    rmse = math.sqrt(sum(e**2 for e in errors) / n)
    mape = sum(pct_errors) / n

    return {"mae": mae, "rmse": rmse, "mape": mape, "n": n}


def print_report(data: dict, metrics: dict):
    preds = data["predictions"]
    print(f"\nModel   : {data['model']}")
    print(f"Strateji: {data.get('strategy', 'N/A')}")
    indicators = ", ".join(data.get("indicators_used", []))
    if indicators:
        print(f"Göstergeler: {indicators}")
    print(f"\n{'Tarih':<12} {'Tahmin':>12} {'Gerçek':>12} {'Fark':>10} {'Fark %':>8}")
    print("-" * 58)

    for p in preds:
        actual = p.get("actual_price")
        if actual:
            diff = p["predicted_price"] - actual
            diff_pct = diff / actual * 100
            print(
                f"{p['date']:<12} ${p['predicted_price']:>10.2f} "
                f"${actual:>10.2f} ${diff:>+8.2f} {diff_pct:>+7.1f}%"
            )
        else:
            print(f"{p['date']:<12} ${p['predicted_price']:>10.2f} {'N/A':>12}")

    if metrics:
        print(f"\n--- Metrikler ({metrics['n']} gün) ---")
        print(f"MAE  (Ortalama Mutlak Hata) : ${metrics['mae']:.2f}")
        print(f"RMSE (Kare Ortalama Hata)   : ${metrics['rmse']:.2f}")
        print(f"MAPE (Ortalama Yüzde Hata)  : %{metrics['mape']:.2f}")


def plot_results(data: dict):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\nmatplotlib yüklü değil, grafik atlanıyor.")
        return

    valid = [p for p in data["predictions"] if p.get("actual_price") is not None]
    if not valid:
        return

    dates = [p["date"] for p in valid]
    predicted = [p["predicted_price"] for p in valid]
    actual = [p["actual_price"] for p in valid]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(dates, actual, marker="o", label="Gerçek Fiyat", color="steelblue")
    ax.plot(dates, predicted, marker="s", linestyle="--", label="Claude Tahmini", color="orange")
    ax.set_title("ETH/USD: Claude Tahmini vs Gerçek Fiyat")
    ax.set_xlabel("Tarih")
    ax.set_ylabel("Fiyat (USD)")
    ax.legend()
    plt.xticks(rotation=45)
    plt.tight_layout()

    out_path = os.path.join(DATA_DIR, "evaluation.png")
    plt.savefig(out_path)
    print(f"\nGrafik kaydedildi -> {out_path}")


def main():
    if not os.path.exists(PREDICTIONS_FILE):
        print(f"Hata: {PREDICTIONS_FILE} bulunamadı. Önce predict.py çalıştırın.")
        return

    with open(PREDICTIONS_FILE) as f:
        data = json.load(f)

    metrics = calc_metrics(data["predictions"])
    print_report(data, metrics)
    plot_results(data)


if __name__ == "__main__":
    main()
