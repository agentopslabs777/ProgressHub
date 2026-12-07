import secrets
from fastapi.testclient import TestClient

from backend.app.core.security import get_password_hash
from backend.app.db.session import SessionLocal
from backend.app.main import app, init_db
from backend.app.models.models import Enrollment, LearningDay, LearningTrack, Program, RewardWallet, User

client = TestClient(app)


def _ensure_admin_headers():
    init_db()
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.email == "admin@training.local").first()
        if not admin:
            admin = User(
                email="admin@training.local",
                full_name="Test Admin",
                password_hash=get_password_hash("AdminPass123!"),
                role="admin",
                status="active",
            )
            db.add(admin)
            db.commit()
    finally:
        db.close()

    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@training.local", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_student_and_login(email_prefix: str):
    suffix = secrets.token_hex(4)
    email = f"{email_prefix}_{suffix}@test.local"
    password = "StudentPass123!"
    db = SessionLocal()
    try:
        user = User(
            email=email,
            full_name=f"Student {suffix}",
            password_hash=get_password_hash(password),
            role="student",
            status="active",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    finally:
        db.close()

    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return user_id, {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_checklist_assignments_end_to_end_and_security():
    admin_headers = _ensure_admin_headers()
    student_id, student_headers = _create_student_and_login("chk_student")
    _, other_student_headers = _create_student_and_login("other_student")

    suffix = secrets.token_hex(4)
    db = SessionLocal()
    try:
        prog = Program(
            name=f"Job Hunting Playbook {suffix}",
            code=f"JHP_{suffix}",
            description="Test program",
            status="published",
        )
        db.add(prog)
        db.commit()
        db.refresh(prog)
        prog_id = prog.id

        enr = Enrollment(
            student_id=student_id,
            program_id=prog_id,
            status="active",
        )
        db.add(enr)
        db.commit()
    finally:
        db.close()

    # 1. Non-admin cannot create a checklist assignment
    forbidden_res = client.post(
        f"/api/v1/programs/{prog_id}/checklist-assignments",
        headers=student_headers,
        json={
            "category": "LinkedIn Profile",
            "title": "Unauthorized",
            "instructions": ["Step 1"],
        },
    )
    assert forbidden_res.status_code == 403

    # 2. Admin can create multiple checklist assignments
    steps_1 = [
        "Identify relevant industry keywords matching your role.",
        "Analyze top LinkedIn profiles for headline inspiration.",
        "Draft a headline emphasizing expertise and achievements.",
    ]
    res1 = client.post(
        f"/api/v1/programs/{prog_id}/checklist-assignments",
        headers=admin_headers,
        json={
            "category": "LinkedIn Profile",
            "title": "03.Write a Compelling Headline",
            "description": "Create compelling headline with keywords",
            "instructions": steps_1,
            "points_reward": 10,
            "estimated_minutes": 30,
            "difficulty": "medium",
        },
    )
    assert res1.status_code == 201
    tpl1 = res1.json()
    assert tpl1["instructions"] == steps_1

    res2 = client.post(
        f"/api/v1/programs/{prog_id}/checklist-assignments",
        headers=admin_headers,
        json={
            "category": "Resume Profile",
            "title": "01.Format Resume Header",
            "instructions": ["Add full name and contact details", "Add LinkedIn URL"],
            "points_reward": 15,
            "estimated_minutes": 20,
            "difficulty": "easy",
        },
    )
    assert res2.status_code == 201

    # 3. Unenrolled student cannot start or submit
    unauth_start = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/start",
        headers=other_student_headers,
    )
    assert unauth_start.status_code == 403

    # 3b. LinkedIn Profile task (tpl1) is LOCKED until Resume Profile task (res2) is completed!
    tpl2 = res2.json()
    locked_linkedin = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/start",
        headers=student_headers,
    )
    assert locked_linkedin.status_code == 403

    # Complete Resume Profile task (tpl2) first -> unlocks LinkedIn Profile task (tpl1)
    start_r = client.post(f"/api/v1/checklist-assignments/{tpl2['id']}/start", headers=student_headers)
    assert start_r.status_code == 200
    sub_r = client.post(
        f"/api/v1/checklist-assignments/{tpl2['id']}/submit",
        headers=student_headers,
        json={"completed_steps": ["Add full name and contact details", "Add LinkedIn URL"]},
    )
    assert sub_r.status_code == 200
    assert sub_r.json()["assignment"]["status"] == "verified"

    # 4. Enrolled student starts LinkedIn Profile assignment now that Resume Profile is done
    start_res = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/start",
        headers=student_headers,
    )
    assert start_res.status_code == 200
    assert start_res.json()["assignment"]["status"] == "started"

    # 5. Empty or partially checked submission must fail
    empty_res = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/submit",
        headers=student_headers,
        json={"completed_steps": []},
    )
    assert empty_res.status_code == 400

    partial_res = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/submit",
        headers=student_headers,
        json={"completed_steps": [steps_1[0]]},
    )
    assert partial_res.status_code == 400

    # 6. Full submission persists evidence, marks verified, and awards points once
    submit_res = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/submit",
        headers=student_headers,
        json={"completed_steps": steps_1},
    )
    assert submit_res.status_code == 200
    submitted_data = submit_res.json()
    assert submitted_data["assignment"]["status"] == "verified"
    assert submitted_data["assignment"]["points_earned"] == 10.0
    assert submitted_data["assignment"]["reward_awarded"] is True
    assert submitted_data["assignment"]["evidence"]["evidence_type"] == "checklist"
    assert submitted_data["assignment"]["evidence"]["completed_steps"] == steps_1
    assert submitted_data["assignment"]["evidence"]["submitted_at"]

    # 7. Duplicate submission is idempotent and does not award points twice
    dup_res = client.post(
        f"/api/v1/checklist-assignments/{tpl1['id']}/submit",
        headers=student_headers,
        json={"completed_steps": steps_1},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["assignment"]["status"] == "verified"

    db = SessionLocal()
    try:
        wallet = db.query(RewardWallet).filter(RewardWallet.user_id == student_id).first()
        assert wallet is not None
        assert float(wallet.balance) == 25.0
    finally:
        db.close()


def test_day_by_day_checklist_auto_and_teacher_approval():
    admin_headers = _ensure_admin_headers()
    student_id, student_headers = _create_student_and_login("day_chk_student")

    suffix = secrets.token_hex(4)
    db = SessionLocal()
    try:
        prog = Program(
            name=f"Day By Day Program {suffix}",
            code=f"DBD_{suffix}",
            description="Test day unlock",
            status="published",
        )
        db.add(prog)
        db.flush()

        track = LearningTrack(program_id=prog.id, name="Module 1", position=1)
        db.add(track)
        db.flush()

        day1 = LearningDay(track_id=track.id, day_number=1, title="Day 1", published=True)
        day2 = LearningDay(track_id=track.id, day_number=2, title="Day 2", published=True)
        day3 = LearningDay(track_id=track.id, day_number=3, title="Day 3", published=True)
        db.add_all([day1, day2, day3])
        db.flush()

        enr = Enrollment(student_id=student_id, program_id=prog.id, status="active")
        db.add(enr)
        db.commit()
        prog_id, track_id, day1_id, day2_id, day3_id = prog.id, track.id, day1.id, day2.id, day3.id
    finally:
        db.close()

    # 1. Auto-approval checklist on Day 1
    auto_tpl = client.post(
        f"/api/v1/programs/{prog_id}/checklist-assignments",
        headers=admin_headers,
        json={
            "track_id": track_id,
            "day_id": day1_id,
            "category": "LinkedIn Profile",
            "title": "Day 1 Auto Checklist",
            "instructions": ["Step A"],
            "points_reward": 5,
            "require_approval": False,
        },
    ).json()

    # Submit Day 1 Auto checklist -> Day 1 completes & Day 2 unlocks immediately
    sub1 = client.post(
        f"/api/v1/checklist-assignments/{auto_tpl['id']}/submit",
        headers=student_headers,
        json={"completed_steps": ["Step A"]},
    )
    assert sub1.status_code == 200
    assert sub1.json()["assignment"]["status"] == "verified"

    progress_res = client.get(f"/api/v1/student/programs/{prog_id}/progress", headers=student_headers)
    assert progress_res.status_code == 200
    days_after_d1 = progress_res.json()[0]["days"]
    assert days_after_d1[0]["completed"] is True
    assert days_after_d1[1]["status"] == "available"  # Day 2 unlocked!
    assert days_after_d1[2]["status"] == "locked"     # Day 3 still locked

    # 2. Teacher-approval checklist on Day 2
    teacher_tpl = client.post(
        f"/api/v1/programs/{prog_id}/checklist-assignments",
        headers=admin_headers,
        json={
            "track_id": track_id,
            "day_id": day2_id,
            "category": "Resume Profile",
            "title": "Day 2 Teacher Approval Checklist",
            "instructions": ["Step B"],
            "points_reward": 15,
            "require_approval": True,
        },
    ).json()

    sub2 = client.post(
        f"/api/v1/checklist-assignments/{teacher_tpl['id']}/submit",
        headers=student_headers,
        json={"completed_steps": ["Step B"]},
    )
    assert sub2.status_code == 200
    sub2_data = sub2.json()["assignment"]
    assert sub2_data["status"] == "submitted"
    assert sub2_data["reward_awarded"] is False

    # Day 3 must still be locked until teacher approves
    progress_pending = client.get(f"/api/v1/student/programs/{prog_id}/progress", headers=student_headers).json()
    assert progress_pending[0]["days"][1]["status"] == "pending_review"
    assert progress_pending[0]["days"][2]["status"] == "locked"

    # Teacher approves -> Day 2 completes, points awarded, Day 3 unlocks!
    rev = client.post(
        f"/api/v1/checklist-assignments/submissions/{sub2_data['id']}/review",
        headers=admin_headers,
        json={"action": "approve", "review_comments": "Great job!"},
    )
    assert rev.status_code == 200
    assert rev.json()["assignment"]["status"] == "verified"
    assert rev.json()["assignment"]["reward_awarded"] is True

    progress_approved = client.get(f"/api/v1/student/programs/{prog_id}/progress", headers=student_headers).json()
    assert progress_approved[0]["days"][1]["completed"] is True
    assert progress_approved[0]["days"][2]["status"] == "available"
    assert day3_id == progress_approved[0]["days"][2]["id"]
