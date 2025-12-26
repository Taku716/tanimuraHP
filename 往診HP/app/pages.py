# app/pages.py
from flask import (
    Blueprint, render_template, request, jsonify, session,
    redirect, url_for, flash
)
from flask_login import login_required, current_user
from . import db
from .models import VisitList
import json
from functools import wraps
from datetime import timezone, timedelta

bp = Blueprint("pages", __name__)

# ========================
# 管理者（医院側）: 最短で動くセッションログイン
# ========================

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("pages.admin_login"))
        return view(*args, **kwargs)
    return wrapper


# ========================
# 日時/JST補正
# ========================
JST = timezone(timedelta(hours=9))


def _to_jst(dt):
    """
    DBのcreated_atが naive/aware どちらでも、とにかくJST表示に寄せる。
    ※ SQLite等で created_at が naive の場合は「UTCとして扱う」前提でJSTへ。
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST)


# ========================
# 画像データ（DataURL）正規化
# ========================
def _normalize_image_srcs(images_value):
    """
    施設側/個人側から来る images の形が混在しても、最終的に dataURL文字列の配列にする

    想定：
      - ["data:image/...","data:image/..."]
      - [{"data":"data:image/...", "name":"x.jpg"}]
      - {"data":"data:image/...", "name":"x.jpg"}  ← 単体
      - {"src": "..."} / {"url": "..."} も拾う
    """
    out = []
    if not images_value:
        return out

    # dict 単体
    if isinstance(images_value, dict):
        for k in ("data", "src", "url"):
            v = images_value.get(k)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
                return out
        return out

    # list/tuple
    if isinstance(images_value, (list, tuple)):
        for it in images_value:
            if isinstance(it, str) and it.strip():
                out.append(it.strip())
                continue
            if isinstance(it, dict):
                for k in ("data", "src", "url"):
                    v = it.get(k)
                    if isinstance(v, str) and v.strip():
                        out.append(v.strip())
                        break
        return out

    return out


# ========================
# 公開ページ
# ========================

@bp.route("/")
def index():
    # すでにログイン済みなら施設ページへ
    if current_user.is_authenticated:
        return redirect(url_for("pages.facility"))
    return render_template("index.html")


@bp.route("/select")
def select():
    return render_template("select.html")


# 施設メニュー（ログイン不要の入口）
@bp.route("/facility/auth")
def facility_auth():
    if current_user.is_authenticated:
        return redirect(url_for("pages.facility"))
    return render_template("facility-auth.html")


# 施設ログイン画面
@bp.route("/facility/login")
def facility_login():
    if current_user.is_authenticated:
        return redirect(url_for("pages.facility"))
    return render_template("facility-login.html")


# 施設新規登録画面
@bp.route("/facility/register")
def facility_register():
    if current_user.is_authenticated:
        return redirect(url_for("pages.facility"))
    return render_template("facility-register.html")


# ========================
# ログイン必須ページ（施設）
# ========================

@bp.route("/facility")
@login_required
def facility():
    return render_template("facility.html", me=current_user)


@bp.route("/reservation")
def reservation():
    return render_template("reservation.html")


@bp.route("/visit-list")
@login_required
def visit_list():
    # visit-list.html は JS が /auth/me を叩いて施設名を固定表示する想定
    return render_template("visit-list.html", me=current_user)


# ============================================================
# ※重要：/api/visit-list は pages.py では扱わない
# いまは app/api.py 側の Blueprint（login_required）で保存する
# ============================================================


# ========================
# 医院側（管理者側）ログイン/ログアウト
# ========================

@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "GET":
        return render_template("admin-login.html")

    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""

    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        session["admin_logged_in"] = True
        return redirect(url_for("pages.admin_visit_lists"))

    flash("ユーザー名またはパスワードが違います", "error")
    return redirect(url_for("pages.admin_login"))


@bp.route("/admin/logout")
def admin_logout():
    session.pop("admin_logged_in", None)
    return redirect(url_for("pages.admin_login"))


# ========================
# 医院側：往診リスト一覧
# ========================

@bp.route("/admin/visit-lists/")
@admin_required
def admin_visit_lists():
    # 最新200件まで
    lists = VisitList.query.order_by(VisitList.id.desc()).limit(200).all()

    for v in lists:
        v.created_at_jst = _to_jst(getattr(v, "created_at", None))

        # 一覧表示名（施設/個人で切替）
        kind = getattr(v, "kind", None) or "facility"
        if kind == "personal":
            d = v.data or {}
            applicant = d.get("applicant") or {}
            v.display_sender_name = (
                d.get("display_name")
                or applicant.get("name")
                or "個人申し込み"
            )
        else:
            fac = getattr(v, "facility", None)
            v.display_sender_name = (
                (getattr(fac, "name", None) if fac else None)
                or f"施設ID {v.facility_id}"
            )

    return render_template("admin-visit-lists.html", lists=lists)


# ========================
# 医院側：往診リスト詳細（施設入力形式っぽく表示＋画像表示）
# ========================

@bp.route("/admin/visit-lists/<int:visit_list_id>/")
@admin_required
def admin_visit_list_detail(visit_list_id):
    vl = VisitList.query.get_or_404(visit_list_id)

    # ✅ 詳細を開いたら既読にする（new の時だけ）
    if (vl.status or "new") == "new":
        vl.status = "checked"
        db.session.commit()

    data = vl.data or {}
    kind = getattr(vl, "kind", None) or "facility"

    # 施設名（facility or personal）
    if kind == "personal":
        applicant = data.get("applicant") or {}
        facility_name = (
            data.get("display_name")
            or applicant.get("name")
            or "個人申し込み"
        )
    else:
        facility_obj = getattr(vl, "facility", None)
        facility_name = (
            (getattr(facility_obj, "name", None) if facility_obj else None)
            or data.get("facility_name")     # 新キー
            or data.get("facilityName")      # 旧キー互換
            or f"施設ID {vl.facility_id}"
        )

    # patients を用意（personal は疑似1件、facility は既存通り）
    if kind == "personal":
        applicant = data.get("applicant") or {}
        imgs_val = data.get("images") or []
        patients = [{
            "name": applicant.get("name", ""),
            "kana": "",
            "gender": "",
            "birthDate": "",
            "age": "",
            "part": "",
            "symptom": "",
            "notes": data.get("remarks", ""),
            "images": imgs_val,
        }]
    else:
        patients = data.get("patients", [])
        if isinstance(patients, str):
            try:
                patients = json.loads(patients)
            except Exception:
                patients = []
        if not isinstance(patients, list):
            patients = []

    # 表示用患者データ（画像は images_srcs に DataURL配列として揃える）
    patients_view = []
    for p in patients:
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except Exception:
                continue
        if not isinstance(p, dict):
            continue

        imgs_val = p.get("images") or p.get("image") or p.get("photos") or []
        img_srcs = _normalize_image_srcs(imgs_val)

        patients_view.append({
            "name": p.get("name", ""),
            "kana": p.get("kana", ""),
            "gender": p.get("gender", ""),
            "birthDate": p.get("birthDate", ""),
            "age": p.get("age", ""),
            "part": p.get("part", ""),
            "symptom": p.get("symptom", ""),
            "notes": p.get("notes", p.get("remarks", "")),  # 互換
            "images_srcs": img_srcs,
        })

    created_at_jst = _to_jst(getattr(vl, "created_at", None))
    pretty_json = json.dumps(data, ensure_ascii=False, indent=2)

    return render_template(
        "admin-visit-list-detail.html",
        vl=vl,
        data=data,
        facility_name=facility_name,
        patients_view=patients_view,
        created_at_jst=created_at_jst,
        pretty_json=pretty_json,
    )
