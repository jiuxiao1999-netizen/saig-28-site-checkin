"""Full HTTP acceptance flow. ./tests/run_all.sh provisions an isolated server."""
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "data/fixtures"
ORIGIN = "http://127.0.0.1:8728"
STATES = ("passed", "missing", "pending", "mismatch", "rectifying")
MATRIX = {
    "pass": {"passed"}, "empty": {"missing"}, "hue": {"mismatch"},
    "missing_part": {"missing", "mismatch"}, "blurry_dark": {"retake"},
}


def get(client, route, **params):
    return client.get("/api/" + route, params=params).raise_for_status().json()


def post(client, route, **body):
    return client.post("/api/" + route, json=body).raise_for_status().json()


def check_isolation(client):
    # Neither import26 nor purge may run on a user's existing database.
    data = Path(os.environ.get("SAIG28_DATA_DIR", "")).resolve()
    if not (os.getenv("SAIG28_TEST_PID") and data.parent.name.startswith("saig28-test.")
            and data.name == "e2e" and (data / "runtime/sitecheckin.db").is_file()):
        pytest.fail("请通过 ./tests/run_all.sh 运行，禁止在已有服务上执行导入和销毁")
    os.kill(int(os.environ["SAIG28_TEST_PID"]), 0)
    db = get(client, "admin/overview")["db"]
    assert Path(db["path"]).resolve() == data / "runtime/sitecheckin.db"
    assert db["projects"] == 2 and db["checkins"] == 0
    return data / "uploads"


def check_exif(source):
    with Image.open(source) as image:
        image.load()
        assert not image.getexif() and "exif" not in image.info
        return image.size


def upload(client, point, key, case, round_no=1):
    image = FIXTURES / f"{key}_{case}.jpg"
    if image.name == "bagong_pass.jpg":
        with Image.open(image) as source:
            assert source.getexif().get_ifd(34853) and source.getexif()[272]
    params = dict(point_id=point["id"], worker="验收测试", note=case, is_demo=1)
    data = client.post("/api/checkins", params=params, content=image.read_bytes(),
                       headers={"Content-Type": "image/jpeg"}).raise_for_status().json()
    visit = data["checkin"]
    assert visit["verdict"] in MATRIX[case], (key, case, visit)
    assert visit["is_demo"] and visit["round_no"] == round_no
    status = "mismatch" if visit["verdict"] == "retake" else visit["verdict"]
    assert visit["status_after"] == data["point"]["status"] == status
    assert visit["point_id"] == point["id"] and visit["reasons"]
    dims = visit["dimensions"]
    for name in ("color_shift", "structure_diff", "emptiness", "coverage"):
        assert 0 <= dims[name] <= 1
    if case == "pass":
        assert visit["score"] >= 80
    elif case == "empty":
        assert dims["emptiness"] >= .45
    elif case == "hue":
        assert dims["color_shift"] >= max(.40, dims["structure_diff"], dims["emptiness"], 1 - dims["coverage"])
    elif case == "missing_part":
        assert dims["coverage"] < .75 or dims["structure_diff"] >= .42
    else:
        assert not dims["quality_ok"] and "重拍" in visit["reasons"][0]
    for kind in ("photo", "diff"):
        url = visit[kind + "_url"]
        assert url.startswith(f"/api/media/{kind}/")
        response = client.get(url).raise_for_status()
        assert "no-store" in response.headers["cache-control"]
        assert response.headers["x-content-type-options"] == "nosniff"
        size = check_exif(BytesIO(response.content))
        if kind == "photo":
            assert size[0] == 960
        else:
            assert size == (1280, 760)
            if case in ("hue", "empty"):
                with Image.open(BytesIO(response.content)) as annotated:
                    region = annotated.crop((652, 100, 1252, 550))
                    red = sum(r > 170 and g < 90 and b < 130 and r - g > 105
                              for r, g, b in region.get_flattened_data())
                    assert red > 100, "差异图右半侧缺少红色标注"
    return visit


def assert_totals(row, points):
    by_state = Counter(point["status"] for point in points)
    assert row["total"] == len(points) == sum(row[s] for s in STATES)
    for state in STATES:
        assert row[state] == by_state[state]
    assert row["missing_total"] == row["pending"] + row["missing"]
    assert row["rate"] == int(100 * row["passed"] / row["total"] + .5)


def check_report(client, pid):
    detail = get(client, "projects/" + pid)
    points = detail["points"]
    stats = detail["stats"]
    assert_totals(stats, points)
    summary = get(client, "report/summary", project_id=pid)
    assert summary["stats"] == stats
    assert {issue["code"] for issue in summary["issues"]} == {
        p["code"] for p in points if p["status"] in ("missing", "mismatch", "rectifying")
    }
    for group in ("area", "team"):
        result = get(client, "stats", project_id=pid, group_by=group)
        assert result["stats"] == stats and result["group_by"] == group
        rows = result["rows"]
        assert rows == summary["by_" + group]
        assert {r["name"] for r in rows} == {p[group + "_name"] for p in points}
        for field in (*STATES, "total", "missing_total"):
            assert sum(row[field] for row in rows) == stats[field]
        for row in rows:
            assert_totals(row, [p for p in points if p[group + "_name"] == row["name"]])
    text = summary["wechat_text"]
    assert detail["project"]["name"] in text and f"{stats['rate']}%" in text
    assert all(row["name"] in text for row in summary["by_area"])
    assert summary["issues"] and all(issue["code"] in text for issue in summary["issues"])
    assert re.search(r"\d{1,2}:\d{2}", text)
    workbook = client.get("/api/export/xlsx", params={"project_id": pid}).raise_for_status()
    check_workbook(workbook.content, summary, points)
    pdf = client.get("/api/export/pdf", params={"project_id": pid}).raise_for_status()
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-") and pdf.content.rstrip().endswith(b"%%EOF")
    assert len(pdf.content) > 10000 and len(re.findall(rb"/Type\s*/Page\b", pdf.content)) >= 2


def read_workbook(content):
    """Read xlsxwriter output with standard XML/ZIP support, preserving empty columns."""
    with ZipFile(BytesIO(content)) as archive:
        assert archive.testzip() is None
        def xml(file):
            return ET.fromstring(archive.read("xl/" + file + ".xml"))
        sheets = xml("workbook").findall(".//{*}sheet")
        assert len(sheets) == 5
        strings = ["".join(si.itertext()) for si in xml("sharedStrings")]
        result = {}
        for i, sheet in enumerate(sheets, 1):
            rows = []
            for row in xml(f"worksheets/sheet{i}").findall(".//{*}sheetData/{*}row"):
                cells = []
                for cell in row.findall("{*}c"):
                    col = 0
                    for char in re.match("[A-Z]+", cell.attrib["r"])[0]:
                        col = col * 26 + ord(char) - 64
                    cells.extend([""] * (col - len(cells) - 1))
                    value = cell.findtext("{*}v", "")
                    if cell.get("t") == "s":
                        value = strings[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = "".join(cell.itertext())
                    elif value and cell.get("t", "n") == "n":
                        value = float(value)
                    cells.append(value)
                if cells:
                    rows.append(cells)
            result[sheet.attrib["name"]] = rows
    return result


def check_workbook(content, summary, points):
    sheets = read_workbook(content)
    assert set(sheets) == {"进度总览", "点位明细", "问题与整改清单", "按区域统计", "按施工队统计"}

    def records(sheet):
        banner, _, headers, *rows = sheets[sheet]
        assert summary["project"]["name"] in banner[0]
        return [dict(zip(headers, row, strict=True)) for row in rows]

    metrics = {"总点位": "total", "已完成": "passed", "缺项": "missing", "未打卡": "pending",
               "与效果图不符": "mismatch", "待整改": "rectifying", "缺项合计": "missing_total", "完成率": "rate"}

    def expected(source):
        return {header: source[key] for header, key in metrics.items()}

    assert records("进度总览") == [{
        "项目": summary["project"]["name"], **expected(summary["stats"]), "需处理": len(summary["issues"]),
    }]
    for title, column, group in (("按区域统计", "区域", "by_area"), ("按施工队统计", "施工队", "by_team")):
        rows = records(title)
        assert len(rows) == len(summary[group])
        assert {row[column]: row for row in rows} == {
            row["name"]: {column: row["name"], **expected(row)} for row in summary[group]
        }
    affected = {issue["code"] for issue in summary["issues"]}
    for title in ("点位明细", "问题与整改清单"):
        by_code = {p["code"]: p for p in points if title == "点位明细" or p["code"] in affected}
        rows = records(title)
        assert len(rows) == len(by_code) and {row["编号"] for row in rows} == by_code.keys()
        for row in rows:
            p = by_code[row["编号"]]
            assert row["点位名称"] == p["name"] and row["状态"] == p["status_label"]
            assert row["区域"] == p["area_name"] and row["施工队"] == p["team_name"]
            assert row["匹配分"] == ("" if p["score"] is None else p["score"])
            assert row["打卡轮次"] == p["round_no"]
            assert row["验收说明"] == "\n".join(p["reasons"])
            if title == "点位明细":
                assert row["规格"] == p["spec"] and row["材料"] == p["material"]


def test_flow():
    if not os.getenv("SAIG28_TEST_PID"):
        pytest.fail("请使用 ./tests/run_all.sh 启动独立验收实例")
    with httpx.Client(base_url=ORIGIN, trust_env=False, timeout=40) as client:
        health = get(client, "health")
        assert health["ok"] and health["db"] == "ok" and health["service"] == "saig28-site-checkin"
        assert health["outbound_requests"] == 0 and not health["mm_hook_enabled"]
        uploads = check_isolation(client)
        builtins = {"bagong-26", "saig-26"}
        projects = get(client, "projects")["projects"]
        assert {p["id"] for p in projects if p["source"] == "builtin"} == builtins
        assert all(p["point_count"] == p["stats"]["pending"] == 10 for p in projects)
        imported = post(client, "projects/import26", mode="local")
        assert imported["imported_points"] >= 20 and imported["target_images"] >= 2
        all_projects = get(client, "projects")["projects"]
        assert {"imp26-v1-outdoor", "imp26-v2-indoor"} <= {p["id"] for p in all_projects if p["source"] == "import26"}
        visits = []
        for key in ("bagong", "saig"):
            pid = key + "-26"
            points = sorted(get(client, "projects/" + pid)["points"], key=lambda p: p["code"])
            assert len(points) == 10 and all(p["status"] == "pending" for p in points)
            imported_pid = "imp26-v1-outdoor" if key == "bagong" else "imp26-v2-indoor"
            other = sorted(get(client, "projects/" + imported_pid)["points"], key=lambda p: p["code"])
            for p, q in zip(points, other, strict=True):
                for field in ("code", "name", "kind", "x", "y", "w", "d", "spec", "material", "area_name", "team_name"):
                    assert p[field] == q[field]
            for point, case in zip(points, MATRIX):
                visits.append(upload(client, point, key, case))
            raw = uploads / "raw" / (visits[-5]["id"] + ".jpg")
            assert raw.is_file()
            check_exif(raw)
            for path in ("/api/media/raw/", "/raw/", "/data/uploads/raw/", "/uploads/raw/"):
                assert client.get(path + raw.name).status_code in (403, 404)
            changed = points[2]
            route = "points/" + changed["id"]
            revised = post(client, route + "/rectify", actor="项目负责人", reason="复核背景色")
            assert revised["point"]["status"] == "rectifying"
            visits.append(upload(client, changed, key, "pass", 2))
            history = get(client, route)
            assert history["point"]["status"] == "passed"
            assert [c["verdict"] for c in history["checkins"]] == ["passed", "mismatch"]
            # Leave a different issue under rectification to exercise the report column.
            pending_fix = post(client, "points/" + points[1]["id"] + "/rectify",
                               actor="项目负责人", reason="确认材料进场并补拍")
            assert pending_fix["point"]["status"] == "rectifying"
            check_report(client, pid)
        overview = get(client, "privacy/overview")
        policy = overview["policy"]
        assert policy["exif_stripped"] and not policy["raw_dir_exposed"] and policy["watermark_text"]
        assert policy["outbound_policy"] == "deny-all" and policy["outbound_requests"] == 0
        assert overview["counts"]["demo"] == overview["counts"]["total"] == len(visits)
        files = [file for kind in ("raw", "photo", "diff") for file in (uploads / kind).glob("*.jpg")]
        assert len(files) == 3 * len(visits)
        for file in files:
            check_exif(file)
        invalid = client.post("/api/privacy/purge", json={"scope": "demo", "confirm": "NO"})
        assert invalid.status_code == 400 and all(file.is_file() for file in files)
        purged = post(client, "privacy/purge", scope="demo", confirm="PURGE")
        assert purged["deleted_files"] == len(files) and purged["deleted_checkins"] == len(visits)
        assert purged["remaining_demo"] == purged["remaining_total"] == 0
        assert all(not file.exists() for file in files)
        for visit in visits:
            assert client.get(visit["photo_url"]).status_code in (403, 404)
            assert client.get(visit["diff_url"]).status_code in (403, 404)
        for pid in builtins:
            detail = get(client, "projects/" + pid)
            assert detail["stats"]["pending"] == 10
            assert all(p["status"] == "pending" and p["round_no"] == 0 for p in detail["points"])
        overview = get(client, "privacy/overview")
        assert overview["counts"]["total"] == 0
        assert any(log["action"] == "purge_test_photos" for log in overview["recent_audit"])
        actions = {entry["action"] for entry in get(client, "admin/audit", limit=100)["logs"]}
        assert {"import_from_26", "checkin", "rectify", "export_xlsx", "export_pdf", "purge_test_photos"} <= actions
        assert get(client, "health")["outbound_requests"] == 0
