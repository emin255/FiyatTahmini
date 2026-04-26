// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/**
 * @title PriceLogger
 * @notice Claude'un ETH fiyat tahminlerini ve gerçek fiyatları Sepolia'ya kaydeder.
 * @dev Fiyatlar USD * 100 (cent) cinsinden int256 olarak saklanır.
 *      Örnek: $2150.75 -> 215075
 */
contract PriceLogger {
    struct PriceEntry {
        uint256 timestamp;
        int256  predictedPrice;
        int256  actualPrice;
        string  date;          // "YYYY-MM-DD"
    }

    PriceEntry[] public entries;
    address public owner;

    event PriceLogged(
        uint256 indexed timestamp,
        string  date,
        int256  predictedPrice,
        int256  actualPrice
    );

    error NotOwner();

    constructor() {
        owner = msg.sender;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    /**
     * @notice Yeni bir tahmin/gerçek fiyat çifti kaydeder.
     * @param predicted Tahmin edilen fiyat (USD * 100)
     * @param actual    Gerçek kapanış fiyatı (USD * 100)
     * @param date      ISO tarih stringi "YYYY-MM-DD"
     */
    function logPrice(int256 predicted, int256 actual, string calldata date)
        external
        onlyOwner
    {
        entries.push(PriceEntry(block.timestamp, predicted, actual, date));
        emit PriceLogged(block.timestamp, date, predicted, actual);
    }

    function getEntryCount() external view returns (uint256) {
        return entries.length;
    }

    function getEntry(uint256 index) external view returns (PriceEntry memory) {
        return entries[index];
    }

    function getAllEntries() external view returns (PriceEntry[] memory) {
        return entries;
    }
}
