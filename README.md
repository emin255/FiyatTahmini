# ETH Fiyat Tahmini

Claude API kullanarak Ethereum fiyat tahmini yapar ve sonuçları Sepolia testnet'e kaydeder.

## Nasıl Çalışır

1. CoinGecko'dan 365 günlük ETH/USD verisi çekilir
2. RSI(14), MACD(12,26,9) hesaplanır, Fear & Greed endeksi eklenir
3. Walk-forward stratejiyle Claude'a her gün için indikatörler gönderilir, ertesi gün tahmini alınır
4. Tahminler gerçek fiyatlarla karşılaştırılır
5. Sonuçlar Sepolia'daki PriceLogger kontratına yazılır

## Kurulum

```bash
pip install -r requirements.txt
cp .env.example .env
# .env dosyasını doldurun
```

## Gerekli Ortam Değişkenleri

| Değişken | Açıklama |
|----------|----------|
| `ANTHROPIC_API_KEY` | Claude API anahtarı |
| `SEPOLIA_RPC_URL` | Sepolia RPC endpoint (Alchemy, Infura veya public) |
| `WALLET_PRIVATE_KEY` | İşlem imzalayacak cüzdanın private key'i |
| `CONTRACT_ADDRESS` | Deploy edilmiş PriceLogger kontrat adresi |

## Kullanım

```bash
# 1. Veri çek ve indikatörleri hesapla
python scripts/fetch_data.py

# 2. Claude ile tahmin yap
python scripts/predict.py

# 3. Doğruluk analizi ve grafik
python scripts/evaluate.py

# 4. Tahminleri Sepolia'ya yaz
python scripts/automate_contract.py

# 5. Kontratı oku
python scripts/read_contract.py
```

## Sonuçlar

Son 30 günlük walk-forward test:

| Metrik | Değer |
|--------|-------|
| MAE | $37.57 |
| RMSE | $48.35 |
| MAPE | %1.69 |

## Kontrat

`contracts/PriceLogger.sol` — Sepolia testnet'e deploy edilir. Her kayıt tahmin edilen fiyat, gerçek fiyat ve tarihi saklar.

Remix IDE ile deploy edip adresini `.env` dosyasına eklemek yeterli.

## Proje Yapısı

```
fiyatTahmini/
├── scripts/
│   ├── fetch_data.py        # Fiyat verisi + indikatör hesaplama
│   ├── predict.py           # Claude API ile walk-forward tahmin
│   ├── evaluate.py          # MAE/RMSE/MAPE analizi
│   ├── automate_contract.py # Sepolia'ya veri yazma
│   ├── read_contract.py     # Kontrat okuma
│   └── read_events.py       # Event log okuma
├── contracts/
│   └── PriceLogger.sol
├── requirements.txt
└── .env.example
```
