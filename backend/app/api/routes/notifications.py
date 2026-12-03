import asyncio
from typing import List
from fastapi import APIRouter, Depends
from app.database.connection import get_database
from app.core.dependencies import get_current_user
from app.core.date_utils import is_approaching_deadline, get_time_remaining
from app.api.routes.conferences import format_conf_doc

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
        raw_confs, eligible_students = await asyncio.gather(
            db.conferences.find({"status": {"$ne": "Archived"}}, conf_projection).to_list(None),
            db.students.find(
                {"status": "Active", "section": {"$in": coord_sections}},
                {"rollNumber": 1, "_id": 1, "id": 1},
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
            {"conferenceId": 1, "rollNumber": 1, "studentId": 1, "_id": 0},
        ).to_list(None)

        applied_by_conf = {}
        for a in app_docs:
            cid = str(a.get("conferenceId", ""))
            bucket = applied_by_conf.setdefault(cid, set())
            if a.get("rollNumber"):
                bucket.add(a["rollNumber"])
            if a.get("studentId"):
                bucket.add(str(a["studentId"]))

        alerts = []
        for conf in conferences:
            applied_ids = applied_by_conf.get(conf["id"], set())
            unapplied_count = sum(
                1 for s in eligible_students
                if s.get("rollNumber") not in applied_ids and str(s.get("_id") or s.get("id")) not in applied_ids
            )
            remaining = get_time_remaining(conf["deadline"])
            alerts.append({
                "id": f"alert-{conf['id']}",
                "conferenceId": conf["id"],
                "conferenceName": conf["shortName"],
                "fullName": conf["fullName"],
                "deadline": conf["deadline"],
                "remainingTime": remaining["text"],
                "eligibleCount": len(eligible_students),
                "unappliedCount": unapplied_count,
                "message": f"{conf['shortName']} deadline closes in {remaining['text']}! {unapplied_count} student(s) still pending."
            })
        return alerts

    elif role == "student":
        roll = current_user.get("rollNumber")
        s_id = str(current_user.get("_id") or current_user.get("id"))
        sec = current_user.get("section")

        raw_confs, app_docs = await asyncio.gather(
            db.conferences.find({"status": {"$ne": "Archived"}}, conf_projection).to_list(None),
            db.applications.find(
                {"$or": [{"rollNumber": roll}, {"studentId": s_id}], "status": "Applied"},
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
