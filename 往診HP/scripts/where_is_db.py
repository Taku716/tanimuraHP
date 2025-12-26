# scripts/where_is_db.py
from app import create_app, db
from sqlalchemy import inspect
import os, time

app = create_app()

with app.app_context():
    db_path = db.engine.url.database
    print("DB path (as configured):", db_path)
    abs_path = os.path.abspath(db_path)
    print("Absolute path:", abs_path)
    print("Exists?:", os.path.exists(abs_path))
    if os.path.exists(abs_path):
        info = os.stat(abs_path)
        print("Size:", info.st_size, "bytes")
        print("Modified:", time.ctime(info.st_mtime))
    print("Tables:", inspect(db.engine).get_table_names())
