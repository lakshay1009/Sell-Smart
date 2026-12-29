import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from main import app
from models.restock import recommend_restock


@pytest.mark.parametrize("forecast, stock, expected", [
    # ratio 0.69, 0.7, 1.3, 1.31
    (69, 100, "Stock Less"),
    (70, 100, "Stock Same"),
    (130, 100, "Stock Same"),
    (131, 100, "Stock More"),
    # no stock counts as 1
    (0, 0, "Stock Less"),
    (0.69, 0, "Stock Less"),
    (0.7, 0, "Stock Same"),
    (1.3, 0, "Stock Same"),
    (1.31, 0, "Stock More"),
    (5, 0, "Stock More"),
])
def test_rule(forecast, stock, expected):
    assert recommend_restock(forecast, stock) == expected


def test_exact_boundaries_for_whole_numbers():
    for tens in range(1, 1001):
        stock = tens * 10
        assert recommend_restock(tens * 7, stock) == "Stock Same"
        assert recommend_restock(tens * 7 - 1, stock) == "Stock Less"
        assert recommend_restock(tens * 13, stock) == "Stock Same"
        assert recommend_restock(tens * 13 + 1, stock) == "Stock More"


def test_exact_boundaries_with_decimal_quantities():
    # Goods sold by weight. Without rounding, 2.47 / 1.9 comes out just above 1.3.
    assert 2.47 / 1.9 > 1.3
    assert recommend_restock(2.47, 1.9) == "Stock Same"
    assert recommend_restock(2.48, 1.9) == "Stock More"


def test_response_has_the_fields_the_report_page_uses():
    # Same body as server/routes/ml.js sends; 130 sold in May, 100 in stock.
    record = {"productId": "p", "productName": "Soap", "year": 2026, "currentStock": 100, "category": "Home"}
    res = TestClient(app).post("/predict", json={
        "records": [{**record, "qty": 130, "month": 5}, {**record, "qty": 4, "month": 6}],
        "currentMonth": 6,
        "currentYear": 2026,
    })
    assert res.status_code == 200
    assert res.json() == [{
        "productId": "p",
        "productName": "Soap",
        "category": "Home",
        "qtySoldThisMonth": 4,
        "predictedQty": 130,
        "currentStock": 100,
        "recommendation": "Stock Same",
    }]
