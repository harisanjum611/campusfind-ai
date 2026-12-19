"""Optional demo dataset for supervisor presentations.

Creates clearly-labelled demo accounts, synthetic item photos (drawn with Pillow
so no external images are needed), real AI embeddings & matches, a sample
claim and reward history. Does NOT invent real-world university coordinates.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from flask import current_app
from PIL import Image, ImageDraw

from .database.connection import init_db, query_value
from .database.repositories import claims as claims_repo
from .database.repositories import items as items_repo
from .database.repositories import misc as misc_repo
from .database.repositories import users as users_repo
from .services import auth_service, matching_service, reward_service


def _make_sample_image(dest: Path, bg: tuple, shape_color: tuple, kind: str) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (400, 300), bg)
    draw = ImageDraw.Draw(img)
    if kind == "wallet":
        draw.rectangle([90, 80, 310, 220], fill=shape_color, outline=(220, 220, 220), width=4)
        draw.line([200, 80, 200, 220], fill=(180, 180, 180), width=3)
    elif kind == "phone":
        draw.rounded_rectangle([140, 40, 260, 260], radius=18, fill=shape_color, outline=(200, 220, 210), width=4)
        draw.rectangle([152, 60, 248, 232], fill=(20, 40, 35))
    elif kind == "bottle":
        draw.rounded_rectangle([165, 70, 235, 255], radius=16, fill=shape_color, outline=(230, 230, 230), width=3)
        draw.rectangle([180, 42, 220, 72], fill=(40, 40, 40))
    else:
        draw.ellipse([120, 70, 280, 230], fill=shape_color, outline=(230, 230, 230), width=4)
    img.save(dest, format="JPEG", quality=88)
    return f"items/{dest.name}"


def run_seed(reset: bool = False) -> None:
    db_path = Path(current_app.config["DATABASE"])
    if reset and db_path.exists():
        from .database.connection import close_db

        close_db()
        db_path.unlink()
        from .cli import bootstrap_database

        bootstrap_database()

    init_db()
    if query_value("SELECT COUNT(*) FROM items", default=0) > 0 and not reset:
        print("Database already contains items. Pass --reset to recreate demo data.")
        return

    pw = auth_service.hash_password("DemoPass123")
    admin_id = users_repo.get_auth_by_email("admin@campusfind.demo")
    if not admin_id:
        users_repo.create("Demo Admin", "admin@campusfind.demo", pw, role="admin")
    students = {}
    for name, email, sid, dept in [
        ("Ayesha Khan (Demo)", "ayesha@campusfind.demo", "CS-2024-001", "Computer Science"),
        ("Bilal Ahmed (Demo)", "bilal@campusfind.demo", "EE-2024-014", "Electrical Engineering"),
        ("Sara Malik (Demo)", "sara@campusfind.demo", "BBA-2024-022", "Business School"),
    ]:
        row = users_repo.get_auth_by_email(email)
        students[email] = row["id"] if row else users_repo.create(name, email, pw, "student", sid, dept)

    locs = {r["name"]: r["id"] for r in misc_repo.list_locations()}
    upload_dir = Path(current_app.config["UPLOAD_DIR"]) / "items"
    today = date.today()

    demo_items = [
        dict(user_id=students["ayesha@campusfind.demo"], type="lost", title="Black leather bifold wallet",
             category="Wallet", color="black", brand="Fossil",
             description="Lost my black leather bifold wallet near the second-floor study tables. Contains student ID and metro card.",
             location_id=locs.get("Main Library"), location_detail="2nd floor reading hall",
             event_date=(today - timedelta(days=2)).isoformat(),
             image_path=_make_sample_image(upload_dir / "demo_wallet_lost.jpg", (235, 240, 238), (28, 28, 30), "wallet")),
        dict(user_id=students["bilal@campusfind.demo"], type="found", title="Dark bifold wallet found in library",
             category="Wallet", color="black", brand="Fossil",
             description="Found a black leather wallet on a desk near the library printers.",
             private_details="Contains a blue metro card and student ID ending in 001.",
             location_id=locs.get("Main Library"), location_detail="Near 2nd floor printers",
             event_date=(today - timedelta(days=1)).isoformat(),
             image_path=_make_sample_image(upload_dir / "demo_wallet_found.jpg", (225, 232, 229), (32, 32, 35), "wallet")),
        dict(user_id=students["sara@campusfind.demo"], type="found", title="Samsung Galaxy smartphone in dark case",
             category="Phone", color="black", brand="Samsung",
             description="Found an Android phone with a matte black protective case on a bench outside the cafeteria.",
             private_details="Lock screen shows a mountain sunset photo.",
             location_id=locs.get("Main Cafeteria"), location_detail="Outdoor seating bench",
             event_date=today.isoformat(),
             image_path=_make_sample_image(upload_dir / "demo_phone_found.jpg", (240, 245, 242), (24, 24, 28), "phone")),
        dict(user_id=students["ayesha@campusfind.demo"], type="found", title="Emerald insulated water bottle",
             category="Water Bottle", color="green", brand="HydroFlask",
             description="Left behind after the morning lab session in Engineering Block.",
             private_details="Has a small CS Society sticker on the bottom.",
             location_id=locs.get("Engineering Block"), location_detail="Lab 204",
             event_date=(today - timedelta(days=3)).isoformat(),
             image_path=_make_sample_image(upload_dir / "demo_bottle_found.jpg", (236, 242, 238), (16, 140, 95), "bottle")),
        dict(user_id=students["bilal@campusfind.demo"], type="lost", title="Navy blue laptop backpack",
             category="Bag", color="navy", brand="Dell",
             description="Left my navy backpack containing a scientific calculator and notebooks in the Sports Complex bleachers.",
             location_id=locs.get("Sports Complex"), location_detail="Basketball court bleachers",
             event_date=(today - timedelta(days=1)).isoformat(), image_path=None),
    ]

    item_ids = []
    for item in demo_items:
        iid = items_repo.create(**item)
        item_ids.append(iid)
        if item["type"] == "found":
            reward_service.award(item["user_id"], "found_report", f"found_report:item:{iid}", item_id=iid,
                                 note=item["title"], notify=False)
        matching_service.process_item(iid, notify=True)

    # Create one pending claim for admin demo
    claims_repo.create(
        item_ids[1], students["ayesha@campusfind.demo"],
        "It is a black Fossil bifold wallet containing my blue metro card and student ID ending in 001.",
        "Slight scuff on the bottom right corner.", "Metro card, student ID, small receipt.",
        "Can show matching ID at pickup.", None, item_ids[0],
    )
    print("Demo data seeded.")
    print("  Admin login:   admin@campusfind.demo / DemoPass123")
    print("  Student login: ayesha@campusfind.demo / DemoPass123")
