import pandas as pd

from app.eda import build_eda


def test_build_eda_returns_histogram_and_category() -> None:
    df = pd.DataFrame({
        "age": [20, 21, 22, 23, 24, 100, None, 22, 21, 20, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32],
        "city": ["A", "A", "B", "B", "C", "C", "C", "A", "B", "A", "A", "B", "C", "A", "B", "C", "A", "B", "C", "A"],
        "name": [f"n{i}" for i in range(20)],
    })

    result = build_eda(df)

    assert result["summary"]["rows_profiled"] == 20
    assert len(result["charts"]) >= 1
    assert any(chart["chart_type"] == "bar" for chart in result["charts"])
    assert any(item["kind"] == "MEASURED" for item in result["insights"])


def test_build_eda_handles_no_chartable_columns() -> None:
    df = pd.DataFrame({"id": ["a"], "note": ["x"]})

    result = build_eda(df)

    assert result["charts"] == []
    assert result["insights"][0]["kind"] == "MEASURED"
