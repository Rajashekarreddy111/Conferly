from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core.security import decode_access_token
from app.database.connection import get_database

security_bearer = HTTPBearer(auto_error=False)


_AUTH_PROJECTION = {
    "password": 0,
    "password_hash": 0,
    "passwordHash": 0,
    "hashedPassword": 0,
}


async def _find_in_collection(collection, user_id: str, extra_filter: dict = None):
    from bson import ObjectId

    col_name = getattr(collection, "name", "")
    or_clauses = [{"_id": user_id}, {"id": user_id}, {"email": user_id}]
    if col_name == "students":
        or_clauses.append({"rollNumber": user_id})
    elif col_name == "users":
        or_clauses.extend([{"username": user_id}, {"rollNumber": user_id}])

    if ObjectId.is_valid(user_id):
        or_clauses.insert(0, {"_id": ObjectId(user_id)})

    query = {"$or": or_clauses}
    if extra_filter:
        query = {"$and": [extra_filter, query]}
    return await collection.find_one(query, _AUTH_PROJECTION)


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security_bearer)) -> dict:
    """
    Validates JWT token, retrieves the active user from MongoDB scoped strictly by token role,
    and enforces server-side account & section deactivation rules.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired or invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("uid") or payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims.")

    token_role = (payload.get("role") or "").lower()
    if token_role == "mentor":
        token_role = "coordinator"

    db = get_database()
    user = None

    if token_role == "admin":
        user = await _find_in_collection(db["users"], user_id, {"role": "admin"})
    elif token_role == "coordinator":
        user = await _find_in_collection(db["coordinators"], user_id)
        if not user:
            user = await _find_in_collection(db["users"], user_id, {"role": {"$in": ["coordinator", "mentor"]}})
        if user:
            user["role"] = "coordinator"
    elif token_role == "student":
        user = await _find_in_collection(db["students"], user_id)
        if not user:
            user = await _find_in_collection(db["users"], user_id, {"role": "student"})
        if user:
            user["role"] = "student"
    else:
        # Fallback for tokens without explicit role claim
        user = await _find_in_collection(db["users"], user_id)
        if not user:
            user = await _find_in_collection(db["students"], user_id)
            if user:
                user["role"] = "student"
            else:
                user = await _find_in_collection(db["coordinators"], user_id)
                if user:
                    user["role"] = "coordinator"

    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")

    # Session Invalidation check (e.g. after password change)
    if user.get("sessionInvalidatedAt") and payload.get("iat"):
        inv = user["sessionInvalidatedAt"]
        try:
            inv_ts = inv.timestamp() if hasattr(inv, "timestamp") else 0
            if payload["iat"] < int(inv_ts):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session invalidated due to recent password change. Please sign in again.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
        except HTTPException:
            raise
        except Exception:
            pass

    if user.get("status") == "Inactive":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is currently inactive. Please contact administration."
        )

    # Server-Side Section Deactivation Enforcement for Students
    if user.get("role") == "student" and user.get("section"):
        section_doc = await db["sections"].find_one(
            {"sectionName": user["section"]},
            {"status": 1, "_id": 0},
        )
        if section_doc and section_doc.get("status") == "Inactive":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Your class section ({user['section']}) is currently deactivated by administration."
            )

    return user


async def get_current_user_optional(credentials: HTTPAuthorizationCredentials = Depends(security_bearer)) -> dict:
    """
    Attempts to retrieve current user from token, returns None if credentials missing or invalid.
    """
    if not credentials:
        return None
    try:
        return await get_current_user(credentials)
    except HTTPException:
        return None


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required for this operation."
        )
    return user


async def require_coordinator_or_admin(user: dict = Depends(get_current_user)) -> dict:
    role = (user.get("role") or "").lower()
    if role not in ["admin", "coordinator", "mentor"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Faculty coordinator or administrative privileges required."
        )
    return user
