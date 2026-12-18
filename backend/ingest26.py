"""Parse event-planner plans and offline quotation workbooks, without an HTTP client."""
import base64
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from PIL import Image, ImageDraw

from . import config, db, privacy

TEAMS = ["搭建一队·桁架舞台", "搭建二队·座席篷房", "搭建三队·签到导视"]
CHECKS = dict(stage=["舞台台面","舞台背景","地毯"], screen=["LED 屏体","屏幕边框"],
              tv=["辅助屏","立式支架"], audio=["灯光塔桁架","线阵音箱"], seating=["座椅阵列"],
              tent=["篷房顶","篷房围布"], signwall=["背景墙画面"], checkin=["签到台"],
              decor=["拍照装置主体","红砖肌理"], arch=["拱门门头"], catering=["长条桌","台布"],
              booth=["展台主体","KT 板画面"], control=["导播台","设备架"])
OUTDOOR = {"舞台区": ("stage","audio"), "座席区": ("seating",), "市集展棚区": ("tent",),
           "签到入口区": ("signwall","checkin","decor","arch")}
INDOOR = {"舞台大屏区": ("stage","screen","tv"), "座席区": ("seating",),
          "展区与导播": ("booth","control"), "签到茶歇区": ("checkin","signwall","catering")}


def b64(value):
    if not isinstance(value, str):
        raise ValueError("缺少上传内容")
    raw = base64.b64decode(value.split(",", 1)[-1], validate=True)
    if len(raw) > config.MAX_BYTES:
        raise HTTPException(413, "文件超过 15 MB")
    return raw


def read_xml(z, part):
    item = z.getinfo(part)
    if item.file_size > 5_000_000 or item.flag_bits & 1:
        raise ValueError("工作表过大或已加密")
    data = z.read(item)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper() or b"\x00" in data:
        raise ValueError("不支持该工作表格式")
    return ET.fromstring(data)


def quote_rows(blob):
    with ZipFile(BytesIO(blob)) as z:
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(t.text or "" for t in item.iterfind(".//{*}t"))
                       for item in read_xml(z, "xl/sharedStrings.xml")]
        sheet = read_xml(z, "xl/worksheets/sheet1.xml")
        for row in sheet.iterfind(".//{*}row"):
            cells = {}
            for cell in row.findall("{*}c"):
                col = re.match("[A-Z]+", cell.get("r", ""))
                if not col:
                    continue
                text = cell.findtext("{*}v") or ""
                if cell.get("t") == "s":
                    text = strings[int(text)]
                elif cell.get("t") == "inlineStr":
                    text = "".join(t.text or "" for t in cell.iterfind(".//{*}t"))
                cells[col.group()] = text.strip()
            yield cells


def parse_xlsx(blob):
    aliases = {"code": ("编号","点位编号","序号","编码","点位编码","ID"), "name": ("名称","点位名称","项目","项目名称","品名","点位"),
               "qty": ("数量","工程量"), "unit": ("单位",), "spec": ("规格","规格尺寸","规格型号"), "area": ("区域","分区")}
    header, points = {}, []
    try:
        for idx, row in enumerate(quote_rows(blob)):
            if not header:
                if idx >= 10:
                    break
                fields = {key: col for key, names in aliases.items() for col, label in row.items() if label in names}
                if "code" not in fields and "点位" in row.values():
                    name = next((k for k,v in row.items() if v in ("名称","点位名称","项目名称")), None)
                    if name:
                        fields.update(code=next(k for k,v in row.items() if v=="点位"), name=name)
                # Actual #26 sheet A1 is the venue title; B1 is 项目.
                if "name" in fields and ("code" in fields or ("qty" in fields and fields["name"] == "B")):
                    fields.setdefault("code", "A")
                    header = fields
                continue
            p = {key: row.get(col, "") for key, col in header.items()}
            if not p["name"] or not p["code"] or re.search(r"合计|小计|税额|运输费|运费|总价|总计", p["code"]+p["name"]):
                continue
            i = len(points)
            p.update(x=5+20*(i%5), y=5+20*(i//5), w=15, d=12)
            if not p.get("spec"):
                p["spec"] = p.get("qty","")+p.get("unit","")
            points.append(p)
    except (BadZipFile, ET.ParseError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as exc:
        raise ValueError("无法读取报价表，请上传有效的 #26 quote.xlsx") from exc
    if not points:
        raise ValueError("未找到含编号、名称的点位清单")
    indoor = points[0]["code"].startswith("S")
    return dict(title="报价表施工验收", points=points, W=110, H=max(80, 20*math.ceil(len(points)/5)+10),
                venue={"type": "indoor" if indoor else "outdoor"})


def clean(value, limit=120, required=False):
    if value is None:
        value = ""
    if not isinstance(value, (str, int, float)):
        raise ValueError("字段格式不正确")
    value = " ".join(str(value).split())
    if len(value) > limit or (required and not value):
        raise ValueError(f"名称或编号不能为空且不超过 {limit} 字")
    return value


def number(value, positive=False):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("请填写有效的点位尺寸及坐标") from exc
    if not math.isfinite(result) or abs(result) > 1_000_000 or (positive and result <= 0):
        raise ValueError("请检查平面图尺寸及坐标")
    return result


def normalize(plan, pid, name=None, custom=False):
    if not isinstance(plan, dict) or not isinstance(plan.get("venue", {}), dict):
        raise ValueError("请提供有效的 plan.json")
    venue = plan.get("venue", {})
    indoor = venue.get("type") == "indoor"
    points = plan.get("points")
    if not isinstance(points, list) or not 1 <= len(points) <= 500:
        raise ValueError("请提供 1 到 500 个施工点位")
    title = name or plan.get("name") or (not custom and (plan.get("title") or venue.get("name"))) or ""
    proj = dict(id=pid, name=clean(title or ("" if custom else "#26 施工验收"), required=True),
                venue_name=clean(plan.get("venue_name") or venue.get("name") or title),
                width=number(plan.get("width", plan.get("W", venue.get("W", 240))), True),
                height=number(plan.get("height", plan.get("H", venue.get("H", 160))), True), points=[])
    codes, teams = set(), {}
    for i, p in enumerate(points):
        if not isinstance(p, dict):
            raise ValueError("点位格式不正确")
        code = clean(p.get("code") or p.get("id") or f"P{i+1:02d}", 32, True)
        if code in codes:
            raise ValueError("点位编号重复")
        codes.add(code)
        kind = clean(p.get("kind") or "other", 40)
        areas = INDOOR if indoor else OUTDOOR
        area = next((a for a, kinds in areas.items() if kind in kinds), "")
        if (custom or not area) and isinstance(p.get("area"), str):
            area = clean(p["area"], 60)
        area = area or "综合区"
        teams.setdefault(area, TEAMS[len(teams)%3])
        checklist = p.get("checklist") or CHECKS.get(kind) or [p.get("name")]
        if not isinstance(checklist, list) or len(checklist) > 40:
            raise ValueError("点位检查项格式不正确")
        proj["points"].append(dict(code=code, name=clean(p.get("name"), 100, True), kind=kind, area=area,
            team=clean(p.get("team") or teams[area], 60), spec=clean(p.get("spec"), 240),
            material=clean(p.get("material"), 240), checklist=[clean(s, 100, True) for s in checklist],
            x=number(p.get("x", (i%5+.1)*proj["width"]/5)), y=number(p.get("y", (i//5+.1)*proj["height"]/math.ceil(len(points)/5))),
            w=number(p.get("w", proj["width"]*.15), True), d=number(p.get("d", proj["height"]*.7/math.ceil(len(points)/5)), True)))
    return proj


def placeholder():
    image = Image.new("RGB", (960, 720), "#E6EEF2")
    draw = ImageDraw.Draw(image)
    for i in range(7):
        draw.rectangle((100+i*112, 240, 180+i*112, 490), fill="#207976" if i%2 else "#204563")
    draw.text((480,120), "示例点位 · 请上传项目效果图", fill="#173754", font=privacy.font(40), anchor="mm")
    return image


def target_name(image):
    # Immutable, content-addressed reference images survive target changes.
    # Reimporting the same venue must not grow the uploads directory.
    digest = hashlib.sha256(str(image.size).encode())
    digest.update(image.tobytes())
    name = digest.hexdigest() + ".jpg"
    if not privacy.path("target", name).exists():
        privacy.save(image, "target", name, 96)
    return name


def default_target(indoor, warnings):
    n = 2 if indoor else 1
    raw = config.ORDER26 / f"assets/raw/venue{n}_after.jpg"
    key = "saig" if indoor else "bagong"
    seed = config.SEED / f"projects/{key}-26/target/{key}.jpg"
    for file, root in ((raw, config.ORDER26), (seed, config.SEED)):
        if file.resolve().is_relative_to(root.absolute()) and file.is_file():
            return privacy.decode(file.read_bytes())
    warnings.append("未找到默认效果图，已用示意图占位，请更换效果图")
    return placeholder()


def local_plans(local_dir):
    root = config.VENUES.absolute()
    if local_dir and not isinstance(local_dir, str):
        raise ValueError("请检查 #26 目录")
    folder = Path(os.path.abspath(local_dir)) if local_dir else root
    if local_dir is None and not root.is_dir():
        raise HTTPException(404, "未找到 #26 本地方案，可上传 plan.json 导入")
    if (".." in folder.parts or not folder.is_relative_to(root)
            or not folder.resolve().is_relative_to(root)):
        raise HTTPException(403, "仅允许读取 #26 的 venues 交付目录")
    if folder == root:
        paths = sorted(root.glob("venue-*/plan.json"))
    else:
        paths = [folder/"plan.json"]
    if not paths or not all(p.resolve().is_relative_to(root) and p.is_file() for p in paths):
        raise HTTPException(404, "未找到 #26 本地方案，可上传 plan.json 导入")
    for file in paths:
        plan = json.loads(file.read_text(encoding="utf-8-sig"))
        render = file.parent / "render-marked.jpg"
        if not render.resolve().is_relative_to(root):
            raise ValueError("效果图路径无效")
        yield plan, str(file), privacy.decode(render.read_bytes()) if render.is_file() else None


def ingest(conn, body, ip="", custom=False):
    mode = "custom" if custom else body.get("mode", "auto")
    warnings = []
    if mode == "auto":
        mode = "plan" if body.get("plan") else "xlsx" if body.get("xlsx_base64") else "local"
    if mode == "local":
        inputs = local_plans(body.get("local_dir"))
    elif mode in ("custom","plan","xlsx"):
        plan = body if custom else body.get("plan")
        if mode == "xlsx":
            plan = parse_xlsx(b64(body.get("xlsx_base64")))
            warnings.append("Excel 无平面图坐标，已自动布局")
        inputs = [(plan, "upload", None)]
    else:
        raise ValueError("不支持的导入方式")
    uploaded = privacy.decode(b64(body["target_image_base64"])) if body.get("target_image_base64") else None
    projects = []
    for plan, ref, image in inputs:
        if not isinstance(plan, dict) or not isinstance(plan.get("venue",{}), dict):
            raise ValueError("请上传有效的方案")
        venue = plan.get("venue", {})
        if mode == "local":
            slug = clean(venue.get("id"), 34, True).lower()
            if not re.fullmatch("[a-z0-9_-]+", slug):
                raise ValueError("场地编号格式不正确")
            pid = "imp26-"+slug
        elif custom:
            pid = "custom-"+uuid4().hex[:10]
        else:
            digest = hashlib.sha256(json.dumps(plan, sort_keys=True, allow_nan=False).encode()).hexdigest()[:6]
            pid = "imp26-custom-"+digest
        proj = normalize(plan, pid, body.get("name"), custom)
        target = uploaded or image or default_target(venue.get("type") == "indoor", warnings)
        filename = target_name(target)
        for p in proj["points"]:
            p["target_image"] = filename
        projects.append((proj, ref))
    for proj, ref in projects:
        db.put_project(conn, proj, "custom" if custom else "import26", ref, ip)
    result = dict(project_id=projects[0][0]["id"], imported_points=sum(len(p["points"]) for p, _ in projects))
    if not custom:
        result.update(name=projects[0][0]["name"], target_images=len(projects), warnings=warnings)
    return result
