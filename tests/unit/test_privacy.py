from io import BytesIO
import sqlite3

from PIL import Image, ImageChops
import pytest

from backend import config, db, privacy


def tagged_jpeg(image):
    exif = Image.Exif()
    exif[271], exif[272], exif[274] = "模拟品牌", "Simulated camera", 6
    exif[34853] = {1:"N",2:(30,0,0),3:"E",4:(114,0,0)}
    stream = BytesIO()
    image.save(stream,"JPEG",exif=exif)
    return stream.getvalue()


def assert_clean(image):
    assert not image.getexif()
    assert "exif" not in image.info and "xmp" not in image.info


def test_orientation_and_metadata(synthetic):
    src = tagged_jpeg(synthetic)
    with Image.open(BytesIO(src)) as tagged:
        assert tagged.getexif()[272] and tagged.getexif().get_ifd(34853)
    clean = privacy.decode(src,"image/jpeg")
    assert clean.size == synthetic.size[::-1]
    assert_clean(clean)


def test_watermark_tiles(synthetic):
    out = privacy.watermark(synthetic,"P01","验收员",config.now())
    assert out.size==(960,720)
    expected = synthetic.resize(out.size,Image.Resampling.LANCZOS)
    changed = ImageChops.difference(expected,out)
    for x,y in ((0,0),(700,0),(0,415),(700,415),(368,212),(0,677)):
        assert changed.crop((x,y,x+255,min(720,y+255))).getbbox()
    assert_clean(out)


def test_saved_gps_stripped(client,submit,sample):
    assert Image.open(BytesIO(sample())).getexif().get_ifd(34853)
    record = submit()["checkin"]
    for kind in ("photo","raw","diff"):
        file = privacy.path(kind,record["id"]+".jpg")
        assert file.exists()
        with Image.open(file) as image:
            assert_clean(image)
        response = client.get("/api/media/"+kind+"/"+file.name)
        if kind=="raw":
            assert response.status_code==403
        else:
            assert response.content==file.read_bytes()
            assert response.headers["cache-control"]=="no-store"
            assert response.headers["x-content-type-options"]=="nosniff"
            assert response.headers["content-disposition"]=="inline"


@pytest.mark.parametrize("url",[
    "/api/media/raw/secret.jpg","/api/media/photo/%2e%2e%2fraw%2ftest.jpg",
    "/api/media/photo/%252e%252e%252fraw%252fsecret.jpg","/api/media/target/..%5Craw%5Ctest.jpg",
    "/api/media/diff/%2Ftmp%2Ftest.jpg","/api/media/target/thing.jpg%00.png"])
def test_deny_traversal(client,url):
    r = client.get(url)
    assert r.status_code in (400,403)
    assert isinstance(r.json()["detail"],str)


def test_deny_links_and_rollback_corrupt_paths(client,submit,isolated):
    record = submit()["checkin"]
    sentinel = isolated/"sentinel.jpg"
    sentinel.write_bytes(b"protected")
    alias = privacy.directory("photo")/"fake.jpg"
    alias.symlink_to(sentinel)
    assert client.get("/api/media/photo/fake.jpg").status_code==400
    with db.connect(write=True) as conn:
        conn.execute("UPDATE checkins SET photo_file=? WHERE id=?",(alias.name,record["id"]))
    r = client.post("/api/privacy/purge",json=dict(scope="all",confirm="PURGE"))
    assert r.status_code==400 and sentinel.read_bytes()==b"protected"
    assert privacy.path("raw",record["id"]+".jpg").exists()
    assert client.get("/api/checkins/"+record["id"]).status_code==200


@pytest.mark.parametrize("data", [
    {"scope":"all","confirm":"no"}, {"scope":"all","confirm":"PURGE","project_id":""},
    {"scope":"invalid","confirm":"PURGE"}, {"scope":"demo"}])
def test_purge_needs_confirmation(client,data):
    assert client.post("/api/privacy/purge",json=data).status_code==400
    assert not client.get("/api/privacy/overview").json()["purge_history"]


def test_purge_scope_rewind_audit(client,submit):
    real = submit("empty",demo=False)["checkin"]
    demo = submit()["checkin"]
    other = submit("pass","saig-26-S01",venue="saig")["checkin"]
    payload = dict(scope="demo",project_id="bagong-26",confirm="PURGE")
    purged = client.post("/api/privacy/purge",json=payload).json()
    assert purged==dict(deleted_checkins=1,deleted_files=3,remaining_demo=1,remaining_total=2)
    history = client.get("/api/points/"+demo["point_id"]).json()
    assert history["point"]["status"]=="missing" and history["checkins"]==[real]
    assert client.get("/api/checkins/"+demo["id"]).status_code==404
    for kind in ("raw","photo","diff"):
        assert not privacy.path(kind,demo["id"]+".jpg").exists()
        for r in (real,other):
            assert privacy.path(kind,r["id"]+".jpg").exists()
    assert client.get(demo["photo_url"]).status_code==404
    assert client.get(demo["target_url"]).status_code==200
    assert submit()["checkin"]["round_no"]==3
    response = client.post("/api/privacy/purge",json={"scope":"all","confirm":"PURGE"}).json()
    assert response["deleted_files"]==9 and response["remaining_total"]==0
    assert client.get("/api/points/"+demo["point_id"]).json()["point"]["status"]=="pending"
    info = client.get("/api/privacy/overview").json()
    assert info["counts"]=={"total":0,"demo":0,"real":0,"photos_mb":0}
    assert len(info["purge_history"])==2 and info["purge_history"][0]["action"]=="purge_test_photos"
    assert info["policy"]["raw_dir_exposed"] is False


def test_staged_file_never_exposed(client,sample):
    file = privacy.path("photo","not-committed.jpg")
    file.write_bytes(sample())
    assert client.get("/api/media/photo/"+file.name).status_code==404


def test_purge_middle_demo_never_reuses_round(client, submit):
    pid = "saig-26-S05"
    for n, demo in enumerate([False, True, False], 1):
        assert submit("hue", pid, demo, "saig")["checkin"]["round_no"] == n
    purge = dict(scope="demo", confirm="PURGE")
    assert client.post("/api/privacy/purge", json=purge).json()["deleted_checkins"] == 1
    assert submit("pass", pid, False, "saig")["checkin"]["round_no"] == 4
    history = client.get("/api/points/" + pid).json()["checkins"]
    assert [c["round_no"] for c in history] == [4, 3, 1]
    client.post("/api/privacy/purge", json={**purge, "scope":"all"}).raise_for_status()
    assert submit("pass", pid, False, "saig")["checkin"]["round_no"] == 5


def test_legacy_duplicate_round_migration(client, submit):
    pid = "saig-26-S05"
    for demo in (False, True, False):
        submit("hue", pid, demo, "saig")
    client.post("/api/privacy/purge", json=dict(scope="demo", confirm="PURGE")).raise_for_status()
    latest = submit("pass", pid, False, "saig")["checkin"]["id"]
    with db.connect(write=True) as conn:
        conn.execute("DROP INDEX idx_checkins_point_round")
        conn.execute("UPDATE checkins SET round_no=3 WHERE id=?", (latest,))
    db.initialize()
    db.initialize()
    with db.connect() as conn:
        assert [tuple(r) for r in conn.execute("SELECT round_no, deleted FROM checkins ORDER BY rowid")] == [
            (1,0), (2,1), (3,0), (4,0)]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE checkins SET round_no=2 WHERE id=?", (latest,))
    assert client.get("/api/points/" + pid).json()["point"]["round_no"] == 4


def test_purge_bound_decisions_same_second_and_legacy_audit(client, submit, monkeypatch):
    monkeypatch.setattr(config, "now", lambda: "2026-12-18T12:00:00+08:00")
    pid = "saig-26-S03"
    route = "/api/points/" + pid
    formal = submit("hue", pid, False, "saig")["checkin"]["id"]
    for action in ("rectify","accept"):
        client.post(route + "/" + action, json=dict(actor="工长", reason="复核")).raise_for_status()
    submit("hue", pid, True, "saig")
    client.post(route + "/rectify", json=dict(actor="工长", reason="演示")).raise_for_status()
    with db.connect(write=True) as conn:
        conn.execute("DELETE FROM settings WHERE key='manual_decisions_v1'")
        conn.execute("DROP TABLE manual_decisions")
        conn.execute("UPDATE audit_logs SET detail_json=? WHERE action IN ('accept','rectify')",
                     (db.dump({"reason":"复核"}),))
    db.initialize()
    db.initialize()
    client.post("/api/privacy/purge", json=dict(scope="demo", confirm="PURGE")).raise_for_status()
    assert client.get(route).json()["point"]["status"] == "passed"
    with db.connect() as conn:
        assert [tuple(r) for r in conn.execute("SELECT checkin_id, status FROM manual_decisions ORDER BY id")] == [
            (formal,"rectifying"), (formal,"passed")]
    # The older acceptance must not attach to a later formal photo.
    submit("hue", pid, False, "saig")
    submit("pass", pid, True, "saig")
    client.post("/api/privacy/purge", json=dict(scope="demo", confirm="PURGE")).raise_for_status()
    assert client.get(route).json()["point"]["status"] == "mismatch"
