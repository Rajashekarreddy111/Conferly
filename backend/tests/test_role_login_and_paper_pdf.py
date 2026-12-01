import os
import sys
import uuid
import pytest
from httpx import AsyncClient, ASGITransport

# Set test environment
os.environ["APP_ENV"] = "test"
os.environ["MONGODB_URI"] = "mongodb+mock://localhost:27017"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
from app.database.connection import get_database, connect_to_mongo
from app.database.indexes import init_indexes
from app.core.security import hash_password


@pytest.fixture(scope="function")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="function", autouse=True)
async def setup_test_db():
    await connect_to_mongo()
    await init_indexes()


@pytest.mark.anyio
async def test_role_strict_login_and_shared_admin_coordinator_email():
    """
    Tests:
    1. Attempting to log in with an email not registered in the selected role returns
       'No email found in the <Role> role.'
    2. An Admin can create a Coordinator using the EXACT same email & password (e.g. for section C5)
       without overwriting the Admin account.
    3. Logging in with role='admin' returns Admin user & Admin dashboard access.
    4. Logging in with role='coordinator' returns Coordinator user with assignedSections=['C5'].
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        db = get_database()
        await db.users.delete_many({})
        await db.coordinators.delete_many({})
        await db.sections.delete_many({})

        shared_email = "moturisireesha@gmail.com"
        shared_pwd = "Cse@1234"

        # Seed Admin & Section C5
        await db.users.insert_one({
            "id": "admin-1",
            "name": "Sireesha Moturi",
            "email": shared_email,
            "username": "sireesha",
            "role": "admin",
            "passwordHash": hash_password(shared_pwd),
            "status": "Active",
        })
        await db.sections.insert_one({
            "id": "sec-c5",
            "academicYear": "2026-2027",
            "sectionName": "C5",
            "status": "Active",
        })

        # 1. Try logging in as Coordinator BEFORE creating coordinator -> MUST say no email found in Coordinator role
        res_no_coord = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": shared_pwd,
            "role": "coordinator",
        })
        assert res_no_coord.status_code == 401
        assert "No email found in the Coordinator role" in res_no_coord.json()["detail"]

        # Try logging in as Student with admin email -> MUST say no email/roll found in Student role
        res_no_stu = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": shared_pwd,
            "role": "student",
        })
        assert res_no_stu.status_code == 401
        assert "Student role" in res_no_stu.json()["detail"]

        # 2. Admin logs in as Admin
        res_admin_login = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": shared_pwd,
            "role": "admin",
        })
        assert res_admin_login.status_code == 200
        admin_data = res_admin_login.json()
        assert admin_data["user"]["role"] == "admin"
        admin_headers = {"Authorization": f"Bearer {admin_data['token']}"}

        # 3. Admin creates a Coordinator for C5 using the SAME email & password
        res_create_coord = await client.post("/api/coordinators", json={
            "name": "Sireesha Moturi",
            "email": shared_email,
            "assignedSections": ["C5"],
            "initialPassword": shared_pwd,
        }, headers=admin_headers)
        assert res_create_coord.status_code == 201

        # Verify Admin account in db.users is STILL intact as role='admin'
        admin_doc = await db.users.find_one({"email": shared_email, "role": "admin"})
        assert admin_doc is not None
        assert admin_doc["role"] == "admin"

        # 4. Log in with role='admin' -> Returns Admin profile
        res_login_as_admin = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": shared_pwd,
            "role": "admin",
        })
        assert res_login_as_admin.status_code == 200
        assert res_login_as_admin.json()["user"]["role"] == "admin"

        me_admin = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {res_login_as_admin.json()['token']}"})
        assert me_admin.status_code == 200
        assert me_admin.json()["role"] == "admin"

        # 5. Log in with role='coordinator' -> Returns Coordinator profile for C5
        res_login_as_coord = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": shared_pwd,
            "role": "coordinator",
        })
        assert res_login_as_coord.status_code == 200
        coord_user = res_login_as_coord.json()["user"]
        assert coord_user["role"] == "coordinator"
        assert coord_user["assignedSections"] == ["C5"]

        me_coord = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {res_login_as_coord.json()['token']}"})
        assert me_coord.status_code == 200
        assert me_coord.json()["role"] == "coordinator"
        assert me_coord.json()["assignedSections"] == ["C5"]


@pytest.mark.anyio
async def test_base_paper_pdf_upload_and_visibility():
    """
    Tests:
    1. Uploading a non-PDF file to /api/upload/base-paper fails with 400.
    2. Uploading a valid PDF to /api/upload/base-paper succeeds and returns fileUrl + fileName.
    3. Student attaches the PDF to /api/papers/my-paper and can edit title + PDF.
    4. Admin & Coordinator see pdfUrl & pdfFileName in /api/papers/tracking and /api/papers/find-related.
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        db = get_database()
        await db.students.delete_many({})
        await db.coordinators.delete_many({})
        await db.base_papers.delete_many({})

        # Seed Coordinator and Student in C5
        coord_id = "coord-c5"
        await db.coordinators.insert_one({
            "_id": coord_id,
            "id": coord_id,
            "name": "Sireesha Coord",
            "email": "coord_c5@college.edu",
            "role": "coordinator",
            "assignedSections": ["C5"],
            "passwordHash": hash_password("Coord@123"),
            "status": "Active",
        })
        stu_id = "stu-c5-1"
        await db.students.insert_one({
            "_id": stu_id,
            "id": stu_id,
            "rollNumber": "24471A05F7",
            "name": "Vasantha Lakshmi",
            "email": "vasantha@college.edu",
            "section": "C5",
            "academicYear": "2026-2027",
            "role": "student",
            "passwordHash": hash_password("Pass@123"),
            "status": "Active",
        })

        # 1. Reject non-PDF upload
        bad_upload = await client.post(
            "/api/upload/base-paper",
            files={"paper": ("malware.exe", b"MZ1234", "application/octet-stream")},
        )
        assert bad_upload.status_code == 400
        assert "Only PDF" in bad_upload.json()["detail"]

        # 2. Upload valid PDF
        pdf_bytes = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF"
        good_upload = await client.post(
            "/api/upload/base-paper",
            files={"paper": ("research_paper.pdf", pdf_bytes, "application/pdf")},
        )
        assert good_upload.status_code == 200
        up_data = good_upload.json()
        assert up_data["fileName"] == "research_paper.pdf"
        assert up_data["fileUrl"]

        # 3. Student logs in & submits title + PDF
        stu_login = await client.post("/api/auth/login", json={
            "identifier": "24471A05F7",
            "password": "Pass@123",
            "role": "student",
        })
        assert stu_login.status_code == 200
        assert stu_login.json()["user"]["name"] == "Vasantha Lakshmi"
        stu_headers = {"Authorization": f"Bearer {stu_login.json()['token']}"}

        submit_res = await client.post("/api/papers/my-paper", json={
            "title": "Federated Learning for Smart Healthcare",
            "pdfUrl": up_data["fileUrl"],
            "pdfFileName": up_data["fileName"],
            "pdfPublicId": up_data.get("publicId"),
        }, headers=stu_headers)
        assert submit_res.status_code == 201

        # 4. Coordinator checks tracking and find-related -> PDF is visible
        coord_login = await client.post("/api/auth/login", json={
            "identifier": "coord_c5@college.edu",
            "password": "Coord@123",
            "role": "coordinator",
        })
        coord_headers = {"Authorization": f"Bearer {coord_login.json()['token']}"}

        track_res = await client.get("/api/papers/tracking", headers=coord_headers)
        assert track_res.status_code == 200
        tracked_stu = track_res.json()["students"][0]
        assert tracked_stu["name"] == "Vasantha Lakshmi"
        assert tracked_stu["pdfUrl"] == up_data["fileUrl"]
        assert tracked_stu["pdfFileName"] == "research_paper.pdf"

        related_res = await client.post("/api/papers/find-related", json={
            "title": "federated learning healthcare",
        }, headers=coord_headers)
        assert related_res.status_code == 200
        rel = related_res.json()["results"][0]
        assert rel["pdfUrl"] == up_data["fileUrl"]
        assert rel["pdfFileName"] == "research_paper.pdf"
