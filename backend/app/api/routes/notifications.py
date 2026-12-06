import asyncio
from typing import List
from fastapi import APIRouter, Depends
from app.database.connection import get_database
from app.core.dependencies import get_current_user
from app.core.date_utils import is_approaching_deadline, get_time_remaining
from app.api.routes.conferences import format_conf_doc
from app.services.team_service import resolve_student_team, resolve_student_teams_bulk, normalize_roll

router = APIRouter(prefix="/notifications", tags=["Notifications"])

@router.get("/deadlines", response_model=List[dict])
async def get_deadline_notifications(
    current_user: dict = Depends(get_current_user)
):
    db = get_database()
    role = (current_user.get("role") or "").lower()

    conf_projection = {
        "shortName": 1,
        "fullName": 1,
        "deadline": 1,
        "status": 1,
        "scope": 1,
        "targetSections": 1,
        "targetStudents": 1,
        "applicationLink": 1,
        "id": 1,
    }

    if role in ("coordinator", "mentor"):
        coord_sections = current_user.get("assignedSections") or []
        raw_confs, all_teams = await asyncio.gather(
            db.conferences.find({"status": {"$ne": "Archived"}}, conf_projection).to_list(None),
            db.teams.find(
                {"$or": [{"section": {"$in": coord_sections}}, {"sections": {"$in": coord_sections}}]},
                {"teamId": 1, "teamName": 1, "section": 1, "sections": 1, "memberRolls": 1, "_id": 0},
            ).to_list(None) if coord_sections else asyncio.sleep(0, result=[]),
        )

        conferences = []
        for c in raw_confs:
            conf = format_conf_doc(c)
            if conf["status"] == "Active" and is_approaching_deadline(conf["deadline"]):
                is_relevant = (conf["scope"] == "global") or any(
                    sec in coord_sections for sec in (conf.get("targetSections") or [])
                )
                if is_relevant:
                    conferences.append(conf)

        if not conferences:
            return []

        conf_ids = [conf["id"] for conf in conferences]
        app_docs = await db.applications.find(
            {"conferenceId": {"$in": conf_ids}, "status": "Applied"},
            {"conferenceId": 1, "rollNumber": 1, "teamId": 1, "_id": 0},
        ).to_list(None)

        applied_by_conf = {}
        for a in app_docs:
            cid = str(a.get("conferenceId", ""))
            bucket = applied_by_conf.setdefault(cid, set())
            if a.get("rollNumber"):
                bucket.add(normalize_roll(a["rollNumber"]))
            if a.get("teamId"):
                bucket.add(a["teamId"])

        alerts = []
        for conf in conferences:
            applied_ids = applied_by_conf.get(conf["id"], set())
            target_secs = set(conf.get("targetSections") or [])
            target_teams = set(conf.get("targetTeams") or [])

            eligible_teams = []
            for t in all_teams:
                tid = t.get("teamId")
                tname = t.get("teamName", "")
                t_secs = set(t.get("sections") or ([t["section"]] if t.get("section") else []))
                in_scope = (
                    (conf.get("scope") == "global" and not target_secs and not target_teams)
                    or (bool(target_secs) and bool(t_secs & target_secs))
                    or (bool(target_teams) and (tid in target_teams or tname in target_teams))
                )
                if in_scope:
                    eligible_teams.append(t)

            unapplied_teams = 0
            for t in eligible_teams:
                tid = t.get("teamId")
                rolls = [normalize_roll(r) for r in (t.get("memberRolls") or []) if normalize_roll(r)]
                if (tid and tid in applied_ids) or any(r in applied_ids for r in rolls):
                    continue
                unapplied_teams += 1

            remaining = get_time_remaining(conf["deadline"])
            alerts.append({
                "id": f"alert-{conf['id']}",
                "conferenceId": conf["id"],
                "conferenceName": conf["shortName"],
                "fullName": conf["fullName"],
                "deadline": conf["deadline"],
                "remainingTime": remaining["text"],
                "eligibleCount": len(eligible_teams),
                "unappliedCount": unapplied_teams,
                "eligibleTeamsCount": len(eligible_teams),
                "unappliedTeamsCount": unapplied_teams,
                "message": f"{conf['shortName']} deadline closes in {remaining['text']}! {unapplied_teams} team(s) still pending."
            })
        return alerts

    elif role == "student":
        roll = normalize_roll(current_user.get("rollNumber") or "")
        s_id = str(current_user.get("_id") or current_user.get("id"))
        sec = current_user.get("section")
        team = await resolve_student_team(db, roll, s_id)
        member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)] if team else ([roll] if roll else [])

        app_filter = (
            {"$or": [{"teamId": team["teamId"]}, {"rollNumber": {"$in": member_rolls}}, {"studentId": s_id}], "status": "Applied"}
            if team else
            {"$or": [{"rollNumber": roll}, {"studentId": s_id}], "status": "Applied"}
        )

        raw_confs, app_docs = await asyncio.gather(
            db.conferences.find({"status": {"$ne": "Archived"}}, conf_projection).to_list(None),
            db.applications.find(
                app_filter,
                {"conferenceId": 1, "_id": 0},
            ).to_list(None),
        )

        applied_conf_ids = {str(a.get("conferenceId")) for a in app_docs}
        alerts = []
        for c in raw_confs:
            conf = format_conf_doc(c)
            if conf["status"] != "Active" or not is_approaching_deadline(conf["deadline"]):
                continue
            if conf["id"] in applied_conf_ids:
                continue

            is_eligible = (
                (conf["scope"] == "global")
                or (sec and sec in (conf.get("targetSections") or []))
                or (roll and roll in (conf.get("targetStudents") or []))
            )
            if is_eligible:
                remaining = get_time_remaining(conf["deadline"])
                alerts.append({
                    "id": f"alert-{conf['id']}",
                    "conferenceId": conf["id"],
                    "conferenceName": conf["shortName"],
                    "fullName": conf["fullName"],
                    "deadline": conf["deadline"],
                    "remainingTime": remaining["text"],
                    "applicationLink": conf.get("applicationLink"),
                    "message": f"URGENT: {conf['shortName']} application closes in {remaining['text']}! Please apply and upload proof."
                })
        return alerts

    else:
        raw_confs = await db.conferences.find({"status": {"$ne": "Archived"}}, conf_projection).to_list(None)
        alerts = []
        for c in raw_confs:
            conf = format_conf_doc(c)
            if conf["status"] == "Active" and is_approaching_deadline(conf["deadline"]):
                remaining = get_time_remaining(conf["deadline"])
                alerts.append({
                    "id": f"alert-{conf['id']}",
                    "conferenceId": conf["id"],
                    "conferenceName": conf["shortName"],
                    "fullName": conf["fullName"],
                    "deadline": conf["deadline"],
                    "remainingTime": remaining["text"],
                    "message": f'Conference "{conf["shortName"]}" deadline is in {remaining["text"]}.'
                })
        return alerts
