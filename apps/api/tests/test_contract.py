import pandas as pd
import pytest

from app.contract import check_contract, make_contract
from app.errors import AppError


def test_make_contract_records_columns_and_null_limit() -> None:
    dataframe = pd.DataFrame({"Age": [1.0, None, 3.0], "City": ["A", "B", "C"]})

    contract = make_contract(dataframe)

    assert contract["version"] == 1
    assert contract["rows_profiled"] == 3
    assert contract["columns"]["Age"]["dtype"] == "float64"
    assert contract["columns"]["Age"]["max_null_pct"] == 35.3
    assert contract["columns"]["City"]["max_null_pct"] == 2.0


def test_check_contract_passes_for_matching_file() -> None:
    dataframe = pd.DataFrame({"Age": [1, 2, 3], "City": ["A", "B", "C"]})
    contract = make_contract(dataframe)

    result = check_contract(contract, dataframe)

    assert result["passed"] is True
    assert result["issues"] == []


def test_check_contract_reports_missing_dtype_and_null_drift() -> None:
    contract = {
        "columns": {
            "Age": {"dtype": "int64", "max_null_pct": 0.0},
            "City": {"dtype": "object", "max_null_pct": 0.0},
        }
    }
    dataframe = pd.DataFrame({"Age": ["1", None, "3"]})

    result = check_contract(contract, dataframe)

    assert result["passed"] is False
    assert {issue["type"] for issue in result["issues"]} == {
        "missing",
        "dtype_changed",
        "nulls_up",
    }


def test_check_contract_reports_new_columns() -> None:
    contract = {"columns": {"Age": {"dtype": "int64", "max_null_pct": 0.0}}}
    dataframe = pd.DataFrame({"Age": [1], "City": ["A"]})

    result = check_contract(contract, dataframe)

    assert result["passed"] is False
    assert result["issues"] == [
        {"column": "City", "type": "new_column", "detail": "Not in contract."}
    ]


def test_check_contract_rejects_invalid_contract() -> None:
    dataframe = pd.DataFrame({"Age": [1]})

    with pytest.raises(AppError) as error:
        check_contract({"columns": {}}, dataframe)

    assert error.value.code == "BAD_CONTRACT"
