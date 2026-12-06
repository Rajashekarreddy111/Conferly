import asyncio
from typing import List
from fastapi import APIRouter, Depends
from app.database.connection import get_database
from app.core.dependencies import require_coordinator_or_admin
from app.core.date_utils import is_past_deadline
from app.api.routes.conferences import format_conf_doc
from app.services.team_service import normalize_roll

router = APIRouter(prefix="/reports", tags=["Reports"])

def is_student_eligible(student: dict, conf: dict) -> bool:
    if conf.get("scope") == "global":
        return True
    target_sections = conf.get("_targetSectionsSet")
    if target_sections is not None:
        if student.get("section") in target_sections:
            return True
    elif student.get("section") in (conf.get("targetSections") or []):
        return True
    target_students = conf.get("_targetStudentsSet")
    if target_students is not None:
        return student.get("rollNumber") in target_students or student.get("id") in target_students
    raw_students = conf.get("targetStudents") or []
    return student.get("rollNumber") in raw_students or student.get("id") in raw_students

@router.get("/admin")
async def get_admin_reports(current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()

    # Fetch all collections concurrently with strict field projections (1 parallel round-trip)
    raw_students, raw_coords, raw_secs, raw_confs, raw_apps, raw_team_members, raw_teams, raw_papers = await asyncio.gather(
        db.students.find(
            {"status": "Active"},
            {"_id": 1, "id": 1, "name": 1, "studentName": 1, "rollNumber": 1, "section": 1, "academicYear": 1, "teamId": 1},
        ).to_list(None),
        db.coordinators.find(
            {"status": "Active"},
            {"_id": 1, "id": 1, "name": 1, "email": 1, "assignedSections": 1},
        ).to_list(None),
        db.sections.find(
            {"status": "Active"},
            {"_id": 1, "id": 1, "sectionName": 1, "academicYear": 1},
        ).to_list(None),
        db.conferences.find(
            {},
            {"_id": 1, "id": 1, "fullName": 1, "shortName": 1, "deadline": 1, "status": 1, "scope": 1, "targetSections": 1, "targetStudents": 1},
        ).to_list(None),
        db.applications.find(
            {"status": "Applied"},
            {"conferenceId": 1, "rollNumber": 1, "studentId": 1, "teamId": 1, "_id": 0},
        ).to_list(None),
        db.team_members.find({}, {"rollNumber": 1, "teamId": 1, "_id": 0}).to_list(None),
        db.teams.find({}, {"teamId": 1, "teamName": 1, "section": 1, "sections": 1, "memberRolls": 1, "_id": 0}).to_list(None),
        db.base_papers.find({}, {"teamId": 1, "rollNumber": 1, "_id": 0}).to_list(None),
    )

    roll_to_team_id = {normalize_roll(tm.get("rollNumber")): tm.get("teamId") for tm in raw_team_members if tm.get("rollNumber")}
    teams = []
    for t in raw_teams:
        tid = t.get("teamId")
        if not tid:
            continue
        t_secs = set(t.get("sections") or ([t["section"]] if t.get("section") else []))
        teams.append({
            "teamId": tid,
            "teamName": t.get("teamName", ""),
            "section": t.get("section", ""),
            "sections": list(t_secs),
            "memberRolls": [normalize_roll(r) for r in (t.get("memberRolls") or []) if normalize_roll(r)],
        })

    def is_team_eligible(team: dict, conf: dict) -> bool:
        if conf.get("scope") == "global":
            return True
        target_teams = set(conf.get("targetTeams") or [])
        if target_teams and (team["teamId"] in target_teams or team["teamName"] in target_teams):
            return True
        target_secs = conf.get("_targetSectionsSet") or set(conf.get("targetSections") or [])
        team_secs = set(team.get("sections") or ([team["section"]] if team.get("section") else []))
        return bool(target_secs and (team_secs & target_secs))

    def has_team_applied(team: dict, conf: dict) -> bool:
        c_id = conf["id"]
        if (c_id, team["teamId"]) in applied_keys:
            return True
        return any((c_id, r) in applied_keys for r in team.get("memberRolls", []))

    students = [
        {
            "id": str(s.get("_id") or s.get("id")),
            "name": s.get("name") or s.get("studentName") or "",
            "rollNumber": normalize_roll(s.get("rollNumber", "")),
            "section": s.get("section", ""),
            "academicYear": s.get("academicYear", ""),
            "teamId": roll_to_team_id.get(normalize_roll(s.get("rollNumber", ""))) or s.get("teamId"),
        }
        for s in raw_students
    ]

    coordinators = [
        {
            "id": str(c.get("_id") or c.get("id")),
            "name": c.get("name", ""),
            "email": c.get("email", ""),
            "assignedSections": c.get("assignedSections", []),
        }
        for c in raw_coords
    ]

    sections = [
        {
            "id": str(sec.get("_id") or sec.get("id")),
            "sectionName": sec.get("sectionName", ""),
            "academicYear": sec.get("academicYear", ""),
        }
        for sec in raw_secs
    ]

    conferences = []
    for raw_c in raw_confs:
        conf = format_conf_doc(raw_c)
        conf["_isExpired"] = is_past_deadline(conf["deadline"]) or conf["status"] == "Expired"
        conf["_targetSectionsSet"] = set(conf.get("targetSections") or [])
        conf["_targetStudentsSet"] = set(conf.get("targetStudents") or [])
        conferences.append(conf)

    # Map applications by (conferenceId, rollNumber), (conferenceId, studentId), and (conferenceId, teamId)
    applied_keys = set()
    for a in raw_apps:
        conf_id = str(a.get("conferenceId", ""))
        roll = normalize_roll(a.get("rollNumber", ""))
        s_id = str(a.get("studentId", ""))
        t_id = a.get("teamId") or (roll_to_team_id.get(roll) if roll else None)
        if roll:
            applied_keys.add((conf_id, roll))
        if s_id:
            applied_keys.add((conf_id, s_id))
        if t_id:
            applied_keys.add((conf_id, t_id))

    def has_applied(student: dict, conf: dict) -> bool:
        c_id = conf["id"]
        if student.get("teamId") and (c_id, student["teamId"]) in applied_keys:
            return True
        return (c_id, student["rollNumber"]) in applied_keys or (c_id, student["id"]) in applied_keys

    # Pre-index teams and students by section and pre-compute team-based and student-based aggregates
    teams_by_section = {}
    section_team_stats = {}
    team_global_eligible = 0
    team_global_applied = 0
    team_global_pending = 0
    applied_distinct_team_ids = set()

    for t in teams:
        t_sec = t["section"] or (t["sections"][0] if t["sections"] else "")
        teams_by_section.setdefault(t_sec, []).append(t)
        sec_tb = section_team_stats.setdefault(t_sec, [0, 0, 0, 0])
        for conf in conferences:
            if is_team_eligible(t, conf):
                is_expired = conf["_isExpired"]
                applied = has_team_applied(t, conf)
                sec_tb[0] += 1
                team_global_eligible += 1
                if applied:
                    sec_tb[1] += 1
                    team_global_applied += 1
                    applied_distinct_team_ids.add(t["teamId"])
                elif is_expired:
                    sec_tb[3] += 1
                else:
                    sec_tb[2] += 1
                    team_global_pending += 1

    students_by_section = {}
    section_stats = {}
    global_eligible = 0
    global_applied = 0
    global_pending = 0

    for s in students:
        sec_name = s["section"]
        students_by_section.setdefault(sec_name, []).append(s)
        sec_bucket = section_stats.setdefault(sec_name, [0, 0, 0, 0])  # [eligible, applied, pending, expired_not_applied]
        for conf in conferences:
            if is_student_eligible(s, conf):
                is_expired = conf["_isExpired"]
                applied = has_applied(s, conf)
                sec_bucket[0] += 1
                global_eligible += 1
                if applied:
                    sec_bucket[1] += 1
                    global_applied += 1
                elif is_expired:
                    sec_bucket[3] += 1
                else:
                    sec_bucket[2] += 1
                    global_pending += 1

    # --- 1. Conference-Wise Report (Team-based + legacy compatible keys) ---
    conference_wise = []
    for idx, conf in enumerate(conferences):
        is_expired = conf["_isExpired"]
        eligible_teams = [t for t in teams if is_team_eligible(t, conf)]
        t_elig = len(eligible_teams)
        t_app = 0
        t_pen = 0
        t_exp = 0
        for t in eligible_teams:
            if has_team_applied(t, conf):
                t_app += 1
            elif is_expired:
                t_exp += 1
            else:
                t_pen += 1
        t_rate = f"{(t_app / t_elig * 100):.1f}%" if t_elig > 0 else "0%"

        conference_wise.append({
            "id": conf["id"],
            "sno": idx + 1,
            "fullName": conf["fullName"],
            "shortName": conf["shortName"],
            "status": "Expired" if is_expired else "Active",
            "deadline": conf["deadline"],
            "eligibleCount": t_elig,
            "appliedCount": t_app,
            "pendingCount": t_pen,
            "expiredNotAppliedCount": t_exp,
            "participationRate": t_rate,
            "eligibleTeamsCount": t_elig,
            "appliedTeamsCount": t_app,
            "pendingTeamsCount": t_pen,
            "expiredNotAppliedTeamsCount": t_exp,
            "teamParticipationRate": t_rate,
        })

    # --- 2. Section-Wise Report ---
    section_wise = []
    for idx, sec in enumerate(sections):
        sec_name = sec["sectionName"]
        enrollment = len(students_by_section.get(sec_name, []))
        sec_team_count = len(teams_by_section.get(sec_name, []))
        t_tot, t_app, t_pen, t_exp = section_team_stats.get(sec_name, [0, 0, 0, 0])
        t_rate = f"{(t_app / t_tot * 100):.1f}%" if t_tot > 0 else "0%"

        section_wise.append({
            "id": sec["id"],
            "sno": idx + 1,
            "sectionName": sec_name,
            "academicYear": sec["academicYear"],
            "studentEnrollment": enrollment,
            "teamCount": sec_team_count,
            "totalEligibleSubmissions": t_tot,
            "appliedSubmissions": t_app,
            "pendingSubmissions": t_pen,
            "expiredNotAppliedSubmissions": t_exp,
            "participationRate": t_rate,
        })

    # --- 3. Coordinator-Wise Report ---
    coordinator_wise = []
    for idx, coord in enumerate(coordinators):
        assigned_secs = coord.get("assignedSections") or []
        strength = 0
        team_strength = 0
        total_eligible_submissions = 0
        applied_submissions = 0
        pending_submissions = 0
        expired_not_applied_submissions = 0

        for sec_name in set(assigned_secs):
            strength += len(students_by_section.get(sec_name, []))
            team_strength += len(teams_by_section.get(sec_name, []))
            sec_tot, sec_app, sec_pen, sec_exp = section_team_stats.get(sec_name, [0, 0, 0, 0])
            total_eligible_submissions += sec_tot
            applied_submissions += sec_app
            pending_submissions += sec_pen
            expired_not_applied_submissions += sec_exp

        rate = f"{(applied_submissions / total_eligible_submissions * 100):.1f}%" if total_eligible_submissions > 0 else "0%"

        coordinator_wise.append({
            "id": coord["id"],
            "sno": idx + 1,
            "coordinatorName": coord["name"],
            "email": coord["email"],
            "sections": ", ".join(assigned_secs) if assigned_secs else "None",
            "studentStrength": strength,
            "teamStrength": team_strength,
            "totalEligibleSubmissions": total_eligible_submissions,
            "appliedSubmissions": applied_submissions,
            "pendingSubmissions": pending_submissions,
            "expiredNotAppliedSubmissions": expired_not_applied_submissions,
            "participationRate": rate,
        })

    overall_rate = round((global_applied / global_eligible) * 100) if global_eligible > 0 else 0
    team_rate = round((team_global_applied / team_global_eligible) * 100) if team_global_eligible > 0 else 0
    paper_team_ids = {p.get("teamId") for p in raw_papers if p.get("teamId")}

    return {
        "summary": {
            "totalStudents": len(students),
            "totalCoordinators": len(coordinators),
            "totalSections": len(sections),
            "totalConferences": len(conferences),
            "totalTeams": len(teams),
            "teamsWithBasePaper": len(paper_team_ids),
            "totalEligibleTeams": team_global_eligible,
            "totalAppliedTeams": team_global_applied,
            "totalPendingTeams": team_global_pending,
            "appliedTeamCount": len(applied_distinct_team_ids),
            "teamParticipationRate": team_rate,
            "totalApplied": global_applied,
            "totalNotApplied": global_pending,
            "overallParticipationRate": team_rate if teams else overall_rate,
        },
        "conferenceWise": conference_wise,
        "sectionWise": section_wise,
        "coordinatorWise": coordinator_wise,
    }
