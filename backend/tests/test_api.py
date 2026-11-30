"""End-to-end API test with FastAPI's TestClient (SQLite in a temp dir)."""
import time

from fastapi.testclient import TestClient

from app.main import app


def wait(c, H, jid, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = c.get(f"/jobs/{jid}", headers=H).json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.5)
    raise AssertionError("job timed out")


def test_full_flow():
    with TestClient(app) as c:
        r = c.post("/auth/register", json={"email": "test@example.com", "password": "secret12", "name": "T"})
        assert r.status_code in (200, 400)
        r = c.post("/auth/login", json={"email": "test@example.com", "password": "secret12"})
        assert r.status_code == 200
        H = {"Authorization": f"Bearer {r.json()['token']}"}
        assert c.get("/projects").status_code == 401  # auth required

        pid = c.post("/projects", json={"title": "API test"}, headers=H).json()["id"]
        b = c.post(f"/projects/{pid}/brief", json={"text": "30x40 east facing G+1 3BHK pooja parking 45 lakh"}, headers=H).json()
        assert b["fields"]["bhk"] == 3
        rq = c.put(f"/projects/{pid}/requirements", json={}, headers=H).json()
        assert rq["version"] == 1 and not rq["problems"]

        j = wait(c, H, c.post(f"/projects/{pid}/generate", json={"n": 2}, headers=H).json()["job_id"])
        assert j["status"] == "done" and len(j["result"]["plan_ids"]) == 2
        plans = c.get(f"/projects/{pid}/plans", headers=H).json()
        pl = plans[0]["id"]
        assert plans[0]["rank"] == 1

        for fmt, magic in (("svg", b"<svg"), ("pdf", b"%PDF"), ("glb", b"glTF")):
            r = c.get(f"/plans/{pl}/export?format={fmt}", headers=H)
            assert r.status_code == 200 and r.content.startswith(magic)
        assert c.get(f"/plans/{pl}/export?format=dxf", headers=H).status_code == 200

        assert c.get(f"/plans/{pl}/cost?finish=basic", headers=H).json()["finish_level"] == "basic"

        e = c.post(f"/plans/{pl}/edit", json={"instruction": "make the kitchen bigger"}, headers=H).json()
        assert e["understood"]
        j = wait(c, H, e["job_id"])
        new_id = j["result"]["plan_id"]
        assert new_id
        versions = c.get(f"/plans/{new_id}/versions", headers=H).json()
        assert [v["version"] for v in versions] == [1, 2]

        bad = c.post(f"/plans/{pl}/edit", json={"instruction": "blah blah"}, headers=H).json()
        assert bad["understood"] is False

        sh = c.post(f"/plans/{pl}/share", headers=H).json()
        assert c.get(f"/share/{sh['token']}").status_code == 200
        c.delete(f"/plans/{pl}/share", headers=H)
        assert c.get(f"/share/{sh['token']}").status_code == 404

        other = c.post("/auth/guest").json()["token"]
        assert c.get(f"/plans/{pl}", headers={"Authorization": f"Bearer {other}"}).status_code == 404  # isolation

        rates = c.get("/rates").json()
        assert "steel" in rates["items"]
        assert c.put("/rates", json=[{"item": "steel", "finish_level": "standard", "rate_inr": 81}], headers=H).status_code == 200
