"""Security, authentication, role-based access and upload validation tests."""
from __future__ import annotations

import io
from datetime import date

from PIL import Image

from app.database.repositories import claims as claims_repo
from app.database.repositories import items as items_repo
from app.database.repositories import misc as misc_repo
from tests.conftest import login, make_jpeg_bytes


def test_landing_and_security_headers(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"CampusFind" in resp.data
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert "default-src 'self'" in resp.headers.get("Content-Security-Policy", "")


def test_admin_routes_blocked_for_anonymous_and_students(client, seeded_users):
    assert client.get("/admin/").status_code == 302  # redirected to login
    login(client, "alice@test.edu")
    for path in ("/admin/", "/admin/users", "/admin/claims", "/admin/matches", "/admin/api/analytics"):
        assert client.get(path).status_code == 403, f"{path} should return 403 for students"


def test_upload_rejects_fake_image_and_strips_exif(app, client, seeded_users):
    login(client, "alice@test.edu")
    with app.app_context():
        loc_id = misc_repo.list_locations()[0]["id"]

    # Fake executable masquerading as .jpg must be rejected
    resp = client.post(
        "/items/report/found",
        data={
            "title": "Fake photo item",
            "category": "Wallet",
            "event_date": date.today().isoformat(),
            "description": "Testing upload validation with a non-image payload.",
            "location_id": loc_id,
            "image": (io.BytesIO(b"MZ_NOT_A_JPEG"), "evil.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"not a valid image" in resp.data.lower() or b"supported image format" in resp.data.lower()

    # Valid JPEG with EXIF must be accepted and EXIF stripped
    buf = io.BytesIO()
    img = Image.new("RGB", (100, 100), (10, 120, 80))
    exif = Image.Exif()
    exif[0x010F] = "SecretPhoneGPS"
    img.save(buf, format="JPEG", exif=exif)
    buf.seek(0)

    resp = client.post(
        "/items/report/found",
        data={
            "title": "Clean photo wallet",
            "category": "Wallet",
            "event_date": date.today().isoformat(),
            "description": "Found a clean leather wallet in the main library.",
            "location_id": loc_id,
            "image": (buf, "wallet.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        rows, _ = items_repo.search(q="Clean photo wallet")
        assert len(rows) == 1
        saved_path = app.config["UPLOAD_DIR"] / rows[0]["image_path"]
        with Image.open(saved_path) as saved:
            assert len(saved.getexif()) == 0


def test_private_claim_answers_never_exposed_to_students(app, client, seeded_users):
    with app.app_context():
        loc_id = misc_repo.list_locations()[0]["id"]
        found_id = items_repo.create(
            user_id=seeded_users["s1"], type="found", title="Found AirPods Pro",
            description="Found white earbuds case near science block.",
            category="Headphones", location_id=loc_id, event_date=date.today().isoformat(),
            private_details="FINDER_SECRET_ENGRAVING_XYZ",
        )
        claims_repo.create(
            found_id, seeded_users["s2"],
            "CLAIMANT_SECRET_SERIAL_998877", "Sticker on back", "Earbuds", "Have receipt", None, None,
        )

    # Finder (s1) and claimant (s2) must NOT see each other's private details
    login(client, "alice@test.edu")
    r_detail = client.get(f"/items/{found_id}")
    assert b"CLAIMANT_SECRET_SERIAL_998877" not in r_detail.data

    client.post("/auth/logout")
    login(client, "bob@test.edu")
    r_claims = client.get("/claims")
    assert b"CLAIMANT_SECRET_SERIAL_998877" not in r_claims.data
    r_item = client.get(f"/items/{found_id}")
    assert b"FINDER_SECRET_ENGRAVING_XYZ" not in r_item.data

    # Admin CAN see both for verification
    client.post("/auth/logout")
    login(client, "admin@test.edu")
    r_admin = client.get("/admin/claims/1")
    assert b"CLAIMANT_SECRET_SERIAL_998877" in r_admin.data
    assert b"FINDER_SECRET_ENGRAVING_XYZ" in r_admin.data
