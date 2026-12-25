"""PySpark batch ETL pipeline computing vendor+product rolling demand features,
wastage cost, and z-score anomaly flags from exported daily_stock CSVs.
Includes a pure-Python fallback runner for environments without a JVM/Spark cluster."""
import csv
from collections import defaultdict
from datetime import datetime, timezone, date
import hashlib
import json
import math
import os
from statistics import mean, pstdev

_REQUIRED_COLUMNS = {
    "vendor_id",
    "product_id",
    "stock_date",
    "sold_qty",
    "purchased_qty",
    "unit_cost",
}


def _validate_input_csv(input_csv: str) -> tuple[int, str]:
    input_rows = 0
    with open(input_csv, "r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        missing_columns = _REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing_columns:
            raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing_columns))}")

        for line_number, row in enumerate(reader, start=2):
            try:
                vendor_id = int(row["vendor_id"])
                product_id = int(row["product_id"])
                date.fromisoformat(row["stock_date"])
                values = [
                    float(row[field])
                    for field in ("sold_qty", "purchased_qty", "unit_cost")
                ]
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid value in daily_stock CSV row {line_number}") from exc

            if vendor_id <= 0 or product_id <= 0:
                raise ValueError(f"IDs must be positive in daily_stock CSV row {line_number}")
            if any(not math.isfinite(value) or value < 0 for value in values):
                raise ValueError(
                    f"Quantities and costs must be finite and non-negative in daily_stock CSV row {line_number}"
                )
            input_rows += 1

    hasher = hashlib.sha256()
    with open(input_csv, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return input_rows, hasher.hexdigest()


def _provenance(input_rows: int, input_sha256: str) -> dict:
    return {
        "pipeline_version": 1,
        "input_sha256": input_sha256,
        "input_rows": input_rows,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _quality_checks(input_rows: int) -> dict[str, bool]:
    return {
        "required_columns_present": True,
        "valid_dates_and_numeric_values": True,
        "positive_vendor_and_product_ids": True,
        "non_negative_quantities_and_costs": True,
        "non_empty_input": input_rows > 0,
    }


def _write_lineage(output_path: str, provenance: dict, quality_checks: dict) -> None:
    lineage_path = f"{output_path}.provenance.json"
    os.makedirs(os.path.dirname(os.path.abspath(lineage_path)), exist_ok=True)
    with open(lineage_path, "w", encoding="utf-8") as stream:
        json.dump({"provenance": provenance, "quality_checks": quality_checks}, stream, indent=2)


def run_pure_python_etl(input_csv: str, output_json: str) -> dict:
    """Validate, aggregate, and record provenance for exported daily-stock CSV data."""
    input_rows, input_sha256 = _validate_input_csv(input_csv)
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    with open(input_csv, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            grouped[(row["vendor_id"], row["product_id"])].append(row)

    records = []
    for (vendor_id, product_id), rows in grouped.items():
        rows.sort(key=lambda r: r["stock_date"])
        sold_vals = [float(r.get("sold_qty") or 0) for r in rows]
        purchased_vals = [float(r.get("purchased_qty") or 0) for r in rows]
        costs = [float(r.get("unit_cost") or 0) for r in rows]
        unsold_vals = [max(p - s, 0.0) for p, s in zip(purchased_vals, sold_vals)]
        wastage_cost = round(sum(u * c for u, c in zip(unsold_vals, costs)), 2)
        avg_sold = round(mean(sold_vals), 2) if sold_vals else 0.0
        rolling_7d_sold = round(mean(sold_vals[-7:]), 2) if sold_vals else 0.0
        rolling_14d_sold = round(mean(sold_vals[-14:]), 2) if sold_vals else 0.0
        sd_unsold = pstdev(unsold_vals) if len(unsold_vals) > 1 else 0.0
        latest_unsold = unsold_vals[-1] if unsold_vals else 0.0
        anomaly_flag = bool(
            sd_unsold > 0.25 and latest_unsold > mean(unsold_vals) + 1.8 * sd_unsold
        )
        records.append({
            "vendor_id": int(vendor_id),
            "product_id": int(product_id),
            "days_observed": len(rows),
            "avg_daily_sold": avg_sold,
            "rolling_7d_sold": rolling_7d_sold,
            "rolling_14d_sold": rolling_14d_sold,
            "total_wastage_cost": wastage_cost,
            "latest_wastage_anomaly": anomaly_flag,
        })

    os.makedirs(os.path.dirname(os.path.abspath(output_json)), exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)
    provenance = _provenance(input_rows, input_sha256)
    quality_checks = _quality_checks(input_rows)
    _write_lineage(output_json, provenance, quality_checks)
    return {
        "engine": "python_fallback",
        "records_written": len(records),
        "output": output_json,
        "provenance": provenance,
        "quality_checks": quality_checks,
    }


def run_spark_etl(input_csv: str, output_parquet: str) -> dict:
    """Run the PySpark DataFrame window-function ETL pipeline when pyspark is installed."""
    input_rows, input_sha256 = _validate_input_csv(input_csv)
    from pyspark.sql import SparkSession, functions as F
    from pyspark.sql.window import Window

    spark = SparkSession.builder.appName("veggie-vendor-lakehouse-etl").getOrCreate()
    try:
        df = spark.read.option("header", "true").option("inferSchema", "true").csv(input_csv)
        w = Window.partitionBy("vendor_id", "product_id").orderBy("stock_date")
        enriched = (
            df.withColumn("sold_qty", F.coalesce(F.col("sold_qty").cast("double"), F.lit(0.0)))
            .withColumn("purchased_qty", F.coalesce(F.col("purchased_qty").cast("double"), F.lit(0.0)))
            .withColumn("unit_cost", F.coalesce(F.col("unit_cost").cast("double"), F.lit(0.0)))
            .withColumn("unsold_qty", F.greatest(F.col("purchased_qty") - F.col("sold_qty"), F.lit(0.0)))
            .withColumn("wastage_cost", F.round(F.col("unsold_qty") * F.col("unit_cost"), 2))
            .withColumn("rolling_7d_sold", F.round(F.avg("sold_qty").over(w.rowsBetween(-6, 0)), 2))
            .withColumn("rolling_14d_sold", F.round(F.avg("sold_qty").over(w.rowsBetween(-13, 0)), 2))
        )
        summary = enriched.groupBy("vendor_id", "product_id").agg(
            F.count("*").alias("days_observed"),
            F.round(F.avg("sold_qty"), 2).alias("avg_daily_sold"),
            F.round(F.sum("wastage_cost"), 2).alias("total_wastage_cost"),
            F.avg("unsold_qty").alias("_avg_unsold"),
            F.stddev_pop("unsold_qty").alias("_sd_unsold"),
        )
        latest_window = Window.partitionBy("vendor_id", "product_id").orderBy(
            F.col("stock_date").desc()
        )
        latest = (
            enriched.withColumn("_latest_rank", F.row_number().over(latest_window))
            .filter(F.col("_latest_rank") == 1)
            .select(
                "vendor_id",
                "product_id",
                "rolling_7d_sold",
                "rolling_14d_sold",
                F.col("unsold_qty").alias("_latest_unsold"),
            )
        )
        summary = (
            summary.join(latest, on=["vendor_id", "product_id"])
            .withColumn(
                "latest_wastage_anomaly",
                (F.col("_sd_unsold") > 0.25)
                & (F.col("_latest_unsold") > F.col("_avg_unsold") + 1.8 * F.col("_sd_unsold")),
            )
            .drop("_avg_unsold", "_sd_unsold", "_latest_unsold")
        )
        summary.write.mode("overwrite").parquet(output_parquet)
        provenance = _provenance(input_rows, input_sha256)
        quality_checks = _quality_checks(input_rows)
        _write_lineage(output_parquet, provenance, quality_checks)
        return {
            "engine": "pyspark",
            "records_written": summary.count(),
            "output": output_parquet,
            "provenance": provenance,
            "quality_checks": quality_checks,
        }
    finally:
        spark.stop()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run Veggie Vendor batch ETL")
    parser.add_argument("--input", required=True, help="Path to exported daily_stock CSV")
    parser.add_argument("--output", required=True, help="Output path (.json or parquet dir)")
    args = parser.parse_args()

    try:
        import pyspark  # noqa: F401
        print(json.dumps(run_spark_etl(args.input, args.output)))
    except ImportError:
        print(json.dumps(run_pure_python_etl(args.input, args.output)))
