import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from main import app
from models.forecast import forecast_next_month, monthly_quantities


def predict(sold, stock=100, year=2026, month=6):
    records = [
        {"productId": "p", "productName": "Soap", "qty": q, "month": m, "year": y, "currentStock": stock}
        for (y, m), q in sold.items()
    ]
    res = TestClient(app).post("/predict", json={"records": records, "currentYear": year, "currentMonth": month})
    assert res.status_code == 200
    return res.json()[0]


def test_unfinished_month_does_not_drag_forecast_down():
    # Sells 100 a month; report run a few days into June.
    out = predict({(2026, m): 100 for m in range(1, 6)} | {(2026, 6): 16})
    assert out["predictedQty"] == 100
    assert out["qtySoldThisMonth"] == 16
    assert out["recommendation"] == "Stock Same"


def test_month_without_sales_counts_as_zero():
    # Nothing sold in May, so no May record is sent.
    out = predict({(2026, 3): 10, (2026, 4): 10, (2026, 6): 1})
    assert out["predictedQty"] == 0


def test_no_sales_yet_this_month():
    out = predict({(2026, 4): 30, (2026, 5): 40})
    assert out["predictedQty"] == 40
    assert out["qtySoldThisMonth"] == 0


def test_new_product_uses_sales_so_far():
    assert forecast_next_month([0, 0, 0, 0, 0, 7]) == 7


def test_window_crosses_new_year():
    assert monthly_quantities({(2025, 12): 5, (2026, 2): 8}, 2026, 2, window=4) == [0, 5, 0, 8]
