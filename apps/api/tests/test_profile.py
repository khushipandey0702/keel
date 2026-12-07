from pathlib import Path

import pandas as pd
import pytest

from app import profile
from app.errors import AppError
from app.profile import build_profile, read_csv_safely

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "messy.csv"


@pytest.fixture
def messy_csv() -> bytes:
    return FIXTURE_PATH.read_bytes()


def test_profile_reports_deterministic_facts(messy_csv: bytes) -> None:
    dataframe = read_csv_safely(messy_csv)
    result = build_profile(dataframe)

    age = next(column for column in result["columns"] if column["name"] == "Age")
    assert result["rows_profiled"] == 4
    assert result["duplicate_rows"] == 1
    assert age["null_pct"] == 25.0
    assert result["numeric_summary"]["Age"] == {
        "min": 34.0,
        "p50": 34.0,
        "max": 40.0,
        "iqr_outlier_count": 0,
    }
    assert len(result["sample_rows"]) == 4


def test_read_csv_strips_headers_and_accepts_utf8_bom() -> None:
    dataframe = read_csv_safely("\ufeff Age , City \n25,Oslo\n".encode("utf-8"))

    assert list(dataframe.columns) == ["Age", "City"]
    assert dataframe.iloc[0].to_dict() == {"Age": 25, "City": "Oslo"}


def test_read_csv_falls_back_to_latin1() -> None:
    dataframe = read_csv_safely(b"Age,City\n25,Caf\xe9\n")

    assert dataframe.loc[0, "City"] == "Caf\xe9"


@pytest.mark.parametrize(
    ("raw", "expected_columns"),
    [
        (b"Age,City\n25,Pune\n", ["Age", "City"]),
        (b"Age;City\n25;Pune\n", ["Age", "City"]),
        (b"Age\tCity\n25\tPune\n", ["Age", "City"]),
    ],
)
def test_read_csv_detects_common_delimiters(
    raw: bytes, expected_columns: list[str]
) -> None:
    dataframe = read_csv_safely(raw)

    assert list(dataframe.columns) == expected_columns
    assert dataframe.shape == (1, 2)


def test_read_csv_preserves_quoted_delimiter_inside_value() -> None:
    dataframe = read_csv_safely(b"Age,Salary,City\n34,\"50,000\",Pune\n")

    assert dataframe.shape == (1, 3)
    assert dataframe.loc[0, "Salary"] == "50,000"


def test_read_csv_rejects_single_column_file() -> None:
    with pytest.raises(AppError) as error:
        read_csv_safely(b"Age\n25\n")

    assert error.value.code == "BAD_CSV"
    assert "2+ columns" in error.value.message


def test_read_csv_caps_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(profile, "MAX_ROWS", 2)

    dataframe = read_csv_safely(b"Age,City\n20,A\n21,B\n22,C\n")

    assert len(dataframe) == 2


def test_read_csv_rejects_file_over_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(profile, "MAX_BYTES", 4)

    with pytest.raises(AppError) as error:
        read_csv_safely(b"Age,City\n25,Oslo\n")

    assert error.value.code == "FILE_TOO_LARGE"
    assert error.value.status == 413


@pytest.mark.parametrize(
    "raw",
    [
        b" ",
        b"Age,City\n",
        b"Age\n25\n",
        b'Age,City\n25,"unfinished\n',
    ],
)
def test_read_csv_rejects_empty_or_unusable_csv(raw: bytes) -> None:
    with pytest.raises(AppError) as error:
        read_csv_safely(raw)

    assert error.value.code == "BAD_CSV"


def test_profile_skips_non_finite_numeric_values() -> None:
    dataframe = pd.DataFrame({"value": [1.0, float("inf"), 3.0], "label": ["a", "b", "c"]})

    result = build_profile(dataframe)

    assert result["numeric_summary"]["value"]["min"] == 1.0
    assert result["numeric_summary"]["value"]["max"] == 3.0