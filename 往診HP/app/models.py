# app/models.py
from . import db
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import json

class Facility(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    users = db.relationship("User", backref="facility", lazy=True)
    visit_lists = db.relationship("VisitList", backref="facility", lazy=True)

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    facility_id = db.Column(db.Integer, db.ForeignKey("facility.id"), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    role = db.Column(db.String(50), nullable=False, default="facility")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

class VisitList(db.Model):
    __tablename__ = "visit_list"

    id = db.Column(db.Integer, primary_key=True)

    # ✅ 個人申込は facility_id が無いので nullable=True
    facility_id = db.Column(db.Integer, db.ForeignKey("facility.id"), nullable=True)

    # ✅ 種別: facility / personal
    kind = db.Column(db.String(20), nullable=False, default="facility")

    raw_json = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="new")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def data(self) -> dict:
        try:
            return json.loads(self.raw_json)
        except Exception:
            return {}
