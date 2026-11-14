import os

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)
BUILT = os.path.isfile(os.path.join(os.path.dirname(main.__file__), "static", "app", "index.html"))


def test_web_app_index_and_screen_routes():
    if not BUILT:
        assert client.get("/app").status_code == 404
        return
    for path in ("/app", "/app/", "/app/login", "/app/camera"):
        r = client.get(path)
        assert r.status_code == 200 and "<html" in r.text.lower(), path
        assert r.headers["cache-control"] == "no-cache"


def test_web_app_does_not_leave_its_folder():
    for path in ("/app/../main.py", "/app/..%2Fmain.py", "/app/%2e%2e/%2e%2e/requirements.txt"):
        r = client.get(path)
        assert "FastAPI" not in r.text and "fastapi" not in r.text.lower()[:200], path
