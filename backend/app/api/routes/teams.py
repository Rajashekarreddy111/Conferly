import uuid
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.database.connection import get_database, run_in_transaction
from app.core.dependencies import get_current_user, require_coordinator_or_admin
from app.schemas.common import MessageResponse
from app.schemas.teams import (
    TeamImportRequest,
    TeamUpdateRequest,
    TeamTrackingUpdateRequest,
    TeamSelectConferenceRequest,
    TeamExcelExportRequest,
)
from app.services.team_service import (
    normalize_team_name,
    format_team_name,
    normalize_roll,
    resolve_student_team,
    sync_team_tracking_snapshot,
    build_team_detail_payload,
    format_tracking_doc,
)
from app.services.excel_export_service import generate_team_student_excel_bytes

router = APIRouter(prefix="/teams", tags=["Team Management"])
logger = logging.getLogger("conferly.teams.routes")


def _check_coordinator_section_scope(current_user: dict, sections: List[str]):
    role = (current_user.get("role") or "").lower()
    if role not in ("coordinator", "mentor"):
        return
    allowed = {str(s).strip().upper() for s in (current_user.get("assignedSections") or [])}
    team_secs = {str(s).strip().upper() for s in (sections or []) if str(s).strip()}
    if team_secs and allowed and not (team_secs & allowed):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unauthorized to manage or view teams outside your assigned sections.",
        )


async def _analyze_team_import(
    db,
    raw_teams: List[Any],
    current_user: dict,
    resolutions: Optional[List[Any]] = None,
    exclude_team_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validates team rows, checks roll uniqueness, enforces coordinator permissions,
    and detects existing base paper / conference application conflicts before any DB write.
    """
    errors: List[str] = []
    conflicts: List[Dict[str, Any]] = []
    parsed_teams: List[Dict[str, Any]] = []

    seen_team_names: Dict[str, int] = {}
    seen_roll_to_team: Dict[str, str] = {}
    all_rolls: List[str] = []

    for idx, item in enumerate(raw_teams or [], start=1):
        raw_name = getattr(item, "teamName", None) if not isinstance(item, dict) else item.get("teamName")
        raw_serial = getattr(item, "serialNumber", None) if not isinstance(item, dict) else item.get("serialNumber")
        raw_rolls = getattr(item, "rollNumbers", None) if not isinstance(item, dict) else item.get("rollNumbers")

        team_name = format_team_name(raw_name)
        norm_name = normalize_team_name(team_name)
        serial_str = str(raw_serial).strip() if raw_serial is not None and str(raw_serial).strip() else str(idx)

        if not team_name:
            errors.append(f"Row {idx}: Team Name cannot be empty.")
            continue

        if norm_name in seen_team_names:
            errors.append(f"Duplicate Team Name '{team_name}' appears multiple times in the uploaded file.")
            continue
        seen_team_names[norm_name] = idx

        clean_rolls: List[str] = []
        seen_in_team = set()
        for r in (raw_rolls or []):
            nr = normalize_roll(r)
            if not nr:
                continue
            if nr in seen_in_team:
                continue
            if nr in seen_roll_to_team:
                errors.append(
                    f"Roll Number '{nr}' is assigned to multiple teams ('{seen_roll_to_team[nr]}' and '{team_name}')."
                )
                continue
            seen_in_team.add(nr)
            seen_roll_to_team[nr] = team_name
            clean_rolls.append(nr)
            all_rolls.append(nr)

        if not clean_rolls:
            errors.append(f"Team '{team_name}' (Serial {serial_str}) must contain at least one valid Roll Number.")
            continue

        parsed_teams.append({
            "serialNumber": serial_str,
            "teamName": team_name,
            "normalizedTeamName": norm_name,
            "memberRolls": clean_rolls,
        })

    if not parsed_teams and not errors:
        errors.append("No valid team rows found in the import payload.")

    # Pre-fetch registered students, existing teams, existing base_papers, and existing applications in parallel
    unique_rolls = list(dict.fromkeys(all_rolls))
    norm_names = [t["normalizedTeamName"] for t in parsed_teams]

    student_docs, existing_teams_by_name, existing_papers_by_roll, existing_apps_by_roll = await asyncio.gather(
        db["students"].find(
            {"rollNumber": {"$in": unique_rolls}},
            {"_id": 1, "id": 1, "rollNumber": 1, "name": 1, "studentName": 1, "section": 1, "academicYear": 1, "status": 1},
        ).to_list(None) if unique_rolls else asyncio.sleep(0, result=[]),
        db["teams"].find({"normalizedTeamName": {"$in": norm_names}}).to_list(None) if norm_names else asyncio.sleep(0, result=[]),
        db["base_papers"].find({"rollNumber": {"$in": unique_rolls}}).to_list(None) if unique_rolls else asyncio.sleep(0, result=[]),
        db["applications"].find({"rollNumber": {"$in": unique_rolls}}).to_list(None) if unique_rolls else asyncio.sleep(0, result=[]),
    )

    students_map = {normalize_roll(s.get("rollNumber")): s for s in student_docs}
    existing_team_map = {t["normalizedTeamName"]: t for t in existing_teams_by_name}

    user_role = (current_user.get("role") or "").lower()
    coord_sections = {str(s).strip().upper() for s in (current_user.get("assignedSections") or [])}

    # Check if single-team edit assigns a roll number that already belongs to ANOTHER active team not being overwritten
    if exclude_team_id:
        conflict_members = await db["team_members"].find(
            {"rollNumber": {"$in": unique_rolls}, "teamId": {"$ne": exclude_team_id}}
        ).to_list(None)
        if conflict_members:
            teams_lookup = {
                t["teamId"]: t["teamName"]
                for t in await db["teams"].find(
                    {"teamId": {"$in": list({m["teamId"] for m in conflict_members})}},
                    {"teamId": 1, "teamName": 1},
                ).to_list(None)
            }
            for cm in conflict_members:
                other_name = teams_lookup.get(cm["teamId"], cm["teamId"])
                errors.append(f"Roll Number '{cm['rollNumber']}' already belongs to team '{other_name}'.")

    # Fetch extra papers/apps already attached to existing teamIds if updating an existing team
    existing_team_ids = [t["teamId"] for t in existing_teams_by_name]
    if exclude_team_id and exclude_team_id not in existing_team_ids:
        existing_team_ids.append(exclude_team_id)

    team_papers_docs, team_apps_docs = await asyncio.gather(
        db["base_papers"].find({"teamId": {"$in": existing_team_ids}}).to_list(None) if existing_team_ids else asyncio.sleep(0, result=[]),
        db["applications"].find({"teamId": {"$in": existing_team_ids}}).to_list(None) if existing_team_ids else asyncio.sleep(0, result=[]),
    )

    # Index resolutions by normalized teamName
    res_map: Dict[str, Any] = {}
    for res_item in (resolutions or []):
        r_name = getattr(res_item, "teamName", None) if not isinstance(res_item, dict) else res_item.get("teamName")
        if r_name:
            res_map[normalize_team_name(r_name)] = res_item

    # Index papers and apps cleanly
    all_candidate_papers: Dict[str, dict] = {}
    for p in existing_papers_by_roll + team_papers_docs:
        pid = str(p.get("paperId") or p.get("_id"))
        all_candidate_papers[pid] = p

    all_candidate_apps: Dict[str, dict] = {}
    for a in existing_apps_by_roll + team_apps_docs:
        aid = str(a.get("_id") or a.get("id"))
        all_candidate_apps[aid] = a

    # Fetch conference titles for friendly conflict UI
    conf_ids = list({str(a.get("conferenceId")) for a in all_candidate_apps.values() if a.get("conferenceId")})
    conf_map: Dict[str, dict] = {}
    if conf_ids:
        obj_ids = [ObjectId(cid) for cid in conf_ids if ObjectId.is_valid(cid)]
        c_or = [{"id": {"$in": conf_ids}}]
        if obj_ids:
            c_or.append({"_id": {"$in": obj_ids}})
        for c in await db["conferences"].find({"$or": c_or}, {"shortName": 1, "fullName": 1, "id": 1}).to_list(None):
            conf_map[str(c.get("_id") or c.get("id"))] = c
            if c.get("id"):
                conf_map[str(c["id"])] = c

    prepared_teams: List[Dict[str, Any]] = []
    for t in parsed_teams:
        rolls = t["memberRolls"]
        matched_students = [students_map[r] for r in rolls if r in students_map]
        sections = sorted({str(s.get("section", "")).strip().upper() for s in matched_students if s.get("section")})
        years = sorted({str(s.get("academicYear", "")).strip() for s in matched_students if s.get("academicYear")}, reverse=True)

        if user_role in ("coordinator", "mentor") and sections and coord_sections:
            out_of_scope = [sec for sec in sections if sec not in coord_sections]
            if out_of_scope:
                errors.append(
                    f"Team '{t['teamName']}' includes students from unauthorized section(s): {', '.join(out_of_scope)}."
                )

        existing_team = existing_team_map.get(t["normalizedTeamName"])
        target_team_id = exclude_team_id or (existing_team["teamId"] if existing_team else f"TEAM-{uuid.uuid4().hex[:6].upper()}")

        # Find all existing base papers linked to memberRolls or target_team_id
        member_roll_set = set(rolls)
        team_papers = [
            p for p in all_candidate_papers.values()
            if normalize_roll(p.get("rollNumber")) in member_roll_set or p.get("teamId") == target_team_id
        ]
        # Deduplicate by paperId / normalizedTitle
        unique_papers_by_id = {}
        for p in team_papers:
            unique_papers_by_id[str(p.get("paperId") or p.get("_id"))] = p
        distinct_papers = list(unique_papers_by_id.values())

        team_resolution = res_map.get(t["normalizedTeamName"])
        chosen_paper_id = None
        if team_resolution is not None:
            chosen_paper_id = (
                getattr(team_resolution, "chosenPaperId", None)
                if not isinstance(team_resolution, dict)
                else team_resolution.get("chosenPaperId")
            )

        selected_paper = None
        superseded_papers: List[dict] = []
        if len(distinct_papers) == 1:
            selected_paper = distinct_papers[0]
        elif len(distinct_papers) > 1:
            if chosen_paper_id and any(str(p.get("paperId")) == chosen_paper_id for p in distinct_papers):
                for p in distinct_papers:
                    if str(p.get("paperId")) == chosen_paper_id:
                        selected_paper = p
                    else:
                        superseded_papers.append(p)
            else:
                conflicts.append({
                    "type": "base_paper",
                    "teamName": t["teamName"],
                    "message": (
                        f"Team '{t['teamName']}' has {len(distinct_papers)} different existing Base Paper submissions "
                        f"across its members. Choose which submission to keep for the team."
                    ),
                    "options": [
                        {
                            "paperId": p.get("paperId", ""),
                            "title": p.get("title", ""),
                            "rollNumber": p.get("rollNumber", ""),
                            "studentName": p.get("studentName", ""),
                            "pdfUrl": p.get("pdfUrl"),
                            "pdfFileName": p.get("pdfFileName"),
                        }
                        for p in distinct_papers
                    ],
                })

        # Find all existing conference applications linked to memberRolls or target_team_id
        team_apps = [
            a for a in all_candidate_apps.values()
            if normalize_roll(a.get("rollNumber")) in member_roll_set or a.get("teamId") == target_team_id
        ]
        apps_by_conf: Dict[str, List[dict]] = {}
        for a in team_apps:
            cid = str(a.get("conferenceId", ""))
            apps_by_conf.setdefault(cid, []).append(a)

        chosen_conf_apps = {}
        if team_resolution is not None:
            chosen_conf_apps = (
                getattr(team_resolution, "chosenConferenceApps", None)
                if not isinstance(team_resolution, dict)
                else team_resolution.get("chosenConferenceApps")
            ) or {}

        kept_apps: List[dict] = []
        superseded_apps: List[dict] = []
        for cid, conf_app_list in apps_by_conf.items():
            if len(conf_app_list) == 1:
                kept_apps.append(conf_app_list[0])
            else:
                chosen_app_key = chosen_conf_apps.get(cid)
                matched = None
                if chosen_app_key:
                    for ca in conf_app_list:
                        if str(ca.get("_id") or ca.get("id")) == chosen_app_key or normalize_roll(ca.get("rollNumber")) == normalize_roll(chosen_app_key):
                            matched = ca
                            break
                if matched:
                    kept_apps.append(matched)
                    superseded_apps.extend([ca for ca in conf_app_list if ca is not matched])
                else:
                    c_meta = conf_map.get(cid, {})
                    conflicts.append({
                        "type": "application",
                        "teamName": t["teamName"],
                        "conferenceId": cid,
                        "conferenceName": c_meta.get("shortName") or cid,
                        "message": (
                            f"Team '{t['teamName']}' has {len(conf_app_list)} different submissions for conference "
                            f"'{c_meta.get('shortName') or cid}'. Select which proof receipt to keep."
                        ),
                        "options": [
                            {
                                "id": str(ca.get("_id") or ca.get("id")),
                                "rollNumber": ca.get("rollNumber", ""),
                                "studentName": ca.get("studentName", ""),
                                "appliedAt": ca.get("appliedAt", ""),
                                "screenshotProof": ca.get("screenshotProof", ""),
                                "proofFileName": ca.get("proofFileName", ""),
                            }
                            for ca in conf_app_list
                        ],
                    })

        members_preview = []
        for r in rolls:
            s = students_map.get(r)
            members_preview.append({
                "rollNumber": r,
                "name": (s.get("name") or s.get("studentName") or "").strip() if s else "Not Registered Yet",
                "section": s.get("section", "") if s else "",
                "academicYear": s.get("academicYear", "") if s else "",
                "registered": bool(s),
            })

        prepared_teams.append({
            "teamId": target_team_id,
            "isUpdate": bool(existing_team),
            "serialNumber": t["serialNumber"],
            "teamName": t["teamName"],
            "normalizedTeamName": t["normalizedTeamName"],
            "memberRolls": rolls,
            "members": members_preview,
            "section": sections[0] if sections else "",
            "sections": sections,
            "academicYear": years[0] if years else "",
            "selectedPaper": selected_paper,
            "supersededPapers": superseded_papers,
            "keptApps": kept_apps,
            "supersededApps": superseded_apps,
            "existingPaperTitle": selected_paper.get("title") if selected_paper else None,
            "existingApplicationsCount": len(kept_apps),
        })

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "conflicts": conflicts,
        "preparedTeams": prepared_teams,
        "allRolls": unique_rolls,
        "studentsMap": students_map,
    }


async def _commit_prepared_teams(db, analysis: Dict[str, Any], current_user: dict, session=None) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    prepared_teams = analysis["preparedTeams"]
    students_map = analysis["studentsMap"]
    all_rolls = analysis["allRolls"]

    target_team_ids = [t["teamId"] for t in prepared_teams]
    actor_name = current_user.get("name") or current_user.get("email") or "Admin"
    actor_role = (current_user.get("role") or "admin").lower()

    # Clear old memberships for affected teamIds and reassigned rollNumbers cleanly inside transaction
    if target_team_ids or all_rolls:
        del_clauses = []
        if target_team_ids:
            del_clauses.append({"teamId": {"$in": target_team_ids}})
        if all_rolls:
            del_clauses.append({"rollNumber": {"$in": all_rolls}})
        await db["team_members"].delete_many({"$or": del_clauses}, session=session)

    # Unlink stale teamId/teamName on students previously in these teams before setting new ones
    if target_team_ids:
        await db["students"].update_many(
            {"teamId": {"$in": target_team_ids}},
            {"$unset": {"teamId": "", "teamName": "", "teamSerialNumber": ""}},
            session=session,
        )
        # Also remove removed rolls from any other team's memberRolls array so teams never hold stale rolls
        await db["teams"].update_many(
            {"teamId": {"$nin": target_team_ids}, "memberRolls": {"$in": all_rolls}},
            {"$pull": {"memberRolls": {"$in": all_rolls}}},
            session=session,
        )

    created_count = 0
    updated_count = 0
    migrated_papers_count = 0
    migrated_apps_count = 0

    for t in prepared_teams:
        team_id = t["teamId"]
        rolls = t["memberRolls"]
        team_doc = {
            "teamId": team_id,
            "serialNumber": t["serialNumber"],
            "teamName": t["teamName"],
            "normalizedTeamName": t["normalizedTeamName"],
            "memberRolls": rolls,
            "section": t["section"],
            "sections": t["sections"],
            "academicYear": t["academicYear"],
            "updatedBy": actor_name,
            "updatedAt": now_iso,
        }

        if t["isUpdate"]:
            await db["teams"].update_one(
                {"teamId": team_id},
                {"$set": team_doc},
                upsert=True,
                session=session,
            )
            updated_count += 1
        else:
            team_doc["createdBy"] = actor_name
            team_doc["createdAt"] = now_iso
            await db["teams"].update_one(
                {"teamId": team_id},
                {"$set": team_doc},
                upsert=True,
                session=session,
            )
            created_count += 1

        # Insert canonical team_members documents
        member_docs = []
        for r in rolls:
            stu = students_map.get(r)
            member_docs.append({
                "mappingId": f"MAP-{uuid.uuid4().hex[:8].upper()}",
                "teamId": team_id,
                "rollNumber": r,
                "studentId": str(stu.get("id") or stu.get("_id")) if stu else None,
                "studentName": (stu.get("name") or stu.get("studentName") or "").strip() if stu else "",
                "section": stu.get("section", t["section"]) if stu else t["section"],
                "academicYear": stu.get("academicYear", t["academicYear"]) if stu else t["academicYear"],
                "createdAt": now_iso,
                "updatedAt": now_iso,
            })
        if member_docs:
            await db["team_members"].insert_many(member_docs, session=session)

        # Link teamId/teamName on registered students
        if rolls:
            await db["students"].update_many(
                {"rollNumber": {"$in": rolls}},
                {
                    "$set": {
                        "teamId": team_id,
                        "teamName": t["teamName"],
                        "teamSerialNumber": t["serialNumber"],
                    }
                },
                session=session,
            )

        # Migrate base paper safely (and delete only explicitly resolved superseded conflict duplicates)
        selected_paper = t["selectedPaper"]
        for sup_p in t["supersededPapers"]:
            await db["base_papers"].delete_one({"_id": sup_p["_id"]}, session=session)

        if selected_paper:
            migrated_papers_count += 1
            await db["base_papers"].update_one(
                {"_id": selected_paper["_id"]},
                {
                    "$set": {
                        "teamId": team_id,
                        "teamName": t["teamName"],
                        "memberRolls": rolls,
                        "uploadedByRoll": selected_paper.get("uploadedByRoll") or selected_paper.get("rollNumber"),
                        "uploadedByName": selected_paper.get("uploadedByName") or selected_paper.get("studentName"),
                    }
                },
                session=session,
            )
            # Mirror paper summary fields onto all team members' student docs so dashboards stay consistent
            if rolls:
                await db["students"].update_many(
                    {"rollNumber": {"$in": rolls}},
                    {
                        "$set": {
                            "paperId": selected_paper.get("paperId"),
                            "paperTitle": selected_paper.get("title"),
                            "normalizedTitle": selected_paper.get("normalizedTitle"),
                            "paperPdfUrl": selected_paper.get("pdfUrl"),
                            "paperPdfFileName": selected_paper.get("pdfFileName"),
                        }
                    },
                    session=session,
                )

        # Migrate conference applications safely
        for sup_a in t["supersededApps"]:
            await db["applications"].delete_one({"_id": sup_a["_id"]}, session=session)

        for app_doc in t["keptApps"]:
            migrated_apps_count += 1
            await db["applications"].update_one(
                {"_id": app_doc["_id"]},
                {
                    "$set": {
                        "teamId": team_id,
                        "teamName": t["teamName"],
                        "memberRolls": rolls,
                        "appliedByRoll": app_doc.get("appliedByRoll") or app_doc.get("rollNumber"),
                        "appliedByName": app_doc.get("appliedByName") or app_doc.get("studentName"),
                    }
                },
                session=session,
            )

        await sync_team_tracking_snapshot(
            db,
            team_doc,
            paper_doc=selected_paper,
            app_docs=t["keptApps"],
            history_event={
                "action": "Team Mapping Synced",
                "remarks": f"Team '{t['teamName']}' mapped with members: {', '.join(rolls)}.",
                "updatedByName": actor_name,
                "updatedByRole": actor_role,
                "updatedAt": now_iso,
            },
            session=session,
        )

    return {
        "createdCount": created_count,
        "updatedCount": updated_count,
        "totalImported": len(prepared_teams),
        "migratedPapersCount": migrated_papers_count,
        "migratedApplicationsCount": migrated_apps_count,
    }


@router.get("")
async def list_teams(
    q: Optional[str] = Query(None),
    section: Optional[str] = Query(None),
    academicYear: Optional[str] = Query(None),
    teamId: Optional[str] = Query(None),
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """Lists mapped teams with members, shared paper summary, conference status, and tracking status."""
    db = get_database()
    role = (current_user.get("role") or "").lower()
    query: Dict[str, Any] = {}

    if role in ("coordinator", "mentor"):
        coord_secs = [str(s).strip().upper() for s in (current_user.get("assignedSections") or []) if str(s).strip()]
        if coord_secs:
            query["$or"] = [
                {"sections": {"$in": coord_secs}},
                {"section": {"$in": coord_secs}},
                {"section": ""},
            ]

    if section and section != "ALL":
        sec_norm = section.strip().upper()
        query["$or"] = [{"sections": sec_norm}, {"section": sec_norm}]

    if teamId and teamId != "ALL":
        query["teamId"] = teamId.strip()

    teams_raw = await db["teams"].find(query).to_list(1000)

    def _sort_key(t):
        sn = str(t.get("serialNumber") or "")
        return (0, int(sn), t.get("teamName", "")) if sn.isdigit() else (1, 0, t.get("teamName", ""))

    teams_raw.sort(key=_sort_key)

    team_ids = [t["teamId"] for t in teams_raw if t.get("teamId")]
    all_rolls = list({normalize_roll(r) for t in teams_raw for r in (t.get("memberRolls") or []) if normalize_roll(r)})

    students_docs, papers_docs, tracking_docs, apps_docs = await asyncio.gather(
        db["students"].find(
            {"rollNumber": {"$in": all_rolls}},
            {
                "_id": 1,
                "id": 1,
                "rollNumber": 1,
                "name": 1,
                "studentName": 1,
                "phoneNumber": 1,
                "section": 1,
                "academicYear": 1,
                "payslipLink": 1,
                "paperLink": 1,
                "proposedTitle": 1,
                "studentMentor": 1,
            },
        ).to_list(None) if all_rolls else asyncio.sleep(0, result=[]),
        db["base_papers"].find(
            {"$or": [{"teamId": {"$in": team_ids}}, {"rollNumber": {"$in": all_rolls}}]}
            if (team_ids or all_rolls) else {"teamId": None}
        ).to_list(None),
        db["team_paper_tracking"].find({"teamId": {"$in": team_ids}}).to_list(None) if team_ids else asyncio.sleep(0, result=[]),
        db["applications"].find(
            {"$or": [{"teamId": {"$in": team_ids}}, {"rollNumber": {"$in": all_rolls}}]}
            if (team_ids or all_rolls) else {"teamId": None},
            {"teamId": 1, "rollNumber": 1, "conferenceId": 1, "status": 1, "_id": 0},
        ).to_list(None),
    )

    stu_by_roll = {normalize_roll(s.get("rollNumber")): s for s in students_docs}
    paper_by_team = {}
    paper_by_roll = {}
    for p in papers_docs:
        if p.get("teamId"):
            paper_by_team[p["teamId"]] = p
        if p.get("rollNumber"):
            paper_by_roll[normalize_roll(p["rollNumber"])] = p

    tracking_by_team = {tr["teamId"]: format_tracking_doc(tr) for tr in tracking_docs}

    apps_by_team: Dict[str, int] = {}
    for a in apps_docs:
        tid = a.get("teamId")
        if tid:
            apps_by_team[tid] = apps_by_team.get(tid, 0) + 1

    year_filter = academicYear.strip() if (academicYear and academicYear != "ALL") else None
    q_low = q.strip().lower() if (q and q.strip()) else None

    results = []
    for t in teams_raw:
        tid = t["teamId"]
        rolls = [normalize_roll(r) for r in (t.get("memberRolls") or []) if normalize_roll(r)]
        members = []
        team_years = []
        for r in rolls:
            s = stu_by_roll.get(r)
            m_year = (s.get("academicYear", "") if s else t.get("academicYear", "")) or ""
            if m_year and m_year not in team_years:
                team_years.append(m_year)
            members.append({
                "studentId": str(s.get("id") or s.get("_id")) if s else None,
                "rollNumber": r,
                "name": (s.get("name") or s.get("studentName") or "").strip() if s else "",
                "phoneNumber": s.get("phoneNumber", "") if s else "",
                "section": s.get("section", "") if s else t.get("section", ""),
                "academicYear": m_year,
                "payslipLink": s.get("payslipLink", "") if s else "",
                "paperLink": s.get("paperLink", "") if s else "",
                "proposedTitle": s.get("proposedTitle", "") if s else "",
                "studentMentor": s.get("studentMentor", "") if s else "",
                "registered": bool(s),
            })

        if year_filter:
            has_year = year_filter in team_years or (t.get("academicYear", "") == year_filter)
            if not has_year:
                continue

        paper = paper_by_team.get(tid)
        if not paper:
            for r in rolls:
                if r in paper_by_roll:
                    paper = paper_by_roll[r]
                    break

        if q_low:
            matches_team = (
                q_low in str(t.get("teamName", "")).lower()
                or q_low in str(t.get("serialNumber", "")).lower()
                or q_low in str(paper.get("title", "") if paper else "").lower()
                or any(
                    q_low in m["rollNumber"].lower()
                    or q_low in m["name"].lower()
                    or q_low in m.get("studentMentor", "").lower()
                    or q_low in m.get("proposedTitle", "").lower()
                    for m in members
                )
            )
            if not matches_team:
                continue

        tr = tracking_by_team.get(tid) or {}
        results.append({
            "id": tid,
            "teamId": tid,
            "serialNumber": str(t.get("serialNumber") or ""),
            "teamName": t.get("teamName", ""),
            "section": t.get("section", ""),
            "sections": t.get("sections", []),
            "academicYear": t.get("academicYear", ""),
            "academicYears": team_years or ([t["academicYear"]] if t.get("academicYear") else []),
            "memberRolls": rolls,
            "members": members,
            "hasBasePaper": bool(paper),
            "paperId": paper.get("paperId") if paper else None,
            "paperTitle": paper.get("title") if paper else None,
            "paperLink": paper.get("paperLink") if paper else None,
            "pdfUrl": paper.get("pdfUrl") if paper else None,
            "pdfFileName": paper.get("pdfFileName") if paper else None,
            "conferenceName": tr.get("conferenceName"),
            "applicationsCount": apps_by_team.get(tid, 0),
            "submissionStatus": tr.get("submissionStatus") or ("Base Paper Submitted" if paper else "Not Started"),
            "reviewStatus": tr.get("reviewStatus") or "Pending",
            "approvalStatus": tr.get("approvalStatus") or "Pending",
            "publicationStatus": tr.get("publicationStatus") or "Not Published",
            "coordinatorRemarks": tr.get("coordinatorRemarks") or "",
            "adminRemarks": tr.get("adminRemarks") or "",
        })

    return results


@router.get("/find")
async def find_team_by_roll(
    rollNumber: Optional[str] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """
    Retrieves complete team details, members, shared base paper, conferences,
    and tracking status by student roll number.
    Students are restricted read-only to their own team.
    """
    db = get_database()
    role = (current_user.get("role") or "").lower()
    target_roll = normalize_roll(rollNumber or current_user.get("rollNumber") or "")

    if not target_roll:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a student roll number to search.",
        )

    if role == "student":
        own_roll = normalize_roll(current_user.get("rollNumber") or "")
        own_team = await resolve_student_team(db, own_roll, str(current_user.get("_id") or current_user.get("id")))
        if not own_team:
            if target_roll != own_roll:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are only authorized to search your own roll number.",
                )
            return {"found": False, "team": None, "message": f"No team mapping found yet for Roll Number '{target_roll}'."}

        own_rolls = {normalize_roll(r) for r in (own_team.get("memberRolls") or [])}
        if target_roll != own_roll and target_roll not in own_rolls:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You can only view information for your assigned team.",
            )
        details = await build_team_detail_payload(db, own_team)
        return {"found": True, "team": details}

    team = await resolve_student_team(db, target_roll)
    if not team:
        return {
            "found": False,
            "team": None,
            "message": f"No team mapping found for Roll Number '{target_roll}'.",
        }

    _check_coordinator_section_scope(current_user, team.get("sections") or ([team["section"]] if team.get("section") else []))
    details = await build_team_detail_payload(db, team)
    return {"found": True, "team": details}


@router.post("/preview-excel")
async def preview_team_excel_import(
    req: TeamImportRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """Validates parsed Excel team mappings and detects existing submission conflicts without modifying the DB."""
    db = get_database()
    analysis = await _analyze_team_import(db, req.teams, current_user, resolutions=req.resolutions)
    return {
        "valid": analysis["valid"],
        "errors": analysis["errors"],
        "conflicts": analysis["conflicts"],
        "hasConflicts": len(analysis["conflicts"]) > 0,
        "previewTeams": [
            {
                "serialNumber": t["serialNumber"],
                "teamName": t["teamName"],
                "memberRolls": t["memberRolls"],
                "members": t["members"],
                "section": t["section"],
                "academicYear": t["academicYear"],
                "isUpdate": t["isUpdate"],
                "existingPaperTitle": t["existingPaperTitle"],
                "existingApplicationsCount": t["existingApplicationsCount"],
            }
            for t in analysis["preparedTeams"]
        ],
    }


@router.post("/import")
async def import_team_mappings(
    req: TeamImportRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """
    Validates, detects conflicts, and imports team mappings atomically inside a transaction,
    migrating existing student base papers, conference applications, and tracking data cleanly.
    """
    db = get_database()
    analysis = await _analyze_team_import(db, req.teams, current_user, resolutions=req.resolutions)

    if not analysis["valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=" ".join(analysis["errors"]),
        )

    if analysis["conflicts"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Conflicting existing base papers or conference submissions detected across team members. Please resolve conflicts before importing.",
                "conflicts": analysis["conflicts"],
            },
        )

    summary = await run_in_transaction(
        lambda session: _commit_prepared_teams(db, analysis, current_user, session=session)
    )

    return {
        "success": True,
        "message": (
            f"Successfully imported {summary['totalImported']} team(s) "
            f"({summary['createdCount']} created, {summary['updatedCount']} updated)."
        ),
        **summary,
    }


async def _build_filtered_export_response(
    db,
    current_user: dict,
    section: Optional[str] = None,
    academic_year: Optional[str] = None,
    team_id: Optional[str] = None,
    selected_rolls: Optional[List[str]] = None,
    selected_student_ids: Optional[List[str]] = None,
    q: Optional[str] = None,
):
    role = (current_user.get("role") or "").lower()
    coord_secs = {
        str(s).strip().upper()
        for s in (current_user.get("assignedSections") or [])
        if str(s).strip()
    }
    section_filter = section.strip().upper() if (section and section.strip() and section.strip().upper() != "ALL") else None
    year_filter = academic_year.strip() if (academic_year and academic_year.strip() and academic_year.strip().upper() != "ALL") else None
    team_filter = team_id.strip() if (team_id and team_id.strip() and team_id.strip().upper() != "ALL") else None
    q_low = q.strip().lower() if (q and q.strip()) else None

    if role in ("coordinator", "mentor") and section_filter and coord_secs and section_filter not in coord_secs:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not authorized to export data for section '{section_filter}'.",
        )

    teams_raw, students_raw, papers_raw = await asyncio.gather(
        db["teams"].find({}).to_list(2000),
        db["students"].find(
            {},
            {
                "_id": 1,
                "id": 1,
                "rollNumber": 1,
                "name": 1,
                "studentName": 1,
                "phoneNumber": 1,
                "section": 1,
                "academicYear": 1,
                "payslipLink": 1,
                "paperLink": 1,
                "proposedTitle": 1,
                "studentMentor": 1,
                "status": 1,
            },
        ).to_list(None),
        db["base_papers"].find({}).to_list(None),
    )

    # Resolve selected student IDs -> roll numbers alongside explicit selectedRolls
    selected_roll_set = {normalize_roll(r) for r in (selected_rolls or []) if normalize_roll(r)}
    stu_by_roll: Dict[str, dict] = {}
    stu_by_id: Dict[str, dict] = {}
    for s in students_raw:
        nr = normalize_roll(s.get("rollNumber") or "")
        if nr:
            stu_by_roll[nr] = s
        sid = str(s.get("id") or "")
        oid = str(s.get("_id") or "")
        if sid:
            stu_by_id[sid] = s
        if oid:
            stu_by_id[oid] = s

    for sid in (selected_student_ids or []):
        clean_sid = str(sid or "").strip()
        if clean_sid in stu_by_id:
            nr = normalize_roll(stu_by_id[clean_sid].get("rollNumber") or "")
            if nr:
                selected_roll_set.add(nr)
    has_selection_filter = bool(selected_rolls or selected_student_ids)

    paper_by_team: Dict[str, dict] = {}
    paper_by_roll: Dict[str, dict] = {}
    for p in papers_raw:
        if p.get("teamId"):
            paper_by_team[p["teamId"]] = p
        if p.get("rollNumber"):
            paper_by_roll[normalize_roll(p["rollNumber"])] = p

    def _sort_key(t):
        sn = str(t.get("serialNumber") or "")
        return (0, int(sn), t.get("teamName", "")) if sn.isdigit() else (1, 0, t.get("teamName", ""))

    teams_raw.sort(key=_sort_key)

    def _student_matches(roll: str, stu_doc: Optional[dict], team_doc: Optional[dict]) -> bool:
        sec = str((stu_doc.get("section") if stu_doc else None) or (team_doc.get("section") if team_doc else "") or "").strip().upper()
        yr = str((stu_doc.get("academicYear") if stu_doc else None) or (team_doc.get("academicYear") if team_doc else "") or "").strip()

        if role in ("coordinator", "mentor") and coord_secs:
            if not sec or sec not in coord_secs:
                return False

        if section_filter and sec != section_filter:
            return False

        if year_filter and yr != year_filter:
            return False

        if has_selection_filter and roll not in selected_roll_set:
            return False

        return True

    seen_rolls = set()
    team_blocks: List[Dict[str, Any]] = []

    for t in teams_raw:
        tid = t.get("teamId") or ""
        tname = t.get("teamName") or ""
        if team_filter and tid != team_filter and normalize_team_name(tname) != normalize_team_name(team_filter):
            continue

        rolls = [normalize_roll(r) for r in (t.get("memberRolls") or []) if normalize_roll(r)]
        paper = paper_by_team.get(tid)
        if not paper:
            for r in rolls:
                if r in paper_by_roll:
                    paper = paper_by_roll[r]
                    break

        filtered_members = []
        team_level_q_match = False
        if q_low:
            team_level_q_match = (
                q_low in str(tname).lower()
                or q_low in str(t.get("serialNumber") or "").lower()
                or q_low in str(paper.get("title") or "" if paper else "").lower()
            )

        for r in rolls:
            if r in seen_rolls:
                continue
            s = stu_by_roll.get(r)
            if not _student_matches(r, s, t):
                continue
            member_obj = {
                "rollNumber": r,
                "name": (s.get("name") or s.get("studentName") or "").strip() if s else "",
                "phoneNumber": (s.get("phoneNumber") or "").strip() if s else "",
                "studentMentor": (s.get("studentMentor") or "").strip() if s else "",
                "proposedTitle": (s.get("proposedTitle") or "").strip() if s else "",
                "payslipLink": (s.get("payslipLink") or "").strip() if s else "",
                "paperLink": (s.get("paperLink") or "").strip() if s else "",
            }
            if q_low and not team_level_q_match:
                matches_member = (
                    q_low in r.lower()
                    or q_low in member_obj["name"].lower()
                    or q_low in member_obj["studentMentor"].lower()
                    or q_low in member_obj["proposedTitle"].lower()
                )
                if not matches_member:
                    continue
            seen_rolls.add(r)
            filtered_members.append(member_obj)

        if filtered_members:
            entered_paper_link = (
                (paper.get("paperLink") or "").strip() if paper else ""
            ) or next((m.get("paperLink") for m in filtered_members if m.get("paperLink")), "")
            export_paper_link = entered_paper_link or (paper.get("pdfUrl") if paper else "")
            team_blocks.append({
                "serialNumber": str(t.get("serialNumber") or ""),
                "teamName": tname,
                "paperTitle": paper.get("title") if paper else "",
                "pdfUrl": export_paper_link,
                "members": filtered_members,
            })

    mapped_team_rolls = {
        normalize_roll(r)
        for t in teams_raw
        for r in (t.get("memberRolls") or [])
        if normalize_roll(r)
    }

    # Include unmapped students within scope when no specific Team filter is active
    if not team_filter:
        unmapped_students = sorted(
            [s for r, s in stu_by_roll.items() if r not in seen_rolls and r not in mapped_team_rolls],
            key=lambda x: normalize_roll(x.get("rollNumber") or ""),
        )
        for s in unmapped_students:
            r = normalize_roll(s.get("rollNumber") or "")
            if not r or r in seen_rolls:
                continue
            if not _student_matches(r, s, None):
                continue
            member_obj = {
                "rollNumber": r,
                "name": (s.get("name") or s.get("studentName") or "").strip(),
                "phoneNumber": (s.get("phoneNumber") or "").strip(),
                "studentMentor": (s.get("studentMentor") or "").strip(),
                "proposedTitle": (s.get("proposedTitle") or "").strip(),
                "payslipLink": (s.get("payslipLink") or "").strip(),
            }
            p = paper_by_roll.get(r)
            if q_low:
                matches_unmapped = (
                    q_low in r.lower()
                    or q_low in member_obj["name"].lower()
                    or q_low in member_obj["studentMentor"].lower()
                    or q_low in member_obj["proposedTitle"].lower()
                    or q_low in str(p.get("title") or "" if p else "").lower()
                )
                if not matches_unmapped:
                    continue
            seen_rolls.add(r)
            entered_unmapped_link = ((s.get("paperLink") or "").strip()) or ((p.get("paperLink") or "").strip() if p else "")
            export_unmapped_link = entered_unmapped_link or (p.get("pdfUrl") if p else "")
            team_blocks.append({
                "serialNumber": "",
                "teamName": "",
                "paperTitle": p.get("title") if p else "",
                "pdfUrl": export_unmapped_link,
                "members": [member_obj],
            })

    xlsx_bytes = generate_team_student_excel_bytes(team_blocks)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="team_student_details.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export-excel")
async def export_teams_excel_get(
    section: Optional[str] = Query(None),
    academicYear: Optional[str] = Query(None),
    teamId: Optional[str] = Query(None),
    selectedRolls: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """Exports filtered Team & Student details formatted identically to the uploaded Excel template."""
    db = get_database()
    rolls_list = [r.strip() for r in selectedRolls.split(",") if r.strip()] if selectedRolls else []
    return await _build_filtered_export_response(
        db,
        current_user,
        section=section,
        academic_year=academicYear,
        team_id=teamId,
        selected_rolls=rolls_list,
        q=q,
    )


@router.post("/export-excel")
async def export_teams_excel_post(
    req: TeamExcelExportRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """Exports filtered Team & Student details using JSON filter payload (supports arbitrary selection counts)."""
    db = get_database()
    return await _build_filtered_export_response(
        db,
        current_user,
        section=req.section,
        academic_year=req.academicYear,
        team_id=req.teamId,
        selected_rolls=req.selectedRolls,
        selected_student_ids=req.selectedStudentIds,
        q=req.q,
    )


@router.get("/{team_id}")
async def get_team_details(
    team_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    team = await db["teams"].find_one({"teamId": team_id})
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    role = (current_user.get("role") or "").lower()
    if role == "student":
        own_roll = normalize_roll(current_user.get("rollNumber") or "")
        member_rolls = {normalize_roll(r) for r in (team.get("memberRolls") or [])}
        if own_roll not in member_rolls:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized to access another team.")
    else:
        _check_coordinator_section_scope(current_user, team.get("sections") or ([team["section"]] if team.get("section") else []))

    return await build_team_detail_payload(db, team)


@router.put("/{team_id}")
async def update_team(
    team_id: str,
    req: TeamUpdateRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    existing = await db["teams"].find_one({"teamId": team_id})
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    _check_coordinator_section_scope(current_user, existing.get("sections") or ([existing["section"]] if existing.get("section") else []))

    new_norm = normalize_team_name(req.teamName)
    dup = await db["teams"].find_one({"normalizedTeamName": new_norm, "teamId": {"$ne": team_id}})
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Another team named '{dup.get('teamName')}' already exists.",
        )

    resolutions = [req.resolutions] if req.resolutions else []
    analysis = await _analyze_team_import(
        db,
        [{"serialNumber": req.serialNumber or existing.get("serialNumber"), "teamName": req.teamName, "rollNumbers": req.rollNumbers}],
        current_user,
        resolutions=resolutions,
        exclude_team_id=team_id,
    )

    if not analysis["valid"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=" ".join(analysis["errors"]))

    if analysis["conflicts"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Conflicting existing submissions found across updated team members.",
                "conflicts": analysis["conflicts"],
            },
        )

    analysis["preparedTeams"][0]["isUpdate"] = True
    await run_in_transaction(
        lambda session: _commit_prepared_teams(db, analysis, current_user, session=session)
    )
    updated_team = await db["teams"].find_one({"teamId": team_id})
    return await build_team_detail_payload(db, updated_team)


@router.delete("/{team_id}", response_model=MessageResponse)
async def delete_team(
    team_id: str,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    db = get_database()
    existing = await db["teams"].find_one({"teamId": team_id})
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    _check_coordinator_section_scope(current_user, existing.get("sections") or ([existing["section"]] if existing.get("section") else []))

    async def _delete_ops(session=None):
        await db["teams"].delete_one({"teamId": team_id}, session=session)
        await db["team_members"].delete_many({"teamId": team_id}, session=session)
        await db["team_paper_tracking"].delete_one({"teamId": team_id}, session=session)
        await db["students"].update_many(
            {"teamId": team_id},
            {"$unset": {"teamId": "", "teamName": "", "teamSerialNumber": ""}},
            session=session,
        )

    await run_in_transaction(_delete_ops)
    return MessageResponse(message=f"Team '{existing.get('teamName')}' mapping removed safely.")


@router.patch("/{team_id}/tracking")
async def update_team_tracking(
    team_id: str,
    req: TeamTrackingUpdateRequest,
    current_user: dict = Depends(require_coordinator_or_admin),
):
    """Updates team-level paper tracking statuses, payment details, remarks, and history."""
    db = get_database()
    team = await db["teams"].find_one({"teamId": team_id})
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    _check_coordinator_section_scope(current_user, team.get("sections") or ([team["section"]] if team.get("section") else []))

    now_iso = datetime.now(timezone.utc).isoformat()
    actor_name = current_user.get("name") or current_user.get("email") or "Faculty"
    actor_role = (current_user.get("role") or "coordinator").lower()

    await sync_team_tracking_snapshot(db, team)
    current_tr = await db["team_paper_tracking"].find_one({"teamId": team_id})
    updates: Dict[str, Any] = {"updatedAt": now_iso}
    changes_desc = []

    if req.submissionStatus is not None:
        updates["submissionStatus"] = req.submissionStatus
        changes_desc.append(f"Submission: {req.submissionStatus}")
    if req.reviewStatus is not None:
        updates["reviewStatus"] = req.reviewStatus
        changes_desc.append(f"Review: {req.reviewStatus}")
    if req.approvalStatus is not None:
        updates["approvalStatus"] = req.approvalStatus
        changes_desc.append(f"Approval: {req.approvalStatus}")
    if req.publicationStatus is not None:
        updates["publicationStatus"] = req.publicationStatus
        changes_desc.append(f"Publication: {req.publicationStatus}")
    if req.paymentDetails is not None:
        updates["paymentDetails"] = req.paymentDetails.model_dump()
        changes_desc.append(f"Payment: {req.paymentDetails.status}")
    if req.coordinatorRemarks is not None:
        updates["coordinatorRemarks"] = req.coordinatorRemarks.strip()
        changes_desc.append("Updated Coordinator Remarks")
    if req.adminRemarks is not None and actor_role == "admin":
        updates["adminRemarks"] = req.adminRemarks.strip()
        changes_desc.append("Updated Admin Remarks")

    if req.selectedConferenceId is not None:
        cid = req.selectedConferenceId.strip()
        if cid:
            c_or = [{"id": cid}]
            if ObjectId.is_valid(cid):
                c_or.insert(0, {"_id": ObjectId(cid)})
            conf_doc = await db["conferences"].find_one({"$or": c_or})
            if not conf_doc:
                raise HTTPException(status_code=404, detail="Selected conference not found.")
            updates["selectedConferenceId"] = str(conf_doc.get("_id") or conf_doc.get("id"))
            updates["conferenceName"] = conf_doc.get("shortName")
            updates["conferenceFullName"] = conf_doc.get("fullName")
            updates["conferenceDeadline"] = conf_doc.get("deadline")
            updates["conferenceVenue"] = conf_doc.get("venue")
            updates["conferenceDates"] = conf_doc.get("dates")
            changes_desc.append(f"Conference: {conf_doc.get('shortName')}")

    history = list(current_tr.get("history") or [])
    history.append({
        "action": "Tracking Updated",
        "status": updates.get("submissionStatus") or current_tr.get("submissionStatus"),
        "remarks": req.remarksNote or "; ".join(changes_desc) or "Updated team tracking",
        "updatedByName": actor_name,
        "updatedByRole": actor_role,
        "updatedAt": now_iso,
    })
    updates["history"] = history

    await db["team_paper_tracking"].update_one({"teamId": team_id}, {"$set": updates})
    return await build_team_detail_payload(db, team)


@router.post("/{team_id}/select-conference")
async def select_team_conference(
    team_id: str,
    req: TeamSelectConferenceRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Allows any student member of the team (or Coordinator/Admin) to select a target conference
    for the team so all team members share the selected conference in real time.
    """
    db = get_database()
    team = await db["teams"].find_one({"teamId": team_id})
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    role = (current_user.get("role") or "").lower()
    if role == "student":
        own_roll = normalize_roll(current_user.get("rollNumber") or "")
        member_rolls = {normalize_roll(r) for r in (team.get("memberRolls") or [])}
        if own_roll not in member_rolls:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized to modify another team.")
    else:
        _check_coordinator_section_scope(current_user, team.get("sections") or ([team["section"]] if team.get("section") else []))

    cid = req.conferenceId.strip()
    c_or = [{"id": cid}]
    if ObjectId.is_valid(cid):
        c_or.insert(0, {"_id": ObjectId(cid)})
    conf_doc = await db["conferences"].find_one({"$or": c_or})
    if not conf_doc:
        raise HTTPException(status_code=404, detail="Conference not found.")

    now_iso = datetime.now(timezone.utc).isoformat()
    actor_name = current_user.get("name") or current_user.get("rollNumber") or "Member"
    await sync_team_tracking_snapshot(db, team)
    tr = await db["team_paper_tracking"].find_one({"teamId": team_id})

    new_sub_status = tr.get("submissionStatus")
    if new_sub_status in (None, "", "Not Started", "Base Paper Submitted"):
        new_sub_status = "Conference Selected"

    history = list(tr.get("history") or [])
    history.append({
        "action": "Conference Selected",
        "status": new_sub_status,
        "remarks": f"Selected target conference '{conf_doc.get('shortName')}' for team {team.get('teamName')}.",
        "updatedByName": actor_name,
        "updatedByRole": role,
        "updatedAt": now_iso,
    })

    await db["team_paper_tracking"].update_one(
        {"teamId": team_id},
        {
            "$set": {
                "selectedConferenceId": str(conf_doc.get("_id") or conf_doc.get("id")),
                "conferenceName": conf_doc.get("shortName"),
                "conferenceFullName": conf_doc.get("fullName"),
                "conferenceDeadline": conf_doc.get("deadline"),
                "conferenceVenue": conf_doc.get("venue"),
                "conferenceDates": conf_doc.get("dates"),
                "submissionStatus": new_sub_status,
                "history": history,
                "updatedAt": now_iso,
            }
        },
    )
    return await build_team_detail_payload(db, team)
