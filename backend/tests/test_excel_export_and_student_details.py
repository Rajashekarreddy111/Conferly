import io
import os
import sys
import pytest
from httpx import AsyncClient, ASGITransport
from openpyxl import load_workbook

os.environ["APP_ENV"] = "test"
os.environ["MONGODB_URI"] = "mongodb+mock://localhost:27017"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
from app.core.security import hash_password
from app.database.connection import get_database, connect_to_mongo


@pytest.fixture(scope="function")
def anyio_backend():
    return "asyncio"


async def _clear_collections(db):
    for col in (
        "users",
        "students",
        "coordinators",
        "base_papers",
        "conferences",
        "applications",
        "sections",
        "academic_years",
        "teams",
        "team_members",
        "team_paper_tracking",
    ):
        await db[col].delete_many({})


async def _login(client: AsyncClient, identifier: str, password: str, role: str) -> str:
    resp = await client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password, "role": role},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(scope="function", autouse=True)
async def setup_export_and_details_db():
    await connect_to_mongo()
    db = get_database()
    await _clear_collections(db)

    await db.sections.insert_many([
        {"sectionName": "CSE-A", "academicYear": "2025-2026", "status": "Active"},
        {"sectionName": "CSE-B", "academicYear": "2025-2026", "status": "Active"},
    ])
    await db.academic_years.insert_many([
        {"year": "2024-2025", "status": "Active"},
        {"year": "2025-2026", "status": "Active"},
    ])

    await db.users.insert_one({
        "username": "admin_user",
        "email": "admin@college.edu",
        "name": "Admin User",
        "role": "admin",
        "passwordHash": hash_password("Admin@123"),
        "status": "Active",
    })

    coord_pw = hash_password("CoordPass123")
    await db.coordinators.insert_one({
        "id": "coord-a",
        "email": "coord.csea@college.edu",
        "name": "Coordinator CSE-A",
        "role": "coordinator",
        "assignedSections": ["CSE-A"],
        "passwordHash": coord_pw,
        "status": "Active",
    })
    await db.users.insert_one({
        "email": "coord.csea@college.edu",
        "name": "Coordinator CSE-A",
        "role": "coordinator",
        "assignedSections": ["CSE-A"],
        "passwordHash": coord_pw,
        "status": "Active",
    })

    stu_pw = hash_password("StudentPass1")
    students = [
        # Team C11 (CSE-A, 2025-2026) - leading zero phone + leading zero roll
        {
            "rollNumber": "24471A0519",
            "name": "Gadi Durga Kiran",
            "email": "24471a0519@college.edu",
            "phoneNumber": "0987654321",
            "section": "CSE-A",
            "academicYear": "2025-2026",
            "passwordHash": stu_pw,
            "status": "Active",
            "payslipLink": "",
            "proposedTitle": "",
            "studentMentor": "",
        },
        {
            "rollNumber": "24471A0521",
            "name": "Goli Pavan Kumar",
            "email": "24471a0521@college.edu",
            "phoneNumber": "9014758203",
            "section": "CSE-A",
            "academicYear": "2025-2026",
            "passwordHash": stu_pw,
            "status": "Active",
            "payslipLink": "https://pay.college.edu/pavan",
            "proposedTitle": "Smart Campus AI",
            "studentMentor": "Dr. S. Rao",
        },
        # Team C12 (CSE-A, 2024-2025) - leading zero roll
        {
            "rollNumber": "0024A0501",
            "name": "Zero Lead Student",
            "email": "0024a0501@college.edu",
            "phoneNumber": "0012345678",
            "section": "CSE-A",
            "academicYear": "2024-2025",
            "passwordHash": stu_pw,
            "status": "Active",
            "payslipLink": "https://pay.college.edu/zero1",
            "proposedTitle": "Edge Quantum Mesh",
            "studentMentor": "Prof. K. Verma",
        },
        # Team B01 (CSE-B, 2025-2026)
        {
            "rollNumber": "24471A0601",
            "name": "CSE B Student One",
            "email": "24471a0601@college.edu",
            "phoneNumber": "9123456780",
            "section": "CSE-B",
            "academicYear": "2025-2026",
            "passwordHash": stu_pw,
            "status": "Active",
            "payslipLink": "https://pay.college.edu/b01",
            "proposedTitle": "Autonomous Microgrid",
            "studentMentor": "Dr. M. Devi",
        },
    ]
    for s in students:
        await db.students.insert_one(dict(s))
        await db.users.insert_one({
            "rollNumber": s["rollNumber"],
            "name": s["name"],
            "email": s["email"],
            "phoneNumber": s["phoneNumber"],
            "section": s["section"],
            "academicYear": s["academicYear"],
            "role": "student",
            "passwordHash": stu_pw,
            "status": "Active",
            "payslipLink": s["payslipLink"],
            "proposedTitle": s["proposedTitle"],
            "studentMentor": s["studentMentor"],
        })

    await db.teams.insert_many([
        {
            "teamId": "TEAM-C11",
            "serialNumber": 1,
            "teamName": "C11",
            "normalizedTeamName": "C11",
            "section": "CSE-A",
            "sections": ["CSE-A"],
            "academicYear": "2025-2026",
            "memberRolls": ["24471A0519", "24471A0521"],
            "basePaperId": "BP-C11",
        },
        {
            "teamId": "TEAM-C12",
            "serialNumber": 2,
            "teamName": "C12",
            "normalizedTeamName": "C12",
            "section": "CSE-A",
            "sections": ["CSE-A"],
            "academicYear": "2024-2025",
            "memberRolls": ["0024A0501"],
            "basePaperId": "BP-C12",
        },
        {
            "teamId": "TEAM-B01",
            "serialNumber": 3,
            "teamName": "B01",
            "normalizedTeamName": "B01",
            "section": "CSE-B",
            "sections": ["CSE-B"],
            "academicYear": "2025-2026",
            "memberRolls": ["24471A0601"],
            "basePaperId": None,
        },
    ])

    await db.team_members.insert_many([
        {"mappingId": "MAP-C11-1", "teamId": "TEAM-C11", "rollNumber": "24471A0519", "section": "CSE-A"},
        {"mappingId": "MAP-C11-2", "teamId": "TEAM-C11", "rollNumber": "24471A0521", "section": "CSE-A"},
        {"mappingId": "MAP-C12-1", "teamId": "TEAM-C12", "rollNumber": "0024A0501", "section": "CSE-A"},
        {"mappingId": "MAP-B01-1", "teamId": "TEAM-B01", "rollNumber": "24471A0601", "section": "CSE-B"},
    ])

    await db.base_papers.insert_many([
        {
            "paperId": "BP-C11",
            "teamId": "TEAM-C11",
            "rollNumber": "24471A0519",
            "title": "Deep Learning Intrusion Detection",
            "normalizedTitle": "deep learning intrusion detection",
            "pdfUrl": "https://res.cloudinary.com/demo/raw/upload/bp_c11.pdf",
            "section": "CSE-A",
            "academicYear": "2025-2026",
        },
        {
            "paperId": "BP-C12",
            "teamId": "TEAM-C12",
            "rollNumber": "0024A0501",
            "title": "Federated Learning IoT Security",
            "normalizedTitle": "federated learning iot security",
            "pdfUrl": "https://res.cloudinary.com/demo/raw/upload/bp_c12.pdf",
            "section": "CSE-A",
            "academicYear": "2024-2025",
        },
    ])

    yield
    await _clear_collections(db)


@pytest.mark.anyio
async def test_student_additional_details_save_validate_and_isolation():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        stu1_token = await _login(client, "24471A0519", "StudentPass1", "student")
        stu2_token = await _login(client, "24471A0521", "StudentPass1", "student")
        admin_token = await _login(client, "admin_user", "Admin@123", "admin")

        # 1. Invalid URL is rejected cleanly
        bad_resp = await client.put(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {stu1_token}"},
            json={
                "payslipLink": "ftp://invalid.example.com/file",
                "proposedTitle": "Valid Title",
                "studentMentor": "Dr. A",
            },
        )
        assert bad_resp.status_code == 422

        # 2. Valid update succeeds & preserves untouched existing fields
        save_resp = await client.put(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {stu1_token}"},
            json={
                "payslipLink": "https://payments.college.edu/receipt/519",
                "proposedTitle": "AI Guardrail Platform",
                "studentMentor": "Dr. S. Rao",
            },
        )
        assert save_resp.status_code == 200, save_resp.text
        saved = save_resp.json()
        assert saved["payslipLink"] == "https://payments.college.edu/receipt/519"
        assert saved["proposedTitle"] == "AI Guardrail Platform"
        assert saved["studentMentor"] == "Dr. S. Rao"

        # 3. GET /me/details and /api/auth/me reflect persisted fields & preserve untouched existing fields
        get_resp = await client.get(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {stu1_token}"},
        )
        assert get_resp.status_code == 200
        assert get_resp.json()["payslipLink"] == "https://payments.college.edu/receipt/519"

        me_resp = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {stu1_token}"},
        )
        assert me_resp.status_code == 200
        me_data = me_resp.json()
        assert me_data["proposedTitle"] == "AI Guardrail Platform"
        assert me_data["studentMentor"] == "Dr. S. Rao"
        assert me_data["name"] == "Gadi Durga Kiran"
        assert me_data["phoneNumber"] == "0987654321"
        assert me_data["section"] == "CSE-A"
        assert me_data["academicYear"] == "2025-2026"

        # 4. Student 2's details remain untouched (no cross-student mutation)
        stu2_get = await client.get(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {stu2_token}"},
        )
        assert stu2_get.status_code == 200
        assert stu2_get.json()["payslipLink"] == "https://pay.college.edu/pavan"
        assert stu2_get.json()["proposedTitle"] == "Smart Campus AI"

        # 5. Admin / Coordinator cannot access student-only /me/details
        admin_me = await client.put(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"payslipLink": "https://x.com", "proposedTitle": "X", "studentMentor": "Y"},
        )
        assert admin_me.status_code == 403


@pytest.mark.anyio
async def test_excel_export_exact_template_and_dynamic_filters():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        stu1_token = await _login(client, "24471A0519", "StudentPass1", "student")
        admin_token = await _login(client, "admin_user", "Admin@123", "admin")
        coord_token = await _login(client, "coord.csea@college.edu", "CoordPass123", "coordinator")

        # Update Student 1 details first so exported Excel verifies updated values too (including entered paperLink!)
        up = await client.put(
            "/api/students/me/details",
            headers={"Authorization": f"Bearer {stu1_token}"},
            json={
                "payslipLink": "https://pay.college.edu/updated519",
                "paperLink": "https://ieeexplore.ieee.org/document/9991234",
                "proposedTitle": "Smart Campus AI",
                "studentMentor": "Dr. S. Rao",
            },
        )
        assert up.status_code == 200
        assert up.json()["paperLink"] == "https://ieeexplore.ieee.org/document/9991234"

        # A. Unfiltered export as Admin -> All 3 teams, exact template formatting & merged blocks
        resp_all = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"section": "ALL", "academicYear": "ALL", "teamId": "ALL", "selectedRolls": []},
        )
        assert resp_all.status_code == 200, resp_all.text
        assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in resp_all.headers["content-type"]

        wb = load_workbook(io.BytesIO(resp_all.content))
        assert wb.sheetnames == ["Teams"]
        ws = wb["Teams"]
        assert ws.max_column == 9
        headers = [ws.cell(row=1, column=c).value for c in range(1, 10)]
        assert headers == [
            "S.No",
            "Team no",
            "Student Mentor",
            "RollNumber",
            "Names",
            "Phone No",
            "Base Paper Title",
            "Basepaper link",
            "Proposed Title",
        ]

        # Check Team C11 block spans rows 2..4 (min 3 rows) with exact merged ranges
        merged_strs = {str(rng) for rng in ws.merged_cells.ranges}
        for col_letter in ("A", "B", "G", "H", "I"):
            assert f"{col_letter}2:{col_letter}4" in merged_strs
        assert "J2:J4" not in merged_strs

        # Row 2 & 3 member details + leading-zero text formatting preserved
        assert str(ws["A2"].value) == "1"
        assert ws["B2"].value == "C11"
        assert ws["C2"].value == "Dr. S. Rao"
        assert ws["D2"].value == "24471A0519"
        assert ws["E2"].value == "Gadi Durga Kiran"
        assert ws["F2"].value == "0987654321"
        assert ws["F2"].number_format == "@"
        assert ws["G2"].value == "Deep Learning Intrusion Detection"
        assert ws["H2"].value == "https://ieeexplore.ieee.org/document/9991234"
        assert ws["I2"].value == "Smart Campus AI"
        assert ws["H5"].value == "https://res.cloudinary.com/demo/raw/upload/bp_c12.pdf"

        # Leading-zero roll in Team C12 (rows 5..7)
        assert ws["D5"].value == "0024A0501"
        assert ws["D5"].number_format == "@"
        assert ws["F5"].value == "0012345678"

        # Total populated roll numbers in unfiltered admin export == 4 (no duplicates)
        exported_rolls = [
            ws.cell(row=r, column=4).value
            for r in range(2, ws.max_row + 1)
            if ws.cell(row=r, column=4).value
        ]
        assert exported_rolls == ["24471A0519", "24471A0521", "0024A0501", "24471A0601"]

        # B. Section filter (CSE-B only) -> excludes CSE-A students
        resp_sec_b = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"section": "CSE-B"},
        )
        assert resp_sec_b.status_code == 200
        ws_b = load_workbook(io.BytesIO(resp_sec_b.content))["Teams"]
        rolls_b = [ws_b.cell(row=r, column=4).value for r in range(2, ws_b.max_row + 1) if ws_b.cell(row=r, column=4).value]
        assert rolls_b == ["24471A0601"]

        # C. Academic Year filter (2024-2025 only)
        resp_yr = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"academicYear": "2024-2025"},
        )
        assert resp_yr.status_code == 200
        ws_yr = load_workbook(io.BytesIO(resp_yr.content))["Teams"]
        rolls_yr = [ws_yr.cell(row=r, column=4).value for r in range(2, ws_yr.max_row + 1) if ws_yr.cell(row=r, column=4).value]
        assert rolls_yr == ["0024A0501"]

        # D. Team filter (TEAM-C11 only)
        resp_team = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"teamId": "TEAM-C11"},
        )
        assert resp_team.status_code == 200
        ws_tm = load_workbook(io.BytesIO(resp_team.content))["Teams"]
        rolls_tm = [ws_tm.cell(row=r, column=4).value for r in range(2, ws_tm.max_row + 1) if ws_tm.cell(row=r, column=4).value]
        assert rolls_tm == ["24471A0519", "24471A0521"]

        # E. Selected students only -> unselected teammate 24471A0521 must be excluded!
        resp_sel = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"selectedRolls": ["24471A0519", "0024A0501"]},
        )
        assert resp_sel.status_code == 200
        ws_sel = load_workbook(io.BytesIO(resp_sel.content))["Teams"]
        rolls_sel = [ws_sel.cell(row=r, column=4).value for r in range(2, ws_sel.max_row + 1) if ws_sel.cell(row=r, column=4).value]
        assert rolls_sel == ["24471A0519", "0024A0501"]

        # F. Combined filters (2025-2026 + CSE-A + selectedRolls=[24471A0519, 0024A0501])
        # Only 24471A0519 matches ALL 3 conditions (0024A0501 is 2024-2025)!
        resp_combo = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "section": "CSE-A",
                "academicYear": "2025-2026",
                "selectedRolls": ["24471A0519", "0024A0501"],
            },
        )
        assert resp_combo.status_code == 200
        ws_combo = load_workbook(io.BytesIO(resp_combo.content))["Teams"]
        rolls_combo = [ws_combo.cell(row=r, column=4).value for r in range(2, ws_combo.max_row + 1) if ws_combo.cell(row=r, column=4).value]
        assert rolls_combo == ["24471A0519"]

        # G. Coordinator security: cannot export unauthorized CSE-B section, unfiltered excludes CSE-B
        coord_forbid = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {coord_token}"},
            json={"section": "CSE-B"},
        )
        assert coord_forbid.status_code == 403

        coord_unfiltered = await client.get(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {coord_token}"},
        )
        assert coord_unfiltered.status_code == 200
        ws_c = load_workbook(io.BytesIO(coord_unfiltered.content))["Teams"]
        rolls_c = [ws_c.cell(row=r, column=4).value for r in range(2, ws_c.max_row + 1) if ws_c.cell(row=r, column=4).value]
        assert rolls_c == ["24471A0519", "24471A0521", "0024A0501"]

        # H. Empty combination returns valid header-only Excel with 0 student rows
        empty_resp = await client.post(
            "/api/teams/export-excel",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"section": "CSE-B", "academicYear": "2024-2025"},
        )
        assert empty_resp.status_code == 200
        ws_empty = load_workbook(io.BytesIO(empty_resp.content))["Teams"]
        assert ws_empty.max_row == 1
        rolls_empty = [ws_empty.cell(row=r, column=4).value for r in range(2, ws_empty.max_row + 1) if ws_empty.cell(row=r, column=4).value]
        assert rolls_empty == []
