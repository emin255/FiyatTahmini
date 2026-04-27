"""
predictions.json dosyasını okuyarak yön tahminlerinin doğruluğunu hesaplar.
Doğruluk oranı, doğru/yanlış dağılımı yazdırır ve grafik kaydeder.
"""

import json
import os

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
PREDICTIONS_FILE = os.path.join(DATA_DIR, "predictions.json")


def calc_metrics(predictions: list[dict]) -> dict:
    valid = [p for p in predictions if p.get("correct") is not None]
    if not valid:
        return {}

    n = len(valid)
    correct = sum(1 for p in valid if p["correct"])
    wrong = n - correct
    accuracy = correct / n * 100

    up_preds = [p for p in valid if p["direction"] == "UP"]
    down_preds = [p for p in valid if p["direction"] == "DOWN"]
    up_correct = sum(1 for p in up_preds if p["correct"])
    down_correct = sum(1 for p in down_preds if p["correct"])

    return {
        "n": n,
        "correct": correct,
        "wrong": wrong,
        "accuracy": accuracy,
        "up_total": len(up_preds),
        "up_correct": up_correct,
        "down_total": len(down_preds),
        "down_correct": down_correct,
    }


def print_report(data: dict, metrics: dict):
    preds = data["predictions"]
    print(f"\nModel   : {data['model']}")
    print(f"Strateji: {data.get('strategy', 'N/A')}")
    indicators = ", ".join(data.get("indicators_used", []))
    if indicators:
        print(f"Göstergeler: {indicators}")
    print(f"\n{'Tarih':<12} {'Önceki Fiyat':>14} {'Tahmin':>8} {'Gerçek':>8} {'Sonuç':>8}")
    print("-" * 54)

    for p in preds:
        actual_dir = p.get("actual_direction") or "N/A"
        last_price = p.get("last_known_price")
        price_str = f"${last_price:>10.2f}" if last_price is not None else f"{'N/A':>11}"
        if p.get("correct") is not None:
            sonuc = "DOGRU" if p["correct"] else "YANLIS"
        else:
            sonuc = "N/A"
        print(f"{p['date']:<12} {price_str} {p['direction']:>8} {actual_dir:>8} {sonuc:>8}")

    if metrics:
        print(f"\n--- Metrikler ({metrics['n']} gün) ---")
        print(f"Dogruluk         : {metrics['correct']}/{metrics['n']} = %{metrics['accuracy']:.1f}")
        print(f"Dogru tahmin     : {metrics['correct']}")
        print(f"Yanlis tahmin    : {metrics['wrong']}")
        if metrics["up_total"]:
            print(f"UP  tahmini      : {metrics['up_correct']}/{metrics['up_total']} dogru  (%{metrics['up_correct']/metrics['up_total']*100:.1f})")
        if metrics["down_total"]:
            print(f"DOWN tahmini     : {metrics['down_correct']}/{metrics['down_total']} dogru  (%{metrics['down_correct']/metrics['down_total']*100:.1f})")


def plot_results(data: dict, metrics: dict):
    try:
        import matplotlib.pyplot as plt
        import matplotlib.patches as mpatches
    except ImportError:
        print("\nmatplotlib yüklü değil, grafik atlanıyor.")
        return

    valid = [p for p in data["predictions"] if p.get("correct") is not None]
    if not valid:
        return

    dates = [p["date"] for p in valid]
    colors = ["green" if p["correct"] else "red" for p in valid]
    labels = [p["direction"] for p in valid]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8))

    # Üst grafik: her günün doğru/yanlış durumu
    bars = ax1.bar(dates, [1] * len(valid), color=colors, edgecolor="white", width=0.8)
    for bar, label in zip(bars, labels):
        ax1.text(bar.get_x() + bar.get_width() / 2, 0.5, label,
                 ha="center", va="center", fontsize=7, color="white", fontweight="bold")
    ax1.set_title("ETH/USD: Yön Tahmini Doğruluğu (Yeşil=Doğru, Kırmızı=Yanlış)")
    ax1.set_ylabel("Tahmin")
    ax1.set_yticks([])
    plt.setp(ax1.get_xticklabels(), rotation=45, ha="right", fontsize=8)

    # Alt grafik: kümülatif doğruluk
    cumulative = []
    for i, p in enumerate(valid, 1):
        correct_so_far = sum(1 for pp in valid[:i] if pp["correct"])
        cumulative.append(correct_so_far / i * 100)
    ax2.plot(dates, cumulative, marker="o", color="steelblue", linewidth=2)
    ax2.axhline(y=50, color="gray", linestyle="--", linewidth=1, label="Rastgele (%50)")
    if metrics:
        ax2.axhline(y=metrics["accuracy"], color="orange", linestyle="-.",
                    linewidth=1, label=f"Genel doğruluk (%{metrics['accuracy']:.1f})")
    ax2.set_title("Kümülatif Doğruluk (%)")
    ax2.set_ylabel("Doğruluk (%)")
    ax2.set_ylim(0, 100)
    ax2.legend()
    plt.setp(ax2.get_xticklabels(), rotation=45, ha="right", fontsize=8)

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
    plot_results(data, metrics)


if __name__ == "__main__":
    main()
