from app import main


def test_eda_endpoint_returns_charts_and_insights(asgi_request) -> None:
    csv = b"Age,City,Salary\n20,A,1000\n21,A,1100\n22,B,1200\n23,B,1300\n24,C,1400\n25,C,1500\n26,A,1600\n27,B,1700\n28,C,1800\n29,A,1900\n30,B,2000\n31,C,2100\n"
    response = asgi_request(main.app, "POST", "/api/eda", files={"file": ("sample.csv", csv, "text/csv")})

    assert response.status_code == 200
    body = response.json()
    assert "charts" in body
    assert "insights" in body
    assert body["summary"]["rows_profiled"] == 12


def test_eda_endpoint_rejects_non_csv(asgi_request) -> None:
    response = asgi_request(main.app, "POST", "/api/eda", files={"file": ("notes.txt", b"hi", "text/plain")})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_FILE_TYPE"
