"""
PriceLogger kontratının PriceLogged event loglarını okur.
getAllEntries()'den farkı: event indexi üzerinden çalışır,
blok numarası ve tx hash gibi ekstra bilgi de gelir.
"""

import os
from datetime import datetime, timezone

from web3 import Web3
from dotenv import load_dotenv

load_dotenv()

CONTRACT_ABI = [
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True,  "internalType": "uint256", "name": "timestamp",      "type": "uint256"},
            {"indexed": False, "internalType": "string",  "name": "date",           "type": "string"},
            {"indexed": False, "internalType": "int256",  "name": "predictedPrice", "type": "int256"},
            {"indexed": False, "internalType": "int256",  "name": "actualPrice",    "type": "int256"},
        ],
        "name": "PriceLogged",
        "type": "event",
    }
]


def cents_to_usd(cents: int) -> float:
    return cents / 100.0


def main():
    rpc_url = os.getenv("SEPOLIA_RPC_URL")
    contract_address = os.getenv("CONTRACT_ADDRESS")

    if not rpc_url or not contract_address:
        print("Hata: .env dosyasında SEPOLIA_RPC_URL ve CONTRACT_ADDRESS tanımlı olmalı.")
        return

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    contract = w3.eth.contract(
        address=Web3.to_checksum_address(contract_address),
        abi=CONTRACT_ABI,
    )

    # Kontratın deploy edildiği bloktan itibaren tüm eventleri getir
    logs = contract.events.PriceLogged.get_logs(from_block=0)
    print(f"{len(logs)} PriceLogged event bulundu.\n")

    print(f"{'Tarih':<12} {'Tahmin':>12} {'Gerçek':>12} {'Fark %':>8}  {'Blok':>10}  TX Hash")
    print("-" * 90)

    for log in logs:
        args = log["args"]
        date      = args["date"]
        predicted = cents_to_usd(args["predictedPrice"])
        actual    = cents_to_usd(args["actualPrice"])
        diff_pct  = (predicted - actual) / actual * 100 if actual else 0
        block_num = log["blockNumber"]
        tx_hash   = log["transactionHash"].hex()

        print(
            f"{date:<12} ${predicted:>10.2f} ${actual:>10.2f} "
            f"{diff_pct:>+7.1f}%  {block_num:>10}  {tx_hash[:20]}..."
        )


if __name__ == "__main__":
    main()
