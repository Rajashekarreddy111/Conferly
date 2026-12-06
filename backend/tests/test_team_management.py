import os
import sys
import pytest
from httpx import AsyncClient, ASGITransport

# Set test environment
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


@pytest.fixture(scope="function", autouse=True)
async def setup_team_test_db():
    await connect_to_mongo()
    db = get_database()
    await _clear_collections(db)

    await db.sections.insert_many([
        {"sectionName": "CSE-A", "status": "Active"},
        {"sectionName": "CSE-B", "status": "Active"},
    ])
    await db.academic_years.insert_one({"yearLabel": "2025-2026", "status": "Active"})

    # 1. Admin
    await db.users.insert_one({
        "username": "medurimounika4",
        "email": "medurimounika4@gmail.com",
        "name": "Mounika Meduri",
        "role": "admin",
        "passwordHash": hash_password("Cse@1234"),
        "status": "Active",
    })

    # 2. Coordinator (CSE-A)
    coord_hash = hash_password("CoordPass123")
    await db.coordinators.insert_one({
        "id": "coord-01",
        "email": "coord.csea@college.edu",
        "name": "Prof. Alan Turing",
        "role": "coordinator",
        "assignedSections": ["CSE-A"],
        "passwordHash": coord_hash,
        "status": "Active",
    })
    await db.users.insert_one({
        "email": "coord.csea@college.edu",
        "name": "Prof. Alan Turing",
        "role": "coordinator",
        "assignedSections": ["CSE-A"],
        "passwordHash": coord_hash,
        "status": "Active",
    })

    # 3. Students in CSE-A and leading-zero student rolls
    stu_pw = hash_password("StudentPass1")
    students_seed = [
        ("24471A05FM", "Ravi Kumar", "CSE-A"),
        ("24471A05FA", "Priya Sharma", "CSE-A"),
        ("24471A05J8", "Kiran Rao", "CSE-A"),
        ("24471A05K8", "Sneha Reddy", "CSE-A"),
        ("0024A0501", "Zero Lead One", "CSE-A"),
        ("0024A0502", "Zero Lead Two", "CSE-A"),
        ("24471A05X1", "Conflict Stu 1", "CSE-B"),
        ("24471A05X2", "Conflict Stu 2", "CSE-B"),
        ("24471A05Z9", "Extra Scope Stu", "CSE-B"),
    ]
    for roll, name, sec in students_seed:
        await db.students.insert_one({
            "rollNumber": roll,
            "name": name,
            "email": f"{roll.lower()}@college.edu",
            "section": sec,
            "academicYear": "2025-2026",
            "passwordHash": stu_pw,
            "status": "Active",
        })

    # 4. Two Active Conferences
    await db.conferences.insert_many([
        {
            "id": "conf-ieee-1",
            "shortName": "IEEE-CONF-2026",
            "fullName": "IEEE International Conference on Computing",
            "deadline": "2026-12-30",
            "applicationLink": "https://cmt.example.org/ieee1",
            "targetSections": ["CSE-A", "CSE-B"],
            "status": "Active",
        },
        {
            "id": "conf-acm-2",
            "shortName": "ACM-AI-2026",
            "fullName": "ACM Applied AI Symposium",
            "deadline": "2026-12-31",
            "applicationLink": "https://cmt.example.org/acm2",
            "targetSections": ["CSE-A", "CSE-B"],
            "status": "Active",
        },
    ])

    yield

    await _clear_collections(db)


async def _login(client: AsyncClient, identifier: str, password: str) -> tuple[dict, dict]:
    res = await client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.text
    data = res.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


@pytest.mark.anyio
async def test_1_excel_mapping_import_and_leading_zeros():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")

        payload = {
            "teams": [
                {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                {"serialNumber": "2", "teamName": "C5B2", "rollNumbers": ["24471A05J8", "24471A05K8"]},
                {"serialNumber": "3", "teamName": "TEAM03", "rollNumbers": ["0024A0501", "0024A0502"]},
            ]
        }

        # Preview should report valid & 0 conflicts
        prev_res = await client.post("/api/teams/preview-excel", json=payload, headers=admin_hdrs)
        assert prev_res.status_code == 200
        prev_data = prev_res.json()
        assert prev_data["valid"] is True
        assert len(prev_data["previewTeams"]) == 3
        assert prev_data["conflicts"] == []

        # Import teams transactionally
        imp_res = await client.post("/api/teams/import", json=payload, headers=admin_hdrs)
        assert imp_res.status_code == 200
        imp_data = imp_res.json()
        assert imp_data["createdCount"] == 3

        # Leading zeros preserved and team lookup matches both students
        list_res = await client.get("/api/teams?q=0024A0501", headers=admin_hdrs)
        assert list_res.status_code == 200
        teams = list_res.json()
        assert len(teams) == 1
        assert teams[0]["teamName"] == "TEAM03"
        assert teams[0]["memberRolls"] == ["0024A0501", "0024A0502"]

        # Auth login/me includes team context
        _, stu_user = await _login(client, "0024A0501", "StudentPass1")
        assert stu_user["teamName"] == "TEAM03"
        assert stu_user["teamMemberRolls"] == ["0024A0501", "0024A0502"]


@pytest.mark.anyio
async def test_2_and_3_shared_base_paper_both_directions():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                    {"serialNumber": "3", "teamName": "TEAM03", "rollNumbers": ["0024A0501", "0024A0502"]},
                ]
            },
            headers=admin_hdrs,
        )

        # Scenario 1: Student 1 submits -> Student 2 sees exact same paper & PDF
        fm_hdrs, _ = await _login(client, "24471A05FM", "StudentPass1")
        fa_hdrs, _ = await _login(client, "24471A05FA", "StudentPass1")

        sub1 = await client.post(
            "/api/papers/my-paper",
            json={
                "title": "Federated Healthcare Privacy Preservation",
                "pdfUrl": "/uploads/papers/c5b1.pdf",
                "pdfFileName": "c5b1.pdf",
            },
            headers=fm_hdrs,
        )
        assert sub1.status_code == 201
        paper1 = sub1.json()["paper"]
        assert paper1["teamName"] == "C5B1"

        fa_get = await client.get("/api/papers/my-paper", headers=fa_hdrs)
        assert fa_get.status_code == 200
        fa_data = fa_get.json()
        assert fa_data["hasPaper"] is True
        assert fa_data["paper"]["paperId"] == paper1["paperId"]
        assert fa_data["paper"]["title"] == "Federated Healthcare Privacy Preservation"
        assert fa_data["paper"]["pdfUrl"] == "/uploads/papers/c5b1.pdf"
        assert fa_data["team"]["teamName"] == "C5B1"
        assert fa_data["tracking"]["submissionStatus"] == "Base Paper Submitted"

        # Scenario 2 (Reverse Order): Student 2 of TEAM03 submits first -> Student 1 sees & updates it
        s01_hdrs, _ = await _login(client, "0024A0501", "StudentPass1")
        s02_hdrs, _ = await _login(client, "0024A0502", "StudentPass1")

        sub2 = await client.post(
            "/api/papers/my-paper",
            json={
                "title": "Quantum Resistant Blockchain Ledger",
                "pdfUrl": "/uploads/papers/team03.pdf",
                "pdfFileName": "team03.pdf",
            },
            headers=s02_hdrs,
        )
        assert sub2.status_code == 201

        s01_get = await client.get("/api/papers/my-paper", headers=s01_hdrs)
        assert s01_get.json()["hasPaper"] is True
        assert s01_get.json()["paper"]["title"] == "Quantum Resistant Blockchain Ledger"

        # Student 1 updates shared paper -> reflected for Student 2
        upd1 = await client.put(
            "/api/papers/my-paper",
            json={
                "title": "Quantum Resistant Blockchain Ledger v2",
                "pdfUrl": "/uploads/papers/team03_v2.pdf",
                "pdfFileName": "team03_v2.pdf",
            },
            headers=s01_hdrs,
        )
        assert upd1.status_code == 200

        s02_get = await client.get("/api/papers/my-paper", headers=s02_hdrs)
        assert s02_get.json()["paper"]["title"] == "Quantum Resistant Blockchain Ledger v2"
        assert s02_get.json()["paper"]["pdfUrl"] == "/uploads/papers/team03_v2.pdf"


@pytest.mark.anyio
async def test_4_and_5_shared_conference_selection_proof_and_tracking_remarks():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        coord_hdrs, _ = await _login(client, "coord.csea@college.edu", "CoordPass123")

        await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                ]
            },
            headers=admin_hdrs,
        )

        fm_hdrs, fm_user = await _login(client, "24471A05FM", "StudentPass1")
        fa_hdrs, fa_user = await _login(client, "24471A05FA", "StudentPass1")
        team_id = fm_user["teamId"]

        # Student 1 selects conference -> Student 2 immediately sees selected conference
        sel_res = await client.post(
            f"/api/teams/{team_id}/select-conference",
            json={"conferenceId": "conf-ieee-1"},
            headers=fm_hdrs,
        )
        assert sel_res.status_code == 200
        selected_cid = sel_res.json()["tracking"]["selectedConferenceId"]
        assert sel_res.json()["tracking"]["conferenceName"] == "IEEE-CONF-2026"

        fa_paper = await client.get("/api/papers/my-paper", headers=fa_hdrs)
        assert fa_paper.json()["tracking"]["selectedConferenceId"] == selected_cid
        assert fa_paper.json()["tracking"]["conferenceName"] == "IEEE-CONF-2026"

        # Student 1 submits proof -> only 1 application in DB, and Student 2 sees Applied
        app_res = await client.post(
            "/api/applications/submit",
            json={
                "conferenceId": "conf-ieee-1",
                "rollNumber": "24471A05FM",
                "screenshotProof": "https://cdn.example.com/proof1.png",
                "proofFileName": "proof1.png",
            },
            headers=fm_hdrs,
        )
        assert app_res.status_code == 200

        fa_apps = await client.get(f"/api/students/{fa_user['id']}/applications", headers=fa_hdrs)
        assert fa_apps.status_code == 200
        assert len(fa_apps.json()) == 1
        assert fa_apps.json()[0]["conferenceId"] == "conf-ieee-1"
        assert fa_apps.json()[0]["appliedByRoll"] == "24471A05FM"

        conf_trk = await client.get("/api/conferences/conf-ieee-1/tracking", headers=coord_hdrs)
        assert conf_trk.status_code == 200
        assert "students" not in conf_trk.json()
        team_row = next(t for t in conf_trk.json()["teams"] if t["teamName"] == "C5B1")
        assert "24471A05FA" in team_row["memberRolls"]
        assert team_row["status"] == "Applied"

        # Coordinator updates tracking statuses & remarks -> visible to both students and paper tracking API
        trk_res = await client.patch(
            f"/api/teams/{team_id}/tracking",
            json={
                "reviewStatus": "Under Review",
                "approvalStatus": "Approved",
                "publicationStatus": "Accepted",
                "paymentDetails": {"status": "Paid", "amount": "6500", "transactionId": "TXN999", "notes": "Verified"},
                "coordinatorRemarks": "Strong experimental section",
            },
            headers=coord_hdrs,
        )
        assert trk_res.status_code == 200
        tr = trk_res.json()["tracking"]
        assert tr["reviewStatus"] == "Under Review"
        assert tr["approvalStatus"] == "Approved"
        assert tr["publicationStatus"] == "Accepted"
        assert tr["paymentDetails"]["transactionId"] == "TXN999"
        assert tr["coordinatorRemarks"] == "Strong experimental section"

        fa_find = await client.get("/api/teams/find", headers=fa_hdrs)
        assert fa_find.status_code == 200
        assert fa_find.json()["team"]["tracking"]["coordinatorRemarks"] == "Strong experimental section"
        assert fa_find.json()["team"]["tracking"]["approvalStatus"] == "Approved"

        paper_trk = await client.get("/api/papers/tracking", headers=coord_hdrs)
        assert paper_trk.status_code == 200
        pt_data = paper_trk.json()
        assert pt_data["teamSummary"]["totalTeams"] == 1
        assert pt_data["teams"][0]["teamName"] == "C5B1"
        assert pt_data["teams"][0]["coordinatorRemarks"] == "Strong experimental section"


@pytest.mark.anyio
async def test_6_find_your_team_lookup_and_cross_team_isolation():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                    {"serialNumber": "2", "teamName": "C5B2", "rollNumbers": ["24471A05J8", "24471A05K8"]},
                ]
            },
            headers=admin_hdrs,
        )

        fm_hdrs, _ = await _login(client, "24471A05FM", "StudentPass1")
        fa_hdrs, _ = await _login(client, "24471A05FA", "StudentPass1")
        j8_hdrs, j8_user = await _login(client, "24471A05J8", "StudentPass1")

        # Either teammate finds identical C5B1 team
        r1 = await client.get("/api/teams/find?rollNumber=24471A05FM", headers=fm_hdrs)
        r2 = await client.get("/api/teams/find?rollNumber=24471A05FA", headers=fa_hdrs)
        r_by_mate = await client.get("/api/teams/find?rollNumber=24471A05FA", headers=fm_hdrs)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r_by_mate.status_code == 200
        assert r1.json()["found"] is True
        assert r1.json()["team"]["teamId"] == r2.json()["team"]["teamId"] == r_by_mate.json()["team"]["teamId"]
        assert r1.json()["team"]["teamName"] == "C5B1"
        assert r1.json()["team"]["memberRolls"] == ["24471A05FM", "24471A05FA"]

        # Student from C5B1 cannot search another team's roll or teamId -> 403 Forbidden
        forbidden_roll = await client.get("/api/teams/find?rollNumber=24471A05J8", headers=fm_hdrs)
        assert forbidden_roll.status_code == 403

        forbidden_id = await client.get(f"/api/teams/{j8_user['teamId']}", headers=fm_hdrs)
        assert forbidden_id.status_code == 403


@pytest.mark.anyio
async def test_7_existing_data_migration_preserves_papers_and_apps():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Before mapping, J8 already submitted a base paper and a conference proof
        j8_hdrs, _ = await _login(client, "24471A05J8", "StudentPass1")
        pre_paper = await client.post(
            "/api/papers/my-paper",
            json={
                "title": "Pre-existing Deepfake Forensics Paper",
                "pdfUrl": "/uploads/papers/pre_j8.pdf",
                "pdfFileName": "pre_j8.pdf",
            },
            headers=j8_hdrs,
        )
        assert pre_paper.status_code == 201
        orig_paper_id = pre_paper.json()["paper"]["paperId"]

        pre_app = await client.post(
            "/api/applications/submit",
            json={
                "conferenceId": "conf-acm-2",
                "rollNumber": "24471A05J8",
                "screenshotProof": "https://cdn.example.com/j8_acm.png",
                "proofFileName": "j8_acm.png",
            },
            headers=j8_hdrs,
        )
        assert pre_app.status_code == 200

        # Now Admin uploads Team C5B2 = [J8, K8] (K8 has no paper)
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        imp = await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "2", "teamName": "C5B2", "rollNumbers": ["24471A05J8", "24471A05K8"]},
                ]
            },
            headers=admin_hdrs,
        )
        assert imp.status_code == 200
        assert imp.json()["migratedPapersCount"] == 1
        assert imp.json()["migratedApplicationsCount"] == 1

        # K8 now seamlessly sees J8's preserved base paper & conference application!
        k8_hdrs, k8_user = await _login(client, "24471A05K8", "StudentPass1")
        k8_paper = await client.get("/api/papers/my-paper", headers=k8_hdrs)
        assert k8_paper.json()["hasPaper"] is True
        assert k8_paper.json()["paper"]["paperId"] == orig_paper_id
        assert k8_paper.json()["paper"]["pdfUrl"] == "/uploads/papers/pre_j8.pdf"

        k8_apps = await client.get(f"/api/students/{k8_user['id']}/applications", headers=k8_hdrs)
        assert len(k8_apps.json()) == 1
        assert k8_apps.json()[0]["conferenceId"] == "conf-acm-2"


@pytest.mark.anyio
async def test_8_conflict_detection_and_explicit_resolution():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        x1_hdrs, _ = await _login(client, "24471A05X1", "StudentPass1")
        x2_hdrs, _ = await _login(client, "24471A05X2", "StudentPass1")

        p1 = await client.post(
            "/api/papers/my-paper",
            json={"title": "Paper By X1", "pdfUrl": "/uploads/p1.pdf", "pdfFileName": "p1.pdf"},
            headers=x1_hdrs,
        )
        p2 = await client.post(
            "/api/papers/my-paper",
            json={"title": "Paper By X2", "pdfUrl": "/uploads/p2.pdf", "pdfFileName": "p2.pdf"},
            headers=x2_hdrs,
        )
        assert p1.status_code == 201
        assert p2.status_code == 201
        p2_id = p2.json()["paper"]["paperId"]

        # Both also applied to same conference
        await client.post(
            "/api/applications/submit",
            json={"conferenceId": "conf-ieee-1", "rollNumber": "24471A05X1", "screenshotProof": "https://cdn/1.png"},
            headers=x1_hdrs,
        )
        a2 = await client.post(
            "/api/applications/submit",
            json={"conferenceId": "conf-ieee-1", "rollNumber": "24471A05X2", "screenshotProof": "https://cdn/2.png"},
            headers=x2_hdrs,
        )
        a2_id = a2.json()["id"]

        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        conflict_payload = {
            "teams": [
                {"serialNumber": "9", "teamName": "CONFLICT-T1", "rollNumbers": ["24471A05X1", "24471A05X2"]},
            ]
        }

        # Import without resolution -> 409 Conflict with paper & conference conflicts
        c_res = await client.post("/api/teams/import", json=conflict_payload, headers=admin_hdrs)
        assert c_res.status_code == 409
        detail = c_res.json()["detail"]
        conflict_types = {c["type"] for c in detail["conflicts"]}
        assert "base_paper" in conflict_types
        assert "application" in conflict_types

        # Resolve explicitly keeping p2 & a2 -> 200 OK and X1 sees p2!
        resolved_payload = {
            **conflict_payload,
            "resolutions": [
                {
                    "teamName": "CONFLICT-T1",
                    "chosenPaperId": p2_id,
                    "chosenConferenceApps": {"conf-ieee-1": a2_id},
                }
            ],
        }
        r_res = await client.post("/api/teams/import", json=resolved_payload, headers=admin_hdrs)
        assert r_res.status_code == 200

        x1_paper = await client.get("/api/papers/my-paper", headers=x1_hdrs)
        assert x1_paper.json()["paper"]["paperId"] == p2_id
        assert x1_paper.json()["paper"]["title"] == "Paper By X2"


@pytest.mark.anyio
async def test_9_and_10_duplicate_team_submission_and_validation_errors():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")

        # Duplicate roll number across different teams -> 400 validation error
        dup_roll_res = await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "T1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                    {"serialNumber": "2", "teamName": "T2", "rollNumbers": ["24471A05FA", "24471A05J8"]},
                ]
            },
            headers=admin_hdrs,
        )
        assert dup_roll_res.status_code == 400
        assert "24471A05FA" in dup_roll_res.text

        # Empty team name -> 400 validation error
        empty_name_res = await client.post(
            "/api/teams/import",
            json={"teams": [{"serialNumber": "1", "teamName": "   ", "rollNumbers": ["24471A05FM"]}]},
            headers=admin_hdrs,
        )
        assert empty_name_res.status_code == 400

        # Valid import then second teammate posting does NOT create a duplicate team paper (updates single team record),
        # while another team using the same title gets 409 Conflict
        await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                    {"serialNumber": "2", "teamName": "C5B2", "rollNumbers": ["24471A05J8", "24471A05K8"]},
                ]
            },
            headers=admin_hdrs,
        )
        fm_hdrs, fm_user = await _login(client, "24471A05FM", "StudentPass1")
        fa_hdrs, _ = await _login(client, "24471A05FA", "StudentPass1")
        j8_hdrs, _ = await _login(client, "24471A05J8", "StudentPass1")

        ok_sub = await client.post(
            "/api/papers/my-paper",
            json={"title": "First Team Paper", "pdfUrl": "/uploads/1.pdf"},
            headers=fm_hdrs,
        )
        assert ok_sub.status_code == 201
        orig_pid = ok_sub.json()["paper"]["paperId"]

        # Teammate cannot create a second paper row; DB retains 1 shared team paper
        mate_sub = await client.post(
            "/api/papers/my-paper",
            json={"title": "Updated Shared Team Paper", "pdfUrl": "/uploads/1_updated.pdf"},
            headers=fa_hdrs,
        )
        assert mate_sub.status_code == 201
        assert mate_sub.json()["paper"]["paperId"] == orig_pid

        db = get_database()
        assert await db.base_papers.count_documents({"teamId": fm_user["teamId"]}) == 1

        # Different team attempting duplicate title is rejected with 409
        other_dup = await client.post(
            "/api/papers/my-paper",
            json={"title": "Updated Shared Team Paper", "pdfUrl": "/uploads/other.pdf"},
            headers=j8_hdrs,
        )
        assert other_dup.status_code == 409

        # Duplicate proof submission by teammate updates single team record (no duplicate records)
        await client.post(
            "/api/applications/submit",
            json={"conferenceId": "conf-ieee-1", "rollNumber": "24471A05FM", "screenshotProof": "https://cdn/a.png"},
            headers=fm_hdrs,
        )
        await client.post(
            "/api/applications/submit",
            json={"conferenceId": "conf-ieee-1", "rollNumber": "24471A05FA", "screenshotProof": "https://cdn/b.png"},
            headers=fa_hdrs,
        )
        app_count = await db.applications.count_documents({"conferenceId": "conf-ieee-1"})
        assert app_count == 1


@pytest.mark.anyio
async def test_11_student_write_forbidden_and_safe_reupload_preserves_history():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        coord_hdrs, _ = await _login(client, "coord.csea@college.edu", "CoordPass123")

        await client.post(
            "/api/teams/import",
            json={"teams": [{"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]}]},
            headers=admin_hdrs,
        )

        fm_hdrs, fm_user = await _login(client, "24471A05FM", "StudentPass1")
        orig_team_id = fm_user["teamId"]

        # Student write/list actions blocked with 403
        assert (await client.get("/api/teams", headers=fm_hdrs)).status_code == 403
        assert (
            await client.post(
                "/api/teams/import",
                json={"teams": [{"serialNumber": "1", "teamName": "HACK", "rollNumbers": ["24471A05FM"]}]},
                headers=fm_hdrs,
            )
        ).status_code == 403
        assert (
            await client.put(
                f"/api/teams/{orig_team_id}",
                json={"teamName": "HACK", "rollNumbers": ["24471A05FM"]},
                headers=fm_hdrs,
            )
        ).status_code == 403
        assert (await client.delete(f"/api/teams/{orig_team_id}", headers=fm_hdrs)).status_code == 403
        assert (
            await client.patch(
                f"/api/teams/{orig_team_id}/tracking",
                json={"approvalStatus": "Approved"},
                headers=fm_hdrs,
            )
        ).status_code == 403

        # Add base paper + tracking remarks
        await client.post(
            "/api/papers/my-paper",
            json={"title": "Preserved Team Paper", "pdfUrl": "/uploads/preserved.pdf"},
            headers=fm_hdrs,
        )
        await client.patch(
            f"/api/teams/{orig_team_id}/tracking",
            json={"coordinatorRemarks": "Must remain after re-upload", "approvalStatus": "Approved"},
            headers=coord_hdrs,
        )

        # Safe re-upload updates member roster without losing teamId, paper, or tracking history!
        re_imp = await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {
                        "serialNumber": "1",
                        "teamName": "C5B1",
                        "rollNumbers": ["24471A05FM", "24471A05FA", "24471A05J8"],
                    }
                ]
            },
            headers=admin_hdrs,
        )
        assert re_imp.status_code == 200
        assert re_imp.json()["updatedCount"] == 1

        det = await client.get(f"/api/teams/{orig_team_id}", headers=admin_hdrs)
        assert det.status_code == 200
        det_data = det.json()
        assert det_data["teamId"] == orig_team_id
        assert det_data["memberRolls"] == ["24471A05FM", "24471A05FA", "24471A05J8"]
        assert det_data["basePaper"]["title"] == "Preserved Team Paper"
        assert det_data["tracking"]["coordinatorRemarks"] == "Must remain after re-upload"
        assert det_data["tracking"]["approvalStatus"] == "Approved"
        assert len(det_data["tracking"]["history"]) >= 2


@pytest.mark.anyio
async def test_12_manage_conferences_team_targeting_and_applied_teams():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_hdrs, _ = await _login(client, "medurimounika4", "Cse@1234")
        coord_hdrs, _ = await _login(client, "coord.csea@college.edu", "CoordPass123")

        await client.post(
            "/api/teams/import",
            json={
                "teams": [
                    {"serialNumber": "1", "teamName": "C5B1", "rollNumbers": ["24471A05FM", "24471A05FA"]},
                    {"serialNumber": "2", "teamName": "C5B2", "rollNumbers": ["24471A05J8", "24471A05K8"]},
                ]
            },
            headers=admin_hdrs,
        )

        fm_hdrs, fm_user = await _login(client, "24471A05FM", "StudentPass1")
        fa_hdrs, _ = await _login(client, "24471A05FA", "StudentPass1")
        j8_hdrs, _ = await _login(client, "24471A05J8", "StudentPass1")
        c5b1_id = fm_user["teamId"]

        # Create conference targeted exclusively to Team C5B1
        create_res = await client.post(
            "/api/conferences",
            json={
                "fullName": "Targeted Team Research Conference 2026",
                "shortName": "TTRC-2026",
                "applicationLink": "https://cmt.example.org/ttrc",
                "deadline": "2026-12-30",
                "scope": "targeted",
                "targetSections": [],
                "targetTeams": [c5b1_id],
            },
            headers=admin_hdrs,
        )
        assert create_res.status_code == 201
        new_conf_id = create_res.json()["id"]

        # C5B1 teammates see TTRC-2026, while C5B2 does not
        fa_confs = await client.get("/api/conferences", headers=fa_hdrs)
        assert any(c["id"] == new_conf_id for c in fa_confs.json())
        j8_confs = await client.get("/api/conferences", headers=j8_hdrs)
        assert all(c["id"] != new_conf_id for c in j8_confs.json())

        # Submit proof for C5B1
        app_res = await client.post(
            "/api/applications/submit",
            json={
                "conferenceId": new_conf_id,
                "rollNumber": "24471A05FM",
                "screenshotProof": "https://cdn.example.com/ttrc_proof.png",
            },
            headers=fm_hdrs,
        )
        assert app_res.status_code == 200

        # Coordinator / Admin GET /api/conferences resolves targetTeamNames and appliedTeams dynamically
        list_res = await client.get("/api/conferences", headers=admin_hdrs)
        ttrc = next(c for c in list_res.json() if c["id"] == new_conf_id)
        assert ttrc["targetTeamNames"] == ["C5B1"]
        assert ttrc["appliedTeams"] == ["C5B1"]

        # Conference tracking returns team metrics and team roster keyed by Team Name
        trk_res = await client.get(f"/api/conferences/{new_conf_id}/tracking", headers=coord_hdrs)
        assert trk_res.status_code == 200
        trk = trk_res.json()
        assert trk["eligibleTeamsCount"] == 1
        assert trk["appliedTeamsCount"] == 1
        assert trk["teamCompletionPercentage"] == 100.0
        assert trk["teams"][0]["teamName"] == "C5B1"
        assert trk["teams"][0]["status"] == "Applied"
