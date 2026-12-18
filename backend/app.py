"""Local-only ASGI entry point. No remote assets, telemetry or model requests."""
from contextlib import asynccontextmanager
import json
import subprocess
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, db, export_pdf, export_xlsx, ingest26, privacy, qr, report, seed, vision

FRONT = config.ROOT / "frontend"
START = perf_counter()
POLICY = dict(photo_scope="仅项目内部施工验收使用", exif_stripped=True, watermark_text=config.WATERMARK,
              outbound_policy="deny-all", outbound_requests=0, storage_dir="data/uploads", raw_dir_exposed=False)


@asynccontextmanager
async def lifespan(application):
    db.initialize()
    seed.seed()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    msg = {"Not Found": "未找到资源", "Method Not Allowed":"不支持此请求方式"}.get(exc.detail,exc.detail)
    return JSONResponse({"detail": msg}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail":"请检查请求参数与格式"}, status_code=400)


@app.exception_handler(ValueError)
async def bad_input(request, exc):
    message = str(exc)
    if not message or not "\u4e00" <= message[0] <= "\u9fff":
        message = "请检查提交的数据或图片格式"
    return JSONResponse({"detail": message}, status_code=400)


@app.exception_handler(subprocess.CalledProcessError)
@app.exception_handler(OSError)
async def storage_error(request, exc):
    return JSONResponse({"detail":"本机文件操作失败，请检查目录权限及磁盘空间"},status_code=500)


@app.middleware("http")
async def access(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or path == "/api/admin/logs":
        return await call_next(request)
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    finally:
        await run_in_threadpool(db.api_log, request.method, path, status,
                                round(1000*(perf_counter()-start)), "正常" if status < 400 else "请求失败")


def client_ip(request):
    return request.client.host if request.client else ""


async def bounded_body(request, limit):
    if int(request.headers.get("content-length","0")) > limit:
        raise HTTPException(413,"提交的文件过大")
    data = bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk) > limit:
            raise HTTPException(413,"提交的文件过大")
        data.extend(chunk)
    if not data:
        raise HTTPException(400,"提交内容不能为空")
    return bytes(data)


async def image_body(request):
    content_type = request.headers.get("content-type","").split(";")[0].strip().lower()
    if content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "仅受理 JPEG 或 PNG 图片")
    return await bounded_body(request,config.MAX_BYTES), content_type


async def project_input(request):
    body = json.loads(await bounded_body(request, 44*1024*1024))
    if not isinstance(body, dict):
        raise ValueError("请检查项目信息")
    return body


@app.get("/api/health")
def health():
    with db.connect() as conn:
        conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone()
    return dict(ok=True, service=config.SERVICE, version=config.VERSION, time=config.now(), db="ok",
                port=config.PORT,outbound_requests=0,mm_hook_enabled=False)


@app.get("/api/config")
def settings():
    return dict(port=config.PORT,lan_enabled=config.LAN_ENABLED,mm_hook_enabled=False,
                watermark_text=config.WATERMARK,storage_dir=POLICY["storage_dir"],purge_available=True)


@app.get("/api/projects")
def projects():
    with db.connect() as conn:
        result = []
        for row in conn.execute("""SELECT id,name,venue_name,source,width,height,canvas_unit FROM projects
                                   WHERE archived=0 ORDER BY rowid"""):
            points = db.points(conn,row["id"])
            result.append(dict(row,point_count=len(points),stats=report.stats(points),
                               cover_url=points[0]["target_url"] if points else None))
        return {"projects": result}


@app.get("/api/projects/{pid}")
def one_project(pid: str, request: Request):
    with db.connect() as conn:
        project = db.project(conn,pid)
        project["base_url"] = str(request.base_url).rstrip("/")
        points = db.points(conn,pid)
        areas = [dict(row) for row in conn.execute("SELECT id,name FROM areas WHERE project_id=? ORDER BY sort",(pid,))]
        teams = [dict(row) for row in conn.execute("SELECT id,name,leader FROM teams WHERE project_id=? ORDER BY rowid",(pid,))]
        return dict(project=project,areas=areas,teams=teams,stats=report.stats(points),points=points)


def import_project(body, ip, custom):
    with db.connect(write=True) as conn:
        return ingest26.ingest(conn,body,ip,custom)


@app.post("/api/projects/import26")
async def import26(request: Request):
    return await run_in_threadpool(import_project,await project_input(request),client_ip(request),False)


@app.post("/api/projects/custom")
async def custom(request: Request):
    return await run_in_threadpool(import_project,await project_input(request),client_ip(request),True)


def checkin(point_id, data, mime, worker, note, demo, ip, start):
    with db.connect() as conn:
        old = db.internal(conn,point_id)
    photo = privacy.decode(data,mime)
    with Image.open(privacy.path("target",old["target_image"])) as target:
        result = vision.compare(target,photo,json.loads(old["checklist_json"]))
        timestamp = config.now()
        diff = vision.render_diff(target,photo,result,old,timestamp)
    stamped = privacy.watermark(photo,old["code"],worker,timestamp)
    cid = uuid4().hex
    name = cid+".jpg"
    created = []
    try:
        with db.connect(write=True) as conn:
            current = db.internal(conn,point_id)
            if old["target_image"] != current["target_image"]:
                raise HTTPException(409,"效果图已更新，请重新提交照片")
            for kind,image,quality in (("raw",photo,94),("photo",stamped,85),("diff",diff,88)):
                created.append((kind,name))
                privacy.save(image,kind,name,quality)
            db.add_round(conn,current,result,cid,worker,note,demo,timestamp,vision.ENGINE_VERSION,ip)
            response = dict(checkin=db.checkins(conn,cid=cid)[0],point=db.point(conn,point_id),
                            stats=report.stats(db.points(conn,current["project_id"])))
    except Exception:
        privacy.trash_files(created)
        raise
    return dict(response,elapsed_ms=round((perf_counter()-start)*1000))


@app.post("/api/checkins")
async def new_checkin(request: Request, point_id: str, worker: str=Query("施工员", max_length=60),
                      note: str=Query("",max_length=1000), is_demo: int=Query(0,ge=0,le=1)):
    start = perf_counter()
    blob,mime = await image_body(request)
    return await run_in_threadpool(checkin,point_id,blob,mime,worker.strip() or "施工员",note,is_demo,client_ip(request),start)


def replace_target(point_id, data, mime, ip):
    image = privacy.decode(data,mime)
    with db.connect(write=True) as conn:
        db.internal(conn,point_id)
        name = ingest26.target_name(image)
        conn.execute("UPDATE points SET target_image=? WHERE id=?",(name,point_id))
        db.audit(conn,"update_target_image","point",point_id,{"target_image":name},"管理员",ip)
        return {"point":db.point(conn,point_id)}


@app.post("/api/points/{point_id}/target")
async def update_target(point_id: str,request: Request):
    blob,mime = await image_body(request)
    return await run_in_threadpool(replace_target,point_id,blob,mime,client_ip(request))


@app.get("/api/points/{point_id}")
def point_detail(point_id: str):
    with db.connect() as conn:
        return dict(point=db.point(conn,point_id),checkins=db.checkins(conn,point_id=point_id))


@app.get("/api/points/{point_id}/qr.png")
def get_qr(point_id: str, base: str="http://127.0.0.1:8728"):
    base = base.rstrip("/")
    parts = urlsplit(base)
    if (parts.scheme not in ("http","https") or not parts.hostname or parts.username is not None
            or parts.path or "?" in base or "#" in base or not base.isascii() or "\\" in base
            or any(c.isspace() for c in base)):
        raise ValueError("请使用有效的扫码访问地址")
    with db.connect() as conn:
        db.internal(conn,point_id)
    return Response(qr.png(f"{base}/m/point/{point_id}"),media_type="image/png")


def transition(point_id, action, data, ip):
    actor = ingest26.clean(data.get("actor"),60,True)
    reason = ingest26.clean(data.get("reason"),500,action=="rectify")
    assignee = ingest26.clean(data.get("assignee"),100)
    with db.connect(write=True) as conn:
        point = db.transition(conn,point_id,action,actor,dict(reason=reason,assignee=assignee),ip)
        result = dict(point=point)
        if action=="accept":
            result["stats"] = report.stats(db.points(conn,point["project_id"]))
        return result


@app.post("/api/points/{point_id}/rectify")
def rectify(point_id: str, data: dict, request: Request):
    return transition(point_id,"rectify",data,client_ip(request))


@app.post("/api/points/{point_id}/accept")
def accept(point_id: str, data: dict, request: Request):
    return transition(point_id,"accept",data,client_ip(request))


@app.get("/api/stats")
def statistics(project_id: str, group_by: str="area"):
    with db.connect() as conn:
        db.project(conn,project_id)
        points = db.points(conn,project_id)
        return dict(stats=report.stats(points), group_by=group_by,rows=report.grouped(points,group_by))


@app.get("/api/report/summary")
def summary(project_id: str):
    with db.connect() as conn:
        return report.snapshot(conn,project_id)[0]


def export(project_id, fmt, ip):
    with db.connect(write=True) as conn:
        summary, points = report.snapshot(conn,project_id)
        if fmt == "xlsx":
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            body = export_xlsx.render(summary,points)
        else:
            mime = "application/pdf"
            body = export_pdf.render(summary,points)
        db.audit(conn,"export_"+fmt,"project",project_id,{"points":len(points)},"管理员",ip)
    return Response(body,media_type=mime,headers={
        "Content-Disposition":f'attachment; filename="saig28_progress_{project_id}.{fmt}"'})


@app.get("/api/export/xlsx")
def excel(project_id: str, request: Request):
    return export(project_id,"xlsx",client_ip(request))


@app.get("/api/export/pdf")
def pdf(project_id: str, request: Request):
    return export(project_id,"pdf",client_ip(request))


@app.get("/api/checkins/{cid}")
def checkin_detail(cid: str):
    with db.connect() as conn:
        record = db.checkins(conn,cid=cid)[0]
        return dict(checkin=record,point=db.point(conn,record["point_id"]))


@app.get("/api/admin/overview")
def admin_overview():
    with db.connect() as conn:
        points = conn.execute("SELECT status FROM points").fetchall()
        count = db.counts(conn)["total"]
        db_info = dict(path=str(config.database()),size_kb=round(config.database().stat().st_size/1024,1),
                       projects=conn.execute("SELECT count(*) FROM projects").fetchone()[0],
                       points=len(points),checkins=count,photos=sum(1 for _ in privacy.directory("photo").glob("*.jpg")))
        return dict(service=config.SERVICE,version=config.VERSION,port=config.PORT,uptime_s=int(perf_counter()-START),
                    db=db_info, engine=dict(version=vision.ENGINE_VERSION,weights=vision.WEIGHTS,thresholds=vision.THRESHOLDS),
                    privacy=dict(POLICY,mm_hook_enabled=False),breakdown=report.stats(points),
                    audit=db.logs(conn,30),api_logs=db.logs(conn,30,api=True))


@app.get("/api/admin/logs")
def api_logs(limit: int=Query(100,ge=1,le=1000)):
    with db.connect() as conn:
        return {"logs":db.logs(conn,limit,api=True)}


@app.get("/api/admin/audit")
def audit_logs(limit: int=Query(100,ge=1,le=1000)):
    with db.connect() as conn:
        return {"logs":db.logs(conn,limit)}


@app.post("/api/privacy/purge")
def purge(data: dict,request: Request):
    if data.get("confirm") != "PURGE" or data.get("scope") not in ("demo","all"):
        raise HTTPException(400,"请选定清理范围并输入 PURGE 确认")
    pid = data.get("project_id")
    if pid is not None and (not isinstance(pid,str) or not pid.strip()):
        raise HTTPException(400,"项目编号无效")
    with db.connect(write=True) as conn:
        return db.purge(conn,data["scope"],pid,client_ip(request))


@app.get("/api/media/{kind}/{filename:path}")
def media(kind: str,filename: str):
    if kind not in privacy.PUBLIC:
        raise HTTPException(403,"禁止访问此图片分类")
    file = privacy.path(kind,filename)
    # Never serve a staged file, an orphan from a failed transaction, or a
    # hidden round, even if its filename is known.
    with db.connect() as conn:
        reference = conn.execute(
            f"SELECT 1 FROM checkins WHERE deleted=0 AND {kind}_file=? LIMIT 1", (filename,)
        ).fetchone()
        if kind == "target" and not reference:
            reference = conn.execute("SELECT 1 FROM points WHERE target_image=? LIMIT 1", (filename,)).fetchone()
        if not reference or not file.is_file():
            raise HTTPException(404,"图片不存在或已清理")
        try:
            body = file.read_bytes()
        except FileNotFoundError:
            raise HTTPException(404,"图片不存在或已清理")
    return Response(body,media_type="image/jpeg",headers={
        "Content-Disposition":"inline","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})


@app.get("/api/privacy/overview")
def privacy_info():
    with db.connect() as conn:
        return dict(policy=POLICY,counts=dict(db.counts(conn),photos_mb=round(privacy.storage_bytes()/1048576,3)),
                    recent_audit=db.logs(conn,20),purge_history=db.logs(conn,100,purge=True))


def html(name):
    file = FRONT / (name+".html")
    if not file.is_file():
        raise HTTPException(404,"页面尚未安装")
    return FileResponse(file,media_type="text/html",headers={"Cache-Control":"no-cache"})


@app.get("/")
def dashboard():
    return html("index")


@app.get("/m")
@app.get("/m/point/{point_id}")
def mobile(point_id: str=""):
    return html("mobile")


@app.get("/admin")
def admin():
    return html("admin")


@app.get("/privacy")
def privacy_page():
    return html("privacy")


app.mount("/static",StaticFiles(directory=FRONT/"static",check_dir=False),name="static")
