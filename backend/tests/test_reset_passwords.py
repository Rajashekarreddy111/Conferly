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
async def test_admin_and_coordinator_reset_passwords():
    """
    Tests:
    1. Admin resets Coordinator's password -> Coordinator logs in with temp password; Admin's password remains unchanged even if sharing email.
    2. Admin resets Student's password -> Student logs in with temp password.
    3. Coordinator resets Student's password inside assigned section -> Succeeds and Student logs in with temp password.
    4. Coordinator tries to reset Student's password outside assigned section -> Rejected with 403 Forbidden.
    5. Coordinator tries to reset another Coordinator's password -> Rejected with 403 Forbidden.
    """
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        db = get_database()
        await db.users.delete_many({})
        await db.coordinators.delete_many({})
        await db.students.delete_many({})
        await db.sections.delete_many({})

        # Seed sections
        await db.sections.insert_many([
            {"id": "sec-c5", "academicYear": "2026-2027", "sectionName": "C5", "status": "Active"},
            {"id": "sec-c6", "academicYear": "2026-2027", "sectionName": "C6", "status": "Active"},
        ])

        # Seed Admin & Coordinator sharing email
        shared_email = "admin_coord@college.edu"
        admin_pwd = "AdminPass@123"
        await db.users.insert_one({
            "id": "admin-1",
            "name": "Sireesha Moturi",
            "email": shared_email,
            "role": "admin",
            "passwordHash": hash_password(admin_pwd),
            "status": "Active",
        })
        await db.coordinators.insert_one({
            "id": "coord-c5",
            "name": "Sireesha Coord",
            "email": shared_email,
            "role": "coordinator",
            "assignedSections": ["C5"],
            "password_hash": hash_password("CoordOld@123"),
            "status": "Active",
        })

        # Seed Student 1 in C5 and Student 2 in C6
        await db.students.insert_many([
            {
                "id": "stu-c5-1",
                "rollNumber": "24C501",
                "name": "Student C5",
                "email": "24c501@college.edu",
                "section": "C5",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("StuOld@123"),
                "status": "Active",
            },
            {
                "id": "stu-c6-1",
                "rollNumber": "24C601",
                "name": "Student C6",
                "email": "24c601@college.edu",
                "section": "C6",
                "academicYear": "2026-2027",
                "role": "student",
                "password_hash": hash_password("StuOld@123"),
                "status": "Active",
            },
        ])

        # Login Admin
        admin_login = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": admin_pwd,
            "role": "admin",
        })
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

        # Validation checks: mismatch & short password rejected
        res_mismatch_coord = await client.post(
            "/api/coordinators/coord-c5/reset-password",
            json={"newPassword": "CoordNew@123", "confirmPassword": "Different@123"},
            headers=admin_headers,
        )
        assert res_mismatch_coord.status_code == 400

        res_short_stu = await client.post(
            "/api/students/stu-c6-1/reset-password",
            json={"newPassword": "123", "confirmPassword": "123"},
            headers=admin_headers,
        )
        assert res_short_stu.status_code == 400

        # 1. Admin resets Coordinator password with explicit Set/Confirm Password
        coord_new_pwd = "CoordCustom@999"
        res_reset_coord = await client.post(
            "/api/coordinators/coord-c5/reset-password",
            json={"newPassword": coord_new_pwd, "confirmPassword": coord_new_pwd},
            headers=admin_headers,
        )
        assert res_reset_coord.status_code == 200
        assert res_reset_coord.json()["success"] is True

        # Coordinator logs in with the newly set password
        coord_login_ok = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": coord_new_pwd,
            "role": "coordinator",
        })
        assert coord_login_ok.status_code == 200
        coord_headers = {"Authorization": f"Bearer {coord_login_ok.json()['token']}"}

        # Admin password STILL works untouched!
        admin_login_still_ok = await client.post("/api/auth/login", json={
            "identifier": shared_email,
            "password": admin_pwd,
            "role": "admin",
        })
        assert admin_login_still_ok.status_code == 200

        # 2. Admin resets Student C6 password with explicit Set/Confirm Password
        stu6_new_pwd = "Stu6Custom@888"
        res_reset_stu_admin = await client.post(
            "/api/students/stu-c6-1/reset-password",
            json={"newPassword": stu6_new_pwd, "confirmPassword": stu6_new_pwd},
            headers=admin_headers,
        )
        assert res_reset_stu_admin.status_code == 200

        stu6_login = await client.post("/api/auth/login", json={
            "identifier": "24C601",
            "password": stu6_new_pwd,
            "role": "student",
        })
        assert stu6_login.status_code == 200

        # 3. Coordinator resets Student C5 password (allowed) with explicit Set/Confirm Password
        stu5_new_pwd = "Stu5Custom@777"
        res_reset_stu_coord = await client.post(
            "/api/students/stu-c5-1/reset-password",
            json={"newPassword": stu5_new_pwd, "confirmPassword": stu5_new_pwd},
            headers=coord_headers,
        )
        assert res_reset_stu_coord.status_code == 200

        stu5_login = await client.post("/api/auth/login", json={
            "identifier": "24C501",
            "password": stu5_new_pwd,
            "role": "student",
        })
        assert stu5_login.status_code == 200

        # 4. Coordinator tries to reset Student C6 password (outside assigned section -> 403)
        res_forbidden_stu = await client.post(
            "/api/students/stu-c6-1/reset-password",
            json={"newPassword": "Hack@1234", "confirmPassword": "Hack@1234"},
            headers=coord_headers,
        )
        assert res_forbidden_stu.status_code == 403

        # 5. Coordinator tries to reset Coordinator password (admin only -> 403)
        res_forbidden_coord = await client.post(
            "/api/coordinators/coord-c5/reset-password",
            json={"newPassword": "Hack@1234", "confirmPassword": "Hack@1234"},
            headers=coord_headers,
        )
        assert res_forbidden_coord.status_code == 403
