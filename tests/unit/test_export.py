from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from backend import db, export_pdf, report


def read_workbook(blob):
    with ZipFile(BytesIO(blob)) as z:
        assert z.testzip() is None
        texts = ["".join(n.itertext()) for n in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheets = ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
        result = {}
        for index,sheet in enumerate(sheets,1):
            table = ET.fromstring(z.read(f"xl/worksheets/sheet{index}.xml"))
            assert not table.findall(".//{*}f")
            rows = []
            for row in table.findall(".//{*}sheetData/{*}row"):
                cells = []
                for cell in row.findall("{*}c"):
                    value = cell.findtext("{*}v")
                    column = ord(cell.get("r")[0])-65
                    cells.extend([None]*(column+1-len(cells)))
                    if value is not None:
                        cells[column] = texts[int(value)] if cell.get("t")=="s" else int(value)
                rows.append(cells)
            result[sheet.get("name")] = rows
            if index in (2,3) and len(rows)>3:
                assert table.findall(".//{*}conditionalFormatting")
        return result


def test_workbook_vs_all_api_counts(client,submit):
    for i,case in enumerate(["pass","hue","empty","blurry_dark"],1):
        submit(case,point=f"bagong-26-P{i:02d}")
    client.post("/api/points/bagong-26-P04/rectify",json=dict(actor="负责人",reason="补拍")).raise_for_status()
    params = {"project_id":"bagong-26"}
    resp = client.get("/api/export/xlsx",params=params)
    assert resp.headers["content-disposition"]=='attachment; filename="saig28_progress_bagong-26.xlsx"'
    assert resp.headers["content-type"].endswith("spreadsheetml.sheet")
    tables = read_workbook(resp.content)
    assert list(tables)==["进度总览","点位明细","问题与整改清单","按区域统计","按施工队统计"]
    metrics = ("total","passed","missing","pending","mismatch","rectifying","missing_total","rate")
    for tab,group in [("按区域统计","area"),("按施工队统计","team")]:
        data = client.get("/api/stats",params={**params,"group_by":group}).json()
        assert tables["进度总览"][3][1:]==[data["stats"][key] for key in metrics]+[3]
        assert tables[tab][3:]==[[row["name"],*(row[key] for key in metrics)] for row in data["rows"]]
    points = client.get("/api/projects/bagong-26").json()["points"]
    for tab in ("点位明细","问题与整改清单"):
        relevant = [p for p in points if tab=="点位明细" or p["status"] in report.ISSUES]
        for row,p in zip(tables[tab][3:],relevant,strict=True):
            assert row[:8]==[p[k] for k in ("code","name","area_name","team_name","status_label","score","round_no","latest_checkin_at")]
            assert (row[8] or "")=="\n".join(p["reasons"])
            if tab=="点位明细":
                assert row[9:]==[p["spec"],p["material"]]


def test_spreadsheet_formula_literal(client):
    payload = {"name":"公式检查","points":[{"name":"=1+1","spec":"https://invalid.example"}]}
    pid = client.post("/api/projects/custom",json=payload).json()["project_id"]
    output = client.get("/api/export/xlsx",params={"project_id":pid}).content
    with ZipFile(BytesIO(output)) as book:
        xml = book.read("xl/worksheets/sheet2.xml")
        assert b"<f>" not in xml and b"<hyperlink" not in xml
        assert b"=1+1" in book.read("xl/sharedStrings.xml")


def test_pdf_page_size_and_evidence(client,submit):
    params = {"project_id":"bagong-26"}
    for i,case in enumerate(["empty","hue","pass"],1):
        submit(case,point=f"bagong-26-P{i:02d}")
    resp = client.get("/api/export/pdf",params=params)
    assert resp.headers["content-type"]=="application/pdf"
    assert resp.headers["content-disposition"].endswith('bagong-26.pdf"')
    pdf = resp.content
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    assert len(re.findall(rb"/Type\s*/Page\b",pdf))==3
    assert len(re.findall(rb"/Width\s+1240\b",pdf))==3
    assert len(re.findall(rb"/Height\s+1754\b",pdf))==3
    assert b"/MediaBox" in pdf and len(pdf)>100000
    assert client.get("/api/admin/audit").json()["logs"][0]["action"]=="export_pdf"


def test_pdf_empty_summary():
    summary = report.summary({"id":"empty","name":"空项目"},[])
    image = export_pdf.cover(summary)
    assert image.size==(1240,1754)
    assert export_pdf.render(summary,[]).startswith(b"%PDF-")


def test_purge_demo_restores_manual_decisions_in_stats_and_exports(client, submit):
    params = {"project_id": "saig-26"}
    decisions = {"S03": ("rectify", "rectifying"), "S04": ("accept", "passed")}
    original = {}
    for code, (action, status) in decisions.items():
        pid = "saig-26-" + code
        item = submit("hue", point=pid, venue="saig", demo=False)["checkin"]
        assert item["status_after"] == "mismatch"
        original[code] = item
        result = client.post(f"/api/points/{pid}/{action}", json={"actor":"负责人", "reason":"核对画面"})
        assert result.raise_for_status().json()["point"]["status"] == status
        demo = submit("pass" if code == "S03" else "hue", point=pid, venue="saig")
        assert demo["point"]["status"] != status
    purge = {**params, "scope":"demo", "confirm":"PURGE"}
    assert client.post("/api/privacy/purge", json=purge).raise_for_status().json()["deleted_checkins"] == 2
    for code, (_, status) in decisions.items():
        detail = client.get("/api/points/saig-26-" + code).json()
        assert detail["checkins"] == [original[code]] and detail["point"]["status"] == status
    with db.connect() as conn:
        rows = conn.execute("SELECT checkin_id,status,actor,reason FROM manual_decisions ORDER BY id").fetchall()
        assert [tuple(r) for r in rows] == [(original[k]["id"], s, "负责人", "核对画面")
                                            for k, (_, s) in decisions.items()]
    stats = client.get("/api/stats", params=params).json()["stats"]
    assert (stats["passed"],stats["rectifying"],stats["mismatch"],stats["pending"],stats["rate"]) == (1,1,0,8,10)
    summary = client.get("/api/report/summary", params=params).json()
    assert summary["stats"] == stats and [item["code"] for item in summary["issues"]] == ["S03"]
    assert "S03" in summary["wechat_text"] and "S04" not in summary["wechat_text"]
    assert "完成 1/10 个点位（10%）" in summary["wechat_text"] and "待整改 1" in summary["wechat_text"]
    tables = read_workbook(client.get("/api/export/xlsx", params=params).raise_for_status().content)
    assert tables["进度总览"][3][1:] == [10,1,0,8,0,1,8,10,1]
    assert [(row[0],row[4]) for row in tables["点位明细"][5:7]] == [("S03","待整改"), ("S04","已完成")]
    assert [row[0] for row in tables["问题与整改清单"][3:]] == ["S03"]
    pdf = client.get("/api/export/pdf", params=params).raise_for_status().content
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 2
    client.post("/api/privacy/purge", json={**purge,"scope":"all"}).raise_for_status()
    assert client.get("/api/stats", params=params).json()["stats"]["pending"] == 10
    with db.connect() as conn:
        assert not conn.execute("SELECT 1 FROM manual_decisions").fetchone()
