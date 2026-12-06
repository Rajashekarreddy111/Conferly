import uuid
import asyncio
import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional, Any
from bson import ObjectId

logger = logging.getLogger("conferly.teams")


def normalize_team_name(name: Optional[str]) -> str:
    """Normalizes team name for case-insensitive, whitespace-tolerant uniqueness checks."""
    return " ".join(str(name or "").strip().split()).lower()


def format_team_name(name: Optional[str]) -> str:
    """Formats team name preserving casing while collapsing extra spaces."""
    return " ".join(str(name or "").strip().split())


def normalize_roll(roll: Any) -> str:
    """Preserves roll numbers as uppercase strings without stripping leading zeros."""
    return str(roll or "").strip().upper()


def _serialize_dt(val: Any) -> Optional[str]:
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val) if val is not None else None


async def resolve_student_team(
    db,
    roll_number: Optional[str],
    student_id: Optional[str] = None,
) -> Optional[dict]:
    """Resolves the team document for a given student roll number or ID."""
    clean_roll = normalize_roll(roll_number) if roll_number else ""
    clauses = []
    if clean_roll:
        clauses.append({"rollNumber": clean_roll})
    if student_id:
        clauses.append({"studentId": str(student_id)})

    if not clauses:
        return None

    member = await db["team_members"].find_one({"$or": clauses}, {"teamId": 1, "_id": 0})
    if not member or not member.get("teamId"):
        if clean_roll:
            team = await db["teams"].find_one({"memberRolls": clean_roll})
            return team
        return None

    return await db["teams"].find_one({"teamId": member["teamId"]})


async def resolve_student_teams_bulk(db, roll_numbers: List[str]) -> Dict[str, dict]:
    """Returns rollNumber -> team document map for a list of roll numbers in 2 queries."""
    clean_rolls = [normalize_roll(r) for r in roll_numbers if normalize_roll(r)]
    if not clean_rolls:
        return {}

    members = await db["team_members"].find(
        {"rollNumber": {"$in": clean_rolls}},
        {"rollNumber": 1, "teamId": 1, "_id": 0},
    ).to_list(None)

    team_ids = list({m["teamId"] for m in members if m.get("teamId")})
    if not team_ids:
        return {}

    teams = await db["teams"].find({"teamId": {"$in": team_ids}}).to_list(None)
    teams_by_id = {t["teamId"]: t for t in teams}
    return {
        m["rollNumber"]: teams_by_id[m["teamId"]]
        for m in members
        if m.get("teamId") in teams_by_id
    }


def _default_tracking_doc(team_doc: dict, now_iso: str) -> dict:
    return {
        "trackingId": f"TRK-{uuid.uuid4().hex[:8].upper()}",
        "teamId": team_doc["teamId"],
        "teamName": team_doc.get("teamName", ""),
        "serialNumber": str(team_doc.get("serialNumber") or ""),
        "section": team_doc.get("section", ""),
        "sections": team_doc.get("sections", []),
        "academicYear": team_doc.get("academicYear", ""),
        "memberRolls": team_doc.get("memberRolls", []),
        "paperId": None,
        "basePaperTitle": None,
        "basePaperPdfUrl": None,
        "basePaperPdfFileName": None,
        "selectedConferenceId": None,
        "conferenceName": None,
        "conferenceFullName": None,
        "conferenceDeadline": None,
        "conferenceVenue": None,
        "conferenceDates": None,
        "submissionStatus": "Not Started",
        "reviewStatus": "Pending",
        "approvalStatus": "Pending",
        "publicationStatus": "Not Published",
        "paymentDetails": {
            "status": "Unpaid",
            "amount": "",
            "transactionId": "",
            "notes": "",
        },
        "uploadedDocuments": [],
        "coordinatorRemarks": "",
        "adminRemarks": "",
        "history": [],
        "createdAt": now_iso,
        "updatedAt": now_iso,
    }


async def sync_team_tracking_snapshot(
    db,
    team_doc: dict,
    paper_doc: Optional[dict] = None,
    app_docs: Optional[List[dict]] = None,
    history_event: Optional[dict] = None,
    session=None,
) -> dict:
    """
    Ensures team_paper_tracking has an up-to-date record for `team_doc`,
    preserving existing review/approval/publication statuses, remarks, and history.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    team_id = team_doc["teamId"]
    existing = await db["team_paper_tracking"].find_one({"teamId": team_id}, session=session)
    doc = dict(existing) if existing else _default_tracking_doc(team_doc, now_iso)

    doc["teamName"] = team_doc.get("teamName", doc.get("teamName", ""))
    doc["serialNumber"] = str(team_doc.get("serialNumber") if team_doc.get("serialNumber") is not None else doc.get("serialNumber", ""))
    doc["section"] = team_doc.get("section", doc.get("section", ""))
    doc["sections"] = team_doc.get("sections", doc.get("sections", []))
    doc["academicYear"] = team_doc.get("academicYear", doc.get("academicYear", ""))
    doc["memberRolls"] = team_doc.get("memberRolls", doc.get("memberRolls", []))
    doc["updatedAt"] = now_iso

    if paper_doc is not None:
        doc["paperId"] = paper_doc.get("paperId")
        doc["basePaperTitle"] = paper_doc.get("title")
        doc["basePaperPdfUrl"] = paper_doc.get("pdfUrl")
        doc["basePaperPdfFileName"] = paper_doc.get("pdfFileName")
        if doc.get("submissionStatus") in (None, "", "Not Started"):
            doc["submissionStatus"] = "Base Paper Submitted"

        if paper_doc.get("pdfUrl"):
            existing_docs = [
                d for d in (doc.get("uploadedDocuments") or [])
                if d.get("type") != "base_paper"
            ]
            existing_docs.insert(0, {
                "type": "base_paper",
                "label": "Base Paper PDF",
                "url": paper_doc.get("pdfUrl"),
                "fileName": paper_doc.get("pdfFileName") or "base_paper.pdf",
                "publicId": paper_doc.get("pdfPublicId"),
                "uploadedByRoll": paper_doc.get("uploadedByRoll") or paper_doc.get("rollNumber"),
                "uploadedAt": _serialize_dt(paper_doc.get("updatedAt") or paper_doc.get("createdAt") or now_iso),
            })
            doc["uploadedDocuments"] = existing_docs

    if app_docs:
        latest_app = app_docs[-1]
        if not doc.get("selectedConferenceId") and latest_app.get("conferenceId"):
            doc["selectedConferenceId"] = str(latest_app.get("conferenceId"))
        if doc.get("submissionStatus") in (None, "", "Not Started", "Base Paper Submitted"):
            doc["submissionStatus"] = "Applied"

        non_proof_docs = [
            d for d in (doc.get("uploadedDocuments") or [])
            if d.get("type") != "conference_proof"
        ]
        for app in app_docs:
            if app.get("screenshotProof"):
                non_proof_docs.append({
                    "type": "conference_proof",
                    "label": f"Proof ({app.get('conferenceShortName') or app.get('conferenceId')})",
                    "conferenceId": str(app.get("conferenceId", "")),
                    "url": app.get("screenshotProof"),
                    "fileName": app.get("proofFileName") or "proof_screenshot.png",
                    "publicId": app.get("cloudinaryPublicId"),
                    "uploadedByRoll": app.get("appliedByRoll") or app.get("rollNumber"),
                    "uploadedAt": app.get("appliedAt") or now_iso,
                })
        doc["uploadedDocuments"] = non_proof_docs

    if history_event:
        history = list(doc.get("history") or [])
        history.append({
            "action": history_event.get("action", "Updated"),
            "status": history_event.get("status") or doc.get("submissionStatus"),
            "remarks": history_event.get("remarks", ""),
            "updatedByName": history_event.get("updatedByName", "System"),
            "updatedByRole": history_event.get("updatedByRole", "system"),
            "updatedAt": history_event.get("updatedAt") or now_iso,
        })
        doc["history"] = history

    if existing:
        update_payload = {k: v for k, v in doc.items() if k != "_id"}
        await db["team_paper_tracking"].update_one(
            {"teamId": team_id},
            {"$set": update_payload},
            session=session,
        )
    else:
        await db["team_paper_tracking"].insert_one(doc, session=session)

    doc.pop("_id", None)
    return doc


def format_tracking_doc(doc: Optional[dict]) -> Optional[dict]:
    if not doc:
        return None
    out = dict(doc)
    out["id"] = str(out.get("trackingId") or out.get("_id") or out.get("teamId"))
    out.pop("_id", None)
    return out


async def build_team_detail_payload(db, team_doc: dict) -> dict:
    """Assembles the complete team details, members, shared paper, conferences, and tracking."""
    team_id = team_doc["teamId"]
    member_rolls = [normalize_roll(r) for r in (team_doc.get("memberRolls") or []) if normalize_roll(r)]

    student_docs, paper_doc, app_docs, tracking_doc = await asyncio.gather(
        db["students"].find(
            {"rollNumber": {"$in": member_rolls}},
            {"password": 0, "password_hash": 0, "passwordHash": 0, "hashedPassword": 0},
        ).to_list(None) if member_rolls else asyncio.sleep(0, result=[]),
        db["base_papers"].find_one(
            {"$or": [{"teamId": team_id}, {"rollNumber": {"$in": member_rolls}}]}
            if member_rolls else {"teamId": team_id}
        ),
        db["applications"].find(
            {"$or": [{"teamId": team_id}, {"rollNumber": {"$in": member_rolls}}]}
            if member_rolls else {"teamId": team_id}
        ).to_list(None),
        db["team_paper_tracking"].find_one({"teamId": team_id}),
    )

    students_by_roll = {normalize_roll(s.get("rollNumber")): s for s in student_docs}
    members = []
    for r in member_rolls:
        s = students_by_roll.get(r)
        if s:
            members.append({
                "id": str(s.get("id") or s.get("_id")),
                "rollNumber": r,
                "name": (s.get("name") or s.get("studentName") or "").strip(),
                "email": s.get("email", ""),
                "phoneNumber": s.get("phoneNumber", ""),
                "section": s.get("section", ""),
                "academicYear": s.get("academicYear", ""),
                "status": s.get("status", "Active"),
                "payslipLink": s.get("payslipLink", ""),
                "paperLink": s.get("paperLink", ""),
                "proposedTitle": s.get("proposedTitle", ""),
                "studentMentor": s.get("studentMentor", ""),
                "registered": True,
            })
        else:
            members.append({
                "id": r,
                "rollNumber": r,
                "name": "Not Registered Yet",
                "email": "",
                "phoneNumber": "",
                "section": team_doc.get("section", ""),
                "academicYear": team_doc.get("academicYear", ""),
                "status": "Unregistered",
                "payslipLink": "",
                "paperLink": "",
                "proposedTitle": "",
                "studentMentor": "",
                "registered": False,
            })

    # Fetch conference details referenced by selectedConferenceId or applications
    conf_ids = []
    if tracking_doc and tracking_doc.get("selectedConferenceId"):
        conf_ids.append(tracking_doc["selectedConferenceId"])
    for a in app_docs:
        if a.get("conferenceId"):
            conf_ids.append(str(a["conferenceId"]))
    conf_ids = list(dict.fromkeys(conf_ids))

    conf_map = {}
    if conf_ids:
        conf_or = [{"id": {"$in": conf_ids}}]
        obj_ids = [ObjectId(cid) for cid in conf_ids if ObjectId.is_valid(cid)]
        if obj_ids:
            conf_or.append({"_id": {"$in": obj_ids}})
        conf_docs = await db["conferences"].find({"$or": conf_or}).to_list(None)
        for c in conf_docs:
            cid = str(c.get("_id") or c.get("id"))
            conf_map[cid] = c
            if c.get("id"):
                conf_map[str(c["id"])] = c

    formatted_apps = []
    seen_conf_ids = set()
    for a in app_docs:
        cid = str(a.get("conferenceId", ""))
        if cid in seen_conf_ids:
            continue
        seen_conf_ids.add(cid)
        c_info = conf_map.get(cid, {})
        formatted_apps.append({
            "id": str(a.get("_id") or a.get("id")),
            "conferenceId": cid,
            "conferenceShortName": c_info.get("shortName") or a.get("conferenceShortName") or "Conference",
            "conferenceFullName": c_info.get("fullName") or "",
            "applicationLink": c_info.get("applicationLink") or "",
            "deadline": c_info.get("deadline") or "",
            "venue": c_info.get("venue"),
            "dates": c_info.get("dates"),
            "status": a.get("status", "Applied"),
            "appliedAt": a.get("appliedAt", ""),
            "appliedByRoll": a.get("appliedByRoll") or a.get("rollNumber"),
            "appliedByName": a.get("appliedByName") or a.get("studentName"),
            "screenshotProof": a.get("screenshotProof", ""),
            "proofFileName": a.get("proofFileName", ""),
        })

    base_paper = None
    if paper_doc:
        base_paper = {
            "id": str(paper_doc.get("_id") or paper_doc.get("id") or paper_doc.get("paperId")),
            "paperId": paper_doc.get("paperId", ""),
            "title": paper_doc.get("title", ""),
            "pdfUrl": paper_doc.get("pdfUrl"),
            "pdfFileName": paper_doc.get("pdfFileName"),
            "pdfPublicId": paper_doc.get("pdfPublicId"),
            "paperLink": paper_doc.get("paperLink") or "",
            "uploadedByRoll": paper_doc.get("uploadedByRoll") or paper_doc.get("rollNumber"),
            "uploadedByName": paper_doc.get("uploadedByName") or paper_doc.get("studentName"),
            "createdAt": _serialize_dt(paper_doc.get("createdAt")),
            "updatedAt": _serialize_dt(paper_doc.get("updatedAt")),
        }

    tracking_formatted = format_tracking_doc(tracking_doc)
    if not tracking_formatted:
        tracking_formatted = {
            "trackingId": None,
            "teamId": team_id,
            "teamName": team_doc.get("teamName", ""),
            "submissionStatus": "Applied" if formatted_apps else ("Base Paper Submitted" if base_paper else "Not Started"),
            "reviewStatus": "Pending",
            "approvalStatus": "Pending",
            "publicationStatus": "Not Published",
            "paymentDetails": {"status": "Unpaid", "amount": "", "transactionId": "", "notes": ""},
            "coordinatorRemarks": "",
            "adminRemarks": "",
            "selectedConferenceId": formatted_apps[0]["conferenceId"] if formatted_apps else None,
            "conferenceName": formatted_apps[0]["conferenceShortName"] if formatted_apps else None,
            "conferenceFullName": formatted_apps[0]["conferenceFullName"] if formatted_apps else None,
            "uploadedDocuments": [],
            "history": [],
        }

    if tracking_formatted.get("selectedConferenceId") and tracking_formatted["selectedConferenceId"] in conf_map:
        sel_c = conf_map[tracking_formatted["selectedConferenceId"]]
        tracking_formatted["conferenceName"] = sel_c.get("shortName")
        tracking_formatted["conferenceFullName"] = sel_c.get("fullName")
        tracking_formatted["conferenceDeadline"] = sel_c.get("deadline")
        tracking_formatted["conferenceVenue"] = sel_c.get("venue")
        tracking_formatted["conferenceDates"] = sel_c.get("dates")
        tracking_formatted["conferenceLink"] = sel_c.get("applicationLink")

    return {
        "id": team_id,
        "teamId": team_id,
        "serialNumber": str(team_doc.get("serialNumber") or ""),
        "teamName": team_doc.get("teamName", ""),
        "section": team_doc.get("section", ""),
        "sections": team_doc.get("sections", []),
        "academicYear": team_doc.get("academicYear", ""),
        "memberRolls": member_rolls,
        "members": members,
        "basePaper": base_paper,
        "conferences": formatted_apps,
        "tracking": tracking_formatted,
        "createdAt": _serialize_dt(team_doc.get("createdAt")),
        "updatedAt": _serialize_dt(team_doc.get("updatedAt")),
    }
