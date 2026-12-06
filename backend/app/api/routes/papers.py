import asyncio
import re
import uuid
import logging
from typing import Optional, List, Dict
from datetime import datetime, timezone
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database.connection import get_database
from app.core.dependencies import get_current_user, require_coordinator_or_admin
from app.services.cloudinary_service import delete_image_from_cloudinary
from app.services.team_service import (
    resolve_student_team,
    resolve_student_teams_bulk,
    sync_team_tracking_snapshot,
    format_tracking_doc,
    normalize_roll,
)
from app.schemas.papers import (
    BasePaperSubmit,
    BasePaperResponse,
    MyPaperResponse,
    PaperTrackingStudentItem,
    PaperTrackingTeamItem,
    PaperTrackingSummary,
    PaperTrackingTeamSummary,
    PaperTrackingResponse,
    FindRelatedPapersRequest,
    RelatedPaperResult,
    FindRelatedPapersResponse,
)

router = APIRouter(prefix="/papers", tags=["Base Papers"])
logger = logging.getLogger("conferly.papers")

STOP_WORDS = {
    "using", "for", "of", "the", "a", "an", "in", "on", "and", "with", "based",
    "to", "from", "by", "at", "is", "are", "was", "were", "via", "through",
    "into", "over", "under", "after", "before", "between", "about", "against",
    "as", "during", "without", "within", "because", "such", "each", "all",
    "both", "few", "more", "most", "other", "some", "it", "its", "or", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "but", "if",
    "then", "than", "so", "can", "could", "will", "would", "shall", "should",
    "may", "might", "must"
}


def normalize_title(title: str) -> str:
    """Collapses multiple spaces into a single space and converts to lowercase."""
    return " ".join(title.strip().split()).lower()


def format_title_display(title: str) -> str:
    """Collapses multiple spaces into a single space, preserving casing."""
    return " ".join(title.strip().split())


async def get_student_record(user: dict, db) -> dict:
    """Fetches the complete student document associated with the logged-in user."""
    student_id = str(user.get("_id") or user.get("id"))
    roll = user.get("rollNumber")
    email = user.get("email")

    query = []
    if roll:
        query.append({"rollNumber": roll})
    if email:
        query.append({"email": email})
    if ObjectId.is_valid(student_id):
        query.append({"_id": ObjectId(student_id)})
    query.append({"id": student_id})

    student = await db["students"].find_one({"$or": query})
    if not student:
        return {
            "id": student_id,
            "rollNumber": roll or "",
            "name": (user.get("name") or user.get("studentName") or "").strip(),
            "section": user.get("section", ""),
            "academicYear": user.get("academicYear", ""),
        }
    return {
        "id": str(student.get("_id") or student.get("id")),
        "rollNumber": student.get("rollNumber", ""),
        "name": (student.get("name") or student.get("studentName") or "").strip(),
        "section": student.get("section", ""),
        "academicYear": student.get("academicYear", ""),
    }


# =========================================================================
# FEATURE 1: Student Endpoints - Base Paper Title & Mandatory PDF
# =========================================================================

@router.get("/my-paper", response_model=MyPaperResponse)
async def get_my_paper(current_user: dict = Depends(get_current_user)):
    """Retrieves the shared team (or individual) base paper title, PDF, and tracking status."""
    role = (current_user.get("role") or "").lower()
    if role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students have an assigned base paper title."
        )

    db = get_database()
    student = await get_student_record(current_user, db)
    roll = normalize_roll(student["rollNumber"])
    team = await resolve_student_team(db, roll, student["id"])

    if team:
        team_id = team["teamId"]
        member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)]
        paper, tracking = await asyncio.gather(
            db["base_papers"].find_one({"$or": [{"teamId": team_id}, {"rollNumber": {"$in": member_rolls}}]}),
            db["team_paper_tracking"].find_one({"teamId": team_id}),
        )
        team_meta = {
            "teamId": team_id,
            "teamName": team.get("teamName", ""),
            "serialNumber": str(team.get("serialNumber") or ""),
            "memberRolls": member_rolls,
        }
        tracking_meta = format_tracking_doc(tracking)
    else:
        paper = await db["base_papers"].find_one({"rollNumber": roll})
        team_meta = None
        tracking_meta = None

    if not paper:
        return MyPaperResponse(hasPaper=False, paper=None, team=team_meta, tracking=tracking_meta)

    return MyPaperResponse(
        hasPaper=True,
        paper=BasePaperResponse(
            id=str(paper.get("_id") or paper.get("id") or paper.get("paperId")),
            paperId=paper.get("paperId", ""),
            title=paper.get("title", ""),
            rollNumber=paper.get("rollNumber", roll),
            studentName=paper.get("studentName") or student["name"],
            section=paper.get("section", ""),
            academicYear=paper.get("academicYear", ""),
            teamId=paper.get("teamId") or (team_meta["teamId"] if team_meta else None),
            teamName=paper.get("teamName") or (team_meta["teamName"] if team_meta else None),
            memberRolls=paper.get("memberRolls") or (team_meta["memberRolls"] if team_meta else []),
            uploadedByRoll=paper.get("uploadedByRoll") or paper.get("rollNumber"),
            uploadedByName=paper.get("uploadedByName") or paper.get("studentName"),
            pdfUrl=paper.get("pdfUrl"),
            pdfFileName=paper.get("pdfFileName"),
            pdfPublicId=paper.get("pdfPublicId"),
            paperLink=paper.get("paperLink") or "",
            createdAt=paper.get("createdAt"),
            updatedAt=paper.get("updatedAt")
        ),
        team=team_meta,
        tracking=tracking_meta,
    )


@router.post("/my-paper", status_code=status.HTTP_201_CREATED)
async def submit_my_paper(req: BasePaperSubmit, current_user: dict = Depends(get_current_user)):
    """
    Submits or updates a team's (or unmapped student's) base paper title and mandatory PDF document.
    Prevents duplicate titles across other teams/students while allowing teammates to share & update the same submission.
    """
    role = (current_user.get("role") or "").lower()
    if role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students can submit a base paper title."
        )

    db = get_database()
    student = await get_student_record(current_user, db)
    roll = normalize_roll(student["rollNumber"])
    if not roll:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student profile is missing a valid roll number."
        )

    clean_title = format_title_display(req.title)
    if len(clean_title) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Base paper title must be at least 3 characters long."
        )
    if len(clean_title) > 400:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Base paper title cannot exceed 400 characters."
        )

    norm_title = normalize_title(clean_title)
    team = await resolve_student_team(db, roll, student["id"])
    team_id = team["teamId"] if team else None
    team_name = team.get("teamName") if team else None
    member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)] if team else [roll]

    # 1. Pre-check if title is taken by another team or outside student
    dup_filter: Dict = {"normalizedTitle": norm_title}
    if team_id:
        dup_filter["teamId"] = {"$ne": team_id}
        dup_filter["rollNumber"] = {"$nin": member_rolls}
    else:
        dup_filter["rollNumber"] = {"$ne": roll}

    existing_other = await db["base_papers"].find_one(dup_filter)
    if existing_other:
        if existing_other.get("teamName"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This paper title is already taken by Team '{existing_other['teamName']}'.",
            )
        owner_name = existing_other.get("studentName") or "another student"
        owner_roll = existing_other.get("rollNumber") or "N/A"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This paper title is already taken by {owner_name} (Roll No: {owner_roll})."
        )

    now = datetime.now(timezone.utc)
    if team_id:
        existing_my_paper = await db["base_papers"].find_one(
            {"$or": [{"teamId": team_id}, {"rollNumber": {"$in": member_rolls}}]}
        )
    else:
        existing_my_paper = await db["base_papers"].find_one({"rollNumber": roll})

    # Determine PDF fields & optional external paperLink
    new_pdf_url = (req.pdfUrl or "").strip() if req.pdfUrl else None
    new_pdf_name = req.pdfFileName
    new_pdf_public_id = req.pdfPublicId
    new_pdf_res_type = req.pdfResourceType
    new_paper_link = (req.paperLink or "").strip() if req.paperLink is not None else None

    if existing_my_paper:
        final_pdf_url = new_pdf_url or existing_my_paper.get("pdfUrl")
        final_pdf_name = new_pdf_name or existing_my_paper.get("pdfFileName")
        final_pdf_public_id = new_pdf_public_id or existing_my_paper.get("pdfPublicId")
        final_pdf_res_type = new_pdf_res_type or existing_my_paper.get("pdfResourceType")
        final_paper_link = new_paper_link if req.paperLink is not None else (existing_my_paper.get("paperLink") or "")
    else:
        final_pdf_url = new_pdf_url
        final_pdf_name = new_pdf_name
        final_pdf_public_id = new_pdf_public_id
        final_pdf_res_type = new_pdf_res_type
        final_paper_link = new_paper_link or ""

    if not final_pdf_url and not final_paper_link:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploading your Base Paper PDF document or providing a Base Paper Link is mandatory."
        )

    try:
        if existing_my_paper:
            old_pub_id = existing_my_paper.get("pdfPublicId")
            old_res_type = existing_my_paper.get("pdfResourceType")
            if new_pdf_public_id and old_pub_id and old_pub_id != new_pdf_public_id:
                try:
                    await delete_image_from_cloudinary(old_pub_id, resource_type=old_res_type)
                except Exception as exc:
                    logger.warning("Failed deleting replaced base paper PDF %s: %s", old_pub_id, exc)

            paper_id = existing_my_paper.get("paperId")
            update_fields = {
                "title": clean_title,
                "normalizedTitle": norm_title,
                "pdfUrl": final_pdf_url,
                "pdfFileName": final_pdf_name,
                "pdfPublicId": final_pdf_public_id,
                "pdfResourceType": final_pdf_res_type,
                "paperLink": final_paper_link,
                "uploadedByRoll": roll,
                "uploadedByName": student["name"],
                "updatedAt": now,
            }
            if team_id:
                update_fields["teamId"] = team_id
                update_fields["teamName"] = team_name
                update_fields["memberRolls"] = member_rolls
            else:
                update_fields["studentName"] = student["name"]
                update_fields["section"] = student["section"]
                update_fields["academicYear"] = student["academicYear"]

            await db["base_papers"].update_one({"_id": existing_my_paper["_id"]}, {"$set": update_fields})
            saved_paper = await db["base_papers"].find_one({"_id": existing_my_paper["_id"]})

            team_stu_set = {
                "paperId": paper_id,
                "paperTitle": clean_title,
                "normalizedTitle": norm_title,
                "paperPdfUrl": final_pdf_url,
                "paperPdfFileName": final_pdf_name,
                "paperLink": final_paper_link,
                "paperUpdatedAt": now,
            }
            await db["students"].update_many({"rollNumber": {"$in": member_rolls}}, {"$set": team_stu_set})
            await db["users"].update_many({"rollNumber": {"$in": member_rolls}}, {"$set": {"paperLink": final_paper_link}})

            own_extra_updates = {}
            if req.proposedTitle is not None:
                own_extra_updates["proposedTitle"] = re.sub(r"\s+", " ", req.proposedTitle).strip()
            if req.studentMentor is not None:
                own_extra_updates["studentMentor"] = re.sub(r"\s+", " ", req.studentMentor).strip()
            if own_extra_updates:
                await db["students"].update_one({"rollNumber": roll}, {"$set": own_extra_updates})
                await db["users"].update_one({"rollNumber": roll}, {"$set": own_extra_updates})

            if team:
                await sync_team_tracking_snapshot(
                    db,
                    team,
                    paper_doc=saved_paper,
                    history_event={
                        "action": "Base Paper Updated",
                        "remarks": f"Title updated to '{clean_title}' by {student['name']} ({roll}).",
                        "updatedByName": student["name"] or roll,
                        "updatedByRole": "student",
                    },
                )

            return {
                "message": "Base paper details saved successfully.",
                "paper": {
                    "id": str(existing_my_paper.get("_id") or paper_id),
                    "paperId": paper_id,
                    "title": clean_title,
                    "rollNumber": saved_paper.get("rollNumber", roll),
                    "studentName": saved_paper.get("studentName") or student["name"],
                    "section": saved_paper.get("section") or student["section"],
                    "academicYear": saved_paper.get("academicYear") or student["academicYear"],
                    "teamId": team_id,
                    "teamName": team_name,
                    "memberRolls": member_rolls if team_id else [],
                    "uploadedByRoll": roll,
                    "uploadedByName": student["name"],
                    "pdfUrl": final_pdf_url,
                    "pdfFileName": final_pdf_name,
                    "pdfPublicId": final_pdf_public_id,
                    "paperLink": final_paper_link,
                    "updatedAt": now,
                }
            }
        else:
            paper_id = f"PID-{uuid.uuid4().hex[:6].upper()}"
            doc = {
                "paperId": paper_id,
                "studentId": student["id"],
                "rollNumber": roll,
                "studentName": student["name"],
                "section": student["section"],
                "academicYear": student["academicYear"],
                "title": clean_title,
                "normalizedTitle": norm_title,
                "pdfUrl": final_pdf_url,
                "pdfFileName": final_pdf_name,
                "pdfPublicId": final_pdf_public_id,
                "pdfResourceType": final_pdf_res_type,
                "paperLink": final_paper_link,
                "uploadedByRoll": roll,
                "uploadedByName": student["name"],
                "createdAt": now,
                "updatedAt": now,
            }
            if team_id:
                doc["teamId"] = team_id
                doc["teamName"] = team_name
                doc["memberRolls"] = member_rolls

            res = await db["base_papers"].insert_one(doc)
            await db["students"].update_many(
                {"rollNumber": {"$in": member_rolls}},
                {
                    "$set": {
                        "paperId": paper_id,
                        "paperTitle": clean_title,
                        "normalizedTitle": norm_title,
                        "paperPdfUrl": final_pdf_url,
                        "paperPdfFileName": final_pdf_name,
                        "paperLink": final_paper_link,
                        "paperSubmittedAt": now,
                        "paperUpdatedAt": now,
                    }
                },
            )
            await db["users"].update_many({"rollNumber": {"$in": member_rolls}}, {"$set": {"paperLink": final_paper_link}})

            own_extra_updates = {}
            if req.proposedTitle is not None:
                own_extra_updates["proposedTitle"] = re.sub(r"\s+", " ", req.proposedTitle).strip()
            if req.studentMentor is not None:
                own_extra_updates["studentMentor"] = re.sub(r"\s+", " ", req.studentMentor).strip()
            if own_extra_updates:
                await db["students"].update_one({"rollNumber": roll}, {"$set": own_extra_updates})
                await db["users"].update_one({"rollNumber": roll}, {"$set": own_extra_updates})

            if team:
                await sync_team_tracking_snapshot(
                    db,
                    team,
                    paper_doc=doc,
                    history_event={
                        "action": "Base Paper Submitted",
                        "remarks": f"Base paper '{clean_title}' submitted by {student['name']} ({roll}).",
                        "updatedByName": student["name"] or roll,
                        "updatedByRole": "student",
                    },
                )

            return {
                "message": "Base paper details saved successfully.",
                "paper": {
                    "id": str(res.inserted_id),
                    "paperId": paper_id,
                    "title": clean_title,
                    "rollNumber": roll,
                    "studentName": student["name"],
                    "section": student["section"],
                    "academicYear": student["academicYear"],
                    "teamId": team_id,
                    "teamName": team_name,
                    "memberRolls": member_rolls if team_id else [],
                    "uploadedByRoll": roll,
                    "uploadedByName": student["name"],
                    "pdfUrl": final_pdf_url,
                    "pdfFileName": final_pdf_name,
                    "pdfPublicId": final_pdf_public_id,
                    "paperLink": final_paper_link,
                    "createdAt": now,
                    "updatedAt": now,
                }
            }

    except DuplicateKeyError:
        conflict = await db["base_papers"].find_one({
            "normalizedTitle": norm_title,
            "rollNumber": {"$nin": member_rolls},
        })
        if conflict:
            if conflict.get("teamName"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"This paper title is already taken by Team '{conflict['teamName']}'.",
                )
            owner_name = conflict.get("studentName") or "another student"
            owner_roll = conflict.get("rollNumber") or "N/A"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This paper title is already taken by {owner_name} (Roll No: {owner_roll})."
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A conflict occurred while registering this base paper title. Please try again."
        )


@router.put("/my-paper")
async def update_my_paper(req: BasePaperSubmit, current_user: dict = Depends(get_current_user)):
    """Explicit PUT endpoint matching POST update logic."""
    return await submit_my_paper(req, current_user)


# =========================================================================
# FEATURE 2: Super Admin & Coordinator - Paper Title Tracking
# =========================================================================

@router.get("/tracking", response_model=PaperTrackingResponse)
async def get_paper_tracking(
    section: Optional[str] = None,
    academicYear: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None, alias="q"),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    current_user: dict = Depends(require_coordinator_or_admin)
):
    """
    Returns student paper tracking list with server-enforced role scope,
    composite filters, search, PDF links, and dynamic summary counts.
    """
    db = get_database()
    user_role = (current_user.get("role") or "").lower()

    if user_role in ["coordinator", "mentor"]:
        allowed_sections = current_user.get("assignedSections", [])
    else:
        admin_sections = current_user.get("assignedSections")
        allowed_sections = admin_sections if (admin_sections and len(admin_sections) > 0) else None

    student_proj = {
        "_id": 1,
        "id": 1,
        "rollNumber": 1,
        "name": 1,
        "studentName": 1,
        "section": 1,
        "academicYear": 1,
        "paperId": 1,
        "paperTitle": 1,
        "paperPdfUrl": 1,
        "paperPdfFileName": 1,
        "paperSubmittedAt": 1,
    }
    base_query = {}
    if allowed_sections is not None:
        base_query["section"] = {"$in": allowed_sections}

    has_sec_filter = bool(section and section.strip() and section != "all")
    has_year_filter = bool(academicYear and academicYear.strip() and academicYear != "all")

    if not has_sec_filter and not has_year_filter:
        students_in_filter = await db["students"].find(base_query, student_proj).to_list(5000)
        all_scoped_students = students_in_filter
    else:
        all_scoped_students = await db["students"].find(base_query, {"section": 1, "academicYear": 1, "_id": 0}).to_list(5000)

    avail_sections = sorted(list(set(s.get("section") for s in all_scoped_students if s.get("section"))))
    avail_years = sorted(list(set(s.get("academicYear") for s in all_scoped_students if s.get("academicYear"))), reverse=True)

    filtered_query = dict(base_query)
    if has_sec_filter:
        sec_clean = section.strip()
        if allowed_sections is not None and sec_clean not in allowed_sections:
            return PaperTrackingResponse(
                summary=PaperTrackingSummary(totalStudents=0, selectedCount=0, notSelectedCount=0),
                students=[],
                availableSections=avail_sections,
                availableAcademicYears=avail_years,
                total=0,
                page=page,
                limit=limit,
                totalPages=1
            )
        filtered_query["section"] = sec_clean

    if has_year_filter:
        filtered_query["academicYear"] = academicYear.strip()

    if has_sec_filter or has_year_filter:
        students_in_filter = await db["students"].find(filtered_query, student_proj).to_list(10000)
    total_students = len(students_in_filter)

    rolls = [normalize_roll(s.get("rollNumber")) for s in students_in_filter if s.get("rollNumber")]

    # Fetch team mappings, tracking docs, and base papers in parallel
    roll_to_team = await resolve_student_teams_bulk(db, rolls) if rolls else {}
    team_ids = list({t["teamId"] for t in roll_to_team.values() if t.get("teamId")})

    paper_docs, tracking_docs = await asyncio.gather(
        db["base_papers"].find(
            {"$or": [{"teamId": {"$in": team_ids}}, {"rollNumber": {"$in": rolls}}]}
            if (team_ids or rolls) else {"rollNumber": None}
        ).to_list(None),
        db["team_paper_tracking"].find({"teamId": {"$in": team_ids}}).to_list(None) if team_ids else asyncio.sleep(0, result=[]),
    )

    paper_by_roll = {}
    paper_by_team = {}
    for p in paper_docs:
        if p.get("rollNumber"):
            paper_by_roll[normalize_roll(p["rollNumber"])] = p
        if p.get("teamId"):
            paper_by_team[p["teamId"]] = p

    tracking_by_team = {tr["teamId"]: format_tracking_doc(tr) for tr in tracking_docs}

    def _resolve_paper_for_student(stu_doc):
        r = normalize_roll(stu_doc.get("rollNumber"))
        team_doc = roll_to_team.get(r)
        if team_doc:
            tid = team_doc["teamId"]
            if tid in paper_by_team:
                return paper_by_team[tid]
            for mr in (team_doc.get("memberRolls") or []):
                nmr = normalize_roll(mr)
                if nmr in paper_by_roll:
                    return paper_by_roll[nmr]
        return paper_by_roll.get(r)

    selected_count = 0
    not_selected_count = 0
    for s in students_in_filter:
        p = _resolve_paper_for_student(s)
        has_paper = (p is not None) or bool(s.get("paperTitle") or s.get("paperId"))
        if has_paper:
            selected_count += 1
        else:
            not_selected_count += 1

    filtered_list = []
    status_lower = (status_filter or "all").lower().strip()
    for s in students_in_filter:
        r = normalize_roll(s.get("rollNumber"))
        team_doc = roll_to_team.get(r)
        tid = team_doc["teamId"] if team_doc else None
        tr = tracking_by_team.get(tid) if tid else None
        p = _resolve_paper_for_student(s)
        has_paper = (p is not None) or bool(s.get("paperTitle") or s.get("paperId"))

        if status_lower == "selected" and not has_paper:
            continue
        if status_lower in ["not_selected", "not selected", "pending"] and has_paper:
            continue

        p_title = p.get("title") if p else s.get("paperTitle")
        p_id = p.get("paperId") if p else s.get("paperId")
        p_pdf_url = p.get("pdfUrl") if p else s.get("paperPdfUrl")
        p_pdf_name = p.get("pdfFileName") if p else s.get("paperPdfFileName")
        submitted_at_dt = (p.get("createdAt") or p.get("updatedAt")) if p else s.get("paperSubmittedAt")
        submitted_at_str = submitted_at_dt.isoformat() if isinstance(submitted_at_dt, datetime) else str(submitted_at_dt or "")

        filtered_list.append(
            PaperTrackingStudentItem(
                id=str(s.get("_id") or s.get("id")),
                rollNumber=r,
                name=(s.get("name") or s.get("studentName") or "").strip(),
                section=s.get("section", ""),
                academicYear=s.get("academicYear", ""),
                teamId=tid,
                teamName=team_doc.get("teamName") if team_doc else None,
                memberRolls=[normalize_roll(mr) for mr in (team_doc.get("memberRolls") or [])] if team_doc else [],
                status="Selected" if has_paper else "Not Selected",
                paperId=p_id if has_paper else None,
                paperTitle=p_title if has_paper else None,
                pdfUrl=p_pdf_url if has_paper else None,
                pdfFileName=p_pdf_name if has_paper else None,
                conferenceName=tr.get("conferenceName") if tr else None,
                submissionStatus=tr.get("submissionStatus") if tr else ("Base Paper Submitted" if has_paper else "Not Started"),
                reviewStatus=tr.get("reviewStatus") if tr else "Pending",
                approvalStatus=tr.get("approvalStatus") if tr else "Pending",
                publicationStatus=tr.get("publicationStatus") if tr else "Not Published",
                coordinatorRemarks=tr.get("coordinatorRemarks") if tr else "",
                adminRemarks=tr.get("adminRemarks") if tr else "",
                submittedAt=submitted_at_str if has_paper else None
            )
        )

    if search and search.strip():
        q_norm = search.strip().lower()
        filtered_list = [
            item for item in filtered_list
            if q_norm in item.name.lower()
            or q_norm in item.rollNumber.lower()
            or (item.teamName and q_norm in item.teamName.lower())
            or (item.paperTitle and q_norm in item.paperTitle.lower())
        ]

    filtered_list.sort(key=lambda x: x.rollNumber)

    # Build team-level tracking list deduplicated by teamId
    stu_by_roll = {normalize_roll(s.get("rollNumber")): s for s in students_in_filter}
    unique_teams_by_id = {}
    for team_doc in roll_to_team.values():
        unique_teams_by_id[team_doc["teamId"]] = team_doc

    all_team_items: List[PaperTrackingTeamItem] = []
    teams_selected_cnt = 0
    teams_not_selected_cnt = 0

    for tid, team_doc in unique_teams_by_id.items():
        t_rolls = [normalize_roll(mr) for mr in (team_doc.get("memberRolls") or []) if normalize_roll(mr)]
        t_names = [
            (stu_by_roll[mr].get("name") or stu_by_roll[mr].get("studentName") or "").strip()
            if mr in stu_by_roll else ""
            for mr in t_rolls
        ]
        p = paper_by_team.get(tid)
        if not p:
            for mr in t_rolls:
                if mr in paper_by_roll:
                    p = paper_by_roll[mr]
                    break
        tr = tracking_by_team.get(tid) or {}
        has_paper = p is not None
        if has_paper:
            teams_selected_cnt += 1
        else:
            teams_not_selected_cnt += 1

        if status_lower == "selected" and not has_paper:
            continue
        if status_lower in ["not_selected", "not selected", "pending"] and has_paper:
            continue

        submitted_at_dt = (p.get("createdAt") or p.get("updatedAt")) if p else None
        submitted_at_str = submitted_at_dt.isoformat() if isinstance(submitted_at_dt, datetime) else str(submitted_at_dt or "")
        t_item = PaperTrackingTeamItem(
            id=tid,
            teamId=tid,
            serialNumber=str(team_doc.get("serialNumber") or ""),
            teamName=team_doc.get("teamName", ""),
            memberRolls=t_rolls,
            memberNames=[n for n in t_names if n],
            section=team_doc.get("section", ""),
            sections=team_doc.get("sections", []),
            academicYear=team_doc.get("academicYear", ""),
            status="Selected" if has_paper else "Not Selected",
            paperId=p.get("paperId") if p else None,
            paperTitle=p.get("title") if p else None,
            pdfUrl=p.get("pdfUrl") if p else None,
            pdfFileName=p.get("pdfFileName") if p else None,
            selectedConferenceId=tr.get("selectedConferenceId"),
            conferenceName=tr.get("conferenceName"),
            submissionStatus=tr.get("submissionStatus") or ("Base Paper Submitted" if has_paper else "Not Started"),
            reviewStatus=tr.get("reviewStatus") or "Pending",
            approvalStatus=tr.get("approvalStatus") or "Pending",
            publicationStatus=tr.get("publicationStatus") or "Not Published",
            paymentDetails=tr.get("paymentDetails") or {"status": "Unpaid", "amount": "", "transactionId": "", "notes": ""},
            coordinatorRemarks=tr.get("coordinatorRemarks") or "",
            adminRemarks=tr.get("adminRemarks") or "",
            uploadedDocuments=tr.get("uploadedDocuments") or [],
            history=tr.get("history") or [],
            submittedAt=submitted_at_str if has_paper else None,
        )

        if search and search.strip():
            q_norm = search.strip().lower()
            matches = (
                q_norm in t_item.teamName.lower()
                or any(q_norm in r.lower() for r in t_item.memberRolls)
                or any(q_norm in n.lower() for n in t_item.memberNames)
                or (t_item.paperTitle and q_norm in t_item.paperTitle.lower())
            )
            if not matches:
                continue

        all_team_items.append(t_item)

    all_team_items.sort(key=lambda t: (0, int(t.serialNumber), t.teamName) if (t.serialNumber or "").isdigit() else (1, 0, t.teamName))

    total_results = len(filtered_list)
    total_pages = max(1, (total_results + limit - 1) // limit)
    start_idx = (page - 1) * limit
    paginated_items = filtered_list[start_idx : start_idx + limit]

    return PaperTrackingResponse(
        summary=PaperTrackingSummary(
            totalStudents=total_students,
            selectedCount=selected_count,
            notSelectedCount=not_selected_count
        ),
        students=paginated_items,
        teams=all_team_items,
        teamSummary=PaperTrackingTeamSummary(
            totalTeams=len(unique_teams_by_id),
            selectedTeamsCount=teams_selected_cnt,
            notSelectedTeamsCount=teams_not_selected_cnt,
        ),
        availableSections=avail_sections,
        availableAcademicYears=avail_years,
        total=total_results,
        page=page,
        limit=limit,
        totalPages=total_pages
    )


# =========================================================================
# FEATURE 3: Super Admin & Coordinator - Find Related Papers
# =========================================================================

@router.post("/find-related", response_model=FindRelatedPapersResponse)
async def find_related_papers(
    req: FindRelatedPapersRequest,
    current_user: dict = Depends(require_coordinator_or_admin)
):
    raw_query = req.title.strip()
    if not raw_query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a paper title to search."
        )

    db = get_database()
    user_role = (current_user.get("role") or "").lower()

    if user_role in ["coordinator", "mentor"]:
        allowed_sections = current_user.get("assignedSections", [])
        scope_query = {"section": {"$in": allowed_sections}}
    else:
        admin_sections = current_user.get("assignedSections")
        if admin_sections and len(admin_sections) > 0:
            scope_query = {"section": {"$in": admin_sections}}
        else:
            scope_query = {}

    clean_input = re.sub(r"[^\w\s-]", " ", raw_query.lower())
    raw_words = [w.strip() for w in clean_input.split() if w.strip()]

    keywords = []
    seen = set()
    for w in raw_words:
        if len(w) > 1 and w not in STOP_WORDS and w not in seen:
            seen.add(w)
            keywords.append(w)

    if not keywords:
        return FindRelatedPapersResponse(
            totalInputKeywords=0,
            keywords=[],
            keywordCounts={},
            results=[]
        )

    total_keywords_count = len(keywords)
    regex_map = {
        kw: re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE)
        for kw in keywords
    }
    keyword_counts: Dict[str, int] = {kw: 0 for kw in keywords}

    papers_cursor = db["base_papers"].find(scope_query)
    papers = await papers_cursor.to_list(5000)

    paper_rolls = [normalize_roll(p.get("rollNumber")) for p in papers if p.get("rollNumber")]
    roll_to_team = await resolve_student_teams_bulk(db, paper_rolls) if paper_rolls else {}

    matched_results: List[dict] = []

    for p in papers:
        paper_title = p.get("title", "")
        matched_kws = []

        for kw, pattern in regex_map.items():
            if pattern.search(paper_title):
                matched_kws.append(kw)
                keyword_counts[kw] += 1

        if matched_kws:
            score = round((len(matched_kws) / total_keywords_count) * 100, 1)
            submitted_at = p.get("createdAt") or p.get("updatedAt")
            submitted_at_str = submitted_at.isoformat() if isinstance(submitted_at, datetime) else str(submitted_at or "")
            team_doc = roll_to_team.get(normalize_roll(p.get("rollNumber")))

            matched_results.append({
                "paperId": p.get("paperId", ""),
                "paperTitle": paper_title,
                "rollNumber": p.get("rollNumber", ""),
                "studentName": p.get("studentName", ""),
                "teamId": p.get("teamId") or (team_doc.get("teamId") if team_doc else None),
                "teamName": p.get("teamName") or (team_doc.get("teamName") if team_doc else None),
                "memberRolls": p.get("memberRolls") or (team_doc.get("memberRolls") if team_doc else []),
                "section": p.get("section", ""),
                "academicYear": p.get("academicYear", ""),
                "pdfUrl": p.get("pdfUrl"),
                "pdfFileName": p.get("pdfFileName"),
                "matchedKeywords": matched_kws,
                "matchScore": score,
                "submittedAt": submitted_at_str
            })

    matched_results.sort(
        key=lambda x: (-x["matchScore"], -len(x["matchedKeywords"]), x["paperTitle"].lower(), x["studentName"].lower())
    )

    results = []
    for idx, item in enumerate(matched_results):
        results.append(
            RelatedPaperResult(
                rank=idx + 1,
                paperId=item["paperId"],
                paperTitle=item["paperTitle"],
                rollNumber=item["rollNumber"],
                studentName=item["studentName"],
                teamId=item.get("teamId"),
                teamName=item.get("teamName"),
                memberRolls=item.get("memberRolls", []),
                section=item["section"],
                academicYear=item["academicYear"],
                pdfUrl=item.get("pdfUrl"),
                pdfFileName=item.get("pdfFileName"),
                matchedKeywords=item["matchedKeywords"],
                matchScore=item["matchScore"],
                submittedAt=item["submittedAt"]
            )
        )

    return FindRelatedPapersResponse(
        totalInputKeywords=total_keywords_count,
        keywords=keywords,
        keywordCounts=keyword_counts,
        results=results
    )
