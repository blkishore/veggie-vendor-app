import csv
import hashlib
import json

import pytest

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
    assert result["provenance"]["input_rows"] == 15
    assert result["provenance"]["input_sha256"] == hashlib.sha256(
        input_csv.read_bytes()
    ).hexdigest()
    assert result["quality_checks"]["non_negative_quantities_and_costs"] is True
    lineage = json.loads(
        (tmp_path / "features.json.provenance.json").read_text(encoding="utf-8")
    )
    assert lineage["provenance"]["input_rows"] == 15
    assert lineage["quality_checks"]["valid_dates_and_numeric_values"] is True
    record = json.loads(output_json.read_text(encoding="utf-8"))[0]
    assert record["avg_daily_sold"] == 8
    assert record["rolling_7d_sold"] == 12
    assert record["rolling_14d_sold"] == 8.5
    assert record["total_wastage_cost"] == 30
    assert record["latest_wastage_anomaly"] is False


@pytest.mark.parametrize(
    ("header", "row", "error"),
    [
        (
            "vendor_id,product_id,stock_date,sold_qty",
            "1,2,2026-01-01,3",
            "missing required columns",
        ),
        (
            "vendor_id,product_id,stock_date,purchased_qty,unit_cost,sold_qty",
            "1,2,2026-01-01,-1,2,3",
            "non-negative",
        ),
        (
            "vendor_id,product_id,stock_date,purchased_qty,unit_cost,sold_qty",
            "1,2,not-a-date,4,2,3",
            "Invalid value",
        ),
    ],
)
def test_etl_rejects_invalid_input_without_writing_output(tmp_path, header, row, error):
    input_csv = tmp_path / "invalid.csv"
    output_json = tmp_path / "features.json"
    input_csv.write_text(f"{header}\n{row}\n", encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        run_pure_python_etl(str(input_csv), str(output_json))
    assert not output_json.exists()
