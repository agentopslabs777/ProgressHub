import json
import re
from datetime import datetime
from typing import Any, List, Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.models.models import (
    ChecklistAssignmentSubmission,
    ChecklistAssignmentTemplate,
    Enrollment,
    LearningDay,
    LearningTrack,
    Program,
    User,
)
from backend.app.permissions.permissions import get_current_user, log_audit, require_admin, require_employee
from backend.app.services.learning_engine import check_and_update_day_progress
from backend.app.services.reward_service import credit_reward_points

router = APIRouter(tags=["Checklist Assignments"])


def parse_checklist_steps(raw: Any) -> List[str]:
    """Normalize instructions (JSON array, newline/bullet string, or {steps: [...]}) into clean step strings."""
    if not raw:
        return []
    if isinstance(raw, str):
        trimmed = raw.strip()
        if not trimmed:
            return []
        if trimmed.startswith("[") or trimmed.startswith("{"):
            try:
                parsed = json.loads(trimmed)
                return parse_checklist_steps(parsed)
            except Exception:
                pass
        lines = re.split(r"\n|•", trimmed)
        steps: List[str] = []
        for line in lines:
            cleaned = re.sub(r"^[-*\d.\s]+", "", line).strip()
            if cleaned:
                steps.append(cleaned)
        return steps
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    if isinstance(raw, dict) and isinstance(raw.get("steps"), list):
        return [str(s).strip() for s in raw["steps"] if str(s).strip()]
    return []


class ChecklistAssignmentCreate(BaseModel):
    track_id: Optional[str] = None
    day_id: Optional[str] = None
    category: str = Field(default="LinkedIn Profile", min_length=1, max_length=100)
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    instructions: Union[str, List[str], dict]
    points_reward: float = Field(default=10.0, ge=0)
    estimated_minutes: int = Field(default=30, ge=1)
    difficulty: str = Field(default="medium")
    require_approval: bool = False
    display_order: Optional[int] = None
    active: bool = True


class ChecklistAssignmentUpdate(BaseModel):
    track_id: Optional[str] = None
    day_id: Optional[str] = None
    category: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    instructions: Optional[Union[str, List[str], dict]] = None
    points_reward: Optional[float] = Field(default=None, ge=0)
    estimated_minutes: Optional[int] = Field(default=None, ge=1)
    difficulty: Optional[str] = None
    require_approval: Optional[bool] = None
    display_order: Optional[int] = None
    active: Optional[bool] = None


class ChecklistSubmitRequest(BaseModel):
    completed_steps: List[str] = Field(default_factory=list)


class ChecklistReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(approve|reject)$")
    review_comments: Optional[str] = None


CATEGORY_ORDER = ["resume", "linkedin", "github", "digital"]


def _category_rank(cat: Optional[str]) -> tuple:
    slug = (cat or "").strip().lower()
    for idx, kw in enumerate(CATEGORY_ORDER):
        if kw in slug:
            return (0, idx, slug)
    return (1, 0, slug)


def _compute_unlock_map(
    db: Session,
    program_id: str,
    enrollment_id: Optional[str],
) -> dict:
    """
    Returns {template_id: (unlocked: bool, lock_reason: Optional[str])}
    enforcing sequential category order (Resume -> LinkedIn -> GitHub -> Digital -> Custom)
    and one-by-one task order within each category.
    """
    all_active = (
        db.query(ChecklistAssignmentTemplate)
        .filter(
            ChecklistAssignmentTemplate.program_id == program_id,
            ChecklistAssignmentTemplate.active == True,
        )
        .order_by(
            ChecklistAssignmentTemplate.display_order.asc(),
            ChecklistAssignmentTemplate.created_at.asc(),
        )
        .all()
    )
    ordered = sorted(
        all_active,
        key=lambda t: (_category_rank(t.category), t.display_order or 0, t.created_at),
    )

    verified_ids = set()
    if enrollment_id and ordered:
        subs = (
            db.query(ChecklistAssignmentSubmission)
            .filter(
                ChecklistAssignmentSubmission.enrollment_id == enrollment_id,
                ChecklistAssignmentSubmission.template_id.in_([t.id for t in ordered]),
            )
            .all()
        )
        verified_ids = {s.template_id for s in subs if s.status == "verified"}

    unlock_map = {}
    blocking_tpl: Optional[ChecklistAssignmentTemplate] = None
    for t in ordered:
        if blocking_tpl is None:
            unlock_map[t.id] = (True, None)
            if t.id not in verified_ids:
                blocking_tpl = t
        else:
            if (blocking_tpl.category or "").strip().lower() != (t.category or "").strip().lower():
                reason = f"Complete all {blocking_tpl.category} tasks first to unlock {t.category}."
            else:
                reason = f"Complete '{blocking_tpl.title}' first to unlock this task."
            unlock_map[t.id] = (False, reason)
    return unlock_map


def _serialize_template(
    t: ChecklistAssignmentTemplate,
    sub: Optional[ChecklistAssignmentSubmission] = None,
    track_name: Optional[str] = None,
    day_info: Optional[LearningDay] = None,
    unlocked: bool = True,
    lock_reason: Optional[str] = None,
) -> dict:
    steps = parse_checklist_steps(t.instructions)
    evidence = None
    if sub and sub.evidence_data:
        try:
            evidence = json.loads(sub.evidence_data)
        except Exception:
            evidence = None

    return {
        "id": t.id,
        "program_id": t.program_id,
        "track_id": t.track_id,
        "track_name": track_name,
        "day_id": t.day_id,
        "day_number": day_info.day_number if day_info else None,
        "day_title": day_info.title if day_info else None,
        "category": t.category,
        "title": t.title,
        "description": t.description,
        "instructions": steps,
        "points_reward": float(t.points_reward or 0),
        "estimated_minutes": int(t.estimated_minutes or 30),
        "difficulty": t.difficulty or "medium",
        "require_approval": bool(getattr(t, "require_approval", False)),
        "display_order": t.display_order,
        "active": t.active,
        "unlocked": unlocked,
        "lock_reason": lock_reason,
        "created_at": t.created_at,
        "assignment": {
            "id": sub.id if sub else None,
            "template_id": t.id,
            "status": sub.status if sub else "assigned",
            "points_earned": float(sub.points_earned or 0) if sub else 0.0,
            "reward_awarded": bool(sub.reward_awarded) if sub else False,
            "started_at": sub.started_at if sub else None,
            "submitted_at": sub.submitted_at if sub else None,
            "verified_at": sub.verified_at if sub else None,
            "reviewed_at": getattr(sub, "reviewed_at", None) if sub else None,
            "review_comments": getattr(sub, "review_comments", None) if sub else None,
            "evidence": evidence,
        },
    }


def _get_student_active_enrollment(db: Session, student_id: str, program_id: str) -> Enrollment:
    enrollment = (
        db.query(Enrollment)
        .filter(
            Enrollment.student_id == student_id,
            Enrollment.program_id == program_id,
            Enrollment.status == "active",
        )
        .first()
    )
    if not enrollment:
        raise HTTPException(
            status_code=403,
            detail="Active enrollment required for this program.",
        )
    return enrollment


def _get_template_context(db: Session, tpl: ChecklistAssignmentTemplate):
    track_name = None
    if tpl.track_id:
        tr = db.query(LearningTrack).filter(LearningTrack.id == tpl.track_id).first()
        track_name = tr.name if tr else None
    day_info = None
    if tpl.day_id:
        day_info = db.query(LearningDay).filter(LearningDay.id == tpl.day_id).first()
    return track_name, day_info


@router.get("/programs/{program_id}/checklist-assignments")
def list_program_checklist_assignments(
    program_id: str,
    student_id: Optional[str] = Query(default=None),
    day_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    program = db.query(Program).filter(Program.id == program_id).first()
    if not program:
        raise HTTPException(status_code=404, detail="Program not found")

    query = db.query(ChecklistAssignmentTemplate).filter(
        ChecklistAssignmentTemplate.program_id == program_id
    )
    if day_id:
        query = query.filter(ChecklistAssignmentTemplate.day_id == day_id)
    if current_user.role == "student":
        query = query.filter(ChecklistAssignmentTemplate.active == True)

    templates = query.order_by(
        ChecklistAssignmentTemplate.display_order.asc(),
        ChecklistAssignmentTemplate.created_at.asc(),
    ).all()

    track_map = {
        tr.id: tr.name
        for tr in db.query(LearningTrack).filter(LearningTrack.program_id == program_id).all()
    }
    day_ids = [t.day_id for t in templates if t.day_id]
    day_map = {}
    if day_ids:
        day_map = {
            d.id: d
            for d in db.query(LearningDay).filter(LearningDay.id.in_(day_ids)).all()
        }

    sub_map = {}
    unlock_map = {}
    target_student_id = None
    if current_user.role == "student":
        target_student_id = current_user.id
        _get_student_active_enrollment(db, current_user.id, program_id)
    elif student_id and current_user.role in ("admin", "employee"):
        target_student_id = student_id

    if target_student_id and templates:
        enrollment = (
            db.query(Enrollment)
            .filter(
                Enrollment.student_id == target_student_id,
                Enrollment.program_id == program_id,
            )
            .first()
        )
        if enrollment:
            subs = (
                db.query(ChecklistAssignmentSubmission)
                .filter(
                    ChecklistAssignmentSubmission.enrollment_id == enrollment.id,
                    ChecklistAssignmentSubmission.template_id.in_([t.id for t in templates]),
                )
                .all()
            )
            sub_map = {s.template_id: s for s in subs}
            unlock_map = _compute_unlock_map(db, program_id, enrollment.id)

    sorted_templates = sorted(
        templates,
        key=lambda t: (_category_rank(t.category), t.display_order or 0, t.created_at),
    )

    return [
        _serialize_template(
            t,
            sub_map.get(t.id),
            track_map.get(t.track_id),
            day_map.get(t.day_id),
            unlocked=unlock_map.get(t.id, (True, None))[0] if target_student_id else True,
            lock_reason=unlock_map.get(t.id, (True, None))[1] if target_student_id else None,
        )
        for t in sorted_templates
    ]


@router.post("/programs/{program_id}/checklist-assignments", status_code=201)
def create_checklist_assignment(
    program_id: str,
    data: ChecklistAssignmentCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    program = db.query(Program).filter(Program.id == program_id).first()
    if not program:
        raise HTTPException(status_code=404, detail="Program not found")

    resolved_track_id = data.track_id
    day_info = None
    if data.day_id:
        day_info = db.query(LearningDay).filter(LearningDay.id == data.day_id).first()
        if not day_info:
            raise HTTPException(status_code=404, detail="Day / Lesson not found")
        if not resolved_track_id:
            resolved_track_id = day_info.track_id

    if resolved_track_id:
        track = (
            db.query(LearningTrack)
            .filter(LearningTrack.id == resolved_track_id, LearningTrack.program_id == program_id)
            .first()
        )
        if not track:
            raise HTTPException(status_code=404, detail="Module not found in this program")

    steps = parse_checklist_steps(data.instructions)
    if not steps:
        raise HTTPException(
            status_code=400,
            detail="Please provide at least one checklist step.",
        )

    order = data.display_order
    if order is None:
        order = (
            db.query(ChecklistAssignmentTemplate)
            .filter(ChecklistAssignmentTemplate.program_id == program_id)
            .count()
            + 1
        )

    tpl = ChecklistAssignmentTemplate(
        program_id=program_id,
        track_id=resolved_track_id,
        day_id=data.day_id,
        category=data.category.strip(),
        title=data.title.strip(),
        description=data.description.strip() if data.description else None,
        instructions=json.dumps(steps),
        points_reward=float(data.points_reward),
        estimated_minutes=int(data.estimated_minutes),
        difficulty=data.difficulty.strip().lower() if data.difficulty else "medium",
        require_approval=bool(data.require_approval),
        display_order=order,
        active=data.active,
    )
    db.add(tpl)
    db.commit()
    db.refresh(tpl)

    log_audit(
        db=db,
        actor=current_user,
        action="CREATE_CHECKLIST_ASSIGNMENT",
        target_type="checklist_assignment_template",
        target_id=tpl.id,
        details=f"Created checklist assignment '{tpl.title}' in program '{program.name}'",
    )

    track_name, day_obj = _get_template_context(db, tpl)
    return _serialize_template(tpl, None, track_name, day_obj)


@router.patch("/checklist-assignments/{template_id}")
def update_checklist_assignment(
    template_id: str,
    data: ChecklistAssignmentUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = (
        db.query(ChecklistAssignmentTemplate)
        .filter(ChecklistAssignmentTemplate.id == template_id)
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Checklist assignment not found")

    if data.track_id is not None:
        if data.track_id == "":
            tpl.track_id = None
        else:
            tr = (
                db.query(LearningTrack)
                .filter(LearningTrack.id == data.track_id, LearningTrack.program_id == tpl.program_id)
                .first()
            )
            if not tr:
                raise HTTPException(status_code=404, detail="Module not found in this program")
            tpl.track_id = data.track_id
    if data.category is not None:
        tpl.category = data.category.strip()
    if data.title is not None:
        tpl.title = data.title.strip()
    if data.description is not None:
        tpl.description = data.description.strip() if data.description else None
    if data.instructions is not None:
        steps = parse_checklist_steps(data.instructions)
        if not steps:
            raise HTTPException(status_code=400, detail="Checklist must contain at least one step.")
        tpl.instructions = json.dumps(steps)
    if data.points_reward is not None:
        tpl.points_reward = float(data.points_reward)
    if data.estimated_minutes is not None:
        tpl.estimated_minutes = int(data.estimated_minutes)
    if data.difficulty is not None:
        tpl.difficulty = data.difficulty.strip().lower()
    if data.day_id is not None:
        tpl.day_id = data.day_id or None
    if data.require_approval is not None:
        tpl.require_approval = bool(data.require_approval)
    if data.display_order is not None:
        tpl.display_order = data.display_order
    if data.active is not None:
        tpl.active = data.active

    tpl.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(tpl)

    track_name, day_obj = _get_template_context(db, tpl)
    return _serialize_template(tpl, None, track_name, day_obj)


@router.delete("/checklist-assignments/{template_id}")
def delete_checklist_assignment(
    template_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = (
        db.query(ChecklistAssignmentTemplate)
        .filter(ChecklistAssignmentTemplate.id == template_id)
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Checklist assignment not found")

    title = tpl.title
    db.delete(tpl)
    db.commit()

    log_audit(
        db=db,
        actor=current_user,
        action="DELETE_CHECKLIST_ASSIGNMENT",
        target_type="checklist_assignment_template",
        target_id=template_id,
        details=f"Deleted checklist assignment '{title}'",
    )
    return {"status": "deleted", "id": template_id}


@router.get("/student/checklist-assignments")
def list_my_checklist_assignments(
    program_id: Optional[str] = Query(default=None),
    day_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "student":
        raise HTTPException(status_code=403, detail="Student access only")

    enr_query = db.query(Enrollment).filter(
        Enrollment.student_id == current_user.id,
        Enrollment.status == "active",
    )
    if program_id:
        enr_query = enr_query.filter(Enrollment.program_id == program_id)
    enrollments = enr_query.all()
    if not enrollments:
        return []

    prog_ids = [e.program_id for e in enrollments]
    enr_by_prog = {e.program_id: e for e in enrollments}

    tpl_query = db.query(ChecklistAssignmentTemplate).filter(
        ChecklistAssignmentTemplate.program_id.in_(prog_ids),
        ChecklistAssignmentTemplate.active == True,
    )
    if day_id:
        tpl_query = tpl_query.filter(ChecklistAssignmentTemplate.day_id == day_id)
    templates = tpl_query.order_by(
        ChecklistAssignmentTemplate.display_order.asc(),
        ChecklistAssignmentTemplate.created_at.asc(),
    ).all()
    if not templates:
        return []

    track_ids = [t.track_id for t in templates if t.track_id]
    track_map = {}
    if track_ids:
        track_map = {
            tr.id: tr.name
            for tr in db.query(LearningTrack).filter(LearningTrack.id.in_(track_ids)).all()
        }
    day_ids = [t.day_id for t in templates if t.day_id]
    day_map = {}
    if day_ids:
        day_map = {
            d.id: d
            for d in db.query(LearningDay).filter(LearningDay.id.in_(day_ids)).all()
        }

    subs = (
        db.query(ChecklistAssignmentSubmission)
        .filter(
            ChecklistAssignmentSubmission.student_id == current_user.id,
            ChecklistAssignmentSubmission.enrollment_id.in_([e.id for e in enrollments]),
            ChecklistAssignmentSubmission.template_id.in_([t.id for t in templates]),
        )
        .all()
    )
    sub_map = {(s.enrollment_id, s.template_id): s for s in subs}
    unlock_by_prog = {
        enr.program_id: _compute_unlock_map(db, enr.program_id, enr.id)
        for enr in enrollments
    }

    sorted_templates = sorted(
        templates,
        key=lambda t: (_category_rank(t.category), t.display_order or 0, t.created_at),
    )

    results = []
    for t in sorted_templates:
        enr = enr_by_prog.get(t.program_id)
        if not enr:
            continue
        sub = sub_map.get((enr.id, t.id))
        is_unlocked, lock_reason = unlock_by_prog.get(t.program_id, {}).get(t.id, (True, None))
        results.append(
            _serialize_template(
                t,
                sub,
                track_map.get(t.track_id),
                day_map.get(t.day_id),
                unlocked=is_unlocked,
                lock_reason=lock_reason,
            )
        )
    return results


@router.post("/checklist-assignments/{template_id}/start")
def start_checklist_assignment(
    template_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "student":
        raise HTTPException(status_code=403, detail="Only students can start checklist assignments")

    tpl = (
        db.query(ChecklistAssignmentTemplate)
        .filter(
            ChecklistAssignmentTemplate.id == template_id,
            ChecklistAssignmentTemplate.active == True,
        )
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Checklist assignment not found")

    enrollment = _get_student_active_enrollment(db, current_user.id, tpl.program_id)

    unlock_map = _compute_unlock_map(db, tpl.program_id, enrollment.id)
    is_unlocked, lock_reason = unlock_map.get(tpl.id, (True, None))
    if not is_unlocked:
        raise HTTPException(
            status_code=403,
            detail=lock_reason or "Complete the previous checklist task first to unlock this task.",
        )

    sub = (
        db.query(ChecklistAssignmentSubmission)
        .filter(
            ChecklistAssignmentSubmission.enrollment_id == enrollment.id,
            ChecklistAssignmentSubmission.template_id == tpl.id,
        )
        .first()
    )

    now = datetime.utcnow()
    if not sub:
        sub = ChecklistAssignmentSubmission(
            template_id=tpl.id,
            enrollment_id=enrollment.id,
            student_id=current_user.id,
            status="started",
            started_at=now,
        )
        db.add(sub)
    else:
        if sub.student_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden")
        if sub.status in ("assigned", "rejected"):
            sub.status = "started"
            if not sub.started_at:
                sub.started_at = now
            sub.updated_at = now

    db.commit()
    db.refresh(sub)

    track_name = None
    if tpl.track_id:
        tr = db.query(LearningTrack).filter(LearningTrack.id == tpl.track_id).first()
        track_name = tr.name if tr else None

    return _serialize_template(tpl, sub, track_name)


@router.post("/checklist-assignments/{template_id}/submit")
def submit_checklist_assignment(
    template_id: str,
    payload: ChecklistSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "student":
        raise HTTPException(status_code=403, detail="Only students can submit checklist assignments")

    tpl = (
        db.query(ChecklistAssignmentTemplate)
        .filter(
            ChecklistAssignmentTemplate.id == template_id,
            ChecklistAssignmentTemplate.active == True,
        )
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Checklist assignment not found")

    enrollment = _get_student_active_enrollment(db, current_user.id, tpl.program_id)

    unlock_map = _compute_unlock_map(db, tpl.program_id, enrollment.id)
    is_unlocked, lock_reason = unlock_map.get(tpl.id, (True, None))
    if not is_unlocked:
        raise HTTPException(
            status_code=403,
            detail=lock_reason or "Complete the previous checklist task first to unlock this task.",
        )

    expected_steps = parse_checklist_steps(tpl.instructions)
    if not expected_steps:
        raise HTTPException(
            status_code=400,
            detail="No instructions available for this assignment.",
        )

    provided_set = {s.strip() for s in payload.completed_steps if str(s).strip()}
    missing_steps = [s for s in expected_steps if s not in provided_set]
    if missing_steps:
        raise HTTPException(
            status_code=400,
            detail="All checklist steps must be completed before submitting.",
        )

    sub = (
        db.query(ChecklistAssignmentSubmission)
        .filter(
            ChecklistAssignmentSubmission.enrollment_id == enrollment.id,
            ChecklistAssignmentSubmission.template_id == tpl.id,
        )
        .first()
    )

    # Idempotency: if already verified, return existing record without double-awarding points
    if sub and sub.status == "verified":
        if sub.student_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden")
        track_name = None
        if tpl.track_id:
            tr = db.query(LearningTrack).filter(LearningTrack.id == tpl.track_id).first()
            track_name = tr.name if tr else None
        return _serialize_template(tpl, sub, track_name)

    now = datetime.utcnow()
    now_iso = now.isoformat() + "Z"
    evidence_payload = {
        "evidence_type": "checklist",
        "completed_steps": expected_steps,
        "submitted_at": now_iso,
    }

    needs_approval = bool(getattr(tpl, "require_approval", False))
    target_status = "submitted" if needs_approval else "verified"

    try:
        if not sub:
            sub = ChecklistAssignmentSubmission(
                template_id=tpl.id,
                enrollment_id=enrollment.id,
                student_id=current_user.id,
                status=target_status,
                evidence_type="DATA_EXPORT",
                evidence_data=json.dumps(evidence_payload),
                started_at=now,
                submitted_at=now,
                verified_at=None if needs_approval else now,
            )
            db.add(sub)
            db.flush()
        else:
            if sub.student_id != current_user.id:
                raise HTTPException(status_code=403, detail="Forbidden")
            sub.status = target_status
            sub.evidence_type = "DATA_EXPORT"
            sub.evidence_data = json.dumps(evidence_payload)
            if not sub.started_at:
                sub.started_at = now
            sub.submitted_at = now
            sub.verified_at = None if needs_approval else now
            sub.review_comments = None
            sub.updated_at = now

        if not needs_approval:
            points_reward = float(tpl.points_reward or 0.0)
            if points_reward > 0 and not sub.reward_awarded:
                credit_reward_points(
                    db=db,
                    user_id=current_user.id,
                    points=points_reward,
                    transaction_type="checklist_assignment",
                    reason=f"Completed checklist assignment: {tpl.title}",
                    related_entity_type="checklist_assignment",
                    related_entity_id=sub.id,
                    commit=False,
                    allow_multiple=False,
                )
                sub.points_earned = points_reward
                sub.reward_awarded = True

            if tpl.day_id:
                day_obj = db.query(LearningDay).filter(LearningDay.id == tpl.day_id).first()
                if day_obj:
                    check_and_update_day_progress(
                        db=db,
                        enrollment=enrollment,
                        day=day_obj,
                        actor=current_user,
                        commit=False,
                    )

        db.commit()
        db.refresh(sub)
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to submit checklist assignment: {exc}")

    track_name, day_obj = _get_template_context(db, tpl)
    return _serialize_template(tpl, sub, track_name, day_obj)


@router.get("/programs/{program_id}/checklist-submissions/pending")
def list_pending_checklist_submissions(
    program_id: str,
    current_user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    templates = (
        db.query(ChecklistAssignmentTemplate)
        .filter(ChecklistAssignmentTemplate.program_id == program_id)
        .all()
    )
    if not templates:
        return []
    tpl_map = {t.id: t for t in templates}
    subs = (
        db.query(ChecklistAssignmentSubmission)
        .filter(
            ChecklistAssignmentSubmission.template_id.in_(list(tpl_map.keys())),
            ChecklistAssignmentSubmission.status == "submitted",
        )
        .order_by(ChecklistAssignmentSubmission.submitted_at.asc())
        .all()
    )
    if not subs:
        return []
    student_ids = list({s.student_id for s in subs})
    students = {u.id: u for u in db.query(User).filter(User.id.in_(student_ids)).all()}
    day_ids = [t.day_id for t in templates if t.day_id]
    day_map = {d.id: d for d in db.query(LearningDay).filter(LearningDay.id.in_(day_ids)).all()} if day_ids else {}

    out = []
    for s in subs:
        tpl = tpl_map.get(s.template_id)
        st = students.get(s.student_id)
        d = day_map.get(tpl.day_id) if tpl and tpl.day_id else None
        out.append({
            "submission_id": s.id,
            "template_id": s.template_id,
            "template_title": tpl.title if tpl else "",
            "category": tpl.category if tpl else "",
            "day_id": tpl.day_id if tpl else None,
            "day_number": d.day_number if d else None,
            "day_title": d.title if d else None,
            "student_id": s.student_id,
            "student_name": st.full_name if st else "Student",
            "student_email": st.email if st else "",
            "submitted_at": s.submitted_at,
            "points_reward": float(tpl.points_reward or 0) if tpl else 0.0,
        })
    return out


@router.post("/checklist-assignments/submissions/{submission_id}/review")
def review_checklist_submission(
    submission_id: str,
    payload: ChecklistReviewRequest,
    current_user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    sub = (
        db.query(ChecklistAssignmentSubmission)
        .filter(ChecklistAssignmentSubmission.id == submission_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=404, detail="Checklist submission not found")

    tpl = (
        db.query(ChecklistAssignmentTemplate)
        .filter(ChecklistAssignmentTemplate.id == sub.template_id)
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Checklist template not found")

    enrollment = db.query(Enrollment).filter(Enrollment.id == sub.enrollment_id).first()
    if not enrollment:
        raise HTTPException(status_code=404, detail="Enrollment not found")

    now = datetime.utcnow()
    sub.reviewer_id = current_user.id
    sub.reviewed_at = now
    sub.review_comments = payload.review_comments.strip() if payload.review_comments else None
    sub.updated_at = now

    if payload.action == "approve":
        sub.status = "verified"
        sub.verified_at = now
        points_reward = float(tpl.points_reward or 0.0)
        if points_reward > 0 and not sub.reward_awarded:
            credit_reward_points(
                db=db,
                user_id=sub.student_id,
                points=points_reward,
                transaction_type="checklist_assignment",
                reason=f"Approved checklist assignment: {tpl.title}",
                related_entity_type="checklist_assignment",
                related_entity_id=sub.id,
                created_by_id=current_user.id,
                commit=False,
                allow_multiple=False,
            )
            sub.points_earned = points_reward
            sub.reward_awarded = True

        if tpl.day_id:
            day_obj = db.query(LearningDay).filter(LearningDay.id == tpl.day_id).first()
            if day_obj:
                check_and_update_day_progress(
                    db=db,
                    enrollment=enrollment,
                    day=day_obj,
                    actor=current_user,
                    commit=False,
                )
    else:
        sub.status = "rejected"

    db.commit()
    db.refresh(sub)

    track_name, day_obj = _get_template_context(db, tpl)
    return _serialize_template(tpl, sub, track_name, day_obj)
