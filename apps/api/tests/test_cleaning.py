import pandas as pd

from app.cleaning import apply_plan


def test_unknown_action_is_skipped() -> None:
    dataframe = pd.DataFrame({"Age": [20, 30]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [{"column": "Age", "action": "run_python", "why": "unsafe"}],
    )

    assert cleaned.equals(dataframe)
    assert applied == []
    assert skipped[0]["reason"] == "action not allowed"


def test_malformed_action_value_is_skipped() -> None:
    dataframe = pd.DataFrame({"Age": [20, 30]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [{"column": "Age", "action": ["fillna_median"]}],
    )

    assert cleaned.equals(dataframe)
    assert applied == []
    assert skipped[0]["reason"] == "action not allowed"


def test_missing_column_is_skipped() -> None:
    dataframe = pd.DataFrame({"Age": [20, None]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [{"column": "Missing", "action": "fillna_median"}],
    )

    assert cleaned.equals(dataframe)
    assert applied == []
    assert skipped[0]["reason"] == "column not found"


def test_cast_numeric_removes_commas() -> None:
    dataframe = pd.DataFrame({"Salary": ["50,000", "61,000", None]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [{"column": "Salary", "action": "cast_numeric"}],
    )

    assert cleaned["Salary"].iloc[:2].tolist() == [50000, 61000]
    assert pd.isna(cleaned["Salary"].iloc[2])
    assert len(applied) == 1
    assert skipped == []


def test_median_fill_on_text_column_is_skipped() -> None:
    dataframe = pd.DataFrame({"City": ["Pune", None]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [{"column": "City", "action": "fillna_median"}],
    )

    assert cleaned.equals(dataframe)
    assert applied == []
    assert skipped[0]["reason"] == "median fill requires a numeric column"


def test_mode_fill_and_drop_duplicates_are_applied() -> None:
    dataframe = pd.DataFrame({"City": ["Pune", None, "Pune"]})

    cleaned, applied, skipped = apply_plan(
        dataframe,
        [
            {"column": "City", "action": "fillna_mode"},
            {"action": "drop_duplicates"},
        ],
    )

    assert cleaned["City"].tolist() == ["Pune"]
    assert len(applied) == 2
    assert skipped == []