from typing import Any

import numpy as np
import pandas as pd


def _clean_series(series: pd.Series) -> pd.Series:
    return series.dropna()


def histogram_chart(series: pd.Series, bins: int = 12) -> dict[str, Any] | None:
    values = pd.to_numeric(_clean_series(series), errors="coerce").dropna()
    if len(values) < 3 or values.nunique() < 2:
        return None
    counts, edges = np.histogram(values.to_numpy(dtype=float), bins=min(bins, max(3, int(values.nunique()))))
    labels = [f"{edges[i]:.2f}-{edges[i + 1]:.2f}" for i in range(len(counts))]
    return {
        "chart_type": "bar",
        "title": f"Distribution of {series.name}",
        "x": labels,
        "series": [{"name": str(series.name), "data": [int(v) for v in counts.tolist()]}],
        "note": "MEASURED from numeric values (missing values ignored).",
    }


def category_chart(series: pd.Series, max_categories: int = 10) -> dict[str, Any] | None:
    values = _clean_series(series).astype(str).str.strip()
    values = values[values != ""]
    if values.empty:
        return None
    unique = int(values.nunique())
    if unique < 2 or unique > 20:
        return None
    counts = values.value_counts().head(max_categories)
    return {
        "chart_type": "bar",
        "title": f"Top categories in {series.name}",
        "x": [str(v) for v in counts.index.tolist()],
        "series": [{"name": "count", "data": [int(v) for v in counts.values.tolist()]}],
        "note": f"MEASURED from top {len(counts)} categories out of {unique} unique values.",
    }


def correlation_chart(dataframe: pd.DataFrame, max_columns: int = 8) -> dict[str, Any] | None:
    numeric = dataframe.select_dtypes(include="number")
    if numeric.shape[1] < 2:
        return None
    # Prefer columns with variance and fewer missing values.
    stats = []
    for col in numeric.columns:
        s = pd.to_numeric(numeric[col], errors="coerce")
        non_null = s.dropna()
        if len(non_null) < 3 or non_null.nunique() < 2:
            continue
        stats.append((col, float(non_null.isna().mean()) if False else non_null.var()))
    cols = [name for name, _ in sorted(stats, key=lambda item: (-item[1], item[0]))[:max_columns]]
    if len(cols) < 2:
        cols = [str(c) for c in numeric.columns[:max_columns]]
    corr = numeric[cols].corr(numeric_only=True).round(3).fillna(0)
    matrix = []
    for row_name in corr.index:
        row = {"column": str(row_name)}
        for col_name in corr.columns:
            row[str(col_name)] = float(corr.loc[row_name, col_name])
        matrix.append(row)
    return {
        "chart_type": "heatmap",
        "title": "Correlation (numeric columns)",
        "x": [str(c) for c in corr.columns.tolist()],
        "series": [{"name": "correlation", "data": matrix}],
        "note": "MEASURED Pearson correlation on numeric columns.",
    }


def _is_skewed(series: pd.Series, threshold: float = 1.0) -> bool:
    values = pd.to_numeric(series.dropna(), errors="coerce").dropna()
    if len(values) < 20:
        return False
    skew = values.skew()
    if pd.isna(skew):
        return False
    return abs(float(skew)) >= threshold


def build_eda(dataframe: pd.DataFrame) -> dict[str, Any]:
    charts: list[dict[str, Any]] = []
    insights: list[dict[str, str]] = []

    numeric_cols = [c for c in dataframe.columns if pd.api.types.is_numeric_dtype(dataframe[c])]
    skewed = [c for c in numeric_cols if _is_skewed(dataframe[c])]
    ordered_numeric = skewed + [c for c in numeric_cols if c not in skewed]

    for col in ordered_numeric:
        chart = histogram_chart(dataframe[col])
        if chart:
            charts.append(chart)
            series = pd.to_numeric(dataframe[col], errors="coerce").dropna()
            insights.append({
                "kind": "MEASURED",
                "text": f"{col}: min {series.min():.3g}, median {series.median():.3g}, max {series.max():.3g}, missing {float(dataframe[col].isna().mean()*100):.1f}%.",
            })
            break

    categorical_cols = [c for c in dataframe.columns if not pd.api.types.is_numeric_dtype(dataframe[c])]
    for col in categorical_cols:
        chart = category_chart(dataframe[col])
        if chart:
            charts.append(chart)
            values = dataframe[col].dropna().astype(str).str.strip()
            values = values[values != ""]
            if not values.empty:
                top = values.value_counts().idxmax()
                insights.append({
                    "kind": "MEASURED",
                    "text": f"{col}: {values.nunique()} unique values; most common is '{top}' ({int(values.value_counts().iloc[0])} rows).",
                })
            break

    corr = correlation_chart(dataframe)
    if corr and len(charts) < 3:
        charts.append(corr)
        numeric = dataframe.select_dtypes(include="number")
        if numeric.shape[1] >= 2:
            c = numeric.corr(numeric_only=True)
            best = None
            for i, a in enumerate(c.columns):
                for b in c.columns[i + 1:]:
                    val = c.loc[a, b]
                    if pd.isna(val):
                        continue
                    score = abs(float(val))
                    if best is None or score > abs(best[2]):
                        best = (str(a), str(b), float(val))
            if best:
                insights.append({
                    "kind": "MEASURED",
                    "text": f"Strongest observed numeric relationship: {best[0]} vs {best[1]} correlation {best[2]:.2f}.",
                })

    if not charts:
        insights.append({
            "kind": "MEASURED",
            "text": "No chartable numeric or low-cardinality categorical columns were found in the first 5,000 rows.",
        })
    else:
        insights.append({
            "kind": "HYPOTHESIS",
            "text": "Use these charts to pick cleaning steps; confirm patterns with domain context before making decisions.",
        })

    return {
        "charts": charts[:3],
        "insights": insights[:5],
        "summary": {
            "rows_profiled": int(len(dataframe)),
            "numeric_columns": int(dataframe.select_dtypes(include="number").shape[1]),
            "categorical_columns": int(dataframe.shape[1] - dataframe.select_dtypes(include="number").shape[1]),
        },
    }
