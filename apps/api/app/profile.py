import csv
import io
import json
import math

import pandas as pd

from .config import MAX_BYTES, MAX_ROWS
from .errors import AppError


def _detect_delimiter(raw: bytes) -> str:
    sample_bytes = raw[:65536]
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            sample = sample_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
        try:
            return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
        except csv.Error:
            return ","
    return ","


def read_csv_safely(raw: bytes) -> pd.DataFrame:
    if len(raw) > MAX_BYTES:
        raise AppError("FILE_TOO_LARGE", "The file is larger than 8 MB.", 413)
    if not raw.strip():
        raise AppError("BAD_CSV", "The file is empty.")

    dataframe = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            dataframe = pd.read_csv(
                io.BytesIO(raw),
                nrows=MAX_ROWS,
                encoding=encoding,
                sep=_detect_delimiter(raw),
                on_bad_lines="skip",
                low_memory=False,
            )
            break
        except UnicodeDecodeError:
            continue
        except pd.errors.EmptyDataError as exc:
            raise AppError("BAD_CSV", "The file has no data.") from exc
        except pd.errors.ParserError as exc:
            raise AppError(
                "BAD_CSV", "This does not look like a valid CSV file."
            ) from exc

    if dataframe is None:
        raise AppError("BAD_CSV", "Could not read the text encoding of this file.")
    if dataframe.shape[1] < 2 or dataframe.shape[0] < 1:
        raise AppError(
            "BAD_CSV",
            "A usable CSV needs a header row, 2+ columns and 1+ rows.",
        )

    dataframe.columns = [str(column).strip() for column in dataframe.columns]
    return dataframe


def build_profile(dataframe: pd.DataFrame) -> dict:
    columns = []
    for column in dataframe.columns:
        series = dataframe[column]
        column_profile = {
            "name": column,
            "dtype": str(series.dtype),
            "null_pct": round(float(series.isna().mean() * 100), 1),
            "unique": int(series.nunique(dropna=True)),
        }
        if pd.api.types.is_object_dtype(series.dtype):
            column_profile["sample"] = [
                str(value) for value in series.dropna().unique()[:3]
            ]
        columns.append(column_profile)

    numeric_summary = {}
    for column in dataframe.select_dtypes(include="number").columns:
        values = dataframe[column].dropna()
        values = values[values.map(math.isfinite)]
        if values.empty:
            continue

        first_quartile = values.quantile(0.25)
        third_quartile = values.quantile(0.75)
        interquartile_range = third_quartile - first_quartile
        outliers = (values < first_quartile - 1.5 * interquartile_range) | (
            values > third_quartile + 1.5 * interquartile_range
        )
        numeric_summary[column] = {
            "min": float(values.min()),
            "p50": float(values.median()),
            "max": float(values.max()),
            "iqr_outlier_count": int(outliers.sum()),
        }

    return {
        "rows_profiled": int(len(dataframe)),
        "duplicate_rows": int(dataframe.duplicated().sum()),
        "columns": columns,
        "numeric_summary": numeric_summary,
        "sample_rows": json.loads(
            dataframe.head(5).to_json(orient="records")
        ),
    }