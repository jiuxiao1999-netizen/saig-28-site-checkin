"""Image decoding and the single storage boundary for installation evidence."""
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import tempfile

from PIL import Image, ImageOps, ImageDraw, ImageFont

from . import config

KINDS = ("raw", "photo", "diff", "target")
PUBLIC = ("photo", "diff", "target")


def directory(kind):
    if kind not in KINDS:
        raise ValueError("无效的图片分类")
    root = config.DATA / "uploads"
    dest = root / kind
    if root.is_symlink() or dest.is_symlink() or dest.resolve() != config.DATA.resolve() / "uploads" / kind:
        raise ValueError("图片目录不安全")
    return dest


def path(kind, name):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}\.jpg", name):
        raise ValueError("图片路径无效")
    base = directory(kind)
    file = base / name
    if file.is_symlink() or file.resolve().parent != base.resolve():
        raise ValueError("禁止访问图片目录之外的文件")
    if file.exists() and (not file.is_file() or file.stat().st_nlink != 1):
        raise ValueError("禁止访问链接文件")
    return file


def trash_files(files):
    """Only called with validated upload paths, after checking the entire batch."""
    files = list({path(kind, name) for kind, name in files if name})
    present = [file for file in files if file.exists()]
    if present:
        if Path("/usr/bin/trash").is_file():
            subprocess.run(["/usr/bin/trash", *map(str, present)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            trash = config.DATA / "trash"
            trash.mkdir(mode=0o700, exist_ok=True)
            if trash.is_symlink() or trash.resolve() != config.DATA.resolve() / "trash":
                raise ValueError("回收目录不安全")
            # Separate batches and image kinds can have identical filenames.
            batch = Path(tempfile.mkdtemp(dir=trash))
            for file in present:
                file.rename(batch / f"{file.parent.name}-{file.name}")
        if any(file.exists() for file in present):
            raise OSError("未能移除全部照片")
    return len(present)


def storage_bytes():
    return sum(p.stat().st_size for kind in ("raw", "photo", "diff")
               for p in directory(kind).glob("*.jpg") if not p.is_symlink() and p.is_file())


def strip_exif(image):
    clean = Image.new("RGB", image.size)
    clean.paste(image.convert("RGB"))
    return clean


def decode(blob, content_type=None):
    if len(blob) > config.MAX_BYTES:
        raise ValueError("图片不能超过 15 MB")
    try:
        with Image.open(BytesIO(blob), formats=("JPEG", "PNG")) as img:
            if content_type and img.get_format_mimetype() != content_type:
                raise ValueError("图片类型与内容不一致")
            w, h = img.size
            if w * h > 32_000_000 or min(w, h) < 8 or max(w, h) > 12 * min(w, h):
                raise ValueError("图片尺寸不合适，请换一张图片")
            ImageOps.exif_transpose(img, in_place=True)
            return strip_exif(img)
    except (Image.DecompressionBombError, OSError, SyntaxError, OverflowError) as exc:
        raise ValueError("无法读取图片，请上传完整的 JPEG 或 PNG 图片") from exc


def save(image, kind, name, quality=94):
    # Exclusive creation prevents clobbering other rounds, including via symlinks.
    destination = path(kind, name)
    with os.fdopen(os.open(destination, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb") as stream:
        image.save(stream, "JPEG", quality=quality, subsampling=0 if kind == "target" else 2)


@lru_cache(maxsize=100)
def font(size):
    for name in ("STHeiti Medium.ttc", "Hiragino Sans GB.ttc", "Supplemental/Arial Unicode.ttf",
                 "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        file = Path("/System/Library/Fonts") / name
        if file.is_file():
            return ImageFont.truetype(str(file), size)
    return ImageFont.truetype("DejaVuSans.ttf", size)


def fit_text(value, size, width):
    value = " ".join(str(value).split())
    face = font(size)
    if face.getlength(value) <= width:
        return value
    low, high = 0, len(value)
    while low < high:
        mid = (low + high + 1) // 2
        if face.getlength(value[:mid] + "…") <= width:
            low = mid
        else:
            high = mid - 1
    return value[:low] + "…"


def watermark(image, code, worker, timestamp, text=config.WATERMARK):
    base = image.resize((960, max(80, round(960 * image.height / image.width))), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", base.size)
    stamp = Image.new("RGBA", (410, 36))
    ImageDraw.Draw(stamp).text((205, 18), text, font=font(21), anchor="mm",
                               fill=(255, 255, 255, 72), stroke_width=1, stroke_fill=(0, 0, 0, 42))
    stamp = stamp.rotate(45, expand=True, resample=Image.Resampling.BICUBIC)
    for row, y in enumerate(range(-230, base.height, 200)):
        for x in range(-310 + row % 2 * 150, 960, 300):
            overlay.alpha_composite(stamp, (x, y))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle((0, base.height - 44, 960, base.height), fill=(0, 0, 0, 190))
    label = f"{text} · {code} · {timestamp[:16].replace('T', ' ')} · 施工人 {worker}"
    draw.text((18, base.height - 22), fit_text(label, 18, 924), anchor="lm", font=font(18), fill="white")
    base.paste(overlay, mask=overlay)
    return base
