"""Build two empty demo projects and ten reproducible local upload samples."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, TiffImagePlugin

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT.parent / "order-26-event-planner"
SEED = ROOT / "data/seed"
FIXTURES = ROOT / "data/fixtures"
TEAMS = ("搭建一队·桁架舞台", "搭建二队·座席篷房", "搭建三队·签到导视")
CHECKLISTS = {
    "stage": ["舞台台面", "舞台背景", "地毯"], "screen": ["LED 屏体", "屏幕边框"],
    "tv": ["辅助屏", "立式支架"], "audio": ["灯光塔桁架", "线阵音箱"],
    "seating": ["座椅阵列"], "tent": ["篷房顶", "篷房围布"], "signwall": ["背景墙画面"],
    "checkin": ["签到台"], "decor": ["拍照装置主体", "红砖肌理"], "arch": ["拱门门头"],
    "catering": ["长条桌", "台布"], "booth": ["展台主体", "KT 板画面"],
    "control": ["导播台", "设备架"],
}
VENUES = (
    ("bagong", "武汉巴公房子户外活动施工验收", "venue-1-outdoor", "P", [
        ("舞台区", {"stage", "audio"}), ("座席区", {"seating"}),
        ("市集展棚区", {"tent"}), ("签到入口区", {"signwall", "checkin", "decor", "arch"}),
    ]),
    ("saig", "SAIG 会场室内峰会搭建验收", "venue-2-indoor", "S", [
        ("舞台大屏区", {"stage", "screen", "tv"}), ("座席区", {"seating"}),
        ("展区与导播", {"booth", "control"}), ("签到茶歇区", {"checkin", "signwall", "catering"}),
    ]),
)


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def mock_exif():
    """An invented device and coordinates at 0°N, 0°E. Never copy device metadata."""
    exif = Image.Exif()
    exif[271], exif[272] = "SAIG Test", "Fixture Camera"
    zero = TiffImagePlugin.IFDRational(0, 1)
    exif[34853] = {1: "N", 2: (zero, zero, zero), 3: "E", 4: (zero, zero, zero)}
    return exif


def empty_site(size, indoor):
    """Sparse panel joints and perspective paving keep the empty scene in focus."""
    w, h = size
    seam = int(h * (0.66 if indoor else 0.52))
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(h):
        v = round(199 - 44 * y / seam if y < seam else 128 + 44 * (y - seam) / (h - seam))
        draw.line((0, y, w, y), (v + 3, v + 2, v) if indoor else (v, v + 1, v + 3))
    for x in range(w // 12, w, w // 6):
        draw.line((x, 0, x, seam), (127, 127, 126), 2)
        draw.line((x + 2, 0, x + 2, seam), (206, 206, 204))
    draw.rectangle((0, seam - 12, w, seam), fill=(91, 92, 93))
    draw.line((0, seam - 13, w, seam - 13), (202, 201, 200), 2)
    for i in range(-7, 8):
        x = w // 2 + i * (w // 13)
        draw.line((x, seam, w // 2 + (x - w // 2) * 2.6, h), (106, 107, 108), 2)
    for f in (0.08, 0.21, 0.4, 0.68):
        y = seam + round(f * (h - seam))
        draw.line((0, y, w, y), (110, 111, 112), 2)
        draw.line((0, y + 2, w, y + 2), (176, 175, 174))
    shade = Image.new("L", size)
    ImageDraw.Draw(shade).polygon([(0, 0), (w // 4, 0), (w * 2 // 3, h), (0, h)], fill=42)
    return Image.composite(Image.new("RGB", size, (70, 73, 75)), image, shade.filter(ImageFilter.GaussianBlur(28)))


def stage_mockup(indoor):
    """Illustrated fallback only when a planner export has no original rendering."""
    image = empty_site((1344, 756), indoor)
    d = ImageDraw.Draw(image)
    ink = (16, 42, 57)
    if not indoor:
        d.rectangle((0, 0, 1344, 330), fill="#B36E50")
        for y in (8, 156):
            for x in range(20, 1344, 107):
                d.rounded_rectangle((x, y, x + 72, y + 130), radius=30, fill="#EBC09B")
                d.rounded_rectangle((x + 6, y + 6, x + 66, y + 123), radius=24, fill=ink)
                d.line((x + 36, y + 8, x + 36, y + 122), "#D9AA87", 3)
    for x in (207, 1080):
        d.rectangle((x, 68, x + 50, 438), fill=ink)
        for y in range(70, 407, 42):
            d.line([(x, y), (x + 50, y + 21), (x, y + 42)], fill="#B7CCD2", width=4)
    d.rectangle((205, 48, 1132, 81), fill=ink)
    for x in range(252, 1100, 84):
        d.ellipse((x, 67, x + 20, 87), fill="#FFDF92")
    d.rectangle((293, 100, 1050, 385), fill=ink)
    for x, color in ((301, "#12607E"), (444, "#117E90"), (604, "#12A898"), (810, "#3CBCA8")):
        d.polygon([(x, 377), (x + 164, 108), (1042, 108), (1042, 377)], fill=color)
    d.text((672, 235), "SAIG  /  28" if indoor else "BAGONG  /  26", font=ImageFont.load_default(61),
           anchor="mm", fill="white")
    d.polygon([(210, 386), (1134, 386), (1240, 458), (104, 458)], fill="#BF6746")
    d.rectangle((104, 458, 1240, 485), fill=ink)
    for row in range(5):
        size = 38 + 6 * row
        y = 492 + row * 47
        for col in range(-7, 8):
            if col:
                x = 672 + col * (size + 11)
                d.rounded_rectangle((x - size // 2, y, x + size // 2, y + size), radius=6,
                                    fill=ink if indoor else "#F3EAD8", outline="#82969C", width=3)
    return image


def samples(key, target):
    def save(case, photo, quality=92, **opts):
        path = FIXTURES / f"{key}_{case}.jpg"
        photo.save(path, quality=quality, optimize=True, **opts)
        with Image.open(path) as result:
            result.load()
            has_gps = bool(result.getexif().get_ifd(34853))
            if has_gps != (key == "bagong" and case == "pass"):
                raise ValueError(f"Unexpected GPS metadata in {path}")

    scaled = target.resize(tuple(round(n * 0.92) for n in target.size), Image.Resampling.LANCZOS)
    warm = Image.merge("RGB", [band.point(lambda n: n * factor)
                               for band, factor in zip(scaled.split(), (1.018, 1.012, 1.005))])
    save("pass", warm, 82, exif=mock_exif() if key == "bagong" else b"")
    save("empty", empty_site(target.size, key == "saig"))

    hue, sat, value = target.convert("HSV").split()
    # Rotate approximately 150 degrees. Outdoors the neutral paving also picks up a cool cast.
    angle = -108 if key == "bagong" else 106
    shifted = Image.merge("HSV", (hue.point(lambda n: (n + angle) % 256),
                                  sat.point(lambda n: min(255, 1.4 * n)), value))
    wrong = shifted.convert("RGB")
    if key == "bagong":
        r, g, b = wrong.split()
        wrong = Image.merge("RGB", (r.point(lambda n: 0.78 * n), g, b.point(lambda n: 1.15 * n)))
    save("hue", wrong)
    panel = target.copy()
    w, h = target.size
    box = tuple(round(p * n) for p, n in zip((0.18, 0.12, 0.84, 0.82), (w, h, w, h)))
    ImageDraw.Draw(panel).rectangle(box, fill=(158, 158, 158))
    save("missing_part", panel)
    save("blurry_dark", ImageEnhance.Brightness(target.filter(ImageFilter.GaussianBlur(12))).enhance(0.22))


def main():
    FIXTURES.mkdir(exist_ok=True, parents=True)
    manifest = []
    for order, (key, title, directory, prefix, groups) in enumerate(VENUES, 1):
        source = PLANNER / "deliverables/venues" / directory / "plan.json"
        plan = json.loads(source.read_text(encoding="utf-8"))
        codes = [f"{prefix}{n:02}" for n in range(1, 11)]
        if sorted(p["id"] for p in plan["points"]) != codes or plan["coordinateUnit"] != "dm":
            raise ValueError(f"Check #26 point codes and units in {source}")
        pid = key + "-26"
        rel_image = f"target/{key}.jpg"
        folder = SEED / "projects" / pid
        (folder / "target").mkdir(exist_ok=True, parents=True)
        raw = PLANNER / f"assets/raw/venue{order}_after.jpg"
        if raw.is_file():
            shutil.copyfile(raw, folder / rel_image)
        else:
            print(f"{raw.name} unavailable · generating an illustrated target")
            stage_mockup(key == "saig").save(folder / rel_image, quality=95)

        points, assignments = [], {}
        for item in plan["points"]:
            area = next(name for name, kinds in groups if item["kind"] in kinds)
            assignments.setdefault(area, TEAMS[len(assignments) % len(TEAMS)])
            fields = {field: item[field] for field in ("name", "kind", "x", "y", "w", "d", "spec", "material")}
            points.append(dict(fields, code=item["id"], area=area, team=assignments[area],
                               checklist=CHECKLISTS[item["kind"]], target_image=rel_image, status="pending"))
        project = dict(id=pid, name=title, venue_name=plan["venue"]["name"], source="builtin",
                       source_ref=plan["venue"]["id"], width=plan["W"], height=plan["H"],
                       canvas_unit=plan["coordinateUnit"], points=points)
        save_json(folder / "project.json", project)
        manifest.append(dict(id=pid, sort=order, path=f"projects/{pid}/project.json"))
        with Image.open(folder / rel_image) as original:
            samples(key, original.convert("RGB"))
        print(f"{pid}: {len(points)} pending, 5 JPEG samples")
    save_json(SEED / "manifest.json", dict(projects=manifest))


if __name__ == "__main__":
    main()
