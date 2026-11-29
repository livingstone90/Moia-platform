from fastapi.testclient import TestClient

from ledger.api.main import create_app
from ledger.config import DATA_DIR, Settings

SAMPLES = DATA_DIR / "samples"


def test_health_and_models(client):
    assert client.get("/health").json()["ok"]
    stages = {m["stage"] for m in client.get("/models").json()}
    assert {"speech_to_text", "extraction", "ocr", "species_from_photo"} <= stages


def test_text_report_review_and_audit(client):
    r = client.post("/reports/text", json={"text": "Kamba mawe 2.5 kilo bei 1800, Kuruwitu, mashua Imani",
                                           "collector": "Amina Said", "bmu": "kuruwitu"}).json()
    d = r["drafts"][0]
    assert d["flags"] == {"crew": "Missing"}
    did = d["draft_id"]
    assert len(client.get("/drafts/pending").json()) == 1
    a = client.post(f"/drafts/{did}/approve", json={"approved_by": "Amina Said", "fields": {"crew": 2}}).json()
    assert a["corrected"] and "crew" in a["corrections"]
    rec = client.get(f"/records/{a['record_id']}").json()
    assert rec["source_report"]["engine"] == "extract:rules"
    assert [e["event"] for e in rec["audit"]] == ["drafted", "approved", "stored"]
    assert client.get("/drafts/pending").json() == []


def test_approve_requires_fields(client):
    r = client.post("/reports/text", json={"text": "Habari", "collector": "Amina Said", "bmu": "kuruwitu"}).json()
    assert client.post(f"/drafts/{r['drafts'][0]['draft_id']}/approve", json={"approved_by": "x"}).status_code == 422


def test_voice_sample(client):
    with open(SAMPLES / "audio" / "v3.wav", "rb") as f:
        r = client.post("/reports/voice", data={"collector": "Fatuma Juma", "bmu": "takaungu"},
                        files={"audio": ("v3.wav", f, "audio/wav")}).json()
    assert r["transcript"].startswith("Takaungu") and len(r["drafts"]) == 2


def test_unknown_recording_explains_engine(client):
    r = client.post("/reports/voice", data={"collector": "Fatuma Juma", "bmu": "takaungu"},
                    files={"audio": ("recording.wav", b"RIFF....", "audio/wav")})
    assert r.status_code == 422 and "faster_whisper" in r.json()["detail"]


def test_document_ocr(client):
    with open(SAMPLES / "catch_sheet_printed.png", "rb") as f:
        r = client.post("/reports/document", data={"collector": "Fatuma Juma", "bmu": "takaungu"},
                        files={"image": ("sheet.png", f, "image/png")}).json()
    assert len(r["drafts"]) == 7 and r["engine"] == "ocr:tesseract"


def test_photo_without_vision_model(client):
    with open(SAMPLES / "catch_sheet_printed.png", "rb") as f:
        r = client.post("/reports/photo", data={"collector": "Fatuma Juma", "bmu": "takaungu"},
                        files={"image": ("fish.png", f, "image/png")}).json()
    assert r["drafts"][0]["flags"]["species_local"]
    media = client.get(f"/reports/{r['report_id']}/media")
    assert media.status_code == 200 and media.headers["content-type"] == "image/png"
    assert client.get("/drafts/pending").json()[0]["has_media"]
    assert client.get("/reports/9999/media").status_code == 404


def test_form_record_flags_then_confirm(client):
    body = {"collector": "Fatuma Juma", "bmu": "takaungu", "landing_site": "Takaungu", "vessel": "Furaha", "crew": 2,
            "gear": "speargun", "species_local": "pono", "weight_kg": 4, "price_kes_per_kg": 900}
    r = client.post("/records", json=body).json()
    assert r["saved"] is False and "price_kes_per_kg" in r["flags"]
    r = client.post("/records", json=body | {"confirm": True}).json()
    assert r["saved"] and client.get("/records", params={"include_synthetic": False}).json()[0]["source"] == "form"


def test_seeded_dashboard_summary_export(tmp_path):
    s = Settings(database_url=f"sqlite:///{tmp_path / 'seed.db'}", media_dir=str(tmp_path / "m"), seed_synthetic=True)
    with TestClient(create_app(s)) as c:
        d = c.get("/dashboard").json()
        assert d["records"] > 300
        assert "Muhtasari" in c.get("/summary/takaungu").json()["sw"]
        assert c.get("/export.csv").text.startswith("landed_at")
        bt = c.get("/forecast/backtest", params={"bmu": "takaungu", "species": "pono"}).json()
        assert bt["result"]["baseline"]["mae"] is not None


def test_fishbase_reference(client):
    fb = client.get("/reference").json()["fishbase"]
    assert fb["tafi"]["scientific"] == "Siganus sutor" and fb["tafi"]["photo"]["url"].startswith("https://www.fishbase.se/")
    assert fb["pweza"]["db"] == "SeaLifeBase"
    group = client.get("/reference/fishbase/changu").json()["species"]
    assert len(group) > 1 and all(s["genus"] == "Lethrinus" for s in group)
    assert client.get("/reference/fishbase/nope").status_code == 404
