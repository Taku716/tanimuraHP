# app/__init__.py
from flask import Flask, render_template, send_from_directory, current_app, session, abort, request
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from .config import Config
import os

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "pages.facility_login"


def create_app():
    app = Flask(
        __name__,
        instance_relative_config=True,
        static_folder="../static",
        template_folder="../templates",
    )
    app.config.from_object(Config)

    # --------------------
    # DB & Migrate
    # --------------------
    db.init_app(app)
    Migrate(app, db)

    # --------------------
    # Login
    # --------------------
    login_manager.init_app(app)

    # --------------------
    # Blueprint
    # --------------------
    from .pages import bp as pages_bp
    from .auth import bp as auth_bp
    from .api import bp as api_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)

    # --------------------
    # ✅ uploads 配信ルート（医院ログイン必須）
    # --------------------
    @app.route("/uploads/<path:filename>")
    def uploaded_file(filename):
        """
        画像は個人情報なので、医院側ログイン中（adminセッション）だけ配信する。

        想定：/admin/login 成功時に session["admin_logged_in"] = True をセットしている
        ※ もしキー名が違う場合は、下の1行だけあなたの実装に合わせて変更してOK
        """
        # ✅ 医院（admin）ログイン判定
        if not session.get("admin_logged_in"):
            # ログインしてない人には見せない（第三者アクセス防止）
            abort(403)

        upload_dir = os.path.join(current_app.instance_path, "uploads")

        # 念のため uploads ディレクトリが無い/ファイルが無い場合
        if not os.path.isdir(upload_dir):
            abort(404)

        resp = send_from_directory(upload_dir, filename)

        # キャッシュを極力させない（個人情報保護）
        resp.headers["Cache-Control"] = "no-store"

        return resp

    # --------------------
    # 403（権限なし）ハンドラ（任意）
    # --------------------
    @app.errorhandler(403)
    def forbidden(e):
        # 管理画面に誘導したい場合はここを変更OK
        return "403 Forbidden", 403

    # --------------------
    # 404
    # --------------------
    @app.errorhandler(404)
    def not_found(e):
        try:
            return render_template("404.html"), 404
        except Exception:
            return "404 Not Found", 404

    from . import models  # noqa

    return app
