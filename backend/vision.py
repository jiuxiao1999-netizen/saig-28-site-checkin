"""Deterministic, offline visual comparison on a 12 by 9 grid."""
from collections import Counter
from math import atan2, cos, degrees, dist, pi, sin, sqrt, sumprod
from statistics import fmean, median

from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageStat

from . import config, mm_hook
from .privacy import font, fit_text

ENGINE_VERSION = "saig28-vision-1.2"
CANVAS, GRID = (384, 288), (12, 9)
WEIGHTS = dict(color_shift=0.25, structure_diff=0.25, emptiness=0.30, coverage=0.20)
THRESHOLDS = dict(sharpness=28, brightness_min=45, brightness_max=220,
                  missing_emptiness=0.45, missing_coverage=0.60, low_coverage=0.50,
                  missing_structure=0.45, score=78, coverage=0.75, emptiness=0.25,
                  color_shift=0.40, structure_diff=0.42, correlation=0.55,
                  block_bad=0.55, cluster_size=5, cluster_mean=0.75, local_score_cap=70,
                  dark_target_min=90, dark_photo_max=45, dark_drop=60, dark_cluster_size=4,
                  fine_correlation=0.70, change_delta=60, change_with_edge_loss=30, change_cluster_size=6)
REGIONS = "左上 上中 右上 左中 正中 右中 左下 下中 右下".split()
BOXES = [(x, y, x+32, y+32) for y in range(0, 288, 32) for x in range(0, 384, 32)]
# Keep the old two-cell reach. Sample densely near the expected position first.
OFFSETS = sorted({(dx, dy) for radius, step in ((64, 32), (32, 4), (16, 2))
                  for dx in range(-radius, radius+1, step) for dy in range(-radius, radius+1, step)},
                 key=lambda p: (sumprod(p, p), p))
LAPLACE = ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], 1, 0)


def preprocess(image):
    return ImageOps.fit(image.convert("RGB"), CANVAS, method=Image.Resampling.LANCZOS,
                        centering=(0.5, 0.5))


def clamp(value):
    return max(0.0, min(1.0, value))


def unit(vector):
    avg = fmean(vector)
    values = [x - avg for x in vector]
    norm = sqrt(sum(x*x for x in values)) or 1
    return [x / norm for x in values]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def hue(image):
    hsv = image.convert("HSV")
    h, s, v = ImageStat.Stat(hsv).mean
    if s < 25:
        return ("灰白" if v > 100 else "深灰黑"), 0
    samples = hsv.resize((48, 36), Image.Resampling.NEAREST).tobytes()
    weights = [(a * 2*pi/255, b*c) for a, b, c in zip(samples[::3], samples[1::3], samples[2::3])]
    angle = degrees(atan2(sum(sin(a)*w for a, w in weights), sum(cos(a)*w for a, w in weights))) % 360
    color = next(name for cutoff, name in zip([15, 45, 75, 160, 195, 255, 325, 361], "红橙黄绿青蓝紫红") if angle < cutoff)
    return color, angle


def histogram(image):
    data = image.tobytes()
    bins = Counter((r >> 4) * 256 + (g >> 4) * 16 + (b >> 4)
                   for r, g, b in zip(data[::3], data[1::3], data[2::3]))
    common = {k: n for k, n in bins.items() if n >= image.width * image.height * 0.01}
    return common or bins


def balance_for_histogram(a, b):
    gain = ImageStat.Stat(a.convert("L")).mean[0] / max(1, ImageStat.Stat(b.convert("L")).mean[0])
    if not .88 <= gain <= 1.12:
        return b
    # Relative to green, a single exposure factor cancels out. The median
    # prevents a recoloured patch from driving the correction for the scene.
    grid = [im.reduce(32).get_flattened_data() for im in (a, b)]
    ratios = [(r*pg/(pr*g), 1., blue*pg/(pb*g)) for (r, g, blue), (pr, pg, pb) in zip(*grid)
              if min(r, g, blue, pr, pg, pb) >= 20]
    gains = [gain]*3
    if len(ratios) >= len(BOXES)//2:
        tint = tuple(map(median, zip(*ratios)))
        luminance = sumprod(tint, (.299, .587, .114))
        # Ignore quantisation noise and leave strong colour casts visible.
        if .02 <= max(abs(c/luminance - 1) for c in tint) <= .06:
            gains = [gain*c/luminance for c in tint]
    return b.point([round(v*g) for g in gains for v in range(256)])


def color_distance(a, b):
    colors = [img.resize((3, 3), Image.Resampling.BOX).convert("YCbCr") for img in (a, b)]
    cells = fmean(dist(x, y)/441.7 for x, y in zip(*(img.get_flattened_data() for img in colors)))
    h, k = histogram(a), histogram(balance_for_histogram(a, b))
    # A neutral background has no hue. Compare chromatic bins where both
    # scenes contain enough colour to support a meaningful hue comparison.
    chroma = [{i: n for i, n in bins.items() if i % 273} for bins in (h, k)]
    if min(map(lambda bins: sum(bins.values()), chroma)) > .05 * a.width * a.height:
        h, k = chroma
    similarity = sum(n * k.get(i, 0) for i, n in h.items()) / sqrt(dot(h.values(), h.values()) * dot(k.values(), k.values()))
    return clamp(0.6 * cells / 0.22 + 0.4 * (1 - similarity) / 0.55)


def features(image):
    gray = ImageOps.autocontrast(image.convert("L"))
    edges = gray.filter(ImageFilter.FIND_EDGES).point([int(i >= 40) for i in range(256)])
    densities = [edges.crop(rect).tobytes().count(1) / 1024 for rect in BOXES]
    sats = image.convert("HSV").getchannel(1).reduce(32).tobytes()
    means = gray.reduce(32).tobytes()
    colors = image.reduce(32).convert("YCbCr").get_flattened_data()
    return densities, sats, means, colors, gray, edges


def nearby(a, b, radius):
    return max(abs(a % 12 - b % 12), abs(a // 12 - b // 12)) <= radius


def clusters(blocks):
    """Eight-connected components, largest first. Never wrap across a row."""
    remaining, groups = set(blocks), []
    while remaining:
        group = [min(remaining)]
        remaining.remove(group[0])
        for pos in group:
            neighbors = {i for i in remaining if nearby(pos, i, 1)}
            remaining.difference_update(neighbors)
            group.extend(neighbors)
        groups.append(group)
    return sorted(groups, key=len, reverse=True)


def local_anomaly(block_bad, target_colors, photo_colors, edge_loss=()):
    # Use raw Y from YCbCr, not independently stretched feature intensities.
    t = THRESHOLDS
    dark = {i for i, (a, b) in enumerate(zip(target_colors, photo_colors))
            if a[0] >= t["dark_target_min"] and b[0] <= t["dark_photo_max"] and a[0]-b[0] >= t["dark_drop"]}
    # Remove the typical exposure / white-balance shift before looking for a
    # local replacement, including a bright object against a busy background.
    deltas = [tuple(y-x for x, y in zip(a, b)) for a, b in zip(target_colors, photo_colors)]
    bias = tuple(max(-24, min(24, median(channel))) for channel in zip(*deltas))
    changed = {i for i, delta in enumerate(deltas)
               if dist(delta, bias) >= (t["change_with_edge_loss"] if i in edge_loss else t["change_delta"])}
    change_groups = clusters(changed)
    largest_change = change_groups[0] if change_groups else []
    # Evaluate the original mixed-error rule separately so new, low-error
    # neighbours cannot dilute a previously critical component's mean.
    blocks = dark | {i for i, error in enumerate(block_bad) if error > t["block_bad"]}
    groups = clusters(blocks)
    dark_groups = clusters(dark)
    dark_core = {i for group in dark_groups if len(group) >= t["dark_cluster_size"] for i in group}
    # Inspect every component: a larger but weaker patch must not mask a defect.
    critical = next((g for g in groups if dark_core.intersection(g) or
                     (len(g) >= t["cluster_size"] and fmean(block_bad[i] for i in g) >= t["cluster_mean"])), [])
    if len(largest_change) >= t["change_cluster_size"] and len(largest_change) > len(critical):
        critical = largest_change
    blocks.update(changed)
    all_groups = clusters(blocks) if changed else groups
    largest = all_groups[0] if all_groups else []
    area = critical or largest
    metrics = dict(max_cluster_ratio=len(largest)/len(BOXES), max_change_cluster=len(largest_change),
                   strong_dark_blocks=len(dark), max_dark_cluster=len(dark_groups[0]) if dark_groups else 0,
                   triggered=bool(critical), cluster_ratio=len(area)/len(BOXES),
                   mean_diff=fmean(block_bad[i] for i in area) if area else 0,
                   dark_in_cluster=len(dark.intersection(area)))
    if area:
        col = int(fmean(i % 12 for i in area) // 4)
        row = int(fmean(i // 12 for i in area) // 3)
        metrics["region"] = REGIONS[row*3 + col]
    return metrics, blocks, critical


def anchors(densities, sats):
    ranks = sorted(range(108), key=lambda i: densities[i] * max(sats[i], 1), reverse=True)
    chosen = []
    for radius in (1, 0):
        for pos in ranks:
            if all(not nearby(pos, other, radius) for other in chosen):
                chosen.append(pos)
                if len(chosen) == 6:
                    return chosen


def classify(d, score):
    t = THRESHOLDS
    if not d["quality_ok"]:
        return "retake"
    if ((d["emptiness"] >= t["missing_emptiness"] and d["coverage"] <= t["missing_coverage"]) or
            (d["coverage"] < t["low_coverage"] and d["structure_diff"] >= t["missing_structure"])):
        return "missing"
    if d.get("local_anomaly", {}).get("triggered"):
        return "mismatch"
    if (score >= t["score"] and d["coverage"] >= t["coverage"] and d["emptiness"] < t["emptiness"]
            and d["color_shift"] < t["color_shift"] and d["structure_diff"] < t["structure_diff"]):
        return "passed"
    return "mismatch"


def explain(result, checklist):
    d, verdict, score = result["dimensions"], result["verdict"], result["score"]
    missing, hits = result["unmatched"], len(result["hits"])
    if verdict == "passed":
        return [f"各维度与效果图一致（匹配分 {score}）：主色/结构边缘/关键元素 {6-len(missing)}/6 均达标"]
    reasons = []
    local = d["local_anomaly"]
    if verdict == "mismatch" and local["triggered"]:
        defect = "疑似遮挡、错装或局部漏装"
        large_change = local["max_change_cluster"] >= THRESHOLDS["change_cluster_size"]
        if (local["max_dark_cluster"] >= THRESHOLDS["dark_cluster_size"] or
                local["dark_in_cluster"] * 2 >= len(result["critical"])):
            defect = "疑似主屏未点亮或黑屏遮挡"
        elif large_change:
            defect = "疑似大块物料缺失、改色或遮挡"
        reasons.append(f"局部大面积显著异常（{local['region']}连续异常区占画面 {local['cluster_ratio']:.1%}），"
                       f"{defect}，请对照效果图复核")
    if d["sharpness"] < THRESHOLDS["sharpness"]:
        reasons.append(f"照片模糊（清晰度 {d['sharpness']}），请擦镜头/对焦重拍")
    brightness = d["brightness"]
    if not THRESHOLDS["brightness_min"] <= brightness <= THRESHOLDS["brightness_max"]:
        issue = "过暗" if brightness < THRESHOLDS["brightness_min"] else "过曝"
        reasons.append(f"画面{issue}（亮度 {brightness}/255），请开闪光灯或避开逆光重拍")
    severity = []
    color, structure, empty = d["color_shift"], d["structure_diff"], d["emptiness"]
    if color >= .25:
        severity.append((color, f"主色偏移：效果图主色偏{result['target_hue']}，现场偏{result['photo_hue']}（色差 {int(color*100)}%），疑似物料/画面颜色用错或灯光色温不符"))
    if structure >= .25:
        regions = "、".join(result["regions"])
        severity.append((structure, f"结构与效果图差异 {int(structure*100)}%：{regions}区域轮廓/摆放与效果图不一致"))
    if empty >= .25:
        severity.append((empty + (1 if verdict == "missing" else 0), f"疑似空场或未施工：目标高细节区有 {hits}/27 处现场为空白（空场指数 {int(empty*100)}%），可能材料未进场或点位错误"))
    if missing:
        labels = checklist or ["主体结构"]
        names = "".join(dict.fromkeys(f"「{labels[min(i, len(labels)-1)]}」" for i in missing))
        severity.append((1-d["coverage"], f"关键元素缺失：未检测到{names}等 {len(missing)}/6 处关键结构，请核对是否漏装"))
    reasons.extend(reason for _, reason in sorted(severity, reverse=True))
    return reasons[:4] or [f"匹配分 {score}，请核对现场结构、颜色和拍摄角度"]


def blank_anchor(target, photo, pos):
    # In an aligned view a similar neighbouring truss must not replace an
    # occluded anchor. Ignore the border introduced by the occlusion.
    x, y, right, bottom = BOXES[pos]
    interior = (x+3, y+3, right-3, bottom-3)
    def contrast(image):
        return ImageStat.Stat(image.crop(interior).convert("L")).stddev[0]
    return contrast(target) >= 6 and contrast(photo) < 3


def anchor_matches(pos, density, target, photo, edges):
    """Slide full 8×8 descriptors over the field visible in both images."""
    x, y, _, _ = BOXES[pos]
    references = {}
    for dx, dy in OFFSETS:
        # At a cropped border move both windows inward together. Keep at
        # least half the anchor on each axis and never pad with black pixels.
        left = min(max(0, x+dx), photo.width-32)
        top = min(max(0, y+dy), photo.height-32)
        if abs(left-x-dx) > 16 or abs(top-y-dy) > 16:
            continue
        box = (left, top, left+32, top+32)
        ref = (left-dx, top-dy, left+32-dx, top+32-dy)
        if ref not in references:
            references[ref] = unit(target.crop(ref).reduce(4).tobytes())
        values = photo.crop(box).reduce(4).tobytes()
        # The reference is already centred and normalised. Avoid constructing
        # a second normalised float vector for every sliding window.
        variance = sumprod(values, values) - sum(values)**2 / len(values)
        threshold = THRESHOLDS["fine_correlation" if dx % 32 or dy % 32 else "correlation"]
        if variance > 0 and sumprod(references[ref], values) >= threshold * sqrt(variance):
            if edges.crop(box).tobytes().count(1) >= .35 * density * 1024:
                return True
    return False


def compare(target, photo, checklist=None):
    a, b = preprocess(target), preprocess(photo)
    gray = b.convert("L")
    sharp = round(ImageStat.Stat(gray.filter(LAPLACE)).var[0])
    bright = round(ImageStat.Stat(gray).mean[0])
    ok = sharp >= THRESHOLDS["sharpness"] and THRESHOLDS["brightness_min"] <= bright <= THRESHOLDS["brightness_max"]
    color = color_distance(a, b)
    et, st, mt, ct, target_gray, _ = features(a)
    ep, sp, mp, cp, photo_gray, edges = features(b)
    errors = [abs(x-y)/(x+.05) for x, y in zip(et, ep)]
    alignment = clamp(dot(unit(mt), unit(mp)))
    structure = clamp(.5 * clamp(fmean(errors)) + .5 * (1 - alignment))
    high = sorted(range(108), key=et.__getitem__, reverse=True)[:27]
    edge_loss = {i for i in range(len(BOXES)) if ep[i] / max(.02, et[i]) < .4}
    hits = [i for i in high if i in edge_loss]
    empty = clamp(.55 * len(hits)/27 + .25 * clamp(1 - sum(ep)/max(sum(et), 1e-6))
                  + .20 * clamp(1 - sum(sp)/max(sum(st), 1e-6)))
    selected = anchors(et, st)
    unmatched = []
    for index, pos in enumerate(selected):
        blank = alignment >= .9 and blank_anchor(a, b, pos)
        if blank or not anchor_matches(pos, et[pos], target_gray, photo_gray, edges):
            unmatched.append(index)
    coverage = (6-len(unmatched))/6
    dims = dict(color_shift=color, structure_diff=structure, emptiness=empty, coverage=coverage,
                sharpness=sharp, brightness=bright, quality_ok=ok)
    bad = clamp(sum(w * (1-dims[key] if key == "coverage" else dims[key]) for key, w in WEIGHTS.items()))
    dims["raw_dist"] = bad
    score = round(100*(1-bad))
    block_bad = [.4*dist(x, y)/(441.7*.22) + .6*error for x, y, error in zip(ct, cp, errors)]
    local, blocks, critical = local_anomaly(block_bad, ct, cp, {i for i in edge_loss if et[i] >= .02})
    dims["local_anomaly"] = local
    verdict = classify(dims, score)
    if verdict == "mismatch" and local["triggered"]:
        score = min(score, THRESHOLDS["local_score_cap"])
    regions = [0.] * 9
    for i, error in enumerate(errors):
        regions[(i//36)*3+(i%12)//4] += error
    th, ta = hue(a)
    ph, pa = hue(b)
    result = dict(verdict=verdict, score=score, dimensions=dims,
                  target_hue=th, photo_hue=ph, hue_swap=abs((ta-pa+180)%360-180)/180,
                  hits=hits, anchors=selected, unmatched=unmatched,
                  regions=[REGIONS[i] for i in sorted(range(9), key=regions.__getitem__, reverse=True)[:2]],
                  blocks=sorted(blocks.union(hits)), critical=critical)
    result["reasons"] = explain(result, checklist)
    review = mm_hook.review(b.tobytes(), a.tobytes(), {"verdict": result["verdict"]})
    if review and review.get("reason"):
        result["reasons"] = result["reasons"][:3] + ["本地多模态复核：" + review["reason"]]
    return result


def rectangles(blocks, critical=()):
    boxes = []
    for group in clusters(blocks):
        xs, ys = [i % 12 for i in group], [i // 12 for i in group]
        box = (min(xs), min(ys), max(xs)+1, max(ys)+1)
        # Keep the veto evidence visible even when four other boxes are larger.
        boxes.append((bool(critical and critical[0] in group), (box[2]-box[0])*(box[3]-box[1]), box))
    return [box for _, _, box in sorted(boxes, key=lambda item: item[:2], reverse=True)[:4]]


def render_diff(target, photo, result, point, timestamp, watermark=config.WATERMARK):
    canvas = Image.new("RGB", (1280, 760), "white")
    draw = ImageDraw.Draw(canvas)
    navy, red, green, orange = "#102D43", "#E11D48", "#008561", "#EA7309"
    passed = result["verdict"] == "passed"
    label = config.STATUS.get(result["verdict"], "请重拍")
    code = point["code"]
    title = f"点位 {code} {point['name']}  ·  验收结果：{label}  ·  匹配分 {result['score']}"
    draw.rectangle((0, 0, 1280, 48), fill=navy)
    draw.text((32, 24), fit_text(title, 24, 1200), font=font(24), fill="white", anchor="lm")
    for x, image, heading in [(28, target, "效果图"), (652, photo, "现场照")]:
        draw.text((x, 74), heading, fill=navy, font=font(23), anchor="lm")
        canvas.paste(preprocess(image).resize((600, 450), Image.Resampling.LANCZOS), (x, 100))
    for index in result["unmatched"]:
        pos = result["anchors"][index]
        x, y = 28 + (pos%12)*50, 100 + (pos//12)*50
        for offset in range(0, 50, 12):
            for side in (0, 48):
                end = min(48, offset+7)
                draw.line((x+offset, y+side, x+end, y+side), orange, 4)
                draw.line((x+side, y+offset, x+side, y+end), orange, 4)
    boxes = rectangles(result["blocks"], result.get("critical"))
    if passed and not boxes:
        draw.rectangle((652, 100, 1251, 549), outline=green, width=5)
        draw.rectangle((652, 100, 734, 137), fill=green)
        draw.text((693, 118), "一致", font=font(22), fill="white", anchor="mm")
    elif not passed and not boxes:
        boxes = [(0, 0, 12, 9)]
    for n, (x, y, right, bottom) in enumerate(boxes):
        x, y = 652+x*50, 100+y*50
        draw.rectangle((x, y, 651+right*50, 99+bottom*50), outline=red, width=5)
        draw.rectangle((x, y, x+35, y+35), fill=red)
        draw.text((x+18, y+17), "①②③④"[n], anchor="mm", fill="white", font=font(26))
    dims = result["dimensions"]
    for i, (key, name) in enumerate(zip(WEIGHTS, ("主色偏移", "结构差异", "空场指数", "元素覆盖"))):
        x = 28+i*312
        value = dims[key]
        draw.text((x, 580), f"{name}   {int(value*100)}%", font=font(22), fill=navy)
        draw.rectangle((x, 623, x+280, 632), fill="#E9F0F4")
        if value:
            draw.rectangle((x, 623, x+round(value*280), 632),
                           fill=red if (1-value if key == "coverage" else value) >= .4 else green)
    draw.rectangle((0, 670, 1280, 760), fill="#F0F5F9")
    reason = result["reasons"][0]
    draw.text((28, 714), fit_text(reason[:42]+("…" if len(reason)>42 else ""), 20, 825),
              fill=navy, font=font(20), anchor="lm")
    for y, line in [(700, watermark), (729, f"{timestamp[:16].replace('T',' ')} · 点位 {code}")]:
        draw.text((1250, y), line, fill="#345369", font=font(17), anchor="rm")
    return canvas
