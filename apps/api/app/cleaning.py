from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

ALLOWED = frozenset(
    {
        "fillna_median",
        "fillna_mode",
        "cast_numeric",
        "drop_duplicates",
        "drop_column",
    }
)


def apply_plan(
    dataframe: pd.DataFrame,
    decisions: Sequence[Mapping[str, Any]],
) -> tuple[pd.DataFrame, list[dict[str, Any]], list[dict[str, Any]]]:
    cleaned = dataframe.copy()
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for decision in decisions:
        if not isinstance(decision, Mapping):
            skipped.append({"reason": "decision must be an object"})
            continue

        item = dict(decision)
        action = item.get("action")
        column = item.get("column")

        if not isinstance(action, str) or action not in ALLOWED:
            skipped.append({**item, "reason": "action not allowed"})
            continue
        if action != "drop_duplicates" and (
            not isinstance(column, str) or column not in cleaned.columns
        ):
            skipped.append({**item, "reason": "column not found"})
            continue

        try:
            if action == "fillna_median":
                series = cleaned[column]
                if not pd.api.types.is_numeric_dtype(series.dtype):
                    skipped.append(
                        {**item, "reason": "median fill requires a numeric column"}
                    )
                    continue
                median = series.median()
                if pd.isna(median):
                    skipped.append(
                        {**item, "reason": "column has no numeric values"}
                    )
                    continue
                cleaned[column] = series.fillna(median)
            elif action == "fillna_mode":
                mode = cleaned[column].mode()
                if mode.empty:
                    skipped.append({**item, "reason": "column has no mode"})
                    continue
                cleaned[column] = cleaned[column].fillna(mode.iloc[0])
            elif action == "cast_numeric":
                values = cleaned[column].astype("string").str.replace(
                    ",", "", regex=False
                )
                cleaned[column] = pd.to_numeric(values, errors="coerce")
            elif action == "drop_duplicates":
                cleaned = cleaned.drop_duplicates()
            elif action == "drop_column":
                cleaned = cleaned.drop(columns=[column])
        except (TypeError, ValueError, OverflowError):
            skipped.append({**item, "reason": "action could not be applied"})
            continue

        applied.append(item)

    return cleaned, applied, skipped