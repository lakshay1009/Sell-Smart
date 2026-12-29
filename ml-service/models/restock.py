"""Restock suggestion: compare the forecast with the stock on hand."""


def recommend_restock(forecast: float, stock: float) -> str:
    # Rounding stops decimal errors from moving a product over a boundary:
    # 2.47 / 1.9 is exactly 1.3 but computes as 1.3000000000000003.
    ratio = round(forecast / max(stock, 1), 9)
    if ratio > 1.3:
        return "Stock More"
    if ratio >= 0.7:
        return "Stock Same"
    return "Stock Less"
