"""Daily sales/wastage anomaly detection and forecast walk-forward backtesting."""
from collections import defaultdict
from datetime import date, timedelta
import math
from statistics import mean, pstdev

from demand_prediction import predict_ml_ridge
from models import DailyStock


def detect_vendor_anomalies(
    vendor_id: int,
    ref_date: date | None = None,
    lookback_days: int = 30,
    z_threshold: float = 1.8,
) -> list[dict]:
    """Detect statistical spikes in unsold wastage or unusual drops/surges in sales."""
    end_date = ref_date or date.today()
    start_date = end_date - timedelta(days=lookback_days)
    rows = (
        DailyStock.query.filter(
            DailyStock.vendor_id == vendor_id,
            DailyStock.stock_date >= start_date,
            DailyStock.stock_date <= end_date,
        )
        .order_by(DailyStock.stock_date.asc())
        .all()
    )

    by_product: dict[int, list] = defaultdict(list)
    for r in rows:
        by_product[r.product_id].append(r)

    anomalies: list[dict] = []
    for _pid, p_rows in by_product.items():
        if len(p_rows) < 5:
            continue
        latest = p_rows[-1]
        history = p_rows[:-1]
        product_name = latest.product.name if latest.product else f"Product #{latest.product_id}"

        # 1. Check unsold spoilage spike
        hist_unsold = [float(r.unsold_qty) for r in history]
        mu_u = mean(hist_unsold)
        sd_u = pstdev(hist_unsold)
        if sd_u > 0.25 and latest.unsold_qty > mu_u + z_threshold * sd_u and latest.unsold_qty >= 1.0:
            z = round((latest.unsold_qty - mu_u) / sd_u, 2)
            anomalies.append({
                "type": "wastage_spike",
                "severity": "high" if z >= 2.5 else "medium",
                "product": product_name,
                "stock_date": latest.stock_date.isoformat(),
                "observed": latest.unsold_qty,
                "baseline_mean": round(mu_u, 2),
                "z_score": z,
                "message": (
                    f"{product_name} unsold stock ({latest.unsold_qty}) is {z}σ above "
                    f"your {len(history)}-day average ({round(mu_u, 1)})."
                ),
            })

        # 2. Check sales surge or drop
        hist_sold = [float(r.sold_qty) for r in history]
        mu_s = mean(hist_sold)
        sd_s = pstdev(hist_sold)
        if sd_s > 0.25:
            z_s = round((float(latest.sold_qty) - mu_s) / sd_s, 2)
            if abs(z_s) >= z_threshold:
                kind = "demand_surge" if z_s > 0 else "demand_drop"
                anomalies.append({
                    "type": kind,
                    "severity": "medium",
                    "product": product_name,
                    "stock_date": latest.stock_date.isoformat(),
                    "observed": latest.sold_qty,
                    "baseline_mean": round(mu_s, 2),
                    "z_score": z_s,
                    "message": (
                        f"{product_name} sales ({latest.sold_qty}) {'surged' if z_s > 0 else 'dropped'} "
                        f"({z_s}σ vs baseline {round(mu_s, 1)})."
                    ),
                })

    return sorted(anomalies, key=lambda a: -abs(a["z_score"]))


def backtest_forecaster(vendor_id: int, eval_days: int = 7) -> dict:
    """Walk-forward evaluation of the demand forecaster on recent DailyStock rows."""
    rows = (
        DailyStock.query.filter_by(vendor_id=vendor_id)
        .order_by(DailyStock.stock_date.asc())
        .all()
    )
    by_product: dict[int, list] = defaultdict(list)
    for r in rows:
        by_product[r.product_id].append(r)

    errors: list[float] = []
    sq_errors: list[float] = []
    samples = 0
    for _pid, p_rows in by_product.items():
        if len(p_rows) <= eval_days + 3:
            continue
        split_start = len(p_rows) - eval_days
        for idx in range(split_start, len(p_rows)):
            train_rows = list(reversed(p_rows[:idx]))  # newest-first expected by forecaster
            actual = float(p_rows[idx].sold_qty)
            pred, _model = predict_ml_ridge(train_rows, p_rows[idx].stock_date)
            err = abs(actual - pred)
            errors.append(err)
            sq_errors.append(err * err)
            samples += 1

    if samples == 0:
        return {"samples": 0, "mae": None, "rmse": None}

    return {
        "samples": samples,
        "mae": round(mean(errors), 3),
        "rmse": round(math.sqrt(mean(sq_errors)), 3),
    }
