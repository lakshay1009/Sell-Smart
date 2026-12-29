from fastapi import APIRouter
from schemas.request import PredictRequest, ProductPrediction
from models.forecast import forecast_next_month, monthly_quantities
from models.restock import recommend_restock
from collections import defaultdict
from datetime import date
from typing import List

router = APIRouter()

@router.post("/predict", response_model=List[ProductPrediction])
def predict(payload: PredictRequest):
    """
    Pipeline:
    1. Group historical records by productId
    2. Forecast next month per product = sales in the last full month
    3. Compare the forecast with current stock → Stock More / Stock Same / Stock Less
    4. Return sorted by qty sold this month (descending)
    """
    records = payload.records

    # ── Group records by product ──────────────────────────────────────────────
    by_product: dict[str, list] = defaultdict(list)
    meta: dict[str, dict] = {}
    now_records: dict[str, float] = {}

    for r in records:
        pid = r.productId
        by_product[pid].append({
            "month": r.month,
            "year":  r.year,
            "qty":   r.qty,
        })
        meta[pid] = {
            "productName":  r.productName,
            "category":     r.category,
            "currentStock": r.currentStock,
        }

    if not by_product:
        return []

    # ── Current (unfinished) month ────────────────────────────────────────────
    today = date.today()
    this_year = payload.currentYear or today.year
    this_month = payload.currentMonth or today.month

    for pid, month_data in by_product.items():
        latest = [d for d in month_data if d["year"] == this_year and d["month"] == this_month]
        now_records[pid] = latest[0]["qty"] if latest else 0.0

    # ── Predict per product ───────────────────────────────────────────────────
    results = []
    for pid, month_data in by_product.items():
        sold = {(d["year"], d["month"]): d["qty"] for d in month_data}
        predicted_qty  = forecast_next_month(monthly_quantities(sold, this_year, this_month))
        current_stock  = meta[pid]["currentStock"]
        recommendation = recommend_restock(predicted_qty, current_stock)

        results.append(ProductPrediction(
            productId=pid,
            productName=meta[pid]["productName"],
            category=meta[pid]["category"],
            qtySoldThisMonth=now_records.get(pid, 0.0),
            predictedQty=predicted_qty,
            currentStock=current_stock,
            recommendation=recommendation,
        ))

    results.sort(key=lambda x: x.qtySoldThisMonth, reverse=True)
    return results