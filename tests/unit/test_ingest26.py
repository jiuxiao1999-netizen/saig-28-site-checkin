from base64 import b64encode
from io import BytesIO
import json
import os
from zipfile import ZipFile

from PIL import Image
import pytest
import xlsxwriter

from backend import config, db, ingest26, seed

IMPORT = "/api/projects/import26"
LOCAL = pytest.mark.skipif(not config.VENUES.is_dir(),reason="交付包未包含相邻的 #26 工程")


def test_empty_start_and_late_seed(monkeypatch,isolated):
    original = config.SEED
    monkeypatch.setattr(config,"SEED",isolated/"not-installed")
    db.initialize()
    seed.seed()
    seed.seed()
    with db.connect() as conn:
        assert db.project(conn,"demo-28")["source"]=="builtin"
        assert len(db.points(conn,"demo-28"))==1
        assert db.counts(conn)["total"]==0
    monkeypatch.setattr(config,"SEED",original)
    seed.seed()
    seed.seed()
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM projects").fetchone()[0]==2
        assert len(db.points(conn,"bagong-26"))==10


@LOCAL
def test_both_venues_and_repeat(client,submit):
    for _ in range(2):
        result = client.post(IMPORT,json={"mode":"local"}).raise_for_status().json()
        assert result["imported_points"]==20 and result["target_images"]==2
        assert result["project_id"]=="imp26-v1-outdoor"
        for file in sorted(config.VENUES.glob("venue-*/plan.json")):
            plan = json.loads(file.read_text())
            project = client.get("/api/projects/imp26-"+plan["venue"]["id"].lower()).json()
            assert len(project["areas"])==4 and len(project["teams"])==3
            assert project["project"]["canvas_unit"]=="dm"
            for p,source in zip(project["points"],plan["points"],strict=True):
                assert p["code"]==source["id"]
                for key in ("x","y","w","d","name","spec","kind","material"):
                    assert p[key]==source[key]
                assert p["checklist"]==ingest26.CHECKS[p["kind"]]
                assert p["status"]=="pending"
            target = client.get(project["points"][0]["target_url"])
            assert Image.open(BytesIO(target.content)).size==Image.open(file.parent/"render-marked.jpg").size
        submit(point="imp26-v1-outdoor-P01")
    assert len(client.get("/api/projects").json()["projects"])==4
    assert sum(x["action"]=="import_from_26" for x in client.get("/api/admin/audit").json()["logs"])==4


@LOCAL
@pytest.mark.parametrize("folder,code",[("venue-1-outdoor","P01"),("venue-2-indoor","S01")])
def test_real_xlsx_and_plan(client,folder,code):
    base = config.VENUES/folder
    uploaded = client.post(IMPORT,json={"mode":"plan","plan":json.loads((base/"plan.json").read_text())}).json()
    assert uploaded["project_id"].startswith("imp26-custom-") and uploaded["imported_points"]==10
    xlsx = b64encode((base/"quote.xlsx").read_bytes()).decode()
    response = client.post(IMPORT,json={"mode":"xlsx","xlsx_base64":xlsx}).raise_for_status().json()
    assert response["imported_points"]==10 and "自动布局" in response["warnings"][0]
    points = client.get("/api/projects/"+response["project_id"]).json()["points"]
    assert points[0]["code"]==code and points[0]["name"]=="主舞台"
    assert points[5]["y"]-points[0]["y"]==20 and points[4]["x"]-points[0]["x"]==80


def test_shared_strings_sparse_headers(client):
    out = BytesIO()
    with xlsxwriter.Workbook(out,{"in_memory":True}) as book:
        sheet = book.add_worksheet()
        sheet.write_row(2,0,["编号","点位名称",None,"区域","数量","单位","规格"])
        sheet.write_row(3,0,["B9","展架",None,"东区",2,"座","广告架"])
        sheet.write_row(4,0,["合计","2座"])
    plan = ingest26.parse_xlsx(out.getvalue())
    a, = plan["points"]
    assert (a["code"],a["name"],a["qty"],a["unit"],a["spec"],a["area"])==("B9","展架","2","座","广告架","东区")
    res = client.post(IMPORT,json={"mode":"auto","xlsx_base64":b64encode(out.getvalue()).decode()}).json()
    assert res["imported_points"]==1


def test_auto_plan_and_target(client,sample):
    payload = dict(mode="auto",name="上传方案",plan={"venue":{"name":"场地","W":90,"H":80},
                       "points":[{"name":"展台","id":"A1","kind":"booth","x":20}]},
                   target_image_base64="data:image/jpeg;base64,"+b64encode(sample()).decode())
    result = client.post(IMPORT,json=payload).raise_for_status().json()
    project = client.get("/api/projects/"+result["project_id"]).json()
    assert project["project"]["width"]==90 and project["project"]["name"]=="上传方案"
    p, = project["points"]
    assert p["code"]=="A1" and p["x"]==20 and p["checklist"]==["展台主体","KT 板画面"]
    assert not Image.open(BytesIO(client.get(p["target_url"]).content)).getexif()


def test_missing_26_prompts_upload(client,isolated,monkeypatch):
    monkeypatch.setattr(config,"VENUES",isolated/"not-present")
    result = client.post(IMPORT,json={"mode":"local"})
    assert result.status_code==404 and "plan.json" in result.json()["detail"]


def test_denies_unrelated_local_directory(client,isolated):
    result = client.post(IMPORT,json={"mode":"local","local_dir":str(isolated)})
    assert result.status_code==403


@pytest.mark.parametrize("data",[
    dict(mode="xlsx",xlsx_base64="!!!"), dict(mode="xlsx",xlsx_base64="YWJj"),
    dict(mode="plan",plan={"points":[]}),dict(mode="plan",plan={"points":[{"name":"x","x":"Infinity"}]}),
    dict(mode="plan",plan={"points":[{"name":"A","id":"1"},{"name":"B","id":"1"}]}),
    dict(mode="unknown")])
def test_invalid_import(client,data):
    assert client.post(IMPORT,json=data).status_code==400
    assert len(client.get("/api/projects").json()["projects"])==2


def test_xml_entities_not_allowed():
    buf = BytesIO()
    with ZipFile(buf,"w") as book:
        book.writestr("xl/worksheets/sheet1.xml",'<!DOCTYPE x [ <!ENTITY a "ab"> ]><x>&a;</x>')
    with pytest.raises(ValueError):
        ingest26.parse_xlsx(buf.getvalue())


@LOCAL
def test_local_single_venue_idempotent_target(client):
    params = {"mode":"local","local_dir":os.path.relpath(config.VENUES / "venue-1-outdoor")}
    first = client.post(IMPORT,json=params).raise_for_status().json()
    assert first["imported_points"]==10 and first["target_images"]==1
    root = config.DATA / "uploads/target"
    before = set(root.glob("*.jpg"))
    assert client.post(IMPORT,json=params).raise_for_status().json()==first
    assert set(root.glob("*.jpg"))==before
