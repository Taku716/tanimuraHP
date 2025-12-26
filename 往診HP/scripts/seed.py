# scripts/seed.py
from app import create_app, db
from app.models import Facility, User
from werkzeug.security import generate_password_hash

app = create_app()
with app.app_context():
    # すでに同じメールがあればスキップ
    if not Facility.query.filter_by(email="demo@example.com").first():
        fac = Facility(name="デモ施設", email="demo@example.com")
        db.session.add(fac); db.session.flush()

        user = User(
            facility_id=fac.id,
            email="demo@example.com",
            password_hash=generate_password_hash("pass1234")
        )
        db.session.add(user)
        db.session.commit()
        print("✅ 追加: demo@example.com / pass1234")
    else:
        print("ℹ️ 既にデータがあります")
