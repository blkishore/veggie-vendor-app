"""
Demand prediction — combines a cold-start heuristic with a Ridge regression
model (solved in pure Python via normal equations so it has zero native DLL
dependencies) once enough daily history exists (>= 21 days), while preventing
pre-order vs. walk-in double counting.
"""
from collections import defaultdict
from statistics import mean

from models import DailyStock

MIN_ML_HISTORY_DAYS = 21


def _walkin_series(rows: list, preorders_by_date: dict | None) -> list[float]:
    preorders_by_date = preorders_by_date or {}
    return [
        max(float(row.sold_qty) - float(preorders_by_date.get(row.stock_date, 0.0)), 0.0)
        for row in rows
    ]


def predict_quantity_from_rows(
    rows: list,
    target_date,
    preorders_by_date: dict | None = None,
) -> float:
    """Heuristic walk-in predictor for cold-start or small histories."""
    if not rows:
        return 0.0

    walkins = _walkin_series(rows, preorders_by_date)
    target_weekday = target_date.weekday()
    recent_sales = walkins[:14]
    same_weekday_sales = [
        w for row, w in zip(rows, walkins) if row.stock_date.weekday() == target_weekday
    ]

    if len(same_weekday_sales) >= 3:
        prediction = 0.6 * mean(same_weekday_sales) + 0.4 * mean(recent_sales)
    else:
        prediction = mean(recent_sales)

    return round(float(prediction), 2)


def _solve_ridge_linear(X: list[list[float]], y: list[float], alpha: float = 1.0) -> list[float]:
    """Solve (X^T X + alpha * I) w = X^T y via Gaussian elimination with partial pivoting.
    Last column is an unpenalized intercept."""
    n_features = len(X[0])
    A = [[0.0] * n_features for _ in range(n_features)]
    b = [0.0] * n_features

    for row, target in zip(X, y):
        for i in range(n_features):
            b[i] += row[i] * target
            for j in range(n_features):
                A[i][j] += row[i] * row[j]

    # L2 penalty on feature weights (skip bias at last index)
    for i in range(n_features - 1):
        A[i][i] += alpha

    # Forward elimination with partial pivoting
    aug = [A[i][:] + [b[i]] for i in range(n_features)]
    for col in range(n_features):
        pivot = max(range(col, n_features), key=lambda r: abs(aug[r][col]))
        aug[col], aug[pivot] = aug[pivot], aug[col]
        if abs(aug[col][col]) < 1e-12:
            continue
        for r in range(col + 1, n_features):
            factor = aug[r][col] / aug[col][col]
            for c in range(col, n_features + 1):
                aug[r][c] -= factor * aug[col][c]

    # Back substitution
    w = [0.0] * n_features
    for i in range(n_features - 1, -1, -1):
        if abs(aug[i][i]) < 1e-12:
            w[i] = 0.0
            continue
        s = aug[i][n_features] - sum(aug[i][j] * w[j] for j in range(i + 1, n_features))
        w[i] = s / aug[i][i]
    return w


def predict_ml_ridge(
    rows: list,
    target_date,
    preorders_by_date: dict | None = None,
) -> tuple[float, str]:
    """Train a lightweight Ridge regression on chronological DailyStock rows.
    Falls back to the heuristic if history is below MIN_ML_HISTORY_DAYS."""
    if len(rows) < MIN_ML_HISTORY_DAYS:
        return predict_quantity_from_rows(rows, target_date, preorders_by_date), "heuristic"

    # Sort oldest -> newest for causal rolling features
    ordered = sorted(rows, key=lambda r: r.stock_date)
    walkins = _walkin_series(ordered, preorders_by_date)

    features: list[list[float]] = []
    targets: list[float] = []
    for idx in range(7, len(ordered)):
        row = ordered[idx]
        wd = [1.0 if row.stock_date.weekday() == k else 0.0 for k in range(7)]
        roll7 = mean(walkins[idx - 7:idx])
        roll14 = mean(walkins[max(0, idx - 14):idx])
        price = float(row.unit_price or 0.0)
        features.append(wd + [roll7, roll14, price, 1.0])
        targets.append(walkins[idx])

    if len(features) < 7:
        return predict_quantity_from_rows(rows, target_date, preorders_by_date), "heuristic"

    weights = _solve_ridge_linear(features, targets, alpha=1.0)

    latest_wd = [1.0 if target_date.weekday() == k else 0.0 for k in range(7)]
    latest_roll7 = mean(walkins[-7:])
    latest_roll14 = mean(walkins[-14:])
    latest_price = float(ordered[-1].unit_price or 0.0)
    x_pred = latest_wd + [latest_roll7, latest_roll14, latest_price, 1.0]
    pred = max(sum(w * x for w, x in zip(weights, x_pred)), 0.0)
    return round(pred, 2), "ml_ridge"


def _compute_wastage_risk(rows: list) -> tuple[str, float]:
    ratios = [
        row.unsold_qty / float(row.purchased_qty)
        for row in rows[:14]
        if row.purchased_qty and float(row.purchased_qty) > 0
    ]
    if not ratios:
        return "low", 0.0
    avg_unsold = round(mean(ratios), 3)
    if avg_unsold >= 0.25:
        return "high", avg_unsold
    if avg_unsold >= 0.12:
        return "medium", avg_unsold
    return "low", avg_unsold


def predict_quantity(vendor_id: int, product_id: int, target_date) -> float:
    """Predict how much walk-in demand a vendor should stock for target_date."""
    from models import DemandRequest

    rows = (
        DailyStock.query.filter_by(vendor_id=vendor_id, product_id=product_id)
        .order_by(DailyStock.stock_date.desc())
        .limit(60)
        .all()
    )
    if not rows:
        return 0.0

    hist_reqs = (
        DemandRequest.query.filter_by(vendor_id=vendor_id, product_id=product_id)
        .filter(DemandRequest.status != "cancelled")
        .all()
    )
    preorders_by_date: dict = defaultdict(float)
    for req in hist_reqs:
        preorders_by_date[req.requested_for_date] += float(req.quantity)

    pred, _model_type = predict_ml_ridge(rows, target_date, preorders_by_date)
    return pred


def build_procurement_list(vendor_id: int, target_date) -> list[dict]:
    """Combine confirmed buyer pre-orders with predicted walk-in demand
    (excluding historical pre-orders to avoid double-counting) to produce
    the vendor's next-day shopping list."""
    from models import DemandRequest, Product

    all_vendor_requests = (
        DemandRequest.query.filter_by(vendor_id=vendor_id)
        .filter(DemandRequest.status != "cancelled")
        .all()
    )

    pre_order_totals: dict[int, float] = {}
    hist_preorders: dict[int, dict] = defaultdict(lambda: defaultdict(float))
    for req in all_vendor_requests:
        hist_preorders[req.product_id][req.requested_for_date] += float(req.quantity)
        if req.requested_for_date == target_date:
            pre_order_totals[req.product_id] = (
                pre_order_totals.get(req.product_id, 0.0) + float(req.quantity)
            )

    history_rows = (
        DailyStock.query.filter_by(vendor_id=vendor_id)
        .order_by(DailyStock.stock_date.desc())
        .all()
    )
    rows_by_product: dict[int, list] = defaultdict(list)
    for row in history_rows:
        if len(rows_by_product[row.product_id]) < 60:
            rows_by_product[row.product_id].append(row)

    products = Product.query.all()
    procurement_list = []
    for product in products:
        product_rows = rows_by_product.get(product.id, [])
        pre_ordered = round(pre_order_totals.get(product.id, 0.0), 2)
        predicted_walkin, model_type = predict_ml_ridge(
            product_rows, target_date, hist_preorders.get(product.id)
        )
        total = round(pre_ordered + predicted_walkin, 2)
        if total > 0:
            wastage_risk, avg_unsold_ratio = _compute_wastage_risk(product_rows)
            recommended_min = round(max(pre_ordered, total * 0.9), 1)
            recommended_max = round(total * 1.1, 1)
            procurement_list.append(
                {
                    "product_id": product.id,
                    "product": product.name,
                    "product_ta": product.name_ta,
                    "product_hi": product.name_hi,
                    "pre_ordered_qty": pre_ordered,
                    "predicted_walkin_qty": predicted_walkin,
                    "recommended_purchase_qty": total,
                    "recommended_min": recommended_min,
                    "recommended_max": recommended_max,
                    "wastage_risk": wastage_risk,
                    "avg_unsold_ratio": avg_unsold_ratio,
                    "model_type": model_type,
                    "unit": product.unit,
                }
            )

    return sorted(procurement_list, key=lambda x: -x["recommended_purchase_qty"])
