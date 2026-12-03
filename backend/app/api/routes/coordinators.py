import asyncio
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from typing import List
from datetime import datetime, timezone
from app.database.connection import get_database
from app.core.dependencies import require_admin, get_current_user
from app.core.security import hash_password
from app.schemas.coordinators import (
    CoordinatorCreate,
    CoordinatorUpdate,
    CoordinatorResponse,
    CoordinatorStatusUpdate,
    CoordinatorPasswordReset,
)
from app.schemas.common import MessageResponse, StatusResponse

router = APIRouter(prefix="/coordinators", tags=["Faculty Coordinators"])


async def _get_valid_sections(db) -> set:
    """Returns uppercase set of all section names present in the database."""
    sections = await db["sections"].find({}, {"sectionName": 1}).to_list(1000)
    return {str(s.get("sectionName", "")).strip().upper() for s in sections if s.get("sectionName")}


def _normalize_sections(raw_sections) -> List[str]:
    if isinstance(raw_sections, str):
        raw_list = raw_sections.split(",")
    elif isinstance(raw_sections, list):
        raw_list = raw_sections
    else:
        raw_list = []
    return [str(s).strip().upper() for s in raw_list if str(s).strip()]


async def _hash_passwords_concurrently(passwords: List[str]) -> List[str]:
    sem = asyncio.Semaphore(8)

    async def _hash_one(pwd: str) -> str:
        async with sem:
            return await asyncio.to_thread(hash_password, pwd)

    return await asyncio.gather(*[_hash_one(p) for p in passwords])


@router.get("", response_model=List[CoordinatorResponse])
async def list_coordinators(current_user: dict = Depends(get_current_user)):
    db = get_database()
    coords = await db["coordinators"].find(
        {},
        {
            "password": 0,
            "password_hash": 0,
            "passwordHash": 0,
            "hashedPassword": 0,
        },
    ).sort("name", 1).to_list(500)
    result = []
    for c in coords:
        result.append(
            CoordinatorResponse(
                id=str(c.get("id") or c.get("_id")),
                name=c.get("name", ""),
                email=c.get("email", ""),
                phoneNumber=c.get("phoneNumber", ""),
                role="coordinator",
                assignedSections=c.get("assignedSections", []),
                status=c.get("status", "Active"),
                createdAt=c.get("createdAt")
            )
        )
    return result


@router.post("", response_model=CoordinatorResponse, status_code=status.HTTP_201_CREATED)
async def create_coordinator(req: CoordinatorCreate, current_user: dict = Depends(require_admin)):
    db = get_database()
    clean_email = req.email.strip().lower()

    existing_coord = await db["coordinators"].find_one({"email": clean_email})
    existing_non_admin_user = await db["users"].find_one({"email": clean_email, "role": {"$ne": "admin"}})
    if existing_coord or existing_non_admin_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A coordinator or non-admin account with email '{clean_email}' already exists."
        )

    sections = _normalize_sections(req.assignedSections)
    if not sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one valid section must be assigned to the coordinator."
        )

    valid_sections = await _get_valid_sections(db)
    missing_sections = [s for s in sections if s not in valid_sections]
    if missing_sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Section(s) {', '.join(missing_sections)} are not present in the database. Please create them first."
        )

    initial_pwd = req.initialPassword or "CoordPass123"
    hashed_pwd = await asyncio.to_thread(hash_password, initial_pwd)

    doc_id = f"coord-{int(datetime.now(timezone.utc).timestamp())}"
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    doc = {
        "id": doc_id,
        "name": req.name.strip(),
        "email": clean_email,
        "phoneNumber": (req.phoneNumber or "").strip(),
        "role": "coordinator",
        "assignedSections": sections,
        "status": "Active",
        "password_hash": hashed_pwd,
        "createdAt": now_str
    }
    await db["coordinators"].insert_one(dict(doc))

    # Sync into users collection ONLY if an admin does not already hold this email
    existing_admin = await db["users"].find_one({"email": clean_email, "role": "admin"})
    if not existing_admin:
        await db["users"].update_one(
            {"email": clean_email, "role": {"$ne": "admin"}},
            {"$set": {
                "id": doc_id,
                "name": req.name.strip(),
                "email": clean_email,
                "phoneNumber": (req.phoneNumber or "").strip(),
                "role": "coordinator",
                "assignedSections": sections,
                "status": "Active",
                "password_hash": hashed_pwd
            }},
            upsert=True
        )

    return CoordinatorResponse(
        id=doc_id,
        name=doc["name"],
        email=clean_email,
        phoneNumber=doc["phoneNumber"],
        role="coordinator",
        assignedSections=sections,
        status="Active",
        createdAt=now_str
    )


@router.put("/{id}", response_model=CoordinatorResponse)
async def update_coordinator(id: str, req: CoordinatorUpdate, current_user: dict = Depends(require_admin)):
    db = get_database()
    clean_email = req.email.strip().lower()

    coord = await db["coordinators"].find_one({"$or": [{"id": id}, {"_id": id}]})
    if not coord:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Coordinator not found.")

    # Check duplicate email
    dup = await db["coordinators"].find_one({"email": clean_email, "id": {"$ne": coord.get("id")}})
    if dup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another coordinator with this email already exists.")

    sections = _normalize_sections(req.assignedSections)
    if not sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one valid section must be assigned to the coordinator."
        )

    valid_sections = await _get_valid_sections(db)
    missing_sections = [s for s in sections if s not in valid_sections]
    if missing_sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Section(s) {', '.join(missing_sections)} are not present in the database. Please create them first."
        )

    update_data = {
        "name": req.name.strip(),
        "email": clean_email,
        "phoneNumber": (req.phoneNumber or "").strip(),
        "assignedSections": sections
    }

    await db["coordinators"].update_one({"$or": [{"id": id}, {"_id": id}]}, {"$set": update_data})
    await db["users"].update_one(
        {"role": {"$in": ["coordinator", "mentor"]}, "$or": [{"id": id}, {"email": coord.get("email")}]},
        {"$set": update_data}
    )

    return CoordinatorResponse(
        id=coord.get("id"),
        name=req.name.strip(),
        email=clean_email,
        phoneNumber=(req.phoneNumber or "").strip(),
        role="coordinator",
        assignedSections=sections,
        status=coord.get("status", "Active"),
        createdAt=coord.get("createdAt")
    )


@router.patch("/{id}/status", response_model=StatusResponse)
async def toggle_coordinator_status(id: str, req: CoordinatorStatusUpdate, current_user: dict = Depends(require_admin)):
    db = get_database()
    coord = await db["coordinators"].find_one({"$or": [{"id": id}, {"_id": id}]})
    if not coord:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Coordinator not found.")

    new_status = req.status
    await db["coordinators"].update_one({"$or": [{"id": id}, {"_id": id}]}, {"$set": {"status": new_status}})
    await db["users"].update_one(
        {"role": {"$in": ["coordinator", "mentor"]}, "$or": [{"id": id}, {"email": coord.get("email")}]},
        {"$set": {"status": new_status}}
    )

    return StatusResponse(success=True, status=new_status, message=f"Coordinator account is now {new_status}.")


@router.post("/{id}/reset-password", response_model=MessageResponse)
async def reset_coordinator_password(
    id: str,
    req: CoordinatorPasswordReset,
    current_user: dict = Depends(require_admin),
):
    """
    Sets a coordinator's password to the admin-specified password.
    Restricted to Admin role; never modifies an Admin record sharing the same email.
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
    or_clauses = [{"id": id}, {"_id": id}]
    if ObjectId.is_valid(id):
        or_clauses.insert(0, {"_id": ObjectId(id)})

    coord = await db["coordinators"].find_one({"$or": or_clauses})
    if not coord:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Coordinator not found.")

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

    await db["coordinators"].update_one({"_id": coord["_id"]}, update_ops)
    await db["users"].update_many(
        {
            "role": {"$in": ["coordinator", "mentor"]},
            "$or": [{"id": coord.get("id")}, {"email": coord.get("email")}],
        },
        update_ops,
    )

    return MessageResponse(
        message=f"Password successfully updated for coordinator '{coord.get('name')}'."
    )


@router.delete("/{id}", response_model=MessageResponse)
async def delete_coordinator(id: str, current_user: dict = Depends(require_admin)):
    db = get_database()
    coord = await db["coordinators"].find_one({"$or": [{"id": id}, {"_id": id}]})
    if not coord:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Coordinator not found.")

    await db["coordinators"].delete_one({"$or": [{"id": id}, {"_id": id}]})
    await db["users"].delete_one({
        "role": {"$in": ["coordinator", "mentor"]},
        "$or": [{"id": id}, {"email": coord.get("email")}]
    })

    return MessageResponse(message=f"Coordinator '{coord.get('name')}' permanently deleted. Associated sections and students were preserved.")


@router.post("/import-bulk", response_model=MessageResponse)
async def bulk_import_coordinators(payload: dict, current_user: dict = Depends(require_admin)):
    db = get_database()
    rows = payload.get("coordinators", [])
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No coordinator rows provided in the uploaded file."
        )

    # 1. Pre-fetch valid sections from DB
    valid_sections = await _get_valid_sections(db)
    missing_sections = set()
    empty_section_rows = []
    parsed_rows = []

    for idx, row in enumerate(rows, start=1):
        email = str(row.get("email", "")).strip().lower()
        if not email or "@" not in email:
            continue

        sections = _normalize_sections(row.get("assignedSections", []))
        if not sections:
            empty_section_rows.append(idx)
            continue

        row_missing = [s for s in sections if s not in valid_sections]
        if row_missing:
            missing_sections.update(row_missing)
            continue

        parsed_rows.append({
            "email": email,
            "name": str(row.get("name", "")).strip(),
            "phone": str(row.get("phoneNumber", "")).strip(),
            "sections": sections,
            "pwd": str(row.get("initialPassword") or "Coord123"),
        })

    if empty_section_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Import rejected: One or more coordinator rows have no assigned sections. No coordinators were added."
        )

    if missing_sections:
        missing_str = ", ".join(sorted(missing_sections))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Import rejected: Section(s) '{missing_str}' are not present in the database. Please create the section(s) first. No coordinators were added."
        )

    # 2. Batch check existing coordinators and non-admin users
    existing_coords = await db["coordinators"].find({}, {"email": 1}).to_list(None)
    existing_users = await db["users"].find({}, {"email": 1, "role": 1}).to_list(None)
    seen_emails = {str(c.get("email", "")).strip().lower() for c in existing_coords if c.get("email")}
    seen_emails.update(
        str(u.get("email", "")).strip().lower()
        for u in existing_users
        if u.get("email") and str(u.get("role", "")).lower() != "admin"
    )
    admin_emails = {
        str(u.get("email", "")).strip().lower()
        for u in existing_users
        if u.get("email") and str(u.get("role", "")).lower() == "admin"
    }

    to_insert_rows = []
    for item in parsed_rows:
        if item["email"] in seen_emails:
            continue
        seen_emails.add(item["email"])
        to_insert_rows.append(item)

    if not to_insert_rows:
        return MessageResponse(message=f"0 new coordinators imported (all {len(parsed_rows)} valid rows already exist).")

    hashed_passwords = await _hash_passwords_concurrently([item["pwd"] for item in to_insert_rows])
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ts = int(datetime.now(timezone.utc).timestamp())

    coord_docs = []
    user_docs = []
    for idx, (item, hashed_pwd) in enumerate(zip(to_insert_rows, hashed_passwords)):
        doc_id = f"coord-{ts}-{idx}"
        doc = {
            "id": doc_id,
            "name": item["name"],
            "email": item["email"],
            "phoneNumber": item["phone"],
            "role": "coordinator",
            "assignedSections": item["sections"],
            "status": "Active",
            "password_hash": hashed_pwd,
            "createdAt": now_str,
        }
        coord_docs.append(doc)
        if item["email"] not in admin_emails:
            user_docs.append(dict(doc))

    await db["coordinators"].insert_many(coord_docs)
    if user_docs:
        await db["users"].insert_many(user_docs)

    return MessageResponse(message=f"Successfully imported {len(coord_docs)} coordinators out of {len(rows)} submitted.")
