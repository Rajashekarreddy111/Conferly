import os
import sys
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
async def test_bulk_delete_students_admin_and_coordinator():
    """
    Tests:
    1. Empty studentIds returns 400 Bad Request.
    2. Coordinator attempting to bulk delete a batch containing an out-of-section student gets 403 Forbidden and deletes nothing.
    3. Coordinator successfully bulk deletes students inside their assigned section, removing linked student users and applications.
    4. Admin successfully bulk deletes students across any sections.
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        db = get_database()
        await db.users.delete_many({})
        await db.coordinators.delete_many({})
        await db.students.delete_many({})
        await db.applications.delete_many({})
        await db.sections.delete_many({})

        await db.sections.insert_many([
            {"id": "sec-c5", "academicYear": "2026-2027", "sectionName": "C5", "status": "Active"},
            {"id": "sec-c6", "academicYear": "2026-2027", "sectionName": "C6", "status": "Active"},
        ])

        await db.users.insert_one({
            "id": "admin-1",
            "name": "Sireesha Moturi",
            "email": "admin@college.edu",
            "role": "admin",
            "passwordHash": hash_password("AdminPass@123"),
            "status": "Active",
        })
        await db.coordinators.insert_one({
            "id": "coord-c5",
            "name": "Coord C5",
            "email": "coordc5@college.edu",
            "role": "coordinator",
            "assignedSections": ["C5"],
            "password_hash": hash_password("CoordPass@123"),
            "status": "Active",
        })

        students_seed = [
            {
                "id": "stu-c5-1",
                "rollNumber": "24C501",
                "name": "Alice C5",
                "email": "24c501@college.edu",
                "section": "C5",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("Stu@123"),
                "status": "Active",
            },
            {
                "id": "stu-c5-2",
                "rollNumber": "24C502",
                "name": "Bob C5",
                "email": "24c502@college.edu",
                "section": "C5",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("Stu@123"),
                "status": "Active",
            },
            {
                "id": "stu-c6-1",
                "rollNumber": "24C601",
                "name": "Charlie C6",
                "email": "24c601@college.edu",
                "section": "C6",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("Stu@123"),
                "status": "Active",
            },
            {
                "id": "stu-c6-2",
                "rollNumber": "24C602",
                "name": "Diana C6",
                "email": "24c602@college.edu",
                "section": "C6",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("Stu@123"),
                "status": "Active",
            },
        ]
        await db.students.insert_many(students_seed)
        await db.users.insert_many([dict(s) for s in students_seed])
        await db.applications.insert_many([
            {"id": "app-1", "studentId": "stu-c5-1", "rollNumber": "24C501", "conferenceId": "conf-1"},
            {"id": "app-2", "studentId": "stu-c5-2", "rollNumber": "24C502", "conferenceId": "conf-1"},
            {"id": "app-3", "studentId": "stu-c6-1", "rollNumber": "24C601", "conferenceId": "conf-1"},
            {"id": "app-4", "studentId": "stu-c6-2", "rollNumber": "24C602", "conferenceId": "conf-1"},
        ])

        coord_login = await client.post("/api/auth/login", json={
            "identifier": "coordc5@college.edu",
            "password": "CoordPass@123",
            "role": "coordinator",
        })
        assert coord_login.status_code == 200
        coord_headers = {"Authorization": f"Bearer {coord_login.json()['access_token']}"}

        # 1. Empty payload rejected
        res_empty = await client.post("/api/students/bulk-delete", json={"studentIds": []}, headers=coord_headers)
        assert res_empty.status_code == 400

        # 2. Out-of-scope atomic rejection
        res_forbid = await client.post(
            "/api/students/bulk-delete",
            json={"studentIds": ["stu-c5-1", "stu-c6-1"]},
            headers=coord_headers,
        )
        assert res_forbid.status_code == 403
        assert await db.students.count_documents({}) == 4
        assert await db.applications.count_documents({}) == 4

        # 3. Coordinator bulk deletes C5 students
        res_coord_ok = await client.post(
            "/api/students/bulk-delete",
            json={"studentIds": ["stu-c5-1", "stu-c5-2"]},
            headers=coord_headers,
        )
        assert res_coord_ok.status_code == 200
        assert "2 students" in res_coord_ok.json()["message"]
        assert await db.students.count_documents({}) == 2
        assert await db.users.count_documents({"role": "student"}) == 2
        assert await db.applications.count_documents({}) == 2

        # Admin account untouched
        assert await db.users.count_documents({"role": "admin"}) == 1

        # 4. Admin bulk deletes remaining C6 students
        admin_login = await client.post("/api/auth/login", json={
            "identifier": "admin@college.edu",
            "password": "AdminPass@123",
            "role": "admin",
        })
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        res_admin_ok = await client.post(
            "/api/students/bulk-delete",
            json={"studentIds": ["stu-c6-1", "stu-c6-2"]},
            headers=admin_headers,
        )
        assert res_admin_ok.status_code == 200
        assert await db.students.count_documents({}) == 0
        assert await db.users.count_documents({"role": "student"}) == 0
        assert await db.applications.count_documents({}) == 0
