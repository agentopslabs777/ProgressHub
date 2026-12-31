from collections import defaultdict
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from backend.app.db.session import get_db
from backend.app.models.models import (
    InterviewToolkit,
    InterviewToolkitAssignment,
    InterviewToolkitDay,
    InterviewToolkitDayCompletion,
    InterviewToolkitItem,
    InterviewToolkitModule,
    User,
)
from backend.app.permissions.permissions import get_current_user, log_audit, require_admin

router = APIRouter(tags=["Interview Tool Kits"])


class ToolkitItemInput(BaseModel):
    item_type: str = Field(default="custom")  # concept_explorer, knowledge_check, quick_revision, custom
    title: str = Field(..., min_length=1, max_length=255)
    url: Optional[str] = None
    notes: Optional[str] = None
    display_order: Optional[int] = None


class ToolkitModuleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    order_index: Optional[int] = None


class ToolkitModuleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    order_index: Optional[int] = None


class ToolkitDayCreate(BaseModel):
    day_number: Optional[int] = None
    module_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    published: bool = True
    items: List[ToolkitItemInput] = Field(default_factory=list)


class ToolkitCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    status: str = Field(default="published")


class ToolkitUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None


class ToolkitAssignRequest(BaseModel):
    student_ids: List[str] = Field(default_factory=list)


def _serialize_item(item: InterviewToolkitItem) -> dict:
    return {
        "id": item.id,
        "day_id": item.day_id,
        "item_type": item.item_type,
        "title": item.title,
        "url": item.url,
        "notes": item.notes,
        "display_order": item.display_order,
    }


def _load_toolkit_options():
    return (
        selectinload(InterviewToolkit.modules),
        selectinload(InterviewToolkit.days).selectinload(InterviewToolkitDay.items),
    )


def _serialize_toolkit_detail(
    tk: InterviewToolkit,
    completed_day_ids: set,
    is_student: bool,
    assigned_students: Optional[List[dict]] = None,
    assigned_count: Optional[int] = None,
) -> dict:
    days_out = []
    prev_completed_by_group: dict = {}
    module_order_map = {m.id: m.order_index for m in tk.modules}
    sorted_days = sorted(
        tk.days,
        key=lambda d: (
            module_order_map.get(d.module_id, 10**9) if d.module_id else 10**9,
            d.day_number,
            d.created_at,
        ),
    )
    if is_student:
        sorted_days = [d for d in sorted_days if d.published]

    days_by_module = defaultdict(list)
    for day in sorted_days:
        group_key = day.module_id
        prev_completed = prev_completed_by_group.get(group_key, True)
        is_completed = day.id in completed_day_ids
        is_unlocked = True if (not is_student or prev_completed) else False
        day_payload = {
            "id": day.id,
            "toolkit_id": day.toolkit_id,
            "module_id": day.module_id,
            "day_number": day.day_number,
            "title": day.title,
            "description": day.description,
            "published": day.published,
            "completed": is_completed,
            "unlocked": is_unlocked,
            "items": [_serialize_item(it) for it in sorted(day.items, key=lambda i: i.display_order)],
        }
        days_out.append(day_payload)
        if day.module_id:
            days_by_module[day.module_id].append(day_payload)
        prev_completed_by_group[group_key] = is_completed

    sorted_modules = sorted(tk.modules, key=lambda m: (m.order_index, m.created_at))
    modules_out = [
        {
            "id": m.id,
            "toolkit_id": m.toolkit_id,
            "name": m.name,
            "description": m.description,
            "order_index": m.order_index,
            "days": sorted(days_by_module.get(m.id, []), key=lambda d: d["day_number"]),
        }
        for m in sorted_modules
    ]

    total_days = len(days_out)
    completed_days = sum(1 for d in days_out if d["completed"])
    return {
        "id": tk.id,
        "title": tk.title,
        "description": tk.description,
        "status": tk.status,
        "created_at": tk.created_at,
        "total_days": total_days,
        "completed_days": completed_days,
        "progress": round((completed_days / total_days) * 100) if total_days > 0 else 0,
        "assigned_count": assigned_count if assigned_count is not None else (len(assigned_students) if assigned_students is not None else 0),
        "assigned_students": assigned_students if assigned_students is not None else [],
        "modules": modules_out,
        "days": days_out,
    }


@router.get("/interview-toolkits")
def list_interview_toolkits(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(InterviewToolkit)
    if current_user.role == "student":
        assigned_ids = [
            a.toolkit_id
            for a in db.query(InterviewToolkitAssignment)
            .filter(InterviewToolkitAssignment.student_id == current_user.id)
            .all()
        ]
        if not assigned_ids:
            return []
        query = query.filter(
            InterviewToolkit.status == "published",
            InterviewToolkit.id.in_(assigned_ids),
        )
    toolkits = (
        query.options(*_load_toolkit_options())
        .order_by(InterviewToolkit.created_at.desc())
        .all()
    )

    completed_day_ids = set()
    if current_user.role == "student" and toolkits:
        all_day_ids = [d.id for tk in toolkits for d in tk.days]
        if all_day_ids:
            completed_day_ids = {
                c.day_id
                for c in db.query(InterviewToolkitDayCompletion.day_id)
                .filter(
                    InterviewToolkitDayCompletion.student_id == current_user.id,
                    InterviewToolkitDayCompletion.day_id.in_(all_day_ids),
                )
                .all()
            }

    is_student = current_user.role == "student"
    counts_by_tk = {}
    if not is_student and toolkits:
        for a in db.query(InterviewToolkitAssignment).filter(
            InterviewToolkitAssignment.toolkit_id.in_([t.id for t in toolkits])
        ).all():
            counts_by_tk[a.toolkit_id] = counts_by_tk.get(a.toolkit_id, 0) + 1

    return [
        _serialize_toolkit_detail(
            tk,
            completed_day_ids,
            is_student,
            assigned_count=counts_by_tk.get(tk.id, 0),
        )
        for tk in toolkits
    ]


@router.post("/interview-toolkits", status_code=201)
def create_interview_toolkit(
    data: ToolkitCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = InterviewToolkit(
        title=data.title.strip(),
        description=data.description.strip() if data.description else None,
        status=data.status or "published",
        created_by_id=current_user.id,
    )
    db.add(tk)
    db.commit()
    db.refresh(tk)

    log_audit(
        db=db,
        actor=current_user,
        action="CREATE_INTERVIEW_TOOLKIT",
        target_type="interview_toolkit",
        target_id=tk.id,
        details=f"Created Interview Tool Kit '{tk.title}'",
    )
    return _serialize_toolkit_detail(tk, set(), False)


@router.get("/interview-toolkits/{toolkit_id}")
def get_interview_toolkit(
    toolkit_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")
    if current_user.role == "student":
        if tk.status != "published":
            raise HTTPException(status_code=404, detail="Interview Tool Kit not found")
        assigned = (
            db.query(InterviewToolkitAssignment)
            .filter(
                InterviewToolkitAssignment.toolkit_id == tk.id,
                InterviewToolkitAssignment.student_id == current_user.id,
            )
            .first()
        )
        if not assigned:
            raise HTTPException(status_code=403, detail="This Interview Tool Kit has not been assigned to you.")

    completed_day_ids = set()
    assigned_students = []
    if current_user.role == "student":
        day_ids = [d.id for d in tk.days]
        if day_ids:
            completed_day_ids = {
                c.day_id
                for c in db.query(InterviewToolkitDayCompletion)
                .filter(
                    InterviewToolkitDayCompletion.student_id == current_user.id,
                    InterviewToolkitDayCompletion.day_id.in_(day_ids),
                )
                .all()
            }
    else:
        assigns = (
            db.query(InterviewToolkitAssignment)
            .filter(InterviewToolkitAssignment.toolkit_id == tk.id)
            .all()
        )
        if assigns:
            s_map = {
                u.id: u
                for u in db.query(User)
                .filter(User.id.in_([a.student_id for a in assigns]))
                .all()
            }
            for a in assigns:
                u = s_map.get(a.student_id)
                if u:
                    assigned_students.append({
                        "id": u.id,
                        "full_name": u.full_name,
                        "email": u.email,
                        "assigned_at": a.assigned_at,
                    })

    return _serialize_toolkit_detail(
        tk,
        completed_day_ids,
        current_user.role == "student",
        assigned_students=assigned_students,
    )


@router.patch("/interview-toolkits/{toolkit_id}")
def update_interview_toolkit(
    toolkit_id: str,
    data: ToolkitUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")
    if data.title is not None:
        tk.title = data.title.strip()
    if data.description is not None:
        tk.description = data.description.strip() if data.description else None
    if data.status is not None:
        tk.status = data.status
    tk.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(tk)
    return _serialize_toolkit_detail(tk, set(), False)


@router.delete("/interview-toolkits/{toolkit_id}")
def delete_interview_toolkit(
    toolkit_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")
    db.delete(tk)
    db.commit()
    return {"status": "deleted", "id": toolkit_id}


@router.post("/interview-toolkits/{toolkit_id}/modules", status_code=201)
def add_toolkit_module(
    toolkit_id: str,
    data: ToolkitModuleCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    order_index = data.order_index
    if order_index is None:
        order_index = len(tk.modules) + 1

    module = InterviewToolkitModule(
        toolkit_id=tk.id,
        name=data.name.strip(),
        description=data.description.strip() if data.description else None,
        order_index=order_index,
    )
    db.add(module)
    db.commit()
    db.refresh(tk)
    return _serialize_toolkit_detail(tk, set(), False)


@router.patch("/interview-toolkit-modules/{module_id}")
def update_toolkit_module(
    module_id: str,
    data: ToolkitModuleUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    module = db.query(InterviewToolkitModule).filter(InterviewToolkitModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")
    if data.name is not None:
        module.name = data.name.strip()
    if data.description is not None:
        module.description = data.description.strip() if data.description else None
    if data.order_index is not None:
        module.order_index = data.order_index
    db.commit()
    tk = db.query(InterviewToolkit).filter(InterviewToolkit.id == module.toolkit_id).first()
    return _serialize_toolkit_detail(tk, set(), False)


@router.delete("/interview-toolkit-modules/{module_id}")
def delete_toolkit_module(
    module_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    module = db.query(InterviewToolkitModule).filter(InterviewToolkitModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")
    db.delete(module)
    db.commit()
    return {"status": "deleted", "id": module_id}


@router.post("/interview-toolkits/{toolkit_id}/days", status_code=201)
def add_toolkit_day(
    toolkit_id: str,
    data: ToolkitDayCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    if data.module_id:
        module = (
            db.query(InterviewToolkitModule)
            .filter(
                InterviewToolkitModule.id == data.module_id,
                InterviewToolkitModule.toolkit_id == tk.id,
            )
            .first()
        )
        if not module:
            raise HTTPException(status_code=404, detail="Module not found in this Interview Tool Kit")

    day_num = data.day_number
    if day_num is None:
        day_num = len(tk.days) + 1

    day = InterviewToolkitDay(
        toolkit_id=tk.id,
        module_id=data.module_id,
        day_number=day_num,
        title=data.title.strip(),
        description=data.description.strip() if data.description else None,
        published=data.published,
    )
    db.add(day)
    db.flush()

    for idx, it in enumerate(data.items):
        db.add(
            InterviewToolkitItem(
                day_id=day.id,
                item_type=it.item_type or "custom",
                title=it.title.strip(),
                url=it.url.strip() if it.url else None,
                notes=it.notes.strip() if it.notes else None,
                display_order=it.display_order or (idx + 1),
            )
        )

    db.commit()
    db.refresh(tk)
    return _serialize_toolkit_detail(tk, set(), False)


@router.delete("/interview-toolkit-days/{day_id}")
def delete_toolkit_day(
    day_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    day = db.query(InterviewToolkitDay).filter(InterviewToolkitDay.id == day_id).first()
    if not day:
        raise HTTPException(status_code=404, detail="Toolkit day not found")
    db.delete(day)
    db.commit()
    return {"status": "deleted", "id": day_id}


@router.post("/interview-toolkit-days/{day_id}/items", status_code=201)
def add_toolkit_item(
    day_id: str,
    data: ToolkitItemInput,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    day = db.query(InterviewToolkitDay).filter(InterviewToolkitDay.id == day_id).first()
    if not day:
        raise HTTPException(status_code=404, detail="Toolkit day not found")

    order = data.display_order or (len(day.items) + 1)
    item = InterviewToolkitItem(
        day_id=day.id,
        item_type=data.item_type or "custom",
        title=data.title.strip(),
        url=data.url.strip() if data.url else None,
        notes=data.notes.strip() if data.notes else None,
        display_order=order,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.patch("/interview-toolkit-items/{item_id}")
def update_toolkit_item(
    item_id: str,
    data: ToolkitItemInput,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.query(InterviewToolkitItem).filter(InterviewToolkitItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Toolkit item not found")
    item.item_type = data.item_type or item.item_type
    item.title = data.title.strip()
    item.url = data.url.strip() if data.url else None
    item.notes = data.notes.strip() if data.notes else None
    if data.display_order is not None:
        item.display_order = data.display_order
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.delete("/interview-toolkit-items/{item_id}")
def delete_toolkit_item(
    item_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.query(InterviewToolkitItem).filter(InterviewToolkitItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Toolkit item not found")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "id": item_id}


@router.post("/interview-toolkit-days/{day_id}/complete")
def complete_toolkit_day(
    day_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "student":
        raise HTTPException(status_code=403, detail="Only students can complete toolkit days")

    day = db.query(InterviewToolkitDay).filter(InterviewToolkitDay.id == day_id).first()
    if not day:
        raise HTTPException(status_code=404, detail="Toolkit day not found")

    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == day.toolkit_id)
        .first()
    )
    if not tk or tk.status != "published":
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    assigned = (
        db.query(InterviewToolkitAssignment)
        .filter(
            InterviewToolkitAssignment.toolkit_id == tk.id,
            InterviewToolkitAssignment.student_id == current_user.id,
        )
        .first()
    )
    if not assigned:
        raise HTTPException(status_code=403, detail="This Interview Tool Kit has not been assigned to you.")

    # Enforce sequential day unlock within the same module (or standalone group)
    module_published_days = sorted(
        [d for d in tk.days if d.published and d.module_id == day.module_id],
        key=lambda d: (d.day_number, d.created_at),
    )
    all_day_ids = [d.id for d in tk.days]
    completed_day_ids = {
        c.day_id
        for c in db.query(InterviewToolkitDayCompletion)
        .filter(
            InterviewToolkitDayCompletion.student_id == current_user.id,
            InterviewToolkitDayCompletion.day_id.in_(all_day_ids),
        )
        .all()
    }

    for idx, d in enumerate(module_published_days):
        if d.id == day.id:
            if idx > 0 and module_published_days[idx - 1].id not in completed_day_ids:
                raise HTTPException(
                    status_code=403,
                    detail="Please complete the previous day in this module first to unlock this day.",
                )
            break

    if day.id not in completed_day_ids:
        db.add(
            InterviewToolkitDayCompletion(
                day_id=day.id,
                student_id=current_user.id,
            )
        )
        db.commit()
        completed_day_ids.add(day.id)

    return _serialize_toolkit_detail(tk, completed_day_ids, True)


@router.post("/interview-toolkits/{toolkit_id}/assign")
def assign_toolkit_to_students(
    toolkit_id: str,
    payload: ToolkitAssignRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tk = (
        db.query(InterviewToolkit)
        .options(*_load_toolkit_options())
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    existing_ids = {
        a.student_id
        for a in db.query(InterviewToolkitAssignment)
        .filter(InterviewToolkitAssignment.toolkit_id == tk.id)
        .all()
    }
    added = 0
    for sid in payload.student_ids:
        if sid in existing_ids:
            continue
        student = db.query(User).filter(User.id == sid, User.role == "student").first()
        if not student:
            continue
        db.add(
            InterviewToolkitAssignment(
                toolkit_id=tk.id,
                student_id=sid,
                assigned_by_id=current_user.id,
            )
        )
        added += 1

    db.commit()
    log_audit(
        db=db,
        actor=current_user,
        action="ASSIGN_INTERVIEW_TOOLKIT",
        target_type="interview_toolkit",
        target_id=tk.id,
        details=f"Assigned Interview Tool Kit '{tk.title}' to {added} student(s)",
    )
    return {"status": "assigned", "added": added}


@router.delete("/interview-toolkits/{toolkit_id}/assign/{student_id}")
def unassign_toolkit_student(
    toolkit_id: str,
    student_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = (
        db.query(InterviewToolkitAssignment)
        .filter(
            InterviewToolkitAssignment.toolkit_id == toolkit_id,
            InterviewToolkitAssignment.student_id == student_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Assignment not found")
    db.delete(row)
    db.commit()
    return {"status": "unassigned", "student_id": student_id}
