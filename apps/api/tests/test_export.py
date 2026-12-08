from app.exporter import build_case_study


def test_build_case_study_includes_key_sections() -> None:
    md = build_case_study({
        "project_name": "Demo",
        "goal": "Understand churn data",
        "profile": {"rows_profiled": 10, "duplicate_rows": 2, "columns": [{"name": "age", "null_pct": 10.0}]},
        "plan": {"decisions": [{"action": "fillna_median", "column": "age", "why": "Numeric"}], "risks": ["May hide outliers"]},
        "drift": {"issues": [{"column": "age", "type": "dtype_changed", "detail": "int64 -> object"}]},
    })
    assert "# Demo" in md
    assert "## Data quality issues" in md
    assert "fillna_median on age" in md
    assert "dtype_changed" in md
