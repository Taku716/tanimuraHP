# app/api.py
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from datetime import datetime
import json
import os
import base64
import uuid
import re

from . import db
from .models import VisitList

bp = Blueprint("api", __name__, url_prefix="/api")

# =========================
# 制限（あなたの希望値）
# =========================
MAX_IMAGES_PERSONAL = 5             # 個人：最大5枚
MAX_IMAGES_PER_PATIENT = 5          # 施設：患者1人あたり最大5枚
MAX_IMAGE_BYTES = 3 * 1024 * 1024   # 1枚：最大3MB（デコード後のバイナリで判定）
MAX_TOTAL_BYTES = 20 * 1024 * 1024  # 全体：最大20MB（保険。基本はMAX_CONTENT_LENGTHで止まる）


# =========================
# 共通：JSONエラー返却
# =========================
def _json_error(message: str, status_code: int = 400):
    return jsonify({"ok": False, "error": message}), status_code


# =========================
# DataURL → 保存
# =========================
_DATAURL_RE = re.compile(r"^data:(image\/[a-zA-Z0-9.+-]+);base64,(.+)$")

_MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def _ensure_list(value):
    """patients が list じゃない形で来ても list に寄せる"""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        # JSON文字列の可能性
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                return list(parsed.values())
        except Exception:
            return []
    if isinstance(value, dict):
        return list(value.values())
    return []


def _check_total_request_size():
    """
    全体サイズ20MBの保険チェック。
    ただし本命は Config.MAX_CONTENT_LENGTH。
    """
    cl = request.content_length
    if cl is not None and cl > MAX_TOTAL_BYTES:
        raise ValueError("送信データが大きすぎます（全体の上限は20MBです）")


def _save_dataurl_to_file(dataurl: str, prefix="personal") -> str:
    m = _DATAURL_RE.match(dataurl or "")
    if not m:
        raise ValueError("invalid dataurl")

    mime = m.group(1)
    b64 = m.group(2)

    ext = _MIME_TO_EXT.get(mime)
    if not ext:
        raise ValueError(f"unsupported mime: {mime}")

    # padding対策
    if len(b64) % 4:
        b64 += "=" * (4 - len(b64) % 4)

    # base64 decode
    try:
        binary = base64.b64decode(b64)
    except Exception:
        raise ValueError("base64 decode failed")

    # ✅ 1枚3MB制限（デコード後のバイナリで判定）
    if len(binary) > MAX_IMAGE_BYTES:
        raise ValueError("1枚あたりの画像サイズは最大3MBです")

    save_dir = os.path.join(current_app.instance_path, "uploads")
    os.makedirs(save_dir, exist_ok=True)

    filename = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    abs_path = os.path.join(save_dir, filename)

    with open(abs_path, "wb") as f:
        f.write(binary)

    # DBには相対パスで保存
    return f"uploads/{filename}"


def _normalize_images_list(images):
    """images配列内の各要素を DataURL or uploads/パス の想定で正規化"""
    if images is None:
        return []
    if not isinstance(images, list):
        return []
    cleaned = []
    for x in images:
        if not x:
            continue
        if isinstance(x, str):
            cleaned.append(x)
    return cleaned


def _convert_images_to_paths(images, prefix, max_count: int):
    """
    DataURLは保存してuploads/へ。すでにuploads/ならそのまま。
    ✅ 枚数上限もここで確実に守る
    """
    normalized = _normalize_images_list(images)

    # ✅ 枚数制限（5枚）
    if len(normalized) > max_count:
        raise ValueError(f"画像は最大{max_count}枚まで添付できます")

    saved = []
    for img in normalized:
        # すでに保存済みパスならスキップ
        if img.startswith("uploads/"):
            saved.append(img)
            continue
        # DataURLなら保存
        if img.startswith("data:image/"):
            saved.append(_save_dataurl_to_file(img, prefix=prefix))
            continue
        # 想定外は捨てる（運用では事故防止）
        current_app.logger.warning("Unknown image format skipped: %s", str(img)[:80])
    return saved


# 個人 payload の images を保存パス化
def _process_personal_images(payload: dict) -> dict:
    payload["images"] = _convert_images_to_paths(
        payload.get("images") or [],
        prefix="personal",
        max_count=MAX_IMAGES_PERSONAL
    )
    return payload


# 施設 payload の patients[*].images を保存パス化
def _process_facility_images(payload: dict) -> dict:
    patients = _ensure_list(payload.get("patients"))

    for idx, patient in enumerate(patients):
        if not isinstance(patient, dict):
            continue

        patient["images"] = _convert_images_to_paths(
            patient.get("images") or [],
            prefix=f"facility_p{idx+1}",
            max_count=MAX_IMAGES_PER_PATIENT
        )

    payload["patients"] = patients
    return payload


# =========================
# 施設：往診リスト送信
# =========================
@bp.route("/visit-list", methods=["POST"])
@login_required
def create_visit_list():
    try:
        _check_total_request_size()

        data = request.get_json(silent=True)
        if not data:
            return _json_error("JSONが空です")

        facility_id = getattr(current_user, "facility_id", None) or getattr(current_user, "id", None)
        data["kind"] = "facility"

        # ✅ patients の画像を保存してパス化
        _process_facility_images(data)

        vl = VisitList(
            kind="facility",
            facility_id=facility_id,
            raw_json=json.dumps(data, ensure_ascii=False),
            status="new",
            created_at=datetime.utcnow(),
        )
        db.session.add(vl)
        db.session.commit()

        return jsonify({"ok": True, "id": vl.id}), 200

    except ValueError as ve:
        db.session.rollback()
        return _json_error(str(ve), 400)

    except Exception as e:
        db.session.rollback()
        current_app.logger.exception("create_visit_list failed")
        return _json_error(f"server error: {e}", 500)


# =========================
# 個人：往診申し込み送信（画像保存込み）
# =========================
@bp.route("/personal-visit", methods=["POST"])
def personal_visit():
    try:
        _check_total_request_size()

        payload = request.get_json(silent=True) or {}

        applicant = payload.get("applicant") or {}
        name = (applicant.get("name") or "").strip()
        if not name:
            return _json_error("name required")

        payload["display_name"] = (payload.get("display_name") or name).strip()
        payload["kind"] = "personal"

        # ✅ 個人 images を uploads/ に保存してパスへ置換（枚数/サイズ制限付き）
        _process_personal_images(payload)

        vl = VisitList(
            facility_id=None,
            kind="personal",
            status="new",
            raw_json=json.dumps(payload, ensure_ascii=False),
            created_at=datetime.utcnow(),
        )
        db.session.add(vl)
        db.session.commit()

        return jsonify({"ok": True, "id": vl.id}), 200

    except ValueError as ve:
        db.session.rollback()
        return _json_error(str(ve), 400)

    except Exception as e:
        db.session.rollback()
        current_app.logger.exception("personal_visit failed")
        return _json_error(f"server error: {e}", 500)
