import io
import csv
from collections import defaultdict
from datetime import datetime
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from backend.app.db.session import get_db
from backend.app.models.models import (
    Enrollment, Program, LearningTrack, LearningDay, DayProgress,
    ChecklistTemplateItem, ChecklistCompletion, DailyTask, TaskSubmission,
    GoogleDriveSubmission, User,
    InterviewToolkit, InterviewToolkitAssignment, InterviewToolkitDay,
    InterviewToolkitDayCompletion, InterviewToolkitModule,
)
from backend.app.permissions.permissions import get_current_user, require_employee, require_admin
from backend.app.services.learning_engine import (
    calculate_enrollment_progress,
    calculate_enrollments_progress_map,
    get_track_days_status,
)

router = APIRouter(prefix="/reviews", tags=["Student Reviews & Performance"])

def _get_sorted_toolkit_days(tk: InterviewToolkit):
    module_order_map = {m.id: (m.order_index, m.created_at) for m in tk.modules}
    return sorted(
        [d for d in tk.days if d.published],
        key=lambda d: (
            module_order_map.get(d.module_id, (10**9, d.created_at))[0] if d.module_id else 10**9,
            d.day_number,
            d.created_at,
        ),
    )


def _get_toolkit_overview(db: Session, toolkit_id: str) -> dict:
    tk = db.query(InterviewToolkit).filter(InterviewToolkit.id == toolkit_id).first()
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    assignments = (
        db.query(InterviewToolkitAssignment)
        .options(joinedload(InterviewToolkitAssignment.student))
        .filter(InterviewToolkitAssignment.toolkit_id == tk.id)
        .all()
    )
    published_days = _get_sorted_toolkit_days(tk)
    day_ids = [d.id for d in published_days]
    total_days = len(published_days)
    total_modules = len(tk.modules)
    total_resources = sum(len(d.items) for d in published_days)

    student_ids = [a.student_id for a in assignments if a.student]
    completed_by_student: Dict[str, int] = defaultdict(int)
    if day_ids and student_ids:
        for sid, _ in (
            db.query(
                InterviewToolkitDayCompletion.student_id,
                InterviewToolkitDayCompletion.day_id,
            )
            .filter(
                InterviewToolkitDayCompletion.day_id.in_(day_ids),
                InterviewToolkitDayCompletion.student_id.in_(student_ids),
            )
            .all()
        ):
            completed_by_student[sid] += 1

    total_students = len(student_ids)
    active_students = sum(1 for a in assignments if a.student and a.student.status == "active")
    progresses = [
        round((completed_by_student.get(sid, 0) / total_days) * 100) if total_days > 0 else 0
        for sid in student_ids
    ]
    avg_progress = round(sum(progresses) / len(progresses), 1) if progresses else 0.0

    return {
        "item_type": "interview_toolkit",
        "total_students": total_students,
        "active_students": active_students,
        "avg_completion_rate": avg_progress,
        "pending_reviews_count": 0,
        "pending_task_submissions": 0,
        "pending_drive_submissions": 0,
        "total_days": total_days,
        "total_modules": total_modules,
        "total_resources": total_resources,
    }


def _get_toolkit_spreadsheet(
    db: Session,
    toolkit_id: str,
    student_id: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> dict:
    tk = (
        db.query(InterviewToolkit)
        .options(
            joinedload(InterviewToolkit.modules),
            joinedload(InterviewToolkit.days).joinedload(InterviewToolkitDay.items),
        )
        .filter(InterviewToolkit.id == toolkit_id)
        .first()
    )
    if not tk:
        raise HTTPException(status_code=404, detail="Interview Tool Kit not found")

    assignments = (
        db.query(InterviewToolkitAssignment)
        .options(
            joinedload(InterviewToolkitAssignment.student),
            joinedload(InterviewToolkitAssignment.assigned_by),
        )
        .filter(InterviewToolkitAssignment.toolkit_id == tk.id)
        .all()
    )

    sorted_modules = sorted(tk.modules, key=lambda m: (m.order_index, m.created_at))
    module_name_map = {m.id: m.name for m in sorted_modules}
    sorted_days = _get_sorted_toolkit_days(tk)
    day_ids = [d.id for d in sorted_days]
    total_days = len(sorted_days)

    student_ids = [a.student_id for a in assignments if a.student]
    completions_by_student: Dict[str, Dict[str, datetime]] = defaultdict(dict)
    if day_ids and student_ids:
        for c in (
            db.query(InterviewToolkitDayCompletion)
            .filter(
                InterviewToolkitDayCompletion.day_id.in_(day_ids),
                InterviewToolkitDayCompletion.student_id.in_(student_ids),
            )
            .all()
        ):
            completions_by_student[c.student_id][c.day_id] = c.completed_at

    enrolled_students = []
    seen_ids = set()
    for a in assignments:
        stu = a.student
        if not stu or stu.id in seen_ids:
            continue
        seen_ids.add(stu.id)
        done_count = len(completions_by_student.get(stu.id, {}))
        progress_pct = round((done_count / total_days) * 100) if total_days > 0 else 0
        enrolled_students.append({
            "id": stu.id,
            "name": stu.full_name,
            "email": stu.email,
            "program_id": None,
            "toolkit_id": tk.id,
            "enrollment_id": a.id,
            "status": stu.status,
            "progress": progress_pct,
            "completed_days": done_count,
            "total_days": total_days,
            "teacher_name": a.assigned_by.full_name if a.assigned_by else "Admin",
        })
    enrolled_students.sort(key=lambda s: s["name"].lower())

    columns = [
        {"key": "student_name", "label": "Student Name", "fixed": True},
        {"key": "student_email", "label": "Email", "fixed": True},
        {"key": "teacher_name", "label": "Assigned By"},
        {"key": "enrollment_status", "label": "Status"},
        {"key": "overall_progress", "label": "Overall Progress"},
        {"key": "completed_days", "label": "Days Completed"},
    ]
    for idx, d in enumerate(sorted_days):
        col_key = f"tk_day_{idx + 1}_status"
        mod_prefix = f"{module_name_map[d.module_id]} - " if d.module_id and d.module_id in module_name_map else ""
        columns.append({
            "key": col_key,
            "label": f"{mod_prefix}Day {d.day_number}: {d.title}",
            "day_id": d.id,
        })

    filtered_assignments = assignments
    if status_filter:
        filtered_assignments = [a for a in filtered_assignments if a.student and a.student.status == status_filter]
    if student_id:
        filtered_assignments = [a for a in filtered_assignments if a.student_id == student_id]

    search_lower = search.lower() if search else None
    rows = []
    for a in filtered_assignments:
        stu = a.student
        if not stu:
            continue
        if search_lower and search_lower not in stu.full_name.lower() and search_lower not in stu.email.lower():
            continue
        stu_done = completions_by_student.get(stu.id, {})
        done_count = len(stu_done)
        progress_pct = round((done_count / total_days) * 100) if total_days > 0 else 0
        row: Dict[str, Any] = {
            "enrollment_id": a.id,
            "student_id": stu.id,
            "student_name": stu.full_name,
            "student_email": stu.email,
            "teacher_name": a.assigned_by.full_name if a.assigned_by else "Admin",
            "enrollment_status": stu.status,
            "overall_progress": f"{progress_pct}%",
            "completed_days": f"{done_count}/{total_days}",
        }
        prev_completed_by_group: Dict[Optional[str], bool] = {}
        for idx, d in enumerate(sorted_days):
            is_comp = d.id in stu_done
            prev_comp = prev_completed_by_group.get(d.module_id, True)
            row[f"tk_day_{idx + 1}_status"] = "Completed" if is_comp else ("In Progress" if prev_comp else "Locked")
            prev_completed_by_group[d.module_id] = is_comp
        rows.append(row)

    # Module-grouped progress structure for the selected student (or overall if none selected)
    selected_done = completions_by_student.get(student_id, {}) if student_id else {}
    toolkit_modules = []
    day_payloads_by_group: Dict[Optional[str], List[dict]] = defaultdict(list)
    prev_completed_by_group: Dict[Optional[str], bool] = {}

    for d in sorted_days:
        group_key = d.module_id if d.module_id in module_name_map else None
        group_name = module_name_map.get(group_key, "General")
        is_comp = d.id in selected_done
        prev_comp = prev_completed_by_group.get(group_key, True)
        completed_at = selected_done.get(d.id)
        sorted_items = sorted(d.items, key=lambda it: it.display_order)
        day_payload = {
            "id": d.id,
            "day_number": d.day_number,
            "title": d.title,
            "description": d.description,
            "trackId": group_key or "general",
            "trackName": group_name,
            "completed": is_comp,
            "is_completed": is_comp,
            "is_unlocked": True if (not student_id or prev_comp) else False,
            "completed_at": completed_at.isoformat() if completed_at else None,
            "items_count": len(sorted_items),
            "items": [
                {
                    "id": it.id,
                    "item_type": it.item_type,
                    "title": it.title,
                    "url": it.url,
                    "notes": it.notes,
                }
                for it in sorted_items
            ],
        }
        day_payloads_by_group[group_key].append(day_payload)
        prev_completed_by_group[group_key] = is_comp

    for m in sorted_modules:
        m_days = day_payloads_by_group.get(m.id, [])
        toolkit_modules.append({
            "trackId": m.id,
            "id": m.id,
            "name": m.name,
            "totalDays": len(m_days),
            "completedDays": sum(1 for d in m_days if d["completed"]),
            "days": m_days,
        })
    if day_payloads_by_group.get(None):
        g_days = day_payloads_by_group[None]
        toolkit_modules.append({
            "trackId": "general",
            "id": "general",
            "name": "General",
            "totalDays": len(g_days),
            "completedDays": sum(1 for d in g_days if d["completed"]),
            "days": g_days,
        })

    student_day_rows = []
    if student_id:
        for mod in toolkit_modules:
            for d in mod["days"]:
                st = "Completed" if d["completed"] else ("In Progress" if d["is_unlocked"] else "Locked")
                res_summary = ", ".join(it["title"] for it in d["items"]) if d["items"] else "None"
                student_day_rows.append({
                    "day_id": d["id"],
                    "day_number": d["day_number"],
                    "submodule_name": f"Day {d['day_number']}: {d['title']}",
                    "track_name": mod["name"],
                    "status": st,
                    "completed_at": d["completed_at"] or "",
                    "resources": res_summary,
                })

    return {
        "item_type": "interview_toolkit",
        "toolkit_id": tk.id,
        "program_id": None,
        "program_name": tk.title,
        "columns": columns,
        "rows": rows,
        "total_rows": len(rows),
        "enrolled_students": enrolled_students,
        "student_day_rows": student_day_rows,
        "toolkit_modules": toolkit_modules,
    }


@router.get("/overview", response_model=dict)
def get_performance_overview(
    program_id: Optional[str] = None,
    toolkit_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role not in ("admin", "employee"):
        raise HTTPException(status_code=403, detail="Access denied")

    if toolkit_id:
        return _get_toolkit_overview(db, toolkit_id)

    enr_query = db.query(Enrollment)
    if current_user.role == "employee":
        enr_query = enr_query.filter(Enrollment.employee_id == current_user.id)
    if program_id:
        enr_query = enr_query.filter(Enrollment.program_id == program_id)

    enrollments = enr_query.all()
    total_students = len(enrollments)
    active_students = sum(1 for e in enrollments if e.status == "active")

    progress_map = calculate_enrollments_progress_map(db, enrollments)
    progresses = [progress_map.get(e.id, 0) for e in enrollments]
    avg_progress = round(sum(progresses) / len(progresses), 1) if progresses else 0.0

    # Pending task submissions
    task_sub_query = db.query(TaskSubmission).filter(TaskSubmission.status.in_(["submitted", "under_review"]))
    drive_sub_query = db.query(GoogleDriveSubmission).filter(GoogleDriveSubmission.status.in_(["submitted", "under_review"]))

    if current_user.role == "employee":
        emp_eids = [e.id for e in enrollments]
        if emp_eids:
            task_sub_query = task_sub_query.filter(TaskSubmission.enrollment_id.in_(emp_eids))
            drive_sub_query = drive_sub_query.filter(GoogleDriveSubmission.enrollment_id.in_(emp_eids))
            pending_tasks = task_sub_query.count()
            pending_drive = drive_sub_query.count()
        else:
            pending_tasks = 0
            pending_drive = 0
    else:
        pending_tasks = task_sub_query.count()
        pending_drive = drive_sub_query.count()

    return {
        "total_students": total_students,
        "active_students": active_students,
        "avg_completion_rate": avg_progress,
        "pending_reviews_count": pending_tasks + pending_drive,
        "pending_task_submissions": pending_tasks,
        "pending_drive_submissions": pending_drive
    }

@router.get("/spreadsheet", response_model=dict)
def get_performance_spreadsheet(
    program_id: Optional[str] = None,
    toolkit_id: Optional[str] = None,
    student_id: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role not in ("admin", "employee"):
        raise HTTPException(status_code=403, detail="Access denied")

    if toolkit_id:
        return _get_toolkit_spreadsheet(
            db=db,
            toolkit_id=toolkit_id,
            student_id=student_id,
            search=search,
            status_filter=status_filter,
        )

    # If program not specified, pick the first published or available program
    if not program_id:
        first_prog = db.query(Program).order_by(Program.created_at.desc()).first()
        if not first_prog:
            return {"columns": [], "rows": [], "program_name": "No Programs", "enrolled_students": []}
        target_program_id = first_prog.id
        program_name = first_prog.name
    else:
        prog = db.query(Program).filter(Program.id == program_id).first()
        if not prog:
            raise HTTPException(status_code=404, detail="Program not found")
        target_program_id = prog.id
        program_name = prog.name

    # Gather list of enrolled students for this program in one joined query
    base_students_query = (
        db.query(Enrollment)
        .options(joinedload(Enrollment.student), joinedload(Enrollment.employee))
        .filter(Enrollment.program_id == target_program_id)
    )
    if current_user.role == "employee":
        base_students_query = base_students_query.filter(Enrollment.employee_id == current_user.id)
    all_enrolled_records = base_students_query.all()

    # Batch compute progress for all enrollments in this program
    progress_map = calculate_enrollments_progress_map(db, all_enrolled_records)

    enrolled_students = []
    seen_ids = set()
    for e in all_enrolled_records:
        if e.student and e.student.id not in seen_ids:
            seen_ids.add(e.student.id)
            enrolled_students.append({
                "id": e.student.id,
                "name": e.student.full_name,
                "email": e.student.email,
                "program_id": e.program_id,
                "enrollment_id": e.id,
                "status": e.status,
                "progress": progress_map.get(e.id, 0),
                "teacher_name": e.employee.full_name if e.employee else "Unassigned"
            })
    # Sort students alphabetically by name
    enrolled_students.sort(key=lambda s: s["name"].lower())

    # Discover all tracks and days in 2 batched queries
    tracks = db.query(LearningTrack).filter(
        LearningTrack.program_id == target_program_id,
        LearningTrack.active == True
    ).order_by(LearningTrack.position.asc()).all()

    all_days = []
    track_ids = [t.id for t in tracks]
    if track_ids:
        days_by_track: Dict[str, List[LearningDay]] = defaultdict(list)
        for d in (
            db.query(LearningDay)
            .filter(LearningDay.track_id.in_(track_ids))
            .order_by(LearningDay.day_number.asc())
            .all()
        ):
            days_by_track[d.track_id].append(d)

        for t in tracks:
            for d in days_by_track.get(t.id, []):
                all_days.append({
                    "id": d.id,
                    "track_name": t.name,
                    "day_number": d.day_number,
                    "title": d.title
                })

    # Define base columns
    columns = [
        {"key": "student_name", "label": "Student Name", "fixed": True},
        {"key": "student_email", "label": "Email", "fixed": True},
        {"key": "teacher_name", "label": "Assigned Instructor"},
        {"key": "enrollment_status", "label": "Enrollment Status"},
        {"key": "overall_progress", "label": "Overall Progress"}
    ]

    # Dynamically append columns for each day
    for d in all_days:
        day_key = f"day_{d['day_number']}"
        columns.append({"key": f"{day_key}_status", "label": f"Day {d['day_number']} Status", "day_id": d["id"]})
        columns.append({"key": f"{day_key}_checklist", "label": f"Day {d['day_number']} Checklist", "day_id": d["id"]})
        columns.append({"key": f"{day_key}_task", "label": f"Day {d['day_number']} Assignment", "day_id": d["id"]})
        columns.append({"key": f"{day_key}_drive", "label": f"Day {d['day_number']} Student Link", "day_id": d["id"]})
        columns.append({"key": f"{day_key}_review", "label": f"Day {d['day_number']} Faculty Review", "day_id": d["id"]})

    # Filter enrollments in-memory (already loaded with student & employee)
    enrollments = all_enrolled_records
    if status_filter:
        enrollments = [e for e in enrollments if e.status == status_filter]
    if student_id:
        enrollments = [e for e in enrollments if e.student_id == student_id]

    enrollment_ids = [e.id for e in enrollments]
    day_ids = [d["id"] for d in all_days]

    # Batch-load all per-day metadata and per-enrollment progress/submissions
    cl_items_by_day: Dict[str, List[str]] = defaultdict(list)
    first_task_by_day: Dict[str, str] = {}
    if day_ids:
        for item_id, item_day_id in (
            db.query(ChecklistTemplateItem.id, ChecklistTemplateItem.day_id)
            .filter(
                ChecklistTemplateItem.day_id.in_(day_ids),
                ChecklistTemplateItem.active == True,
            )
            .all()
        ):
            cl_items_by_day[item_day_id].append(item_id)

        for task_id, task_day_id in (
            db.query(DailyTask.id, DailyTask.day_id)
            .filter(DailyTask.day_id.in_(day_ids))
            .all()
        ):
            if task_day_id not in first_task_by_day:
                first_task_by_day[task_day_id] = task_id

    dp_by_enr: Dict[str, Dict[str, DayProgress]] = defaultdict(dict)
    cl_done_by_enr: Dict[str, set] = defaultdict(set)
    task_subs_by_enr: Dict[str, Dict[str, TaskSubmission]] = defaultdict(dict)
    drive_subs_by_enr: Dict[str, Dict[str, GoogleDriveSubmission]] = defaultdict(dict)

    if enrollment_ids:
        for dp in (
            db.query(DayProgress)
            .filter(DayProgress.enrollment_id.in_(enrollment_ids))
            .all()
        ):
            dp_by_enr[dp.enrollment_id][dp.day_id] = dp

        for enr_id, item_id in (
            db.query(ChecklistCompletion.enrollment_id, ChecklistCompletion.item_id)
            .filter(
                ChecklistCompletion.enrollment_id.in_(enrollment_ids),
                ChecklistCompletion.completed == True,
            )
            .all()
        ):
            cl_done_by_enr[enr_id].add(item_id)

        for ts in (
            db.query(TaskSubmission)
            .filter(TaskSubmission.enrollment_id.in_(enrollment_ids))
            .all()
        ):
            task_subs_by_enr[ts.enrollment_id][ts.task_id] = ts

        for ds in (
            db.query(GoogleDriveSubmission)
            .filter(
                GoogleDriveSubmission.enrollment_id.in_(enrollment_ids),
                GoogleDriveSubmission.is_latest == True,
            )
            .all()
        ):
            drive_subs_by_enr[ds.enrollment_id][ds.day_id] = ds

    rows = []
    search_lower = search.lower() if search else None

    for enr in enrollments:
        stu = enr.student
        if not stu:
            continue

        if search_lower:
            if search_lower not in stu.full_name.lower() and search_lower not in stu.email.lower():
                continue

        progress_pct = progress_map.get(enr.id, 0)

        row: Dict[str, Any] = {
            "enrollment_id": enr.id,
            "student_id": stu.id,
            "student_name": stu.full_name,
            "student_email": stu.email,
            "teacher_name": enr.employee.full_name if enr.employee else "Unassigned",
            "enrollment_status": enr.status,
            "overall_progress": f"{progress_pct}%"
        }

        dp_records = dp_by_enr.get(enr.id, {})
        cl_completions = cl_done_by_enr.get(enr.id, set())
        task_subs = task_subs_by_enr.get(enr.id, {})
        drive_subs = drive_subs_by_enr.get(enr.id, {})

        for d in all_days:
            day_id = d["id"]
            day_num = d["day_number"]
            day_key = f"day_{day_num}"

            dp = dp_records.get(day_id)
            is_comp = dp.is_completed if dp else False

            # Checklist stats
            cl_item_ids = cl_items_by_day.get(day_id)
            if cl_item_ids:
                done_count = sum(1 for it_id in cl_item_ids if it_id in cl_completions)
                checklist_val = f"{done_count}/{len(cl_item_ids)}"
            else:
                checklist_val = "N/A"

            # Task status
            first_task_id = first_task_by_day.get(day_id)
            if first_task_id:
                ts = task_subs.get(first_task_id)
                task_val = ts.status if ts else "Not Submitted"
            else:
                task_val = "N/A"

            # Google Drive status
            ds = drive_subs.get(day_id)
            if ds:
                drive_val = f"{ds.status} ({ds.google_drive_url})"
                review_val = f"Rating: {ds.rating or 'N/A'} - {ds.review_comments or 'No remarks'}"
            else:
                drive_val = "Not Submitted"
                review_val = "Pending Review" if not is_comp else "Completed"

            status_val = "Completed" if is_comp else ("Pending Review" if (ds and ds.status in ("submitted", "under_review")) else "In Progress")

            row[f"{day_key}_status"] = status_val
            row[f"{day_key}_checklist"] = checklist_val
            row[f"{day_key}_task"] = task_val
            row[f"{day_key}_drive"] = drive_val
            row[f"{day_key}_review"] = review_val

        rows.append(row)

    # Compute dedicated Day-by-Day student rows for the selected student (reusing batched maps)
    student_day_rows = []
    if student_id and enrollments:
        target_enr = enrollments[0]
        dp_records = dp_by_enr.get(target_enr.id, {})
        drive_subs = drive_subs_by_enr.get(target_enr.id, {})

        for d in all_days:
            day_id = d["id"]
            day_num = d["day_number"]
            title = d["title"]
            dp = dp_records.get(day_id)
            ds = drive_subs.get(day_id)

            is_comp = dp.is_completed if dp else False

            if is_comp:
                st = "Completed"
            elif ds and ds.status in ("submitted", "under_review"):
                st = "Under Review"
            else:
                st = "In Progress"

            if dp and dp.quiz_score is not None:
                q_marks = f"{dp.quiz_score} / 100"
            elif dp and dp.quiz_completed:
                q_marks = "Completed (Score Pending)"
            else:
                q_marks = "Not Taken"

            if ds and ds.google_drive_url:
                asg_link = ds.google_drive_url
                asg_sub = f"Submitted (Attempt #{ds.attempt_number or 1})"
            else:
                asg_link = ""
                asg_sub = "Not Submitted"

            if ds and ds.reviewed_at:
                verdict = ds.status.upper() if ds.status else "REVIEWED"
                rev_text = f"{verdict} (Score: {ds.rating or 0}/100"
                if ds.additional_reward_points:
                    rev_text += f", +{ds.additional_reward_points} pts"
                rev_text += ")"
                if ds.review_comments:
                    rev_text += f" - {ds.review_comments}"
            elif ds:
                rev_text = "Pending Faculty Review"
            else:
                rev_text = "Pending Evaluation"

            student_day_rows.append({
                "day_id": day_id,
                "day_number": day_num,
                "submodule_name": f"Day {day_num}: {title}",
                "track_name": d["track_name"],
                "status": st,
                "quiz_marks": q_marks,
                "quiz_score": dp.quiz_score if dp else None,
                "assignment_link": asg_link,
                "assignment_submitted": asg_sub,
                "attempt_number": ds.attempt_number if ds else 1,
                "faculty_review": rev_text,
                "review_status": ds.status if ds else None,
                "rating": ds.rating if ds else None,
                "additional_points": ds.additional_reward_points if ds else 0,
                "review_comments": ds.review_comments if ds else None
            })

    return {
        "program_id": target_program_id,
        "program_name": program_name,
        "columns": columns,
        "rows": rows,
        "total_rows": len(rows),
        "enrolled_students": enrolled_students,
        "student_day_rows": student_day_rows
    }

@router.get("/spreadsheet/export")
def export_performance_csv(
    program_id: Optional[str] = None,
    toolkit_id: Optional[str] = None,
    student_id: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role not in ("admin", "employee"):
        raise HTTPException(status_code=403, detail="Access denied")

    data = get_performance_spreadsheet(
        program_id=program_id,
        toolkit_id=toolkit_id,
        student_id=student_id,
        search=search,
        status_filter=status_filter,
        current_user=current_user,
        db=db
    )
    columns = data["columns"]
    rows = data["rows"]
    student_day_rows = data.get("student_day_rows", [])
    program_name = data["program_name"].replace(" ", "_")

    output = io.StringIO()
    writer = csv.writer(output)

    # If exporting for a specific student on an Interview Tool Kit
    if toolkit_id and student_id and student_day_rows:
        headers = ["Module", "Day / Topic", "Status", "Completed At", "Resources"]
        writer.writerow(headers)
        for r in student_day_rows:
            writer.writerow([
                r.get("track_name", ""),
                r.get("submodule_name", ""),
                r.get("status", ""),
                r.get("completed_at", ""),
                r.get("resources", ""),
            ])
    # If exporting for a specific student on a Program, write the dedicated 5-column Day-by-Day worksheet
    elif student_id and student_day_rows:
        headers = ["Submodule Name", "Status", "Quiz Marks", "Assignment Link", "Faculty Review"]
        writer.writerow(headers)
        for r in student_day_rows:
            writer.writerow([
                r.get("submodule_name", ""),
                r.get("status", ""),
                r.get("quiz_marks", ""),
                r.get("assignment_link", "") or r.get("assignment_submitted", ""),
                r.get("faculty_review", "")
            ])
    else:
        # Write general multi-student CSV
        headers = [col["label"] for col in columns]
        writer.writerow(headers)
        for r in rows:
            row_values = [str(r.get(col["key"], "")) for col in columns]
            writer.writerow(row_values)

    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=performance_report_{program_name}.csv"
        }
    )
