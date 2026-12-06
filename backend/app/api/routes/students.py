import asyncio
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status, Query
from typing import List, Optional
from datetime import datetime, timezone
from app.database.connection import get_database
from app.core.dependencies import get_current_user, require_coordinator_or_admin
from app.core.security import hash_password
from app.schemas.students import (
    StudentCreate,
    StudentUpdate,
    StudentResponse,
    StudentStatusUpdate,
    StudentBulkDeleteRequest,
    StudentPasswordReset,
    StudentAdditionalDetailsUpdate,
)
from app.schemas.common import MessageResponse, StatusResponse
from app.services.team_service import resolve_student_team, normalize_roll

router = APIRouter(prefix="/students", tags=["Students"])


async def _get_sections_map(db) -> dict:
    """Returns a mapping of normalized uppercase sectionName -> section document."""
    sections = await db["sections"].find({}, {"sectionName": 1, "status": 1}).to_list(1000)
    sec_map = {}
    for s in sections:
        name = str(s.get("sectionName", "")).strip().upper()
        if name:
            sec_map[name] = s
    return sec_map


async def _hash_passwords_concurrently(passwords: List[str]) -> List[str]:
    """Hashes a list of passwords concurrently across worker threads to avoid blocking/timeouts."""
    sem = asyncio.Semaphore(8)

    async def _hash_one(pwd: str) -> str:
        async with sem:
            return await asyncio.to_thread(hash_password, pwd)

    return await asyncio.gather(*[_hash_one(p) for p in passwords])


@router.get("", response_model=List[StudentResponse])
async def list_students(
    section: Optional[str] = None,
    academicYear: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: dict = Depends(get_current_user)
):
    db = get_database()
    query = {}

    # Enforce Coordinator Scope Restrictions:
    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_sections = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if section:
            norm_sec = section.strip().upper()
            if norm_sec not in coord_sections:
                return []
            query["section"] = norm_sec
        else:
            query["section"] = {"$in": coord_sections}
    elif section:
        query["section"] = section.strip().upper()

    if academicYear:
        query["academicYear"] = academicYear
    if status_filter:
        query["status"] = status_filter

    students = await db["students"].find(
        query,
        {
            "password": 0,
            "password_hash": 0,
            "passwordHash": 0,
            "hashedPassword": 0,
        },
    ).sort("rollNumber", 1).to_list(1000)
    result = []
    for s in students:
        result.append(
            StudentResponse(
                id=str(s.get("id") or s.get("_id")),
                rollNumber=s.get("rollNumber", ""),
                name=s.get("name") or s.get("studentName") or "",
                email=s.get("email", ""),
                phoneNumber=s.get("phoneNumber", ""),
                academicYear=s.get("academicYear", ""),
                section=s.get("section", ""),
                status=s.get("status", "Active"),
                createdAt=s.get("createdAt"),
                payslipLink=s.get("payslipLink", ""),
                paperLink=s.get("paperLink", ""),
                proposedTitle=s.get("proposedTitle", ""),
                studentMentor=s.get("studentMentor", ""),
            )
        )
    return result


@router.get("/me/details")
async def get_my_student_details(current_user: dict = Depends(get_current_user)):
    """Retrieves the authenticated student's own additional details (Paper Link, Payslip Link, Proposed Title, Student Mentor)."""
    role = (current_user.get("role") or "").lower()
    if role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students can access their own additional details form.",
        )

    db = get_database()
    roll = normalize_roll(current_user.get("rollNumber") or "")
    uid = str(current_user.get("id") or current_user.get("_id") or "")
    or_clauses = []
    if roll:
        or_clauses.append({"rollNumber": roll})
    if uid:
        or_clauses.append({"id": uid})
        if ObjectId.is_valid(uid):
            or_clauses.append({"_id": ObjectId(uid)})
    if current_user.get("email"):
        or_clauses.append({"email": str(current_user["email"]).strip().lower()})

    doc = await db["students"].find_one({"$or": or_clauses}) if or_clauses else None
    source = doc or current_user
    paper_link = source.get("paperLink") or ""
    if not paper_link and roll:
        team = await resolve_student_team(db, roll, uid)
        bp_query = {"teamId": team["teamId"]} if team else {"rollNumber": roll}
        bp = await db["base_papers"].find_one(bp_query, {"paperLink": 1, "pdfUrl": 1})
        if bp:
            paper_link = bp.get("paperLink") or bp.get("pdfUrl") or ""
    return {
        "rollNumber": roll or source.get("rollNumber", ""),
        "payslipLink": source.get("payslipLink") or "",
        "paperLink": paper_link,
        "proposedTitle": source.get("proposedTitle") or "",
        "studentMentor": source.get("studentMentor") or "",
        "detailsUpdatedAt": source.get("detailsUpdatedAt"),
    }


@router.put("/me/details")
async def update_my_student_details(
    req: StudentAdditionalDetailsUpdate,
    current_user: dict = Depends(get_current_user),
):
    """Allows an authenticated student to save/update their own Paper Link, Payslip Link, Proposed Title, and Student Mentor."""
    role = (current_user.get("role") or "").lower()
    if role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students can update their own additional details.",
        )

    db = get_database()
    roll = normalize_roll(current_user.get("rollNumber") or "")
    uid = str(current_user.get("id") or current_user.get("_id") or "")
    or_clauses = []
    if roll:
        or_clauses.append({"rollNumber": roll})
    if uid:
        or_clauses.append({"id": uid})
        if ObjectId.is_valid(uid):
            or_clauses.append({"_id": ObjectId(uid)})
    if current_user.get("email"):
        or_clauses.append({"email": str(current_user["email"]).strip().lower()})

    if not or_clauses:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student account not found.")

    now_iso = datetime.now(timezone.utc).isoformat()
    updates = {
        "payslipLink": req.payslipLink or "",
        "paperLink": req.paperLink or "",
        "proposedTitle": req.proposedTitle or "",
        "studentMentor": req.studentMentor or "",
        "detailsUpdatedAt": now_iso,
    }

    res = await db["students"].update_one({"$or": or_clauses}, {"$set": updates})
    await db["users"].update_one({"$or": or_clauses}, {"$set": updates})

    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student record not found.")

    # Also sync paperLink cleanly to team's or student's existing base_paper if one exists
    if req.paperLink is not None and roll:
        team = await resolve_student_team(db, roll, uid)
        if team:
            await db["base_papers"].update_many(
                {"teamId": team["teamId"]},
                {"$set": {"paperLink": req.paperLink or ""}},
            )
            if req.paperLink:
                member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)]
                if member_rolls:
                    await db["students"].update_many(
                        {"rollNumber": {"$in": member_rolls}},
                        {"$set": {"paperLink": req.paperLink}},
                    )
                    await db["users"].update_many(
                        {"rollNumber": {"$in": member_rolls}},
                        {"$set": {"paperLink": req.paperLink}},
                    )
        else:
            await db["base_papers"].update_many(
                {"rollNumber": roll},
                {"$set": {"paperLink": req.paperLink or ""}},
            )

    return {
        "message": "Your additional details have been saved successfully.",
        "rollNumber": roll or current_user.get("rollNumber", ""),
        **updates,
    }


@router.post("", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
async def create_student(req: StudentCreate, current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()
    clean_roll = req.rollNumber.strip().upper()
    clean_email = req.email.strip().lower()
    clean_sec = req.section.strip().upper()

    if not clean_sec:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Section name is required."
        )

    # Verify section exists in DB
    sec_map = await _get_sections_map(db)
    sec = sec_map.get(clean_sec)
    if not sec:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Section '{clean_sec}' is not present in the database. Please create the section first."
        )

    # Coordinator authorization check: section must be in assignedSections
    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_sections = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if clean_sec not in coord_sections:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You are not authorized to manage students in section '{clean_sec}'."
            )

    # Check Section active
    if sec.get("status") == "Inactive":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Section '{clean_sec}' is currently deactivated. Please assign student to an active section."
        )

    # Check duplicate roll number or email across students & non-student users
    dup = await db["students"].find_one({"$or": [{"rollNumber": clean_roll}, {"email": clean_email}]})
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student with roll number '{clean_roll}' or email '{clean_email}' already exists."
        )

    dup_user = await db["users"].find_one({"$or": [{"rollNumber": clean_roll}, {"email": clean_email}]})
    if dup_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An account with roll number '{clean_roll}' or email '{clean_email}' already exists."
        )

    initial_pwd = req.initialPassword or "Student123"
    hashed_pwd = await asyncio.to_thread(hash_password, initial_pwd)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    doc_id = f"stu-{int(datetime.now(timezone.utc).timestamp())}"

    doc = {
        "id": doc_id,
        "rollNumber": clean_roll,
        "name": req.name.strip(),
        "email": clean_email,
        "phoneNumber": (req.phoneNumber or "").strip(),
        "academicYear": req.academicYear.strip(),
        "section": clean_sec,
        "role": "student",
        "status": "Active",
        "password_hash": hashed_pwd,
        "createdAt": now_str
    }
    await db["students"].insert_one(dict(doc))

    # Also sync into users collection for authentication
    await db["users"].update_one(
        {"rollNumber": clean_roll},
        {"$set": doc},
        upsert=True
    )

    return StudentResponse(
        id=doc_id,
        rollNumber=clean_roll,
        name=doc["name"],
        email=clean_email,
        phoneNumber=doc["phoneNumber"],
        academicYear=doc["academicYear"],
        section=clean_sec,
        status="Active",
        createdAt=now_str
    )


@router.put("/{id}", response_model=StudentResponse)
async def update_student(id: str, req: StudentUpdate, current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()
    clean_roll = req.rollNumber.strip().upper()
    clean_email = req.email.strip().lower()
    clean_sec = req.section.strip().upper()

    stu = await db["students"].find_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]})
    if not stu:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    # Verify section exists in DB
    sec_map = await _get_sections_map(db)
    sec = sec_map.get(clean_sec)
    if not sec:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Section '{clean_sec}' is not present in the database. Please create the section first."
        )

    # Scope check for coordinators
    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_secs = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if str(stu.get("section", "")).strip().upper() not in coord_secs or clean_sec not in coord_secs:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized outside of assigned sections.")

    update_data = {
        "rollNumber": clean_roll,
        "name": req.name.strip(),
        "email": clean_email,
        "phoneNumber": (req.phoneNumber or "").strip(),
        "academicYear": req.academicYear.strip(),
        "section": clean_sec
    }

    await db["students"].update_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]}, {"$set": update_data})
    await db["users"].update_one({"$or": [{"id": id}, {"rollNumber": stu.get("rollNumber")}]}, {"$set": update_data})

    return StudentResponse(
        id=stu.get("id"),
        rollNumber=clean_roll,
        name=req.name.strip(),
        email=clean_email,
        phoneNumber=(req.phoneNumber or "").strip(),
        academicYear=req.academicYear.strip(),
        section=clean_sec,
        status=stu.get("status", "Active"),
        createdAt=stu.get("createdAt")
    )


@router.patch("/{id}/status", response_model=StatusResponse)
async def toggle_student_status(id: str, req: StudentStatusUpdate, current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()
    stu = await db["students"].find_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]})
    if not stu:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_secs = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if str(stu.get("section", "")).strip().upper() not in coord_secs:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized outside assigned sections.")

    new_status = req.status
    await db["students"].update_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]}, {"$set": {"status": new_status}})
    await db["users"].update_one({"$or": [{"id": id}, {"rollNumber": stu.get("rollNumber")}]}, {"$set": {"status": new_status}})

    return StatusResponse(success=True, status=new_status, message=f"Student account is now {new_status}.")


@router.post("/{id}/reset-password", response_model=MessageResponse)
async def reset_student_password(
    id: str,
    req: StudentPasswordReset,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Sets a student's password to the specified new password.
    Enforces section scope for coordinators; admins can reset any student.
    """
    if not req.newPassword or len(req.newPassword) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 6 characters long.",
        )
    if req.newPassword != req.confirmPassword:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New Password and Confirm Password do not match.",
        )

    db = get_database()
    or_clauses = [{"id": id}, {"_id": id}, {"rollNumber": id.upper()}, {"rollNumber": id}]
    if ObjectId.is_valid(id):
        or_clauses.insert(0, {"_id": ObjectId(id)})

    stu = await db["students"].find_one({"$or": or_clauses})
    if not stu:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_secs = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if str(stu.get("section", "")).strip().upper() not in coord_secs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unauthorized to reset password for students outside your assigned sections."
            )

    hashed_pwd = await asyncio.to_thread(hash_password, req.newPassword)
    now = datetime.now(timezone.utc)

    update_ops = {
        "$set": {
            "passwordHash": hashed_pwd,
            "password_hash": hashed_pwd,
            "sessionInvalidatedAt": now,
        },
        "$unset": {
            "hashedPassword": "",
            "password": "",
        },
    }

    await db["students"].update_one({"_id": stu["_id"]}, update_ops)
    await db["users"].update_many(
        {
            "role": "student",
            "$or": [
                {"id": stu.get("id")},
                {"rollNumber": stu.get("rollNumber")},
                {"email": stu.get("email")},
            ],
        },
        update_ops,
    )

    return MessageResponse(
        message=f"Password successfully updated for student {stu.get('rollNumber')}."
    )


@router.delete("/{id}", response_model=MessageResponse)
async def delete_student(id: str, current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()
    stu = await db["students"].find_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]})
    if not stu:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_secs = [str(s).strip().upper() for s in current_user.get("assignedSections", [])]
        if str(stu.get("section", "")).strip().upper() not in coord_secs:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized outside assigned sections.")

    roll = stu.get("rollNumber")
    await db["students"].delete_one({"$or": [{"id": id}, {"_id": id}, {"rollNumber": id}]})
    await db["users"].delete_one({"rollNumber": roll})
    await db["applications"].delete_many({"rollNumber": roll})

    return MessageResponse(message=f"Student '{stu.get('name')}' ({roll}) permanently deleted.")


@router.post("/bulk-delete", response_model=MessageResponse)
async def bulk_delete_students(
    req: StudentBulkDeleteRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Permanently deletes multiple students and their linked student user/application records.
    Enforces section scope atomically for coordinators before deleting any record.
    """
    clean_ids = [str(sid).strip() for sid in (req.studentIds or []) if str(sid).strip()]
    if not clean_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one student to delete.",
        )

    db = get_database()
    object_ids = [ObjectId(sid) for sid in clean_ids if ObjectId.is_valid(sid)]
    upper_ids = [sid.upper() for sid in clean_ids]

    or_clauses = [
        {"id": {"$in": clean_ids}},
        {"_id": {"$in": clean_ids}},
        {"rollNumber": {"$in": upper_ids}},
        {"rollNumber": {"$in": clean_ids}},
    ]
    if object_ids:
        or_clauses.append({"_id": {"$in": object_ids}})

    matched_students = await db["students"].find({"$or": or_clauses}).to_list(None)
    if not matched_students:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching students found to delete.",
        )

    user_role = (current_user.get("role") or "").lower()
    if user_role in ["coordinator", "mentor"]:
        coord_secs = {str(s).strip().upper() for s in current_user.get("assignedSections", [])}
        unauthorized = [
            s for s in matched_students
            if str(s.get("section", "")).strip().upper() not in coord_secs
        ]
        if unauthorized:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unauthorized to delete students outside your assigned sections.",
            )

    matched_object_ids = [s["_id"] for s in matched_students if "_id" in s]
    matched_ids = [str(s.get("id") or s.get("_id")) for s in matched_students]
    matched_rolls = [str(s.get("rollNumber", "")).strip() for s in matched_students if s.get("rollNumber")]
    matched_emails = [str(s.get("email", "")).strip().lower() for s in matched_students if s.get("email")]

    await db["students"].delete_many({"_id": {"$in": matched_object_ids}})

    user_or = []
    if matched_ids:
        user_or.append({"id": {"$in": matched_ids}})
    if matched_rolls:
        user_or.append({"rollNumber": {"$in": matched_rolls}})
    if matched_emails:
        user_or.append({"email": {"$in": matched_emails}})
    if user_or:
        await db["users"].delete_many({"role": "student", "$or": user_or})

    app_or = []
    if matched_ids:
        app_or.append({"studentId": {"$in": matched_ids}})
    if matched_rolls:
        app_or.append({"rollNumber": {"$in": matched_rolls}})
    if app_or:
        await db["applications"].delete_many({"$or": app_or})

    deleted_count = len(matched_students)
    return MessageResponse(
        message=f"Successfully deleted {deleted_count} student{'s' if deleted_count != 1 else ''}."
    )


@router.get("/{id}/applications")
async def get_student_applications(id: str, current_user: dict = Depends(get_current_user)):
    db = get_database()
    stu = await db["students"].find_one({"$or": [{"id": id}, {"rollNumber": normalize_roll(id)}, {"rollNumber": id}]})
    stu_roll = normalize_roll(stu.get("rollNumber")) if stu else normalize_roll(id)
    team = await resolve_student_team(db, stu_roll, id)
    if team:
        member_rolls = [normalize_roll(r) for r in (team.get("memberRolls") or []) if normalize_roll(r)]
        app_query = {
            "$or": [
                {"teamId": team["teamId"]},
                {"studentId": id},
                {"rollNumber": {"$in": member_rolls}},
            ]
        }
    else:
        app_query = {"$or": [{"studentId": id}, {"rollNumber": id}, {"rollNumber": stu_roll}]}

    apps = await db["applications"].find(app_query).to_list(100)
    seen_confs = set()
    results = []
    for a in apps:
        cid = str(a.get("conferenceId", ""))
        if cid in seen_confs:
            continue
        seen_confs.add(cid)
        a["id"] = str(a.get("id") or a.get("_id"))
        a.pop("_id", None)
        if team:
            a["teamId"] = team["teamId"]
            a["teamName"] = team.get("teamName")
        results.append(a)
    return results


@router.post("/import-bulk", response_model=MessageResponse)
async def bulk_import_students(payload: dict, current_user: dict = Depends(require_coordinator_or_admin)):
    db = get_database()
    rows = payload.get("students", [])
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No student rows provided in the uploaded file."
        )

    # 1. Pre-fetch valid sections from DB
    sec_map = await _get_sections_map(db)
    user_role = (current_user.get("role") or "").lower()
    coord_sections = {str(s).strip().upper() for s in current_user.get("assignedSections", [])}

    # 2. Strictly validate ALL rows BEFORE adding ANY student to the database
    missing_sections = set()
    unauthorized_sections = set()
    empty_section_rows = []

    parsed_rows = []
    for idx, row in enumerate(rows, start=1):
        roll = str(row.get("rollNumber", "")).strip().upper()
        email = str(row.get("email", "")).strip().lower()
        name = str(row.get("name") or row.get("studentName") or "").strip()
        section = str(row.get("section", "")).strip().upper()
        phone = str(row.get("phoneNumber", "")).strip()
        acad_year = str(row.get("academicYear", "2025-2026")).strip()
        pwd = str(row.get("initialPassword") or "Student123")

        if not roll or not email:
            continue

        if not section:
            empty_section_rows.append(idx)
            continue

        if section not in sec_map:
            missing_sections.add(section)
            continue

        if user_role in ["coordinator", "mentor"] and section not in coord_sections:
            unauthorized_sections.add(section)
            continue

        parsed_rows.append({
            "roll": roll,
            "email": email,
            "name": name,
            "section": section,
            "phone": phone,
            "acad_year": acad_year,
            "pwd": pwd,
        })

    if empty_section_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Import rejected: One or more rows are missing a Section value. No students were added."
        )

    if missing_sections:
        missing_str = ", ".join(sorted(missing_sections))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Import rejected: Section(s) '{missing_str}' are not present in the database. Please create the section(s) first. No students were added."
        )

    if unauthorized_sections:
        unauth_str = ", ".join(sorted(unauthorized_sections))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Import rejected: You are not authorized to add students to section(s) '{unauth_str}'. No students were added."
        )

    # 3. Batch check existing students & users to avoid sequential DB queries
    existing_students = await db["students"].find({}, {"rollNumber": 1, "email": 1}).to_list(None)
    existing_users = await db["users"].find({}, {"rollNumber": 1, "email": 1}).to_list(None)

    seen_rolls = {str(s.get("rollNumber", "")).strip().upper() for s in existing_students if s.get("rollNumber")}
    seen_rolls.update(str(u.get("rollNumber", "")).strip().upper() for u in existing_users if u.get("rollNumber"))

    seen_emails = {str(s.get("email", "")).strip().lower() for s in existing_students if s.get("email")}
    seen_emails.update(str(u.get("email", "")).strip().lower() for u in existing_users if u.get("email"))

    to_insert_rows = []
    for item in parsed_rows:
        if item["roll"] in seen_rolls or item["email"] in seen_emails:
            continue
        seen_rolls.add(item["roll"])
        seen_emails.add(item["email"])
        to_insert_rows.append(item)

    if not to_insert_rows:
        return MessageResponse(message=f"0 new students imported (all {len(parsed_rows)} valid rows already exist).")

    # 4. Concurrent password hashing to eliminate timeout on large batches
    hashed_passwords = await _hash_passwords_concurrently([item["pwd"] for item in to_insert_rows])

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ts = int(datetime.now(timezone.utc).timestamp())

    student_docs = []
    user_docs = []
    for idx, (item, hashed_pwd) in enumerate(zip(to_insert_rows, hashed_passwords)):
        doc_id = f"stu-{ts}-{idx}"
        doc = {
            "id": doc_id,
            "rollNumber": item["roll"],
            "name": item["name"],
            "email": item["email"],
            "phoneNumber": item["phone"],
            "academicYear": item["acad_year"],
            "section": item["section"],
            "role": "student",
            "status": "Active",
            "password_hash": hashed_pwd,
            "createdAt": now_str,
        }
        student_docs.append(doc)
        user_docs.append(dict(doc))

    # 5. Bulk insert in single batch per collection
    await db["students"].insert_many(student_docs)
    await db["users"].insert_many(user_docs)

    return MessageResponse(message=f"Successfully imported {len(student_docs)} students out of {len(rows)} submitted.")
