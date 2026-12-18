"""SQLite transactions. A point and its current round change atomically."""
from contextlib import contextmanager
import json
import sqlite3
from uuid import uuid4

from fastapi import HTTPException

from . import config, privacy

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
 id TEXT PRIMARY KEY, name TEXT, venue_name TEXT, source TEXT CHECK(source IN('builtin','import26','custom')),
 source_ref TEXT, width REAL, height REAL, canvas_unit TEXT DEFAULT 'dm',
 watermark_text TEXT DEFAULT '仅供项目内部施工验收使用 · 严禁外传', created_at TEXT, archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS areas(
 id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects ON DELETE CASCADE, name TEXT, sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS teams(
 id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects ON DELETE CASCADE, name TEXT,
 leader TEXT DEFAULT '', phone TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS points(
 id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects ON DELETE CASCADE, area_id TEXT REFERENCES areas,
 team_id TEXT REFERENCES teams, code TEXT, name TEXT, kind TEXT, spec TEXT, material TEXT,
 x REAL, y REAL, w REAL, d REAL, target_image TEXT, checklist_json TEXT,
 sort INTEGER, status TEXT DEFAULT 'pending', status_updated_at TEXT, current_checkin_id TEXT,
 UNIQUE(project_id,code));
CREATE TABLE IF NOT EXISTS checkins(
 id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects ON DELETE CASCADE, point_id TEXT REFERENCES points ON DELETE CASCADE,
 round_no INTEGER, verdict TEXT, status_after TEXT, score INTEGER, dimensions_json TEXT, reasons_json TEXT,
 raw_file TEXT, photo_file TEXT, diff_file TEXT, worker TEXT, note TEXT, is_demo INTEGER DEFAULT 0,
 deleted INTEGER DEFAULT 0, engine_version TEXT, created_at TEXT, target_file TEXT);
CREATE INDEX IF NOT EXISTS checkin_history ON checkins(point_id,deleted);
CREATE INDEX IF NOT EXISTS project_history ON checkins(project_id,deleted);
CREATE INDEX IF NOT EXISTS media_photo ON checkins(photo_file) WHERE deleted=0;
CREATE INDEX IF NOT EXISTS media_diff ON checkins(diff_file) WHERE deleted=0;
CREATE INDEX IF NOT EXISTS media_target ON checkins(target_file) WHERE deleted=0;
CREATE INDEX IF NOT EXISTS point_target ON points(target_image);
CREATE TABLE IF NOT EXISTS manual_decisions(
 id INTEGER PRIMARY KEY AUTOINCREMENT, point_id TEXT NOT NULL REFERENCES points ON DELETE CASCADE,
 checkin_id TEXT REFERENCES checkins ON DELETE CASCADE,
 status TEXT NOT NULL CHECK(status IN ('rectifying','passed')),
 actor TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS decision_history ON manual_decisions(checkin_id, id);
CREATE TABLE IF NOT EXISTS audit_logs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, target_type TEXT, target_id TEXT,
 detail_json TEXT, ip TEXT);
CREATE TABLE IF NOT EXISTS api_logs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, method TEXT, path TEXT, status INTEGER, ms INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
INSERT OR IGNORE INTO settings VALUES('mm_hook_enabled','0'),('outbound_policy','deny-all');
"""


def initialize():
    runtime = config.database().parent
    if runtime.is_symlink() or config.database().is_symlink():
        raise ValueError("数据库路径不安全")
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    for kind in privacy.KINDS:
        privacy.directory(kind).mkdir(parents=True, exist_ok=True, mode=0o700)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        migrate_history(conn)


def migrate_history(conn):
    # Legacy counts ignored deleted rounds. Preserve existing gaps, never lower
    # a number and repair repeats in insertion order before enforcing uniqueness.
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_checkins_point_round'").fetchone():
        previous = {}
        fixes = []
        for row in conn.execute("SELECT id, point_id, round_no FROM checkins ORDER BY rowid"):
            pid = row["point_id"]
            number = max(previous.get(pid, 0) + 1, row["round_no"] or 0)
            previous[pid] = number
            if row["round_no"] != number:
                fixes.append((number, row["id"]))
        conn.executemany("UPDATE checkins SET round_no=? WHERE id=?", fixes)
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_checkins_point_round
                    ON checkins(point_id, round_no)""")
    if conn.execute("SELECT 1 FROM settings WHERE key='manual_decisions_v1'").fetchone():
        return
    # Before explicit bindings, audit IDs (unlike second-resolution timestamps)
    # record the order of decisions. Never transfer a deleted round's decision.
    latest = {}
    for log in conn.execute("""SELECT * FROM audit_logs WHERE target_type='point'
                               AND action IN ('checkin','rectify','accept') ORDER BY id"""):
        pid = log["target_id"]
        detail = json.loads(log["detail_json"])
        if log["action"] == "checkin":
            latest[pid] = detail.get("id")
            continue
        cid = detail.get("checkin_id", latest.get(pid))
        status = "rectifying" if log["action"] == "rectify" else "passed"
        conn.execute("""INSERT INTO manual_decisions(point_id,checkin_id,status,actor,reason,created_at)
                        SELECT point_id,id,?,?,?,? FROM checkins WHERE id=? AND point_id=? AND deleted=0""",
                     (status, log["actor"], detail.get("reason", ""), log["ts"], cid, pid))
    conn.execute("INSERT INTO settings VALUES('manual_decisions_v1','1')")


@contextmanager
def connect(write=False):
    conn = sqlite3.connect(config.database(), timeout=20)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        with conn:
            yield conn
    finally:
        conn.close()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def audit(conn, action, target_type, target_id, detail, actor="系统", ip=""):
    conn.execute("""INSERT INTO audit_logs(ts,actor,action,target_type,target_id,detail_json,ip)
                    VALUES(?,?,?,?,?,?,?)""",
                 (config.now(), actor, action, target_type, target_id, dump(detail), ip))


def logs(conn, limit, *, api=False, purge=False):
    table = "api_logs" if api else "audit_logs"
    where = "WHERE action='purge_test_photos'" if purge else ""
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table} {where} ORDER BY id DESC LIMIT ?", (limit,))]
    if not api:
        for row in rows:
            row["detail"] = json.loads(row.pop("detail_json"))
    return rows


def api_log(method, path, status, ms, detail):
    with connect(write=True) as conn:
        conn.execute("INSERT INTO api_logs(ts,method,path,status,ms,detail) VALUES(?,?,?,?,?,?)",
                     (config.now(), method, path[:256], status, ms, detail))


def project(conn, pid):
    row = conn.execute("""SELECT id,name,venue_name,source,width,height,canvas_unit,watermark_text
                          FROM projects WHERE id=? AND archived=0""", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "未找到项目")
    return dict(row)


def put_project(conn, proj, source, ref, ip=""):
    pid = proj["id"]
    existing = conn.execute("SELECT source FROM projects WHERE id=?", (pid,)).fetchone()
    if existing:
        if source != "import26" or existing[0] != source:
            raise HTTPException(409, "已有同名项目编号")
        purge(conn, "all", pid, ip, reimport=True)
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    conn.execute("""INSERT INTO projects(id,name,venue_name,source,source_ref,width,height,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                 (pid, proj["name"], proj["venue_name"], source, ref, proj["width"], proj["height"], config.now()))
    areas, teams = {}, {}
    for index, p in enumerate(proj["points"], 1):
        area, team = p["area"], p["team"]
        if area not in areas:
            areas[area] = f"{pid}-a{len(areas)+1}"
            conn.execute("INSERT INTO areas VALUES(?,?,?,?)", (areas[area], pid, area, len(areas)))
        if team not in teams:
            teams[team] = f"{pid}-t{len(teams)+1}"
            conn.execute("INSERT INTO teams(id,project_id,name) VALUES(?,?,?)", (teams[team], pid, team))
        code = p["code"]
        suffix = code if code.isascii() and code.replace("-", "").replace("_", "").isalnum() and len(code) <= 22 else uuid4().hex[:12]
        conn.execute("""INSERT INTO points(id,project_id,area_id,team_id,code,name,kind,spec,material,
                        x,y,w,d,target_image,checklist_json,sort,status_updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (f"{pid}-{suffix}", pid, areas[area], teams[team], code, p["name"], p["kind"],
                      p["spec"], p["material"], p["x"], p["y"], p["w"], p["d"], p["target_image"],
                      dump(p["checklist"]), index, config.now()))
    audit(conn, {"builtin":"seed", "custom":"create_project", "import26":"import_from_26"}[source],
          "project", pid, {"points": len(proj["points"]), "replaced": bool(existing)}, ip=ip)


POINTS = """
 SELECT p.id,p.project_id,p.area_id,a.name AS area_name,p.team_id,t.name AS team_name,
 p.code,p.name,p.kind,p.spec,p.material,p.x,p.y,p.w,p.d,p.checklist_json,p.target_image,p.status,
 c.score,c.reasons_json,c.created_at AS latest_checkin_at,coalesce(c.round_no,0) AS round_no,
 c.diff_file,c.photo_file
 FROM points p JOIN areas a ON a.id=p.area_id JOIN teams t ON t.id=p.team_id
 LEFT JOIN checkins c ON c.id=p.current_checkin_id AND c.deleted=0
"""


def point_dict(row, report=False):
    p = dict(row)
    p["status_label"] = config.STATUS[p["status"]]
    p["checklist"] = json.loads(p.pop("checklist_json"))
    p["reasons"] = json.loads(p.pop("reasons_json") or "[]")
    p["qr_url"] = f"/api/points/{p['id']}/qr.png"
    p["target_url"] = "/api/media/target/" + p.pop("target_image")
    for kind in ("diff", "photo"):
        name = p.pop(kind+"_file")
        if report:
            p[kind+"_url"] = f"/api/media/{kind}/{name}" if name else None
    return p


def points(conn, pid, report=False):
    return [point_dict(r, report) for r in conn.execute(POINTS + " WHERE p.project_id=? ORDER BY p.sort", (pid,))]


def point(conn, point_id):
    row = conn.execute(POINTS + " WHERE p.id=?", (point_id,)).fetchone()
    if not row:
        raise HTTPException(404, "未找到点位")
    return point_dict(row)


def internal(conn, point_id):
    row = conn.execute("SELECT * FROM points WHERE id=?", (point_id,)).fetchone()
    if not row:
        raise HTTPException(404, "未找到点位")
    return row


def checkins(conn, *, point_id=None, cid=None):
    where = "c.id=?" if cid else "c.point_id=?"
    query = """SELECT c.id,c.point_id,p.code AS point_code,p.name AS point_name,c.round_no,c.verdict,
               c.status_after,c.score,c.dimensions_json,c.reasons_json,c.photo_file,c.diff_file,c.target_file,
               c.worker,c.note,c.is_demo,c.created_at FROM checkins c JOIN points p ON p.id=c.point_id
               WHERE c.deleted=0 AND """ + where + " ORDER BY c.round_no DESC"
    results = []
    for row in conn.execute(query, (cid or point_id,)):
        c = dict(row)
        for field in ("reasons", "dimensions"):
            c[field] = json.loads(c.pop(field + "_json"))
        for kind in privacy.PUBLIC:
            c[kind+"_url"] = f"/api/media/{kind}/" + c.pop(kind+"_file")
        c["is_demo"] = bool(c["is_demo"])
        c["status_label"] = config.STATUS[c["status_after"]]
        results.append(c)
    if cid and not results:
        raise HTTPException(404, "未找到验收记录")
    return results


def add_round(conn, current, result, cid, worker, note, demo, timestamp, engine, ip):
    pid, point_id, verdict = current["project_id"], current["id"], result["verdict"]
    status = "mismatch" if verdict == "retake" else verdict
    if current["status"] == "rectifying" and verdict != "passed":
        status = "rectifying"
    number = conn.execute("SELECT COALESCE(MAX(round_no), 0) + 1 FROM checkins WHERE point_id = ?", (point_id,)).fetchone()[0]
    filename = cid + ".jpg"
    conn.execute("""INSERT INTO checkins(id,project_id,point_id,round_no,verdict,status_after,score,
                    dimensions_json,reasons_json,raw_file,photo_file,diff_file,worker,note,is_demo,
                    engine_version,created_at,target_file) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (cid, pid, point_id, number, verdict, status, result["score"], dump(result["dimensions"]),
                  dump(result["reasons"]), filename, filename, filename, worker, note, demo,
                  engine, timestamp, current["target_image"]))
    conn.execute("UPDATE points SET status=?,status_updated_at=?,current_checkin_id=? WHERE id=?",
                 (status, timestamp, cid, point_id))
    audit(conn, "checkin", "point", point_id, {"round": number, "verdict": verdict, "id": cid}, worker, ip)


def transition(conn, point_id, action, actor, detail, ip):
    old = internal(conn, point_id)
    if action == "rectify" and old["status"] not in {"mismatch", "missing"}:
        raise HTTPException(409, "仅缺项或与效果图不符的点位可下发整改")
    status = "rectifying" if action == "rectify" else "passed"
    timestamp, cid = config.now(), old["current_checkin_id"]
    conn.execute("""INSERT INTO manual_decisions(point_id,checkin_id,status,actor,reason,created_at)
                    VALUES(?,?,?,?,?,?)""", (point_id, cid, status, actor, detail["reason"], timestamp))
    conn.execute("UPDATE points SET status=?,status_updated_at=? WHERE id=?", (status, timestamp, point_id))
    audit(conn, action, "point", point_id, {**detail, "previous": old["status"], "checkin_id": cid}, actor, ip)
    return point(conn, point_id)


def counts(conn):
    row = conn.execute("SELECT count(*),coalesce(sum(is_demo),0) FROM checkins WHERE deleted=0").fetchone()
    return dict(total=row[0], demo=row[1], real=row[0]-row[1])


def purge(conn, scope, pid, ip, reimport=False):
    if pid:
        project(conn, pid)
    rows = conn.execute("""SELECT * FROM checkins WHERE deleted=0 AND (?='all' OR is_demo=1)
                           AND (? IS NULL OR project_id=?)""", (scope, pid, pid)).fetchall()
    files = [(kind, row[kind+"_file"]) for row in rows for kind in ("raw","photo","diff")]
    for kind, name in files:
        privacy.path(kind, name)
    ids = [(r["id"],) for r in rows]
    conn.executemany("UPDATE checkins SET deleted=1 WHERE id=?", ids)
    conn.executemany("DELETE FROM manual_decisions WHERE checkin_id=?", ids)
    affected = {row["point_id"] for row in rows}
    if scope == "all":
        # A manager can also accept an unphotographed point. Clear that override
        # only within the selected project, even when it has no photo files.
        affected.update(row[0] for row in conn.execute("""SELECT id FROM points
                        WHERE current_checkin_id IS NULL AND status!='pending'
                        AND (? IS NULL OR project_id=?)""", (pid, pid)))
        conn.execute("""DELETE FROM manual_decisions WHERE checkin_id IS NULL AND point_id IN
                        (SELECT id FROM points WHERE ? IS NULL OR project_id=?)""", (pid, pid))
    for point_id in affected:
        last = conn.execute("""SELECT c.id, coalesce(
                (SELECT d.status FROM manual_decisions d WHERE d.checkin_id=c.id AND d.point_id=c.point_id
                 ORDER BY d.id DESC LIMIT 1), c.status_after) AS status
                FROM checkins c WHERE c.point_id=? AND c.deleted=0 ORDER BY c.round_no DESC LIMIT 1""",
                            (point_id,)).fetchone()
        conn.execute("UPDATE points SET current_checkin_id=?,status=?,status_updated_at=? WHERE id=?",
                     (last["id"] if last else None, last["status"] if last else "pending", config.now(), point_id))
    remaining = counts(conn)
    result = dict(deleted_checkins=len(rows), deleted_files=privacy.trash_files(files),
                  remaining_demo=remaining["demo"], remaining_total=remaining["total"])
    if rows or not reimport:
        audit(conn, "purge_test_photos", "project", pid or "*",
              dict(scope=scope, reimport=reimport, **result), "管理员", ip)
    return result
