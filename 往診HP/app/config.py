import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-key")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///clinic-app.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
 # instance/uploads のパス
    UPLOAD_DIR = "uploads"
    # 既存の設定…
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20MB