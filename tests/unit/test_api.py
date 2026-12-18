import ast
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import shutil
import subprocess

from PIL import Image
import pytest

from backend import config, db, mm_hook, privacy, qr, vision

POINT = "/api/points/bagong-26-P01"
JPEG = {"Content-Type":"image/jpeg"}


def test_readonly_and_admin_contract(client):
    health = client.get("/api/health").json()
    assert health["ok"] and health["db"]=="ok" and health["version"]=="1.0.0"
    assert health["service"]=="saig28-site-checkin" and health["port"]==8728
    assert not health["outbound_requests"] and not health["mm_hook_enabled"]
    settings = client.get("/api/config").json()
    assert settings["purge_available"] and settings["watermark_text"]==config.WATERMARK
    projects = client.get("/api/projects").json()["projects"]
    assert len(projects)==2
    p = projects[0]
    assert p["stats"]["pending"]==p["point_count"]==10
    assert client.get(p["cover_url"]).status_code==200
    detail = client.get("/api/projects/"+p["id"]).json()
    assert detail["stats"]==p["stats"] and len(detail["teams"])==3 and len(detail["areas"])==4
    assert all(r["round_no"]==0 and r["score"] is None and r["status_label"]=="缺项·未打卡" for r in detail["points"])
    info = client.get("/api/admin/overview").json()
    assert info["breakdown"]["total"]==20 and info["db"]["checkins"]==0
    assert info["engine"]==dict(version=vision.ENGINE_VERSION,weights=vision.WEIGHTS,thresholds=vision.THRESHOLDS)
    assert info["privacy"]["outbound_policy"]=="deny-all" and info["db"]["points"]==20
    assert info["audit"] and info["api_logs"]
    with db.connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0]=="wal"


@pytest.mark.parametrize("route",["/","/m","/m/point/bagong-26-P01","/admin","/privacy"])
def test_pages(client,route):
    if not (config.ROOT/"frontend/index.html").is_file():
        pytest.skip("页面尚未交付")
    result = client.get(route)
    assert result.status_code==200 and result.headers["cache-control"]=="no-cache"
    assert "text/html" in result.headers["content-type"]


def test_custom_and_immutable_previous_target(client,sample,submit):
    spec = {"name":"测试布展","points":[{"name":"台面","code":"T01","team":"工程队","area":"A区"}],
            "target_image_base64":b64encode(sample()).decode()}
    created = client.post("/api/projects/custom",json=spec).raise_for_status().json()
    assert created["imported_points"]==1
    data = client.get("/api/projects/"+created["project_id"]).json()
    assert data["project"]["width"]==240 and data["project"]["height"]==160
    p, = data["points"]
    assert p["team_name"]=="工程队" and p["area_name"]=="A区"
    previous = submit(point=p["id"])["checkin"]
    url = "/api/points/"+p["id"]+"/target"
    response = client.post(url,content=sample("hue"),headers=JPEG).json()
    updated = response["point"]
    assert updated["target_url"]!=p["target_url"]
    assert client.get("/api/checkins/"+previous["id"]).json()["checkin"]["target_url"]==p["target_url"]
    assert client.get("/api/admin/audit?limit=1").json()["logs"][0]["action"]=="update_target_image"
    assert submit("hue",point=p["id"])["checkin"]["verdict"]=="passed"
    new = client.post(url,content=sample(),headers=JPEG).json()["point"]
    with Image.open(BytesIO(client.get(new["target_url"]).content)) as img:
        assert not img.getexif() and "exif" not in img.info


def test_png_upload(client,synthetic):
    buf = BytesIO()
    synthetic.save(buf,"PNG")
    for url in (POINT+"/target","/api/checkins?point_id=bagong-26-P01"):
        r = client.post(url,content=buf.getvalue(),headers={"Content-Type":"image/png"})
        assert r.status_code==200
    assert r.json()["checkin"]["verdict"]=="passed"


@pytest.mark.parametrize("path",[POINT+"/target","/api/checkins?point_id=bagong-26-P01"])
@pytest.mark.parametrize("content,mime,status",[(b"","image/jpeg",400),(b"abc","image/jpeg",400),
    (b"bad","image/gif",400),(b"wrong","image/png",400),(None,"image/jpeg",413)])
def test_invalid_images(client,path,content,mime,status):
    data = content if content is not None else b"x"*(config.MAX_BYTES+1)
    result = client.post(path,content=data,headers={"Content-Type":mime})
    assert result.status_code==status and isinstance(result.json()["detail"],str)
    assert not list(privacy.directory("raw").glob("*.jpg"))


def test_states_and_rechecks(client,submit):
    data = dict(actor="工长",reason="核对物料",assignee="一队")
    assert client.post(POINT+"/rectify",json=data).status_code==409
    r1 = submit("blurry_dark")["checkin"]
    assert r1["verdict"]=="retake" and r1["status_after"]=="mismatch"
    assert client.post(POINT+"/rectify",json=data).json()["point"]["status"]=="rectifying"
    r2 = submit("hue")["checkin"]
    assert r2["status_after"]=="rectifying" and r2["round_no"]==2
    assert submit()["point"]["status"]=="passed"
    assert client.post(POINT+"/rectify",json=data).status_code==409
    assert submit("empty")["checkin"]["status_after"]=="missing"
    assert client.post(POINT+"/rectify",json=data).json()["point"]["status"]=="rectifying"
    response = client.post(POINT+"/accept",json={"actor":"项目经理"}).json()
    assert response["point"]["status"]=="passed" and response["stats"]["passed"]==1
    assert [c["round_no"] for c in client.get(POINT).json()["checkins"]]==[4,3,2,1]
    log = client.get("/api/admin/audit").json()["logs"]
    assert log[0]["actor"]=="项目经理" and log[0]["action"]=="accept"
    assert log[1]["detail"]["assignee"]=="一队"


def test_parallel_rounds(submit,client):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit,["hue","pass","empty","pass"]))
    assert sorted(r["checkin"]["round_no"] for r in results)==[1,2,3,4]
    detail = client.get(POINT).json()
    assert detail["point"]["round_no"]==4
    assert detail["point"]["status"]==detail["checkins"][0]["status_after"]


def test_failed_disk_write_rolls_back(client,submit,monkeypatch):
    save = privacy.save
    def fail(image,kind,*args,**kw):
        if kind=="diff":
            raise OSError("写盘异常")
        return save(image,kind,*args,**kw)
    monkeypatch.setattr(privacy,"save",fail)
    with pytest.raises(Exception,match="500"):
        submit()
    assert client.get(POINT).json()["checkins"]==[]
    for kind in ("raw","photo","diff"):
        assert not any(privacy.directory(kind).iterdir())


def test_missing_resources_and_log_visibility(client,sample):
    assert client.post("/api/checkins?point_id=unknown&worker=person",content=sample(),headers=JPEG).status_code==404
    for url in ("/api/projects/missing","/api/points/no-point","/api/checkins/bad","/api/media/photo/none.jpg"):
        result = client.get(url)
        assert result.status_code==404 and isinstance(result.json()["detail"],str)
    logs = client.get("/api/admin/logs").json()["logs"]
    assert logs==client.get("/api/admin/logs").json()["logs"]
    assert len(logs)==5 and all(log["status"]==404 and "?" not in log["path"] for log in logs)
    assert len(client.get("/api/admin/logs?limit=2").json()["logs"])==2
    assert client.get("/api/stats?project_id=bagong-26&group_by=bad").status_code==400


@pytest.mark.parametrize("version,length",list(enumerate([14,26,42,62,84,106],1)))
def test_qr_format_and_quiet_zone(version,length):
    data = qr.png("t"*length)
    image = Image.open(BytesIO(data))
    assert image.format=="PNG" and image.width==image.height==(17+4*version+8)*10
    n = image.width
    for rect in ((0,0,n,40),(0,n-40,n,n),(0,0,40,n),(n-40,0,n,n)):
        assert image.crop(rect).getextrema()==(255,255)
    assert image.getpixel((40,40))==0
    if version==6:
        with pytest.raises(ValueError):
            qr.png("t"*107)


def test_qr_independent_reader(client):
    if not shutil.which("swift"):
        pytest.skip("独立本地 Core Image 解码测试需 macOS Swift")
    samples = ["x"*n for n in [14,26,42,62,84,106]]
    urls = [qr.png(text) for text in samples]
    for base in ("http://127.0.0.1:8728","http://192.168.0.15:8728"):
        response = client.get(POINT+"/qr.png",params={"base":base+"/"})
        assert response.headers["content-type"]=="image/png"
        urls.append(response.content)
        samples.append(base+"/m/point/bagong-26-P01")
    swift = """import CoreImage
import Foundation
let reader = CIDetector(ofType: CIDetectorTypeQRCode, context:nil, options:[CIDetectorAccuracy:CIDetectorAccuracyHigh])!
while let input = readLine() {
 let image = CIImage(data:Data(base64Encoded:input)!)!
 let messages = reader.features(in:image).compactMap{($0 as? CIQRCodeFeature)?.messageString}
 print(messages.first ?? "")
}"""
    decoded = subprocess.run(["/usr/bin/swift","-e",swift],input=b"\n".join(map(b64encode,urls))+b"\n",
                             stdout=subprocess.PIPE,timeout=60,check=True)
    assert decoded.stdout.decode().splitlines()==samples


def test_qr_rejects_non_url(client):
    for base in ("javascript:alert(1)","file:///test", "https://test.invalid/"+"a"*200,
                 "http://localhost:8728?", "http://localhost:8728#", "http://localhost:8728?x=1"):
        assert client.get(POINT+"/qr.png",params={"base":base}).status_code==400


def test_no_network_transport(monkeypatch):
    denied = {"requests","httpx","urllib.request","socket","ftplib","http.client","aiohttp","numpy","cv2",
              "openpyxl","multipart","reportlab"}
    for path in (config.ROOT/"backend").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node,ast.Import):
                assert not {item.name for item in node.names} & denied
            if isinstance(node,ast.ImportFrom):
                assert node.module not in denied
    monkeypatch.setenv("SAIG28_MM_URL","https://invalid.example")
    assert mm_hook.review(b"a",b"b",{}) is None
