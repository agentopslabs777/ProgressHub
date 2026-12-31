import secrets
from fastapi.testclient import TestClient

from backend.app.core.security import get_password_hash
from backend.app.db.session import SessionLocal
from backend.app.main import app, init_db
from backend.app.models.models import User

client = TestClient(app)


def _get_admin_headers():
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
    res = client.post("/api/v1/auth/login", json={"email": "admin@training.local", "password": "AdminPass123!"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_student_headers():
    suffix = secrets.token_hex(4)
    email = f"tk_student_{suffix}@test.local"
    password = "StudentPass123!"
    db = SessionLocal()
    try:
        user = User(
            email=email,
            full_name=f"TK Student {suffix}",
            password_hash=get_password_hash(password),
            role="student",
            status="active",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return uid, {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_interview_toolkit_day_wise_unlock_and_custom_items():
    admin_headers = _get_admin_headers()
    student_id, student_headers = _create_student_headers()
    suffix = secrets.token_hex(4)

    # 1. Admin creates Interview Tool Kit
    tk_res = client.post(
        "/api/v1/interview-toolkits",
        headers=admin_headers,
        json={"title": f"DSA Interview Tool Kit {suffix}", "description": "Concept links"},
    )
    assert tk_res.status_code == 201
    tk_id = tk_res.json()["id"]

    # 2. Admin adds Day 1 with 3 preset links + 1 custom link
    d1_res = client.post(
        f"/api/v1/interview-toolkits/{tk_id}/days",
        headers=admin_headers,
        json={
            "day_number": 1,
            "title": "Arrays & Hashing",
            "items": [
                {"item_type": "concept_explorer", "title": "Interactive Concept Explorer", "url": "https://example.com/concept"},
                {"item_type": "knowledge_check", "title": "Knowledge Check", "url": "https://example.com/quiz"},
                {"item_type": "quick_revision", "title": "Quick Revision & Interview Prep", "url": "https://example.com/rev"},
                {"item_type": "custom", "title": "Cheat Sheet PDF", "url": "https://example.com/sheet"},
            ],
        },
    )
    assert d1_res.status_code == 201

    # 3. Admin adds Day 2
    d2_res = client.post(
        f"/api/v1/interview-toolkits/{tk_id}/days",
        headers=admin_headers,
        json={
            "day_number": 2,
            "title": "Two Pointers",
            "items": [
                {"item_type": "concept_explorer", "title": "Interactive Concept Explorer", "url": "https://example.com/d2"},
            ],
        },
    )
    assert d2_res.status_code == 201
    days = d2_res.json()["days"]
    day1_id, day2_id = days[0]["id"], days[1]["id"]
    assert len(days[0]["items"]) == 4

    # 4. Unassigned student cannot see or access the toolkit
    unassigned_list = client.get("/api/v1/interview-toolkits", headers=student_headers)
    assert unassigned_list.status_code == 200
    assert all(t["id"] != tk_id for t in unassigned_list.json())

    unassigned_get = client.get(f"/api/v1/interview-toolkits/{tk_id}", headers=student_headers)
    assert unassigned_get.status_code == 403

    # 5. Admin assigns toolkit to student
    assign_res = client.post(
        f"/api/v1/interview-toolkits/{tk_id}/assign",
        headers=admin_headers,
        json={"student_ids": [student_id]},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["added"] == 1

    # 6. Assigned student sees Day 1 unlocked and Day 2 locked
    st_get = client.get(f"/api/v1/interview-toolkits/{tk_id}", headers=student_headers)
    assert st_get.status_code == 200
    st_days = st_get.json()["days"]
    assert st_days[0]["unlocked"] is True
    assert st_days[0]["completed"] is False
    assert st_days[1]["unlocked"] is False

    # 7. Student cannot complete Day 2 before Day 1
    early_d2 = client.post(f"/api/v1/interview-toolkit-days/{day2_id}/complete", headers=student_headers)
    assert early_d2.status_code == 403

    # 8. Student completes Day 1 -> Day 2 unlocks!
    comp_d1 = client.post(f"/api/v1/interview-toolkit-days/{day1_id}/complete", headers=student_headers)
    assert comp_d1.status_code == 200
    updated_days = comp_d1.json()["days"]
    assert updated_days[0]["completed"] is True
    assert updated_days[1]["unlocked"] is True

    # 9. Module creation, day inside module, update, and delete
    mod_res = client.post(
        f"/api/v1/interview-toolkits/{tk_id}/modules",
        headers=admin_headers,
        json={"name": "Module 1: Core Foundations", "description": "Basics"},
    )
    assert mod_res.status_code == 201
    mod_id = mod_res.json()["modules"][0]["id"]

    mod_day_res = client.post(
        f"/api/v1/interview-toolkits/{tk_id}/days",
        headers=admin_headers,
        json={"module_id": mod_id, "day_number": 1, "title": "Trees & Graphs"},
    )
    assert mod_day_res.status_code == 201
    assert len(mod_day_res.json()["modules"][0]["days"]) == 1
    assert mod_day_res.json()["modules"][0]["days"][0]["module_id"] == mod_id

    # Student should see Day 1 of this module unlocked independently of standalone days
    st_mod_get = client.get(f"/api/v1/interview-toolkits/{tk_id}", headers=student_headers)
    assert st_mod_get.status_code == 200
    assert st_mod_get.json()["modules"][0]["days"][0]["unlocked"] is True

    mod_patch = client.patch(
        f"/api/v1/interview-toolkit-modules/{mod_id}",
        headers=admin_headers,
        json={"name": "Module 1: Updated"},
    )
    assert mod_patch.status_code == 200
    assert mod_patch.json()["modules"][0]["name"] == "Module 1: Updated"

    # 10. Reviews overview, spreadsheet, and CSV export include Interview Tool Kit progress
    ov_res = client.get(f"/api/v1/reviews/overview?toolkit_id={tk_id}", headers=admin_headers)
    assert ov_res.status_code == 200
    ov = ov_res.json()
    assert ov["item_type"] == "interview_toolkit"
    assert ov["total_students"] == 1
    assert ov["total_days"] == 3
    assert ov["total_modules"] == 1
    assert ov["avg_completion_rate"] == 33.0

    sp_res = client.get(
        f"/api/v1/reviews/spreadsheet?toolkit_id={tk_id}&student_id={student_id}",
        headers=admin_headers,
    )
    assert sp_res.status_code == 200
    sp = sp_res.json()
    assert sp["item_type"] == "interview_toolkit"
    assert len(sp["enrolled_students"]) == 1
    assert sp["enrolled_students"][0]["progress"] == 33
    assert sp["enrolled_students"][0]["completed_days"] == 1
    assert len(sp["student_day_rows"]) == 3
    assert len(sp["toolkit_modules"]) == 2  # 1 module + General (standalone days)

    csv_res = client.get(
        f"/api/v1/reviews/spreadsheet/export?toolkit_id={tk_id}&student_id={student_id}",
        headers=admin_headers,
    )
    assert csv_res.status_code == 200
    assert "Module,Day / Topic,Status,Completed At,Resources" in csv_res.text

    mod_del = client.delete(f"/api/v1/interview-toolkit-modules/{mod_id}", headers=admin_headers)
    assert mod_del.status_code == 200

    # Cleanup toolkit and test student so no dummy data remains
    client.delete(f"/api/v1/interview-toolkits/{tk_id}", headers=admin_headers)
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.id == student_id).first()
        if u:
            db.delete(u)
            db.commit()
    finally:
        db.close()
