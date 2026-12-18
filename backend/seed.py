import json
import re

from . import config, db, ingest26, privacy


def seed():
    with db.connect(write=True) as conn:
        manifest = config.SEED / "manifest.json"
        if conn.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
            if not manifest.is_file() or not conn.execute("SELECT 1 FROM projects WHERE id='demo-28'").fetchone():
                return
            if conn.execute("SELECT 1 FROM projects WHERE id!='demo-28'").fetchone():
                return
            # A newly installed seed pack may replace only an untouched fallback.
            if not conn.execute("SELECT 1 FROM audit_logs WHERE action!='seed' LIMIT 1").fetchone():
                conn.execute("DELETE FROM projects WHERE id='demo-28'")
        if not manifest.is_file():
            project = ingest26.normalize(dict(name="施工验收示例", points=[{"name":"舞台示例","kind":"stage"}]), "demo-28")
            project["points"][0]["target_image"] = ingest26.target_name(ingest26.placeholder())
            db.put_project(conn, project, "builtin", "fallback")
            return
        entries = json.loads(manifest.read_text(encoding="utf-8"))["projects"]
        for entry in sorted(entries, key=lambda e: e.get("sort",0) if isinstance(e, dict) else 0):
            pid = entry["id"] if isinstance(entry, dict) else entry
            if not re.fullmatch(r"[a-z0-9_-]{1,36}", pid):
                raise ValueError("示例项目编号错误")
            folder = config.SEED / "projects" / pid
            file = folder / "project.json"
            if not file.resolve().is_relative_to(config.SEED):
                raise ValueError("示例项目路径错误")
            data = json.loads(file.read_text(encoding="utf-8"))
            project = ingest26.normalize(data, pid, custom=True)
            targets = {}
            for p, raw in zip(project["points"], data["points"]):
                target = folder / raw["target_image"]
                if not target.resolve().is_relative_to(folder/"target"):
                    raise ValueError("示例图片路径错误")
                if target not in targets:
                    targets[target] = ingest26.target_name(privacy.decode(target.read_bytes()))
                p["target_image"] = targets[target]
            db.put_project(conn, project, "builtin", data.get("source_ref", pid))
