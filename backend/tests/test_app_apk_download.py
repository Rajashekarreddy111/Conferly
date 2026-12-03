import os
import sys
import pytest
from httpx import AsyncClient, ASGITransport

os.environ["APP_ENV"] = "test"
os.environ["MONGODB_URI"] = "mongodb+mock://localhost:27017"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app


@pytest.fixture(scope="function")
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_apk_endpoints_and_mobile_cors():
    """
    Tests:
    1. /api/app/info reports APK metadata cleanly.
    2. /api/app/download-apk serves the built APK with application/vnd.android.package-archive content type when present.
    3. CORS allows Capacitor WebView origins (http://localhost, https://localhost, capacitor://localhost) and dev LAN origins.
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for origin in [
            "http://localhost",
            "https://localhost",
            "capacitor://localhost",
            "http://192.168.137.116:5173",
        ]:
            cors_resp = await client.options(
                "/api/auth/login",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert cors_resp.status_code == 200
            assert cors_resp.headers.get("access-control-allow-origin") == origin

        info_resp = await client.get("/api/app/info")
        assert info_resp.status_code == 200
        info_data = info_resp.json()
        assert info_data["filename"] == "Conferly.apk"
        assert "available" in info_data

        dl_resp = await client.get("/api/app/download-apk")
        if info_data["available"]:
            assert dl_resp.status_code == 200
            assert "application/vnd.android.package-archive" in dl_resp.headers.get("content-type", "")
            assert len(dl_resp.content) > 0
        else:
            assert dl_resp.status_code == 404
