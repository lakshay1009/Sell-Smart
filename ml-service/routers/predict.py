from fastapi import APIRouter
from schemas.request import PredictRequest, ProductPrediction
from models.forecast import forecast_next_month, monthly_quantities
from models.decision_tree import classify_restock, train_on_real_data
from collections import defaultdict
from datetime import date
from typing import List

router = APIRouter()

MIN_MONTHS_FOR_REAL_TRAINING = 3

@router.post("/predict", response_model=List[ProductPrediction])
def predict(payload: PredictRequest):
    """
    Pipeline:
    1. Group historical records by productId
    2. Check if shop has >= 3 months of data → train Decision Tree on real data
       Otherwise → use synthetic fallback model
    3. Forecast next month per product = sales in the last full month
    4. Run Decision Tree → Stock More / Stock Same / Stock Less
    5. Return sorted by qty sold this month (descending)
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
            # use historicalStock if provided, else currentStock as proxy
            "stock": r.historicalStock if r.historicalStock is not None else r.currentStock,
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

    # ── Decide: real model or synthetic fallback ──────────────────────────────
    # Count distinct months across ALL products for this shop
    distinct_months = len(set((r.year, r.month) for r in records))
    use_real = distinct_months >= MIN_MONTHS_FOR_REAL_TRAINING

    real_clf = None
    model_type = "synthetic"

    if use_real:
        real_clf = train_on_real_data(by_product)
        if real_clf is not None:
            model_type = "real"
        # If train_on_real_data returned None (not enough samples),
        # classify_restock will automatically use the fallback

    # ── Predict per product ───────────────────────────────────────────────────
    results = []
    for pid, month_data in by_product.items():
        sold = {(d["year"], d["month"]): d["qty"] for d in month_data}
        predicted_qty  = forecast_next_month(monthly_quantities(sold, this_year, this_month))
        current_stock  = meta[pid]["currentStock"]
        recommendation = classify_restock(predicted_qty, current_stock, real_clf)

        results.append(ProductPrediction(
            productId=pid,
            productName=meta[pid]["productName"],
            category=meta[pid]["category"],
            qtySoldThisMonth=now_records.get(pid, 0.0),
            predictedQty=predicted_qty,
            currentStock=current_stock,
            recommendation=recommendation,
            modelType=model_type,
        ))

    results.sort(key=lambda x: x.qtySoldThisMonth, reverse=True)
    return results