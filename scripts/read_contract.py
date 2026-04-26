"""
Sepolia'daki PriceLogger kontratındaki kayıtları okur.
Cüzdan veya gas gerekmez — sadece RPC URL ve kontrat adresi yeterli.
"""

import os
from datetime import datetime, timezone

from web3 import Web3
from dotenv import load_dotenv

load_dotenv()

CONTRACT_ABI = [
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
    {
        "inputs": [{"internalType": "uint256", "name": "index", "type": "uint256"}],
        "name": "getEntry",
        "outputs": [
            {
                "components": [
                    {"internalType": "uint256", "name": "timestamp",      "type": "uint256"},
                    {"internalType": "int256",  "name": "predictedPrice", "type": "int256"},
                    {"internalType": "int256",  "name": "actualPrice",    "type": "int256"},
                    {"internalType": "string",  "name": "date",           "type": "string"},
                ],
                "internalType": "struct PriceLogger.PriceEntry",
                "name": "",
                "type": "tuple",
            }
        ],
        "stateMutability": "view",
        "type": "function",
    },
]


def cents_to_usd(cents: int) -> float:
    return cents / 100.0


def format_timestamp(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def main():
    rpc_url = os.getenv("SEPOLIA_RPC_URL")
    contract_address = os.getenv("CONTRACT_ADDRESS")

    if not rpc_url or not contract_address:
        print("Hata: .env dosyasında SEPOLIA_RPC_URL ve CONTRACT_ADDRESS tanımlı olmalı.")
        return

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise ConnectionError(f"Sepolia'ya bağlanılamadı: {rpc_url}")

    contract = w3.eth.contract(
        address=Web3.to_checksum_address(contract_address),
        abi=CONTRACT_ABI,
    )

    count = contract.functions.getEntryCount().call()
    print(f"Kontratta {count} kayıt bulunuyor.\n")

    if count == 0:
        print("Henüz kayıt yok.")
        return

    entries = contract.functions.getAllEntries().call()

    print(f"{'#':<4} {'Tarih':<12} {'Tahmin (USD)':>14} {'Gerçek (USD)':>14} {'Fark %':>8}  Zaman (UTC)")
    print("-" * 80)

    for i, e in enumerate(entries):
        ts, predicted_cents, actual_cents, date = e
        predicted = cents_to_usd(predicted_cents)
        actual    = cents_to_usd(actual_cents)
        diff_pct  = (predicted - actual) / actual * 100 if actual else 0
        time_str  = format_timestamp(ts)
        print(
            f"{i:<4} {date:<12} ${predicted:>12.2f} ${actual:>12.2f} "
            f"{diff_pct:>+7.1f}%  {time_str}"
        )


if __name__ == "__main__":
    main()
