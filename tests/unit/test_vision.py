from io import BytesIO
from time import perf_counter

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageStat
import pytest

from backend import config, vision
from conftest import jpeg


def variant(a,case):
    if case=="pass":
        small = a.resize(tuple(round(v*.9) for v in a.size))
        return Image.open(BytesIO(jpeg(ImageEnhance.Brightness(small).enhance(1.08),80)))
    if case=="empty":
        return Image.linear_gradient("L").resize(a.size).point(lambda p:118+p//8).convert("RGB")
    if case=="hue":
        h,s,v = a.convert("HSV").split()
        return Image.merge("HSV",(h.point(lambda p:(p+106)%256),s,v)).convert("RGB")
    if case=="missing_part":
        im = vision.preprocess(a)
        e,s,*_ = vision.features(im)
        for index in vision.anchors(e,s)[:2]:
            l,t,r,b = vision.BOXES[index]
            color = tuple(map(round,ImageStat.Stat(im.crop((max(0,l-8),max(0,t-8),r+8,b+8))).mean))
            im.paste(color,(l,t,r,b))
        return im
    if case=="blurry_dark":
        return ImageEnhance.Brightness(a.filter(ImageFilter.GaussianBlur(12))).enhance(.22)
    raise AssertionError(case)


def assert_matrix(case,res):
    v,d = res["verdict"],res["dimensions"]
    assert 1 <= len(res["reasons"]) <= 4
    assert all(0 <= d[key] <= 1 for key in vision.WEIGHTS)
    assert d["raw_dist"] == pytest.approx(.25*d["color_shift"]+.25*d["structure_diff"]+
                                         .30*d["emptiness"]+.20*(1-d["coverage"]))
    assert res["score"] == round((1-d["raw_dist"])*100)
    if case=="pass":
        assert v=="passed" and res["score"]>=80
    elif case=="empty":
        assert v=="missing" and d["emptiness"]>=.45
    elif case=="hue":
        assert v=="mismatch" and d["color_shift"]>=max(.4,d["structure_diff"],d["emptiness"],1-d["coverage"])
    elif case=="missing_part":
        assert v in ("missing","mismatch")
        assert d["coverage"]<.75 or d["structure_diff"]>=.42
    else:
        assert v=="retake" and not d["quality_ok"] and "重拍" in res["reasons"][0]


CASES = ("pass","empty","hue","missing_part","blurry_dark")


@pytest.mark.parametrize("source",["synthetic","venue1","venue2"])
@pytest.mark.parametrize("case",CASES)
def test_matrix(synthetic,source,case):
    if source=="synthetic":
        target = synthetic
    else:
        file = config.ORDER26/f"assets/raw/{source}_after.jpg"
        key = "bagong" if source=="venue1" else "saig"
        target = Image.open(file if file.exists() else config.SEED/f"projects/{key}-26/target/{key}.jpg")
    photo = variant(target,case)
    start = perf_counter()
    res = vision.compare(target,photo,["展架","画面","灯架"])
    print(source,case,res["score"],res["verdict"],round((perf_counter()-start)*1000,1),res["dimensions"])
    assert_matrix(case,res)


@pytest.mark.parametrize("venue",["bagong","saig"])
@pytest.mark.parametrize("case",CASES)
def test_whole_checkin(venue,case,submit):
    point = f"{venue}-26-"+("P01" if venue=="bagong" else "S01")
    res = submit(case,point,venue=venue)
    print(venue,case,res["checkin"]["verdict"],res["checkin"]["score"],res["elapsed_ms"])
    assert_matrix(case,res["checkin"])
    assert 0 < res["elapsed_ms"] <= 1500


@pytest.mark.parametrize("mod,score,expected",[
    ({},78,"passed"), ({},77,"mismatch"), (dict(quality_ok=False,coverage=.1,emptiness=.9),5,"retake"),
    (dict(emptiness=.45,coverage=.60),50,"missing"),(dict(emptiness=.45,coverage=.61),50,"mismatch"),
    (dict(coverage=.49,structure_diff=.45),76,"missing"),(dict(coverage=.5,structure_diff=.45),76,"mismatch"),
    (dict(coverage=.75),80,"passed"),(dict(coverage=.74),80,"mismatch"),(dict(color_shift=.4),88,"mismatch"),
    (dict(emptiness=.25),84,"mismatch"),(dict(structure_diff=.42),87,"mismatch")])
def test_boundary(mod,score,expected):
    d = dict(color_shift=.1,structure_diff=.1,coverage=1.,emptiness=.05,quality_ok=True)
    assert vision.classify({**d,**mod},score)==expected


def test_box_merging_no_row_wrap():
    assert vision.rectangles([0,13,14,12,11])==[(0,0,3,2),(11,0,12,1)]
    assert len(vision.rectangles([1,3,6,8,10,43]))==4


def test_overlay_pixels(synthetic):
    for case,color in [("empty",(225,29,72)), ("pass",(0,133,97))]:
        image = variant(synthetic,case) if case=="empty" else synthetic
        result = vision.compare(synthetic,image)
        out = vision.render_diff(synthetic,image,result,{"code":"T01","name":"搭建"},config.now())
        assert out.size==(1280,760)
        assert out.crop((650,99,1253,551)).get_flattened_data().count(color)>100
        if case=="empty":
            assert out.crop((28,100,628,550)).get_flattened_data().count((234,115,9))>150


@pytest.mark.parametrize("source",["synthetic","bagong","saig"])
def test_all_pairs_of_missing_anchors(synthetic,source):
    from itertools import combinations
    target = synthetic if source=="synthetic" else Image.open(config.SEED/f"projects/{source}-26/target/{source}.jpg")
    base = vision.preprocess(target)
    anchors = vision.compare(base,base)["anchors"]
    for pair in combinations(anchors,2):
        image = base.copy()
        for pos in pair:
            box = vision.BOXES[pos]
            image.paste(tuple(map(round,ImageStat.Stat(base.crop(box)).mean)),box)
        candidate = Image.open(BytesIO(jpeg(image,90)))
        result = vision.compare(base,candidate)
        assert result["verdict"] in ("missing","mismatch"), (source,pair,result)
        assert result["dimensions"]["coverage"]<.75


def test_camera_sized_image(submit,sample):
    image = Image.open(BytesIO(sample()))
    camera = vision.ImageOps.fit(image,(4032,3024),method=Image.Resampling.LANCZOS)
    response = submit(data=jpeg(camera,91))
    assert_matrix("pass",response["checkin"])
    assert response["elapsed_ms"]<=1500


def indoor_target():
    with Image.open(config.SEED / "projects/saig-26/target/saig.jpg") as source:
        return source.convert("RGB")


def test_screen_off_red_box_and_progress(client, submit):
    photo = indoor_target()
    ImageDraw.Draw(photo).polygon([(652,152), (967,158), (953,314), (652,289)], fill=(19,19,19))
    body = jpeg(photo, 89)
    result = submit(point="saig-26-S02", demo=False, data=body)
    check = result["checkin"]
    local = check["dimensions"]["local_anomaly"]
    assert check["verdict"] == result["point"]["status"] == "mismatch"
    assert result["stats"]["passed"] == 0 and result["stats"]["mismatch"] == 1
    assert check["score"] == vision.THRESHOLDS["local_score_cap"] < vision.THRESHOLDS["score"]
    assert local["triggered"] and local["max_cluster_ratio"] >= 5/108
    assert local["strong_dark_blocks"] >= 3 and local["region"] == "上中"
    assert "局部" in check["reasons"][0] and "黑屏" in check["reasons"][0]
    with Image.open(BytesIO(client.get(check["diff_url"]).raise_for_status().content)) as annotated:
        # A red frame on the screen itself, not just a red caption or a full-image border.
        border = annotated.crop((950, 196, 1105, 306))
        assert sum(r > 170 and g < 90 and b < 130 for r,g,b in border.get_flattened_data()) > 600
    assert [i["code"] for i in client.get("/api/report/summary?project_id=saig-26").json()["issues"]] == ["S02"]


@pytest.mark.parametrize("venue,code", [("bagong","P01"), ("saig","S02")])
def test_original_and_valid_photo(venue, code, submit, sample):
    target = (config.SEED / f"projects/{venue}-26/target/{venue}.jpg").read_bytes()
    for body in (target, sample("pass", venue)):
        check = submit(point=f"{venue}-26-{code}", data=body)["checkin"]
        assert check["verdict"] == "passed" and not check["dimensions"]["local_anomaly"]["triggered"]


def test_blind3_small_camera_shift(submit):
    source = indoor_target()
    w,h = source.size
    cropped = source.crop((round(.03*w), round(.03*h), w, h)).resize(source.size, Image.Resampling.LANCZOS)
    tinted = Image.merge("RGB", [channel.point(lambda p: round(p * gain))
                                 for channel, gain in zip(cropped.split(), (1.065, 1.043, 1.017))])
    check = submit(point="saig-26-S02", data=jpeg(tinted, 85))["checkin"]
    assert check["verdict"] == "passed" and not check["dimensions"]["local_anomaly"]["triggered"]


@pytest.mark.parametrize("name,expected", [("blind1", "missing"), ("blind2", "mismatch")])
def test_blind_audit_examples(submit, name, expected):
    # Original synthetic wall/desk and magenta occlusion images from the blind review.
    body = (config.ROOT / "tests/fixtures" / (name+".jpg")).read_bytes()
    check = submit(point="saig-26-S02", data=body)["checkin"]
    assert check["verdict"] == expected
    if name == "blind2":
        assert check["dimensions"]["local_anomaly"]["triggered"]
        assert any("主色" in r for r in check["reasons"])


def test_exact_fixture_matrix(sample):
    expected = {"pass":"passed", "empty":"missing", "missing_part":"missing", "hue":"mismatch", "blurry_dark":"retake"}
    for venue in ("bagong", "saig"):
        with Image.open(config.SEED / f"projects/{venue}-26/target/{venue}.jpg") as target:
            for case, verdict in expected.items():
                with Image.open(BytesIO(sample(case, venue))) as photo:
                    assert vision.compare(target, photo)["verdict"] == verdict, (venue, case)


@pytest.mark.parametrize("cells,level,dark,triggered", [
    ([11,12,13,14,15], .9, False, False),  # no row wrap
    ([0,13,26,39,52], .75, False, True),   # diagonal neighbors count
    ([0,13,26,39,52], .74, False, False),
    ([0,1,2], .1, True, False),
    ([0,1,2,3], .1, True, True),           # strong darkening alone is sufficient
])
def test_local_anomaly_thresholds(cells, level, dark, triggered):
    scores = [level if i in cells else 0 for i in range(108)]
    target = [(105,128,128)]*108
    photo = [(45,128,128) if dark and i in cells else target[i] for i in range(108)]
    metrics, marks, critical = vision.local_anomaly(scores, target, photo)
    assert metrics["triggered"] is triggered and bool(critical) is triggered
    assert marks == set(cells)
    dimensions = dict(quality_ok=True, local_anomaly=metrics, coverage=1, emptiness=0,
                      color_shift=0, structure_diff=0)
    assert vision.classify(dimensions, 100) == ("mismatch" if triggered else "passed")
