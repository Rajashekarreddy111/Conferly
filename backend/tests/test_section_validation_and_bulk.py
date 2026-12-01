import os
import sys
import uuid
import time
import pytest
from httpx import AsyncClient, ASGITransport

# Set test environment
os.environ["APP_ENV"] = "test"
os.environ["MONGODB_URI"] = "mongodb+mock://localhost:27017"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
from app.database.connection import get_database, connect_to_mongo
from app.database.indexes import init_indexes
from app.core.security import hash_password, create_access_token


@pytest.fixture(scope="function")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="function", autouse=True)
async def setup_test_db():
    await connect_to_mongo()
    await init_indexes()


@pytest.mark.anyio
async def test_strict_section_validation_and_fast_bulk_import():
    """
    Tests:
    1. Creating a student or coordinator with a section NOT in db.sections fails with 400.
    2. Bulk Excel upload for students containing ANY non-existent section rejects the ENTIRE batch (0 added).
    3. Bulk Excel upload for coordinators containing ANY non-existent section rejects the ENTIRE batch (0 added).
    4. Bulk Excel upload of 80 students with valid section succeeds quickly and preserves studentName -> name.
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        db = get_database()
        await db.sections.delete_many({})
        await db.students.delete_many({})
        await db.coordinators.delete_many({})

        # Seed Admin
        admin_id = str(uuid.uuid4().hex)
        admin_email = f"admin_{uuid.uuid4().hex[:4]}@college.edu"
        await db.users.insert_one({
            "_id": admin_id,
            "id": admin_id,
            "name": "Sireesha Moturi",
            "email": admin_email,
            "role": "admin",
            "passwordHash": hash_password("Cse@1234"),
            "status": "Active",
        })
        admin_headers = {"Authorization": f"Bearer {create_access_token(admin_email, 'admin', admin_id)}"}

        # Create only ONE valid section: "CSE-C5"
        await db.sections.insert_one({
            "id": "sec-c5",
            "academicYear": "2026-2027",
            "sectionName": "CSE-C5",
            "status": "Active",
            "createdAt": "2026-12-01",
        })

        # 1a. Single Student with non-existent section -> 400
        res_bad_stu = await client.post("/api/students", json={
            "rollNumber": "24471A0501",
            "name": "Test Student",
            "email": "stu01@college.edu",
            "phoneNumber": "9876543210",
            "academicYear": "2026-2027",
            "section": "NONEXISTENT-SEC",
        }, headers=admin_headers)
        assert res_bad_stu.status_code == 400
        assert "not present in the database" in res_bad_stu.json()["detail"]

        # 1b. Single Coordinator with non-existent section -> 400
        res_bad_coord = await client.post("/api/coordinators", json={
            "name": "Test Coord",
            "email": "coord01@college.edu",
            "assignedSections": ["CSE-C5", "MISSING-SEC"],
        }, headers=admin_headers)
        assert res_bad_coord.status_code == 400
        assert "not present in the database" in res_bad_coord.json()["detail"]

        # 2. Bulk Student Import with 1 valid row and 1 invalid section row -> REJECT ALL (0 inserted)
        res_bulk_stu_fail = await client.post("/api/students/import-bulk", json={
            "students": [
                {
                    "rollNumber": "24471A0501",
                    "studentName": "Valid Student",
                    "email": "validstu@college.edu",
                    "phoneNumber": "9876543210",
                    "academicYear": "2026-2027",
                    "section": "CSE-C5",
                    "initialPassword": "Pass@123",
                },
                {
                    "rollNumber": "24471A0502",
                    "studentName": "Bad Section Student",
                    "email": "badstu@college.edu",
                    "phoneNumber": "9876543211",
                    "academicYear": "2026-2027",
                    "section": "UNKNOWN-99",
                    "initialPassword": "Pass@123",
                },
            ]
        }, headers=admin_headers)
        assert res_bulk_stu_fail.status_code == 400
        assert "UNKNOWN-99" in res_bulk_stu_fail.json()["detail"]
        assert "not present in the database" in res_bulk_stu_fail.json()["detail"]
        assert await db.students.count_documents({}) == 0

        # 3. Bulk Coordinator Import with invalid section -> REJECT ALL (0 inserted)
        res_bulk_coord_fail = await client.post("/api/coordinators/import-bulk", json={
            "coordinators": [
                {
                    "name": "Valid Coord",
                    "email": "c1@college.edu",
                    "assignedSections": ["CSE-C5"],
                },
                {
                    "name": "Bad Coord",
                    "email": "c2@college.edu",
                    "assignedSections": ["FAKE-SEC"],
                },
            ]
        }, headers=admin_headers)
        assert res_bulk_coord_fail.status_code == 400
        assert "FAKE-SEC" in res_bulk_coord_fail.json()["detail"]
        assert await db.coordinators.count_documents({}) == 0

        # 4. Bulk Student Import of 80 students in valid section CSE-C5 -> Fast & stores studentName in name
        batch_rows = [
            {
                "rollNumber": f"24471A05{i:02d}",
                "studentName": f"Student Name {i}",
                "email": f"bulk_stu_{i}@college.edu",
                "phoneNumber": f"987654{i:04d}",
                "academicYear": "2026-2027",
                "section": "cse-c5",
                "initialPassword": "StudentPass@2026",
            }
            for i in range(80)
        ]

        t0 = time.perf_counter()
        res_bulk_ok = await client.post("/api/students/import-bulk", json={"students": batch_rows}, headers=admin_headers)
        elapsed = time.perf_counter() - t0
        assert res_bulk_ok.status_code == 200
        assert "80 students" in res_bulk_ok.json()["message"]
        assert elapsed < 10.0  # Well under 15s timeout!
        assert await db.students.count_documents({}) == 80

        # Verify studentName was properly persisted in 'name' and login returns it
        sample_stu = await db.students.find_one({"rollNumber": "24471A0505"})
        assert sample_stu["name"] == "Student Name 5"
        assert sample_stu["section"] == "CSE-C5"

        login_stu = await client.post("/api/auth/login", json={
            "identifier": "24471A0505",
            "password": "StudentPass@2026",
            "role": "student",
        })
        assert login_stu.status_code == 200
        assert login_stu.json()["user"]["name"] == "Student Name 5"
