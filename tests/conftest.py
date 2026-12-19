"""Pytest fixtures for CampusFind AI."""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.database.repositories import users as users_repo  # noqa: E402
from app.services import auth_service  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    os.environ["CAMPUSFIND_ENV"] = "testing"
    application = create_app(
        "testing",
        overrides={
            "INSTANCE_DIR": tmp_path,
            "DATABASE": tmp_path / "test.db",
            "UPLOAD_DIR": tmp_path / "uploads",
            "MODEL_CACHE_DIR": ROOT / "instance" / "models",
            "AI_ENABLED": True,
            "AI_WARMUP": False,
        },
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def seeded_users(app):
    with app.app_context():
        pw = auth_service.hash_password("Pass1234")
        admin_id = users_repo.create("Admin User", "admin@test.edu", pw, role="admin")
        s1_id = users_repo.create("Alice Student", "alice@test.edu", pw, role="student", student_id="S-001")
        s2_id = users_repo.create("Bob Student", "bob@test.edu", pw, role="student", student_id="S-002")
    return {"admin": admin_id, "s1": s1_id, "s2": s2_id}


def login(client, email, password="Pass1234"):
    return client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=False)


def make_jpeg_bytes(color=(20, 160, 100), size=(120, 90)) -> io.BytesIO:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    buf.seek(0)
    return buf
