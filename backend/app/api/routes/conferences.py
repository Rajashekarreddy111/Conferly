import asyncio
import re
from typing import List, Optional
from bson import ObjectId
from datetime import datetime, timezone
import logging
from fastapi import APIRouter, HTTPException, Depends, status, Query
from app.database.connection import get_database
from app.core.dependencies import (
    get_current_user,
    get_current_user_optional,
    require_admin,
    require_coordinator_or_admin,
)
from app.core.date_utils import normalize_date, is_past_deadline
from app.schemas.conferences import (
    ConferenceCreate,
    ConferenceUpdate,
    DuplicateCheckRequest,
    DuplicateCheckResponse,
    BulkConferenceImportRequest,
    BatchSuggestionActionRequest,
)
from app.services.team_service import resolve_student_team, resolve_student_teams_bulk, normalize_roll, normalize_team_name

router = APIRouter(prefix="/conferences", tags=["Conferences"])
logger = logging.getLogger("conferly.conferences")


def normalize_str(s: Optional[str]) -> str:
    return str(s or "").strip().lower()


def normalize_url(url: Optional[str]) -> str:
    if not url:
        return ""
    u = str(url).strip().lower()
    u = re.sub(r"^https?:\/\/", "", u)
    u = re.sub(r"^www\.", "", u)
    return u.rstrip("/")


def format_conf_doc(
    doc: dict,
    team_name_by_key: Optional[dict] = None,
    applied_teams_by_conf: Optional[dict] = None,
) -> dict:
    conf_id = str(doc.get("_id") or doc.get("id"))
    alt_id = str(doc.get("id") or "")
    deadline = normalize_date(doc.get("deadline", ""))

    saved_status = doc.get("status", "Active")
    if saved_status == "Archived":
        final_status = "Archived"
    elif is_past_deadline(deadline):
        final_status = "Expired"
    else:
        final_status = "Active"

    target_teams = list(doc.get("targetTeams", []) or [])
    target_students = list(doc.get("targetStudents", []) or [])
    t_map = team_name_by_key or {}
    target_team_names = []
    seen_tnames = set()
    for raw_ref in target_teams + target_students:
        key = str(raw_ref or "").strip()
        resolved = t_map.get(key) or t_map.get(normalize_roll(key)) or t_map.get(normalize_team_name(key))
        if not resolved and raw_ref in target_teams:
            resolved = key
        if resolved and resolved not in seen_tnames:
            seen_tnames.add(resolved)
            target_team_names.append(resolved)

    applied_map = applied_teams_by_conf or {}
    applied_teams = list(applied_map.get(conf_id) or (applied_map.get(alt_id) if alt_id else None) or [])

    return {
        "id": conf_id,
        "fullName": doc.get("fullName", ""),
        "shortName": doc.get("shortName", ""),
        "applicationLink": doc.get("applicationLink", ""),
        "deadline": deadline,
        "createdBy": doc.get("createdBy", "Admin"),
        "creatorRole": doc.get("creatorRole", "admin"),
        "creatorId": str(doc.get("creatorId", "")) if doc.get("creatorId") else None,
        "creatorEmail": doc.get("creatorEmail"),
        "createdAt": doc.get("createdAt", ""),
        "scope": doc.get("scope", "global"),
        "targetSections": doc.get("targetSections", []),
        "targetTeams": target_teams,
        "targetTeamNames": target_team_names,
        "appliedTeams": applied_teams,
        "targetStudents": target_students,
        "status": final_status,
        "venue": doc.get("venue"),
        "dates": doc.get("dates"),
        "acceptedCoordinators": [str(c) for c in doc.get("acceptedCoordinators", [])],
        "declinedCoordinators": [str(c) for c in doc.get("declinedCoordinators", [])],
        "editHistory": doc.get("editHistory", []),
    }


def is_duplicate_conference(
    doc: dict,
    full_name: str,
    short_name: str,
    app_link: Optional[str] = None,
    venue: Optional[str] = None,
    dates: Optional[str] = None,
) -> bool:
    """
    Checks whether a conference matches by:
    1. Same official URL (applicationLink)
    2. Same full title + dates + venue
    3. Same full title + short name
    """
    doc_url = normalize_url(doc.get("applicationLink"))
    new_url = normalize_url(app_link)
    # Check by official URL (exclude empty or bare generic domain root)
    if new_url and doc_url and len(new_url) > 8 and new_url == doc_url:
        return True

    doc_full = normalize_str(doc.get("fullName"))
    new_full = normalize_str(full_name)
    doc_short = normalize_str(doc.get("shortName"))
    new_short = normalize_str(short_name)

    # Check by title + shortName
    if new_full and doc_full == new_full and new_short and doc_short == new_short:
        return True

    # Check by title + dates + venue
    doc_venue = normalize_str(doc.get("venue"))
    new_venue = normalize_str(venue)
    doc_dates = normalize_str(doc.get("dates"))
    new_dates = normalize_str(dates)
    if (
        new_full
        and doc_full == new_full
        and new_venue
        and doc_venue == new_venue
        and new_dates
        and doc_dates == new_dates
    ):
        return True

    return False


@router.get("", response_model=List[dict])
async def get_conferences(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    db = get_database()
    raw_confs, teams_docs, apps_docs = await asyncio.gather(
        db.conferences.find().to_list(None),
        db["teams"].find({}, {"teamId": 1, "teamName": 1, "memberRolls": 1, "_id": 0}).to_list(None),
        db["applications"].find({}, {"conferenceId": 1, "teamId": 1, "teamName": 1, "rollNumber": 1, "_id": 0}).to_list(None),
    )

    team_name_by_key = {}
    for t in teams_docs:
        tname = t.get("teamName") or ""
        if not tname:
            continue
        if t.get("teamId"):
            team_name_by_key[str(t["teamId"])] = tname
        team_name_by_key[normalize_team_name(tname)] = tname
        for r in (t.get("memberRolls") or []):
            nr = normalize_roll(r)
            if nr:
                team_name_by_key[nr] = tname

    applied_teams_by_conf = {}
    for a in apps_docs:
        cid = str(a.get("conferenceId") or "")
        if not cid:
            continue
        tname = a.get("teamName") or team_name_by_key.get(str(a.get("teamId") or "")) or team_name_by_key.get(normalize_roll(a.get("rollNumber") or ""))
        if tname:
            bucket = applied_teams_by_conf.setdefault(cid, [])
            if tname not in bucket:
                bucket.append(tname)

    conferences = []
    user_role = (current_user.get("role") or "").lower() if current_user else None
    user_section = current_user.get("section") if current_user else None
    user_roll = current_user.get("rollNumber") if current_user else None
    student_team = None
    if user_role == "student" and current_user:
        student_team = await resolve_student_team(
            db,
            normalize_roll(user_roll or ""),
            str(current_user.get("_id") or current_user.get("id") or ""),
        )

    for doc in raw_confs:
        conf = format_conf_doc(doc, team_name_by_key=team_name_by_key, applied_teams_by_conf=applied_teams_by_conf)

        # Status filter check
        if status_filter and conf["status"].lower() != status_filter.lower():
            continue

        # Strict Student Visibility Filtering on Backend
        if user_role == "student":
            if conf["status"] == "Archived":
                continue

            is_global = conf["scope"] == "global"
            is_section_targeted = bool(
                user_section and conf.get("targetSections") and user_section in conf["targetSections"]
            )
            is_team_targeted = bool(
                student_team
                and conf.get("targetTeams")
                and (
                    student_team.get("teamId") in conf["targetTeams"]
                    or student_team.get("teamName") in conf["targetTeams"]
                )
            )
            is_student_targeted = bool(
                user_roll and conf.get("targetStudents") and user_roll in conf["targetStudents"]
            )

            if not (is_global or is_section_targeted or is_team_targeted or is_student_targeted):
                continue

        conferences.append(conf)

    return conferences


@router.get("/suggestions")
async def get_conference_suggestions(
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Returns pending conference suggestions shared by other coordinators.
    Shows only active conferences not already given to this coordinator's students,
    and not previously accepted or declined by this coordinator.
    """
    db = get_database()
    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_sections = current_user.get("assignedSections", [])

    cursor = db.conferences.find({"status": {"$ne": "Archived"}})
    suggestions = []

    async for doc in cursor:
        conf = format_conf_doc(doc)

        # Do not suggest expired conferences
        if conf["status"] == "Expired":
            continue

        creator_id = str(doc.get("creatorId") or "")
        # Skip if created by this coordinator
        if creator_id and creator_id == user_id:
            continue

        # Skip if already accepted by this coordinator
        if user_id in conf.get("acceptedCoordinators", []):
            continue

        # Skip if already declined by this coordinator
        if user_id in conf.get("declinedCoordinators", []):
            continue

        # Check if already given to this coordinator's students (section overlap)
        conf_sections = set(conf.get("targetSections", []))
        if user_sections and any(sec in conf_sections for sec in user_sections):
            # Already active for their students
            continue

        suggestions.append(conf)

    return suggestions


@router.post("/check-duplicate", response_model=DuplicateCheckResponse)
async def check_duplicate(payload: DuplicateCheckRequest):
    db = get_database()
    query = {}
    if payload.excludeId:
        try:
            query["_id"] = {"$ne": ObjectId(payload.excludeId)}
        except Exception:
            query["_id"] = {"$ne": payload.excludeId}

    cursor = db.conferences.find(query)
    async for doc in cursor:
        if is_duplicate_conference(
            doc,
            payload.fullName,
            payload.shortName,
            payload.applicationLink,
            payload.venue,
            payload.dates,
        ):
            existing = format_conf_doc(doc)
            return DuplicateCheckResponse(
                isDuplicate=True,
                existingConference=existing,
                message=(
                    f'A matching conference already exists: "{existing["fullName"]}" ({existing["shortName"]}), '
                    f'created by {existing["createdBy"]}.'
                ),
            )

    return DuplicateCheckResponse(isDuplicate=False, existingConference=None, message=None)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_conference(
    conf_in: ConferenceCreate,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_role = (current_user.get("role") or "").lower()
    user_sections = current_user.get("assignedSections", [])

    # Check for duplicate
    cursor = db.conferences.find({"status": {"$ne": "Archived"}})
    async for doc in cursor:
        if is_duplicate_conference(
            doc,
            conf_in.fullName,
            conf_in.shortName,
            conf_in.applicationLink,
            conf_in.venue,
            conf_in.dates,
        ):
            existing_conf = format_conf_doc(doc)
            # Rule: If a coordinator posts a conference that is already pending for them,
            # treat it as accepted and don't duplicate.
            if user_role in ["coordinator", "mentor"]:
                if user_id not in existing_conf.get("acceptedCoordinators", []):
                    # Auto-accept this conference for the coordinator!
                    await db.conferences.update_one(
                        {"_id": doc["_id"]},
                        {
                            "$addToSet": {
                                "acceptedCoordinators": user_id,
                                "targetSections": {"$each": user_sections},
                            },
                            "$pull": {"declinedCoordinators": user_id},
                        },
                    )
                    updated_doc = await db.conferences.find_one({"_id": doc["_id"]})
                    logger.info(
                        "Coordinator %s posted conference '%s' which matched existing ID %s; treated as accepted.",
                        user_id,
                        conf_in.shortName,
                        str(doc["_id"]),
                    )
                    return format_conf_doc(updated_doc)

            # If already accepted or created by user or admin, raise duplicate error
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'A conference matching "{existing_conf["fullName"]}" ({existing_conf["shortName"]}) already exists in the system.',
            )

    clean_deadline = normalize_date(conf_in.deadline)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Determine targeted sections & teams
    target_sections = conf_in.targetSections or []
    target_teams = conf_in.targetTeams or []
    if user_role in ["coordinator", "mentor"] and not target_sections and not target_teams:
        target_sections = list(user_sections)

    new_doc = {
        "fullName": conf_in.fullName.strip(),
        "shortName": conf_in.shortName.strip(),
        "applicationLink": conf_in.applicationLink.strip(),
        "deadline": clean_deadline,
        "venue": conf_in.venue.strip() if conf_in.venue else None,
        "dates": conf_in.dates.strip() if conf_in.dates else None,
        "createdBy": current_user.get("name") or conf_in.creatorName or "Admin",
        "creatorRole": user_role or conf_in.creatorRole or "admin",
        "creatorId": user_id,
        "creatorEmail": current_user.get("email"),
        "createdAt": today_str,
        "scope": "targeted" if (target_sections or target_teams) else conf_in.scope,
        "targetSections": target_sections,
        "targetTeams": target_teams,
        "targetStudents": conf_in.targetStudents or [],
        "acceptedCoordinators": [user_id] if user_role in ["coordinator", "mentor"] else [],
        "declinedCoordinators": [],
        "editHistory": [],
        "status": "Expired" if is_past_deadline(clean_deadline) else "Active",
    }

    result = await db.conferences.insert_one(new_doc)
    new_doc["_id"] = result.inserted_id
    return format_conf_doc(new_doc)


@router.post("/{conf_id}/accept")
async def accept_conference_suggestion(
    conf_id: str,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Coordinator accepts a conference suggestion.
    Adds coordinator's assigned sections to targetSections and grants their students access.
    """
    db = get_database()
    try:
        query = {"_id": ObjectId(conf_id)}
    except Exception:
        query = {"id": conf_id}

    conf = await db.conferences.find_one(query)
    if not conf:
        raise HTTPException(status_code=404, detail="Conference not found")

    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_sections = current_user.get("assignedSections", [])

    await db.conferences.update_one(
        query,
        {
            "$addToSet": {
                "acceptedCoordinators": user_id,
                "targetSections": {"$each": user_sections},
            },
            "$pull": {"declinedCoordinators": user_id},
        },
    )

    updated_doc = await db.conferences.find_one(query)
    return {
        "success": True,
        "message": f'Conference "{conf.get("shortName")}" accepted and assigned to your student sections.',
        "conference": format_conf_doc(updated_doc),
    }


@router.post("/{conf_id}/decline")
async def decline_conference_suggestion(
    conf_id: str,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Coordinator declines a conference suggestion.
    Ensures the suggestion will not show up again for this coordinator.
    """
    db = get_database()
    try:
        query = {"_id": ObjectId(conf_id)}
    except Exception:
        query = {"id": conf_id}

    conf = await db.conferences.find_one(query)
    if not conf:
        raise HTTPException(status_code=404, detail="Conference not found")

    user_id = str(current_user.get("_id") or current_user.get("id"))

    await db.conferences.update_one(
        query,
        {
            "$addToSet": {"declinedCoordinators": user_id},
            "$pull": {"acceptedCoordinators": user_id},
        },
    )

    return {
        "success": True,
        "message": f'Conference "{conf.get("shortName")}" declined.',
    }


@router.post("/suggestions/batch")
async def batch_suggestion_action(
    payload: BatchSuggestionActionRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Processes batch Accept or Decline for multiple conference suggestions.
    """
    action = payload.action.lower().strip()
    if action not in ["accept", "decline"]:
        raise HTTPException(status_code=400, detail="Action must be 'accept' or 'decline'")

    db = get_database()
    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_sections = current_user.get("assignedSections", [])

    processed_count = 0
    for cid in payload.conferenceIds:
        try:
            q = {"_id": ObjectId(cid)}
        except Exception:
            q = {"id": cid}

        conf = await db.conferences.find_one(q)
        if not conf:
            continue

        if action == "accept":
            await db.conferences.update_one(
                q,
                {
                    "$addToSet": {
                        "acceptedCoordinators": user_id,
                        "targetSections": {"$each": user_sections},
                    },
                    "$pull": {"declinedCoordinators": user_id},
                },
            )
        else:
            await db.conferences.update_one(
                q,
                {
                    "$addToSet": {"declinedCoordinators": user_id},
                    "$pull": {"acceptedCoordinators": user_id},
                },
            )
        processed_count += 1

    return {
        "success": True,
        "action": action,
        "processedCount": processed_count,
        "message": f"Successfully {action}ed {processed_count} conference suggestion(s).",
    }


@router.put("/{conf_id}")
async def update_conference(
    conf_id: str,
    conf_in: ConferenceUpdate,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    try:
        obj_id = ObjectId(conf_id)
        query = {"_id": obj_id}
    except Exception:
        query = {"id": conf_id}

    existing = await db.conferences.find_one(query)
    if not existing:
        raise HTTPException(status_code=404, detail="Conference not found")

    # Duplicate check excluding current
    cursor = db.conferences.find({"_id": {"$ne": existing["_id"]}, "status": {"$ne": "Archived"}})
    async for doc in cursor:
        if is_duplicate_conference(
            doc,
            conf_in.fullName,
            conf_in.shortName,
            conf_in.applicationLink,
            conf_in.venue,
            conf_in.dates,
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'A conference matching "{doc.get("fullName")}" ({doc.get("shortName")}) already exists.',
            )

    clean_deadline = normalize_date(conf_in.deadline)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    # Create audit record
    edit_record = {
        "editedBy": current_user.get("name", "User"),
        "editorRole": current_user.get("role", "admin"),
        "editorEmail": current_user.get("email"),
        "editedAt": today_str,
    }

    update_data = {
        "fullName": conf_in.fullName.strip(),
        "shortName": conf_in.shortName.strip(),
        "applicationLink": conf_in.applicationLink.strip(),
        "deadline": clean_deadline,
        "venue": conf_in.venue.strip() if conf_in.venue else None,
        "dates": conf_in.dates.strip() if conf_in.dates else None,
        "scope": conf_in.scope,
        "targetSections": conf_in.targetSections if conf_in.scope == "targeted" else [],
        "targetTeams": conf_in.targetTeams if conf_in.scope == "targeted" else [],
        "targetStudents": conf_in.targetStudents or [],
    }

    if existing.get("status") != "Archived":
        update_data["status"] = "Expired" if is_past_deadline(clean_deadline) else "Active"

    await db.conferences.update_one(
        query,
        {
            "$set": update_data,
            "$push": {"editHistory": edit_record},
        },
    )

    updated_doc = await db.conferences.find_one(query)
    return format_conf_doc(updated_doc)


@router.delete("/{conf_id}")
async def delete_conference(
    conf_id: str,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Unlink/Withdraw deletion model:
    - If non-creator coordinator deletes: removes their sections and unlinks from their students,
      keeping it intact for other coordinators and existing applicants.
    - If creator deletes: checks if other coordinators accepted or students applied.
      If others accepted/applied, only unlinks creator's sections.
      If nobody else accepted and no applications, permanently deletes from DB.
    - If admin deletes: permanently deletes or archives.
    """
    db = get_database()
    try:
        obj_id = ObjectId(conf_id)
        query = {"_id": obj_id}
    except Exception:
        query = {"id": conf_id}

    existing = await db.conferences.find_one(query)
    if not existing:
        raise HTTPException(status_code=404, detail="Conference not found")

    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_role = (current_user.get("role") or "").lower()
    user_sections = set(current_user.get("assignedSections", []))

    creator_id = str(existing.get("creatorId") or "")
    is_creator = creator_id == user_id
    is_admin = user_role == "admin"

    # Count existing applications for this conference
    apps_count = await db.applications.count_documents(
        {"conferenceId": str(existing.get("_id") or existing.get("id"))}
    )

    accepted_coords = [str(c) for c in existing.get("acceptedCoordinators", []) if str(c) != user_id]

    # Non-creator coordinator OR creator where others accepted/applied -> Unlink/Withdraw
    if not is_admin and (not is_creator or (len(accepted_coords) > 0 or apps_count > 0)):
        # Remove user's assigned sections from targetSections
        current_target_secs = existing.get("targetSections", [])
        new_target_secs = [s for s in current_target_secs if s not in user_sections]

        await db.conferences.update_one(
            query,
            {
                "$set": {"targetSections": new_target_secs},
                "$pull": {"acceptedCoordinators": user_id},
                "$addToSet": {"declinedCoordinators": user_id},
            },
        )
        return {
            "success": True,
            "unlinked": True,
            "message": f'Conference "{existing.get("shortName")}" unlinked from your students. Other cohorts remain unaffected.',
        }

    # Otherwise (Admin or creator with 0 other coordinators and 0 applications) -> Permanent deletion
    await db.conferences.delete_one(query)
    return {
        "success": True,
        "unlinked": False,
        "message": f'Conference "{existing.get("shortName")}" has been permanently removed.',
    }


@router.patch("/{conf_id}/archive")
async def archive_conference(
    conf_id: str,
    current_user: dict = Depends(require_admin),
):
    db = get_database()
    try:
        obj_id = ObjectId(conf_id)
        query = {"_id": obj_id}
    except Exception:
        query = {"id": conf_id}

    existing = await db.conferences.find_one(query)
    if not existing:
        raise HTTPException(status_code=404, detail="Conference not found")

    await db.conferences.update_one(query, {"$set": {"status": "Archived"}})
    return {"success": True, "message": f'Conference "{existing.get("shortName")}" has been archived.'}


@router.post("/import-bulk")
async def import_conferences_bulk(
    payload: BulkConferenceImportRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    user_id = str(current_user.get("_id") or current_user.get("id"))
    user_role = (current_user.get("role") or "admin").lower()

    existing_cursor = db.conferences.find({"status": {"$ne": "Archived"}})
    existing_conferences = []
    async for c in existing_cursor:
        existing_conferences.append(c)

    imported_count = 0
    to_insert = []

    for row in payload.conferences:
        fn = str(row.get("fullName") or "").strip()
        sn = str(row.get("shortName") or "").strip()
        link = str(row.get("applicationLink") or "").strip()
        venue = str(row.get("venue") or "").strip() or None
        dates = str(row.get("dates") or "").strip() or None

        if not fn or not sn:
            continue

        # Check duplicate
        if any(is_duplicate_conference(ec, fn, sn, link, venue, dates) for ec in existing_conferences):
            continue

        clean_deadline = normalize_date(row.get("deadline", ""))
        new_doc = {
            "fullName": fn,
            "shortName": sn,
            "applicationLink": link,
            "deadline": clean_deadline,
            "venue": venue,
            "dates": dates,
            "createdBy": current_user.get("name", "Admin"),
            "creatorRole": user_role,
            "creatorId": user_id,
            "creatorEmail": current_user.get("email"),
            "createdAt": today_str,
            "scope": row.get("scope", "global"),
            "targetSections": row.get("targetSections", []),
            "targetStudents": row.get("targetStudents", []),
            "acceptedCoordinators": [user_id] if user_role in ["coordinator", "mentor"] else [],
            "declinedCoordinators": [],
            "editHistory": [],
            "status": "Expired" if is_past_deadline(clean_deadline) else "Active",
        }
        to_insert.append(new_doc)
        existing_conferences.append(new_doc)
        imported_count += 1

    if to_insert:
        await db.conferences.insert_many(to_insert)

    return {
        "success": True,
        "importedCount": imported_count,
        "totalSubmitted": len(payload.conferences),
    }


@router.get("/{conf_id}/tracking")
async def get_conference_tracking(
    conf_id: str,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    try:
        obj_id = ObjectId(conf_id)
        query = {"_id": obj_id}
    except Exception:
        query = {"id": conf_id}

    conf_doc = await db.conferences.find_one(query)
    if not conf_doc:
        raise HTTPException(status_code=404, detail="Conference not found")

    conf = format_conf_doc(conf_doc)
    is_conf_expired = is_past_deadline(conf["deadline"]) or conf["status"] == "Expired"

    # Eligible active students & conference applications fetched in parallel with tight projections
    student_query = {"status": "Active"}
    if conf["scope"] == "targeted" and conf.get("targetSections"):
        student_query["section"] = {"$in": conf["targetSections"]}

    raw_students, raw_apps = await asyncio.gather(
        db.students.find(
            student_query,
            {"_id": 1, "id": 1, "name": 1, "studentName": 1, "rollNumber": 1, "phoneNumber": 1, "email": 1, "section": 1, "academicYear": 1},
        ).to_list(None),
        db.applications.find(
            {
                "conferenceId": {
                    "$in": list({x for x in [conf["id"], str(conf_doc.get("id") or ""), conf_id] if x})
                }
            },
            {
                "rollNumber": 1,
                "studentId": 1,
                "teamId": 1,
                "teamName": 1,
                "appliedByRoll": 1,
                "appliedAt": 1,
                "screenshotProof": 1,
                "proofFileName": 1,
                "cloudinaryPublicId": 1,
                "_id": 0,
            },
        ).to_list(None),
    )

    eligible_students = [
        {
            "id": str(s.get("_id") or s.get("id")),
            "name": s.get("name") or s.get("studentName") or "",
            "rollNumber": normalize_roll(s.get("rollNumber", "")),
            "phoneNumber": s.get("phoneNumber", ""),
            "email": s.get("email", ""),
            "section": s.get("section", ""),
            "academicYear": s.get("academicYear", ""),
        }
        for s in raw_students
    ]

    roll_to_team = await resolve_student_teams_bulk(db, [s["rollNumber"] for s in eligible_students if s["rollNumber"]])

    apps_by_roll = {}
    apps_by_id = {}
    apps_by_team = {}
    for a in raw_apps:
        app_item = {
            "appliedAt": a.get("appliedAt"),
            "screenshotProof": a.get("screenshotProof"),
            "proofFileName": a.get("proofFileName"),
            "cloudinaryPublicId": a.get("cloudinaryPublicId"),
            "appliedByRoll": a.get("appliedByRoll") or a.get("rollNumber"),
        }
        if a.get("rollNumber"):
            apps_by_roll[normalize_roll(a["rollNumber"])] = app_item
        if a.get("studentId"):
            apps_by_id[a["studentId"]] = app_item
        if a.get("teamId"):
            apps_by_team[a["teamId"]] = app_item

    student_roster = []
    applied_count = 0
    pending_count = 0
    expired_not_applied_count = 0

    target_teams_filter = set(conf.get("targetTeams") or [])
    target_sections_filter = set(conf.get("targetSections") or [])
    for s in eligible_students:
        team_doc = roll_to_team.get(s["rollNumber"])
        tid = team_doc["teamId"] if team_doc else None
        tname = team_doc.get("teamName") if team_doc else None
        if conf["scope"] == "targeted" and (target_teams_filter or target_sections_filter):
            in_team_target = bool(target_teams_filter and (tid in target_teams_filter or tname in target_teams_filter))
            in_sec_target = bool(target_sections_filter and s["section"] in target_sections_filter)
            if not (in_team_target or in_sec_target):
                continue
        app = (apps_by_team.get(tid) if tid else None) or apps_by_roll.get(s["rollNumber"]) or apps_by_id.get(s["id"])
        if not app and team_doc:
            for mr in (team_doc.get("memberRolls") or []):
                if normalize_roll(mr) in apps_by_roll:
                    app = apps_by_roll[normalize_roll(mr)]
                    break

        if app:
            status_val = "Applied"
            applied_count += 1
        elif is_conf_expired:
            status_val = "Expired Not Applied"
            expired_not_applied_count += 1
        else:
            status_val = "Pending"
            pending_count += 1

        student_roster.append(
            {
                "id": s["id"],
                "name": s["name"],
                "rollNumber": s["rollNumber"],
                "teamId": tid,
                "teamName": tname,
                "phoneNumber": s["phoneNumber"],
                "email": s["email"],
                "section": s["section"],
                "academicYear": s["academicYear"],
                "status": status_val,
                "appliedAt": app["appliedAt"] if app else None,
                "appliedByRoll": app.get("appliedByRoll") if app else None,
                "screenshotProof": app["screenshotProof"] if app else None,
                "proofFileName": app["proofFileName"] if app else None,
                "cloudinaryPublicId": app.get("cloudinaryPublicId") if app else None,
            }
        )

    # Team-level summary & deduplicated team roster for Team-Based Conference Tracking
    all_teams_docs = await db["teams"].find({}).to_list(1000)
    team_meta_by_id = {t["teamId"]: t for t in all_teams_docs if t.get("teamId")}

    seen_teams = {}
    for row in student_roster:
        if row.get("teamId"):
            tid = row["teamId"]
            if tid not in seen_teams:
                tmeta = team_meta_by_id.get(tid, {})
                seen_teams[tid] = {
                    "teamId": tid,
                    "serialNumber": str(tmeta.get("serialNumber") or ""),
                    "teamName": row["teamName"],
                    "memberRolls": [],
                    "memberNames": [],
                    "section": row["section"] or tmeta.get("section", ""),
                    "academicYear": row["academicYear"] or tmeta.get("academicYear", ""),
                    "status": row["status"],
                    "appliedAt": row["appliedAt"],
                    "appliedByRoll": row["appliedByRoll"],
                    "screenshotProof": row["screenshotProof"],
                }
            seen_teams[tid]["memberRolls"].append(row["rollNumber"])
            if row["name"]:
                seen_teams[tid]["memberNames"].append(row["name"])

    # Also include mapped teams in scope whose members haven't registered yet
    target_secs_set = set(conf.get("targetSections") or [])
    target_teams_set = set(conf.get("targetTeams") or [])
    for tmeta in all_teams_docs:
        tid = tmeta.get("teamId")
        if not tid or tid in seen_teams:
            continue
        t_secs = set(tmeta.get("sections") or ([tmeta["section"]] if tmeta.get("section") else []))
        in_scope = (
            (conf.get("scope") == "global" and not target_secs_set and not target_teams_set)
            or (target_secs_set and bool(t_secs & target_secs_set))
            or (target_teams_set and (tid in target_teams_set or tmeta.get("teamName") in target_teams_set))
        )
        if not in_scope:
            continue
        app = apps_by_team.get(tid)
        if not app:
            for mr in (tmeta.get("memberRolls") or []):
                if normalize_roll(mr) in apps_by_roll:
                    app = apps_by_roll[normalize_roll(mr)]
                    break
        t_status = "Applied" if app else ("Expired Not Applied" if is_conf_expired else "Pending")
        seen_teams[tid] = {
            "teamId": tid,
            "serialNumber": str(tmeta.get("serialNumber") or ""),
            "teamName": tmeta.get("teamName", ""),
            "memberRolls": [normalize_roll(r) for r in (tmeta.get("memberRolls") or []) if normalize_roll(r)],
            "memberNames": [],
            "section": tmeta.get("section", ""),
            "academicYear": tmeta.get("academicYear", ""),
            "status": t_status,
            "appliedAt": app["appliedAt"] if app else None,
            "appliedByRoll": app.get("appliedByRoll") if app else None,
            "screenshotProof": app["screenshotProof"] if app else None,
        }

    teams_list = list(seen_teams.values())
    eligible_teams_count = len(teams_list)
    applied_teams_count = sum(1 for t in teams_list if t["status"] == "Applied")
    pending_teams_count = sum(1 for t in teams_list if t["status"] == "Pending")
    expired_teams_count = sum(1 for t in teams_list if t["status"] == "Expired Not Applied")
    team_completion_pct = (
        round((applied_teams_count / eligible_teams_count) * 100, 1)
        if eligible_teams_count > 0
        else 0.0
    )

    eligible_count = len(student_roster)
    completion_pct = round((applied_count / eligible_count) * 100, 1) if eligible_count > 0 else 0.0

    return {
        "conference": conf,
        "eligibleCount": eligible_count,
        "appliedCount": applied_count,
        "pendingCount": pending_count,
        "expiredNotAppliedCount": expired_not_applied_count,
        "completionPercentage": completion_pct,
        "eligibleTeamsCount": eligible_teams_count,
        "appliedTeamsCount": applied_teams_count,
        "pendingTeamsCount": pending_teams_count,
        "expiredNotAppliedTeamsCount": expired_teams_count,
        "teamCompletionPercentage": team_completion_pct,
        "students": student_roster,
        "teams": teams_list,
    }
