# app/auth.py
from flask import Blueprint, request, jsonify, current_app
from flask_login import (
    login_user,
    logout_user,
    login_required,
    current_user,
)
from werkzeug.security import generate_password_hash, check_password_hash

import re

from . import db, login_manager
from .models import User, Facility

bp = Blueprint("auth", __name__, url_prefix="/auth")


# Flask-Login に User を教える
@login_manager.user_loader
def load_user(user_id: str):
    if not user_id:
        return None
    try:
        uid = int(user_id)
    except Exception:
        return None
    return db.session.get(User, uid)


_ID_RE = re.compile(r"^[0-9a-zA-Z]{4,}$")


def _pick(data: dict, *keys, default=""):
    """複数候補キーから最初に見つかった値を返す"""
    for k in keys:
        v = data.get(k)
        if v is not None:
            return v
    return default


def _get_facility_for_user(user: User):
    if not user:
        return None
    fac = getattr(user, "facility", None)
    if fac is not None:
        return fac
    fid = getattr(user, "facility_id", None)
    if fid is None:
        return None
    try:
        fid = int(fid)
    except Exception:
        return None
    return db.session.get(Facility, fid)


def _facility_dict_from_user(user: User):
    facility = _get_facility_for_user(user)
    facility_name = getattr(facility, "name", None) if facility else None
    return {
        "facility_id": getattr(user, "facility_id", None),
        "facility_name": facility_name,
    }


# ------------------------------------------------------
# 施設新規登録  POST /auth/register_facility
# ------------------------------------------------------
@bp.post("/register_facility")
def register_facility():
    data = request.get_json(silent=True) or {}

    facility_name = (_pick(data, "facility_name", "facilityName") or "").strip()

    # ✅ 最短方針：DBのemailカラムに「ID」を入れる
    login_id = (_pick(data, "admin_email", "email", "login_id", "id", "loginId") or "").strip()

    password = (_pick(data, "password", "pass") or "")

    # 🔎 デバッグ：400原因が分かるようにログ（本番は消してOK）
    current_app.logger.info("register_facility payload keys=%s", list(data.keys()))
    current_app.logger.info("register_facility facility_name=%s login_id=%s pw_len=%s",
                            facility_name, login_id, len(password or ""))

    if not facility_name or not login_id or not password:
        return jsonify({"ok": False, "error": "missing_params"}), 400

    # ✅ IDルール
    if not _ID_RE.match(login_id):
        return jsonify({"ok": False, "error": "invalid_id"}), 400

    if len(password) < 4:
        return jsonify({"ok": False, "error": "password_too_short"}), 400

    # すでに同じIDがあればエラー
    if Facility.query.filter_by(email=login_id).first() or User.query.filter_by(email=login_id).first():
        return jsonify({"ok": False, "error": "email_exists"}), 400

    facility = Facility(name=facility_name, email=login_id)
    db.session.add(facility)
    db.session.flush()

    user = User(
        facility_id=facility.id,
        email=login_id,
        password_hash=generate_password_hash(password),
    )
    db.session.add(user)
    db.session.commit()

    login_user(user, remember=True)

    return jsonify(
        {
            "ok": True,
            "facility_id": facility.id,
            "facility_name": facility.name,
            "user_id": user.id,
            "email": user.email,  # ここにIDが入る
        }
    )


# ------------------------------------------------------
# ログイン  POST /auth/login
# ------------------------------------------------------
@bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}

    # ✅ emailキーでもidキーでも来れるようにする
    login_id = (_pick(data, "email", "admin_email", "login_id", "id", "loginId") or "").strip()
    password = (_pick(data, "password", "pass") or "")

    if not login_id or not password:
        return jsonify({"ok": False, "error": "missing_params"}), 400

    user = User.query.filter_by(email=login_id).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"ok": False, "error": "invalid_credentials"}), 401

    login_user(user, remember=True)

    fac = _facility_dict_from_user(user)

    return jsonify(
        {
            "ok": True,
            "user_id": user.id,
            "email": user.email,
            "facility_id": fac["facility_id"],
            "facility_name": fac["facility_name"],
        }
    )


# ------------------------------------------------------
# ログアウト  POST /auth/logout
# ------------------------------------------------------
@bp.post("/logout")
@login_required
def logout():
    logout_user()
    return jsonify({"ok": True})


# ------------------------------------------------------
# 現在ログイン中 GET /auth/me
# ------------------------------------------------------
@bp.get("/me")
def me():
    if not current_user.is_authenticated:
        return jsonify({"ok": False, "authenticated": False}), 401

    fac = _facility_dict_from_user(current_user)
    return jsonify(
        {
            "ok": True,
            "authenticated": True,
            "user_id": current_user.id,
            "email": current_user.email,
            "facility_id": fac["facility_id"],
            "facility_name": fac["facility_name"],
        }
    )
