from typing import List, Optional
from bson import ObjectId
from datetime import datetime, timezone
import logging
from fastapi import APIRouter, HTTPException, Depends, status, Query
from app.database.connection import get_database
from app.core.dependencies import get_current_user
from app.schemas.applications import ApplicationSubmitRequest
from app.services.cloudinary_service import delete_image_from_cloudinary
from app.services.team_service import (
    resolve_student_team,
    sync_team_tracking_snapshot,
    normalize_roll,
)

router = APIRouter(prefix="/applications", tags=["Applications"])
logger = logging.getLogger("conferly.applications")


def format_app_doc(doc: dict) -> dict:
    return {
        "id": str(doc.get("_id") or doc.get("id")),
        "conferenceId": str(doc.get("conferenceId", "")),
        "studentId": str(doc.get("studentId", "")),
        "rollNumber": doc.get("rollNumber", ""),
        "studentName": doc.get("studentName", ""),
        "section": doc.get("section", ""),
        "teamId": doc.get("teamId"),
        "teamName": doc.get("teamName"),
        "memberRolls": doc.get("memberRolls", []),
        "appliedByRoll": doc.get("appliedByRoll") or doc.get("rollNumber", ""),
        "appliedByName": doc.get("appliedByName") or doc.get("studentName", ""),
        "status": doc.get("status", "Applied"),
        "appliedAt": doc.get("appliedAt", ""),
        "screenshotProof": doc.get("screenshotProof", ""),
        "proofFileName": doc.get("proofFileName", ""),
        "cloudinaryPublicId": doc.get("cloudinaryPublicId"),
    }


@router.get("", response_model=List[dict])
async def get_applications(
    conferenceId: Optional[str] = Query(None),
    rollNumber: Optional[str] = Query(None),
    studentId: Optional[str] = Query(None),
):
    db = get_database()
    query = {}
    if conferenceId:
        query["conferenceId"] = conferenceId
    if rollNumber:
        query["rollNumber"] = rollNumber
    if studentId:
        query["studentId"] = studentId

    cursor = db.applications.find(query)
    results = []
    async for doc in cursor:
        results.append(format_app_doc(doc))
    return results


@router.post("/submit")
async def submit_application_proof(
    req: ApplicationSubmitRequest,
    current_user: dict = Depends(get_current_user),
):
    if not req.screenshotProof or not req.screenshotProof.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Screenshot proof is mandatory to mark conference application as applied.",
        )

    db = get_database()

    # Verify student section status if current user is student or from request
    roll = normalize_roll(req.rollNumber or current_user.get("rollNumber") or "")
    student_doc = await db.students.find_one({"rollNumber": roll})

    if student_doc:
        student_section = student_doc.get("section")
        if student_section:
            sec_doc = await db.sections.find_one({"sectionName": student_section})
            if sec_doc and sec_doc.get("status") == "Inactive":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Section '{student_section}' is deactivated. Application submissions are disabled.",
                )

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    student_obj_id = str(student_doc.get("_id")) if student_doc else (req.studentId or "")
    team = await resolve_student_team(db, roll, student_obj_id)
    team_id = team["teamId"] if team else None
    team_name = team.get("teamName") if team else None
    member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)] if team else ([roll] if roll else [])

    # Find existing application for conference and student/team
    if team_id:
        match_query = {
            "conferenceId": req.conferenceId,
            "$or": [
                {"teamId": team_id},
                {"rollNumber": {"$in": member_rolls}},
                {"studentId": student_obj_id},
            ],
        }
    else:
        match_query = {
            "conferenceId": req.conferenceId,
            "$or": [
                {"rollNumber": roll},
                {"studentId": student_obj_id},
            ],
        }

    actor_name = (
        (student_doc.get("name") or student_doc.get("studentName") if student_doc else req.studentName)
        or current_user.get("name", "")
    )
    existing_app = await db.applications.find_one(match_query)

    update_payload = {
        "conferenceId": req.conferenceId,
        "studentId": existing_app.get("studentId") if existing_app else student_obj_id,
        "rollNumber": existing_app.get("rollNumber") if existing_app else roll,
        "studentName": existing_app.get("studentName") if existing_app else actor_name,
        "section": (student_doc.get("section") if student_doc else req.section)
        or current_user.get("section", ""),
        "teamId": team_id,
        "teamName": team_name,
        "memberRolls": member_rolls if team_id else [],
        "appliedByRoll": roll,
        "appliedByName": actor_name,
        "status": "Applied",
        "appliedAt": today_str,
        "screenshotProof": req.screenshotProof.strip(),
        "proofFileName": req.proofFileName or "proof_screenshot.png",
        "cloudinaryPublicId": req.cloudinaryPublicId,
    }

    if existing_app:
        old_public_id = existing_app.get("cloudinaryPublicId")
        # If image was replaced with a new one, remove the old Cloudinary image
        if old_public_id and old_public_id != req.cloudinaryPublicId:
            try:
                await delete_image_from_cloudinary(old_public_id)
                logger.info("Deleted replaced Cloudinary asset: %s", old_public_id)
            except Exception as e:
                logger.warning("Could not delete previous Cloudinary asset %s: %s", old_public_id, e)

        await db.applications.update_one({"_id": existing_app["_id"]}, {"$set": update_payload})
        saved_doc = await db.applications.find_one({"_id": existing_app["_id"]})
    else:
        res = await db.applications.insert_one(update_payload)
        saved_doc = await db.applications.find_one({"_id": res.inserted_id})

    if team:
        c_or = [{"id": req.conferenceId}]
        if ObjectId.is_valid(req.conferenceId):
            c_or.insert(0, {"_id": ObjectId(req.conferenceId)})
        conf_doc = await db.conferences.find_one({"$or": c_or})
        tr_doc = await sync_team_tracking_snapshot(
            db,
            team,
            app_docs=[saved_doc],
            history_event={
                "action": "Conference Application Submitted",
                "status": "Applied",
                "remarks": (
                    f"Applied to '{conf_doc.get('shortName') if conf_doc else req.conferenceId}' "
                    f"with proof by {actor_name} ({roll})."
                ),
                "updatedByName": actor_name or roll,
                "updatedByRole": "student",
            },
        )
        if conf_doc and tr_doc:
            await db.team_paper_tracking.update_one(
                {"teamId": team_id},
                {
                    "$set": {
                        "selectedConferenceId": str(conf_doc.get("_id") or conf_doc.get("id")),
                        "conferenceName": conf_doc.get("shortName"),
                        "conferenceFullName": conf_doc.get("fullName"),
                        "conferenceDeadline": conf_doc.get("deadline"),
                        "conferenceVenue": conf_doc.get("venue"),
                        "conferenceDates": conf_doc.get("dates"),
                        "submissionStatus": "Applied"
                        if tr_doc.get("submissionStatus") in (None, "", "Not Started", "Base Paper Submitted", "Conference Selected")
                        else tr_doc.get("submissionStatus"),
                    }
                },
            )

    return format_app_doc(saved_doc)


@router.delete("/{application_id}")
async def delete_application(
    application_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    try:
        query = {"_id": ObjectId(application_id)}
    except Exception:
        query = {"_id": application_id}

    app_doc = await db.applications.find_one(query)
    if not app_doc:
        raise HTTPException(status_code=404, detail="Application not found")

    # If student, verify individual or team ownership
    if current_user.get("role") == "student":
        own_roll = normalize_roll(current_user.get("rollNumber") or "")
        is_owner = normalize_roll(app_doc.get("rollNumber") or "") == own_roll
        if not is_owner and app_doc.get("teamId"):
            own_team = await resolve_student_team(db, own_roll)
            is_owner = bool(own_team and own_team.get("teamId") == app_doc.get("teamId"))
        if not is_owner:
            raise HTTPException(status_code=403, detail="Not authorized to delete this application")

    # Remove Cloudinary asset if present
    public_id = app_doc.get("cloudinaryPublicId")
    if public_id:
        await delete_image_from_cloudinary(public_id)

    await db.applications.delete_one(query)
    return {"message": "Application deleted successfully and image removed"}
