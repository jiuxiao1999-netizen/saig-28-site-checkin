"""Render the structured, editable Markdown handout on a single A4 sheet."""
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DOC = Path(__file__).resolve().parents[1] / "deliverables/doc"
GUIDE = DOC / "ONE_PAGE_GUIDE.md"
OUTPUT = DOC / "SAIG_28_一页交付说明.pdf"
INK, NAVY, TEAL = "#142F3C", "#0B2D39", "#007764"
PAPER, MUTED, LIME, RULE = "#FFFFFF", "#415A62", "#C0F58B", "#CBDAD7"
W, H = 1240, 1754


@lru_cache(maxsize=None)
def face(size, bold):
    for filename, index in (
        ("Hiragino Sans GB.ttc", 2 if bold else 0),
        ("STHeiti Medium.ttc" if bold else "STHeiti Light.ttc", 1),
        ("Supplemental/Arial Unicode.ttf", 0),
    ):
        path = Path("/System/Library/Fonts") / filename
        if path.exists():
            return ImageFont.truetype(str(path), size, index=index)
    raise RuntimeError("请安装简体中文字体后生成说明页")


def render():
    text = GUIDE.read_text(encoding="utf-8")
    head, origin, steps, vision, privacy, table = re.split(r"^## ", text, flags=re.M)
    title, label, problem = head.strip().split("\n\n")
    origin_title, origin_text, photos = origin.strip().split("\n\n")
    steps_title, actions = steps.strip().split("\n\n")
    vision_title, vision_text = vision.strip().split("\n\n")
    privacy_title, privacy_text = privacy.strip().split("\n\n")
    table_title, rows, results = table.strip().split("\n\n")
    samples = re.findall(r"!\[(.*?)\]\((.*?)\)", photos)
    actions = re.findall(r"^\d+\. (.*?)｜(.+)$", actions, flags=re.M)
    cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in rows.splitlines()]
    if (len(samples), len(actions), len(cells)) != (2, 3, 6):
        raise ValueError("说明页需要两张样图、三步操作和四项验收")

    page = Image.new("RGB", (W, H), PAPER)
    draw = ImageDraw.Draw(page)

    def write(x, y, string, size=24, color=INK, bold=False, width=None, lines=1, line_height=36):
        font = face(size, bold)
        limit = width or W - 68 - x
        chunks = []
        for word in re.findall(r"[A-Za-z0-9./#]+|.", string):
            if not chunks or font.getlength(chunks[-1] + word) > limit:
                chunks.append(word)
            else:
                chunks[-1] += word
        if len(chunks) > lines or any(font.getlength(row) > limit for row in chunks):
            raise ValueError(f"内容超出单页版面，请精简文字：{string}")
        for i, row in enumerate(chunks):
            draw.text((x, y + i * line_height), row, font=font, fill=color, anchor="lt")

    # Header registration marks and a field check.
    draw.rectangle((0, 0, W, 251), fill=NAVY)
    draw.rectangle((68, 42, 78, 67), fill=LIME)
    write(96, 43, label, 24, LIME, True)
    write(66, 92, title.removeprefix("# "), 64, PAPER, True)
    write(68, 187, problem, 25, PAPER)
    for x, dx in ((1056, 25), (1168, -25)):
        for y, dy in ((44, 25), (148, -25)):
            draw.line([(x + dx, y), (x, y), (x, y + dy)], fill=PAPER, width=5)
    draw.line([(1076, 97), (1101, 121), (1146, 70)], fill=LIME, width=9, joint="curve")

    write(68, 287, origin_title, 33, TEAL, True)
    write(68, 344, origin_text, 23, MUTED)
    for i, (caption, relative) in enumerate(samples):
        x = 68 + i * 565
        with Image.open((DOC / relative).resolve()) as source:
            thumb = source.convert("RGB")
            thumb.thumbnail((539, 304), Image.Resampling.LANCZOS)
            page.paste(thumb, (x, 392))
        write(x, 713, caption, 22, TEAL if not i else "#A53526", True, width=539)

    write(68, 783, steps_title, 32, INK, True)
    for i, (action, copy) in enumerate(actions):
        x = 68 + 374 * i
        draw.line((x, 837, x + 353, 837), fill=TEAL, width=4)
        write(x, 855, f"0{i + 1}    {action}", 28, TEAL, True)
        write(x, 902, copy, 22, INK, width=355)

    draw.rectangle((0, 963, W, 1211), fill="#EDF5F2")
    draw.line((609, 998, 609, 1177), fill=RULE, width=2)
    for x, heading, body in [(68, vision_title, vision_text), (648, privacy_title, privacy_text)]:
        write(x, 998, heading, 29, TEAL, True)
        write(x, 1053, body, 23, INK, width=515, lines=4, line_height=35)

    write(68, 1250, table_title, 33, INK, True)
    draw.rectangle((68, 1308, 1172, 1362), fill=NAVY)
    for i, row in enumerate([cells[0], *cells[2:]]):
        y = 1324 + 60 * i
        if i:
            draw.line((68, y + 39, 1172, y + 39), fill=RULE, width=2)
        for col, (x, width) in enumerate(((88, 156), (264, 780), (1087, 80))):
            color = PAPER if not i else (TEAL if col == 2 else INK)
            write(x, y, row[col], 22 if not i else 23, color, col != 1 or not i, width=width)
    passed, separator, timing = results.partition("。")
    write(68, 1633, passed + separator, 21, TEAL, True, width=984)
    write(68, 1673, timing.strip(), 21, MUTED, width=984)
    write(1093, 1633, "1  /  1", 20, TEAL, True)
    return page


if __name__ == "__main__":
    render().save(OUTPUT, format="PDF", resolution=150, quality=95, subsampling=0,
                  title="施工进度和现场验收打卡", author="SAIG #28 · T05")
    data = OUTPUT.read_bytes()
    if not data.startswith(b"%PDF-") or len(re.findall(rb"/Type\s*/Page\b", data)) != 1:
        raise ValueError("PDF 页数校验失败")
    print(f"{OUTPUT.name} · 1 page · {OUTPUT.stat().st_size} bytes")
