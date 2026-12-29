import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

from fastapi.testclient import TestClient

from api import app

client = TestClient(app)
REACT_DEV_SERVER = "http://localhost:5173"


def test_the_react_dev_server_origin_is_allowed():
    res = client.get("/health", headers={"Origin": REACT_DEV_SERVER})
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == REACT_DEV_SERVER


def test_other_origins_get_no_permission_header():
    res = client.get("/health", headers={"Origin": "http://somewhere-else.example"})
    assert res.status_code == 200   # the server still answers: it is the BROWSER that enforces CORS
    assert "access-control-allow-origin" not in res.headers


def test_preflight_for_a_put_is_answered():
    res = client.options(
        "/drivers/d1/location",
        headers={
            "Origin": REACT_DEV_SERVER,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == REACT_DEV_SERVER
    assert "PUT" in res.headers["access-control-allow-methods"]


def test_preflight_for_the_browser_post_calls_is_answered():
    for path in ("/bookings", "/agent/chat"):
        res = client.options(
            path,
            headers={
                "Origin": REACT_DEV_SERVER,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert res.status_code == 200, path
        assert res.headers["access-control-allow-origin"] == REACT_DEV_SERVER
        assert "POST" in res.headers["access-control-allow-methods"]
