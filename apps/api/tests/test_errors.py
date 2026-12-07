from fastapi import FastAPI, HTTPException

from app.errors import AppError, install_handlers


def test_app_error_uses_documented_error_shape(asgi_request) -> None:
    app = FastAPI()
    install_handlers(app)

    @app.get("/invalid")
    def invalid_request():
        raise AppError("BAD_CSV", "Upload a usable CSV.", 400, retry=False)

    response = asgi_request(app, "GET", "/invalid")

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "BAD_CSV",
            "message": "Upload a usable CSV.",
            "retry": False,
        }
    }


def test_unexpected_error_is_sanitized(asgi_request) -> None:
    app = FastAPI()
    install_handlers(app)

    @app.get("/unexpected")
    def unexpected_error():
        raise RuntimeError("private implementation detail")

    response = asgi_request(app, "GET", "/unexpected")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL",
            "message": "Something went wrong on our side.",
            "retry": True,
        }
    }
    assert "private implementation detail" not in response.text


def test_http_exception_uses_documented_error_shape(asgi_request) -> None:
    app = FastAPI()
    install_handlers(app)

    @app.get("/missing")
    def missing_resource():
        raise HTTPException(status_code=404, detail="Resource not found.")

    response = asgi_request(app, "GET", "/missing")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "HTTP_ERROR",
            "message": "Resource not found.",
            "retry": False,
        }
    }