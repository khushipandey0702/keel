from typing import Any

import pandas as pd

from .errors import AppError


def _normalize_null_pct(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AppError("BAD_CONTRACT", "The contract contains an invalid null limit.") from exc
    if number < 0 or number > 100:
        raise AppError("BAD_CONTRACT", "The contract contains an invalid null limit.")
    return round(number, 1)


def make_contract(dataframe: pd.DataFrame, null_buffer: float = 2.0) -> dict[str, Any]:
    columns: dict[str, dict[str, Any]] = {}
    for column in dataframe.columns:
        series = dataframe[column]
        null_pct = round(float(series.isna().mean() * 100), 1)
        columns[column] = {
            "dtype": str(series.dtype),
            "max_null_pct": round(min(null_pct + null_buffer, 100.0), 1),
        }
    return {
        "version": 1,
        "rows_profiled": int(len(dataframe)),
        "columns": columns,
    }


def _validate_contract(contract: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(contract, dict):
        raise AppError("BAD_CONTRACT", "The contract must be a JSON object.")
    raw_columns = contract.get("columns")
    if not isinstance(raw_columns, dict) or not raw_columns:
        raise AppError("BAD_CONTRACT", "The contract must include a columns object.")

    columns: dict[str, dict[str, Any]] = {}
    for name, spec in raw_columns.items():
        if not isinstance(name, str) or not name.strip():
            raise AppError("BAD_CONTRACT", "The contract contains an invalid column name.")
        if not isinstance(spec, dict):
            raise AppError("BAD_CONTRACT", f"The contract for '{name}' is invalid.")
        dtype = spec.get("dtype")
        if not isinstance(dtype, str) or not dtype.strip():
            raise AppError("BAD_CONTRACT", f"The contract for '{name}' is missing a dtype.")
        columns[name] = {
            "dtype": dtype,
            "max_null_pct": _normalize_null_pct(spec.get("max_null_pct", 100.0)),
        }
    return columns


def check_contract(contract: Any, dataframe: pd.DataFrame) -> dict[str, Any]:
    columns = _validate_contract(contract)
    issues: list[dict[str, str]] = []

    for name, spec in columns.items():
        if name not in dataframe.columns:
            issues.append({"column": name, "type": "missing", "detail": "Column is missing."})
            continue

        actual_dtype = str(dataframe[name].dtype)
        if actual_dtype != spec["dtype"]:
            issues.append(
                {
                    "column": name,
                    "type": "dtype_changed",
                    "detail": f"{spec['dtype']} -> {actual_dtype}",
                }
            )

        null_pct = round(float(dataframe[name].isna().mean() * 100), 1)
        if null_pct > spec["max_null_pct"]:
            issues.append(
                {
                    "column": name,
                    "type": "nulls_up",
                    "detail": f"null % is {null_pct}, limit {spec['max_null_pct']}",
                }
            )

    for name in dataframe.columns:
        if name not in columns:
            issues.append(
                {"column": name, "type": "new_column", "detail": "Not in contract."}
            )

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "rows_profiled": int(len(dataframe)),
        "columns_checked": len(columns),
        "observed_columns": [str(column) for column in dataframe.columns],
    }
