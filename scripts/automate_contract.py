"""
Sepolia'daki PriceLogger kontratına tahmin ve gerçek fiyatları yazar.
predictions.json dosyasındaki verileri kontrata gönderir.

Gereksinimler (.env):
  SEPOLIA_RPC_URL      - Infura/Alchemy Sepolia RPC endpoint
  WALLET_PRIVATE_KEY   - İşlem imzalayacak cüzdanın private key'i
  CONTRACT_ADDRESS     - Deploy edilmiş PriceLogger kontrat adresi
"""

import json
import os

from web3 import Web3
from dotenv import load_dotenv

load_dotenv()

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
PREDICTIONS_FILE = os.path.join(DATA_DIR, "predictions.json")

# PriceLogger ABI (yalnızca kullanılan fonksiyonlar)
CONTRACT_ABI = [
    {
        "inputs": [
            {"internalType": "int256", "name": "predicted", "type": "int256"},
            {"internalType": "int256", "name": "actual",    "type": "int256"},
            {"internalType": "string", "name": "date",      "type": "string"},
        ],
        "name": "logPrice",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "getEntryCount",
        "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "getAllEntries",
        "outputs": [
            {
                "components": [
                    {"internalType": "uint256", "name": "timestamp",      "type": "uint256"},
                    {"internalType": "int256",  "name": "predictedPrice", "type": "int256"},
                    {"internalType": "int256",  "name": "actualPrice",    "type": "int256"},
                    {"internalType": "string",  "name": "date",           "type": "string"},
                ],
                "internalType": "struct PriceLogger.PriceEntry[]",
                "name": "",
                "type": "tuple[]",
            }
        ],
        "stateMutability": "view",
        "type": "function",
    },
]


def price_to_cents(price: float) -> int:
    """$2150.75 -> 215075"""
    return int(round(price * 100))


def connect() -> tuple:
    rpc_url = os.getenv("SEPOLIA_RPC_URL")
    private_key = os.getenv("WALLET_PRIVATE_KEY")
    contract_address = os.getenv("CONTRACT_ADDRESS")

    if not all([rpc_url, private_key, contract_address]):
        raise EnvironmentError(
            ".env dosyasında SEPOLIA_RPC_URL, WALLET_PRIVATE_KEY ve "
            "CONTRACT_ADDRESS tanımlanmış olmalı."
        )

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise ConnectionError(f"Sepolia'ya bağlanılamadı: {rpc_url}")

    account = w3.eth.account.from_key(private_key)
    contract = w3.eth.contract(
        address=Web3.to_checksum_address(contract_address),
        abi=CONTRACT_ABI,
    )
    return w3, account, contract


def log_predictions(predictions: list[dict], w3, account, contract):
    chain_id = w3.eth.chain_id
    nonce = w3.eth.get_transaction_count(account.address)

    for i, p in enumerate(predictions):
        actual = p.get("actual_price")
        if actual is None:
            print(f"[{p['date']}] Gerçek fiyat yok, atlanıyor.")
            continue

        predicted_cents = price_to_cents(p["predicted_price"])
        actual_cents = price_to_cents(actual)

        tx = contract.functions.logPrice(
            predicted_cents, actual_cents, p["date"]
        ).build_transaction({
            "chainId": chain_id,
            "from": account.address,
            "nonce": nonce + i,
            "gas": 200_000,
            "gasPrice": w3.eth.gas_price,
        })

        signed = account.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        print(f"[{p['date']}] TX gönderildi: {tx_hash.hex()}")

        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        status = "OK" if receipt.status == 1 else "HATA"
        print(f"           Blok: {receipt.blockNumber} | Durum: {status}")


def show_contract_entries(contract):
    count = contract.functions.getEntryCount().call()
    print(f"\nKontratta toplam {count} kayıt var.")
    if count == 0:
        return
    entries = contract.functions.getAllEntries().call()
    print(f"\n{'Tarih':<12} {'Tahmin (cent)':>14} {'Gerçek (cent)':>14}")
    print("-" * 44)
    for e in entries:
        print(f"{e[3]:<12} {e[1]:>14} {e[2]:>14}")


def main():
    if not os.path.exists(PREDICTIONS_FILE):
        print(f"Hata: {PREDICTIONS_FILE} bulunamadı. Önce predict.py çalıştırın.")
        return

    with open(PREDICTIONS_FILE) as f:
        data = json.load(f)

    predictions = data["predictions"]

    w3, account, contract = connect()
    print(f"Bağlantı OK | Cüzdan: {account.address}")
    print(f"Chain ID: {w3.eth.chain_id} | Bakiye: {w3.from_wei(w3.eth.get_balance(account.address), 'ether'):.4f} ETH\n")

    # Kontratta zaten kayıtlı tarihleri al — çift kayıt önleme
    already_logged = contract.functions.getEntryCount().call()
    if already_logged > 0:
        all_entries = contract.functions.getAllEntries().call()
        existing_dates = {e[3] for e in all_entries}
        predictions = [p for p in predictions if p["date"] not in existing_dates]
        print(f"Kontratta {already_logged} kayıt mevcut, {len(predictions)} yeni tahmin yazılacak.\n")
    else:
        print(f"{len(predictions)} tahmin Sepolia'ya gönderiliyor...\n")

    log_predictions(predictions, w3, account, contract)
    show_contract_entries(contract)


if __name__ == "__main__":
    main()
