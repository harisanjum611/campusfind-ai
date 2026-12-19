"""End-to-end workflow tests: report -> AI match -> claim -> approve -> return -> rewards -> assistant."""
from __future__ import annotations

from datetime import date

from app.database.repositories import claims as claims_repo
from app.database.repositories import matches as matches_repo
from app.database.repositories import misc as misc_repo
from app.database.repositories import users as users_repo
from app.services import reward_service
from tests.conftest import login


def test_full_recovery_rewards_and_deduplication(app, client, seeded_users):
    with app.app_context():
        loc_id = misc_repo.list_locations()[0]["id"]

    # 1. Student 1 reports a found wallet -> earns +10 points
    login(client, "alice@test.edu")
    r = client.post("/items/report/found", data={
        "title": "Black leather bifold wallet",
        "category": "Wallet",
        "color": "black",
        "event_date": date.today().isoformat(),
        "description": "Found a black leather bifold wallet near the library entrance.",
        "private_details": "Contains a blue metro card and student ID.",
        "location_id": loc_id,
    }, follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        assert users_repo.get_by_id(seeded_users["s1"])["total_points"] == 10
        # Duplicate reward attempt with same dedupe key must be ignored
        assert reward_service.award(seeded_users["s1"], "found_report", "found_report:item:1") is False
        assert users_repo.get_by_id(seeded_users["s1"])["total_points"] == 10

    # 2. Student 2 reports losing the same wallet -> AI creates a match & notifies
    client.post("/auth/logout")
    login(client, "bob@test.edu")
    r2 = client.post("/items/report/lost", data={
        "title": "Lost black leather wallet",
        "category": "Wallet",
        "color": "black",
        "event_date": date.today().isoformat(),
        "description": "I lost my black leather bifold wallet near the library.",
        "location_id": loc_id,
    }, follow_redirects=True)
    assert r2.status_code == 200
    with app.app_context():
        m_list = matches_repo.for_owner(seeded_users["s2"])
        assert len(m_list) >= 1
        assert m_list[0]["overall_score"] >= 0.50

    # 3. Student 2 asks the AI Campus Assistant all 3 example questions
    for q in (
        "I lost my black wallet near the library.",
        "Show me found mobile phones.",
        "How can I claim my lost item?",
    ):
        res = client.post("/api/assistant/message", json={"message": q})
        assert res.status_code == 200
        payload = res.get_json()
        assert payload["reply"]
        if "wallet" in q:
            assert any("wallet" in i["title"].lower() for i in payload["items"])

    # 4. Student 2 submits a private claim
    r_claim = client.post("/items/1/claim", data={
        "identifying_details": "It is a black Fossil wallet with a blue metro card and my student ID inside.",
    }, follow_redirects=True)
    assert r_claim.status_code == 200

    # 5. Admin approves and marks returned -> finder earns +50 points (total 60)
    client.post("/auth/logout")
    login(client, "admin@test.edu")
    with app.app_context():
        cid = claims_repo.list_admin("pending")[0][0]["id"]
    assert client.post(f"/admin/claims/{cid}/approve", data={"notes": "Verified"}).status_code == 302
    assert client.post(f"/admin/claims/{cid}/returned", data={"notes": "Collected"}).status_code == 302

    with app.app_context():
        assert users_repo.get_by_id(seeded_users["s1"])["total_points"] == 60
        assert users_repo.get_by_id(seeded_users["s2"])["total_points"] == 0
        # Analytics KPIs reflect the return
        kpis = client.get("/admin/api/analytics").get_json()["kpis"]
        assert kpis["recovered"] == 1
        assert kpis["recovery_rate"] == 100.0
