import csv
import json

from data_pipelines.pyspark_etl import run_pure_python_etl


def test_python_etl_writes_latest_rolling_demand_features(tmp_path):
    input_csv = tmp_path / "daily_stock.csv"
    output_json = tmp_path / "features.json"

    with input_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["vendor_id", "product_id", "stock_date", "purchased_qty", "unit_cost", "sold_qty"]
        )
        for day, sold in enumerate(range(1, 16), start=1):
            writer.writerow([1, 2, f"2026-01-{day:02}", sold + 1, 2, sold])

    result = run_pure_python_etl(str(input_csv), str(output_json))

    assert result["records_written"] == 1
    record = json.loads(output_json.read_text(encoding="utf-8"))[0]
    assert record["avg_daily_sold"] == 8
    assert record["rolling_7d_sold"] == 12
    assert record["rolling_14d_sold"] == 8.5
    assert record["total_wastage_cost"] == 30
    assert record["latest_wastage_anomaly"] is False
