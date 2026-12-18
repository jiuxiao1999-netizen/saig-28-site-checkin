"""Camera motion and local material changes, using only packaged or generated pixels."""
from io import BytesIO
from random import Random

from PIL import Image
import pytest

from backend import config, vision
from conftest import jpeg


@pytest.mark.parametrize("venue", ["bagong", "saig"])
@pytest.mark.parametrize("gains", [(.96, 1, 1.04), (1.065, 1.043, 1.017)])
def test_zoom_and_white_balance(venue, gains):
    with Image.open(config.SEED / f"projects/{venue}-26/target/{venue}.jpg") as target:
        w, h = target.size
        dx, dy = round(.03*w), round(.03*h)
        crop = target.crop((dx, dy, w-dx, h-dy)).resize(target.size, Image.Resampling.LANCZOS)
        tinted = Image.merge("RGB", [channel.point(lambda p: round(p*gain))
                                     for channel, gain in zip(crop.split(), gains)])
        with Image.open(BytesIO(jpeg(tinted, 85))) as photo:
            result = vision.compare(target, photo)
    assert result["verdict"] == "passed"
    assert result["dimensions"]["coverage"] == 1
    assert not result["dimensions"]["local_anomaly"]["triggered"]


@pytest.mark.parametrize("pos,shift", [(0, (-10, -6)), (53, (14, -10)), (107, (12, 8))])
def test_subgrid_texture_at_borders_and_centre(pos, shift):
    w, h = vision.CANVAS
    target = Image.frombytes("L", (w, h), Random(42).randbytes(w*h))
    photo = Image.new("L", (w, h), 128)
    photo.paste(target, shift)
    densities, *_ = vision.features(target)
    *_, gray, edges = vision.features(photo)
    assert vision.anchor_matches(pos, densities[pos], target, gray, edges)
    assert not vision.anchor_matches(pos, densities[pos], target, gray, Image.new("L", (w, h)))


@pytest.mark.parametrize("before,after", [
    ((220, 220, 220), (105, 105, 105)),  # lost light foreground, no black pixels
    ((105, 105, 105), (220, 220, 220)),  # added bright obstruction
    ((205, 62, 70), (20, 146, 112)),     # different colour, similar luminance
])
def test_changed_strip_on_detailed_background(before, after):
    with Image.open(config.SEED / "projects/saig-26/target/saig.jpg") as source:
        target = vision.preprocess(source)
    photo = target.copy()
    target.paste(before, (96, 128, 288, 160))
    photo.paste(after, (96, 128, 288, 160))
    result = vision.compare(target, photo)
    dims = result["dimensions"]
    local = dims["local_anomaly"]
    assert vision.classify({**dims, "local_anomaly": {}}, round(100*(1-dims["raw_dist"]))) == "passed"
    assert local["max_change_cluster"] == 6 and local["strong_dark_blocks"] == 0
    assert local["triggered"] and result["verdict"] == "mismatch" and result["score"] == 70
    assert "黑屏" not in result["reasons"][0]
    assert vision.rectangles(result["blocks"], result["critical"])[0] == (3, 4, 9, 5)


@pytest.mark.parametrize("cells,delta,lost,triggered", [
    (range(5), 60, False, False),
    (range(6), 59, False, False),
    (range(6), 60, False, True),
    (range(6), 29, True, False),
    (range(6), 30, True, True),
    (range(9, 15), 75, False, False),  # separate rows, not one strip
])
def test_local_change_boundaries(cells, delta, lost, triggered):
    target = [(110, 128, 128)]*108
    # A scene-wide exposure and tint drift should cancel before applying the boundary.
    photo = [(120+(delta if i in cells else 0), 123, 132) for i in range(108)]
    metrics, _, critical = vision.local_anomaly([0]*108, target, photo, set(cells) if lost else set())
    assert metrics["triggered"] is triggered and bool(critical) is triggered


def test_change_does_not_dilute_existing_defect():
    target = [(100, 128, 128)]*108
    photo = target.copy()
    photo[5] = (180, 128, 128)
    metrics, marks, critical = vision.local_anomaly([.75]*5 + [0]*103, target, photo)
    assert marks == set(range(6))
    assert metrics["triggered"] and set(critical) == set(range(5))
