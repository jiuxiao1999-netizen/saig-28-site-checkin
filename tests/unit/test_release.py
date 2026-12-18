from io import BytesIO

from PIL import Image
import pytest

from backend import qr
from scripts.release_scan import DRAWER, POINT_URL, check_paths, check_qr


@pytest.mark.parametrize("directory", [b"Users", b"home"])
def test_personal_directory_rejected(directory):
    check_paths("README.md", b"python3.12\nrelative/path")
    with pytest.raises(ValueError, match="Personal home path") as exc:
        check_paths("README.md", b"launcher=/" + directory + b"/dummy-profile/bin/python")
    assert "dummy-profile" not in str(exc.value)


@pytest.mark.parametrize("field", ["t", "token", "key", "ToKeN", "%74"])
def test_parameterized_qr_rejected(field):
    with pytest.raises(ValueError, match="Parameterized QR") as exc:
        check_qr({"extra.png": qr.png(POINT_URL + "?" + field + "=dummy-value")})
    assert "dummy-value" not in str(exc.value)


def test_capture_needs_decodable_point_code():
    blank = BytesIO()
    Image.new("RGB", (510, 380), "white").save(blank, "PNG")
    assert check_qr({DRAWER:qr.png(POINT_URL), "other.png":blank.getvalue()}) == {DRAWER:1, "other.png":0}
    with pytest.raises(ValueError, match="Expected one clean"):
        check_qr({DRAWER:blank.getvalue()})


def test_secondary_code_is_also_checked():
    image = Image.new("RGB", (1200, 600), "white")
    for x, link in [(50, POINT_URL), (650, POINT_URL + "?T=example")]:
        image.paste(Image.open(BytesIO(qr.png(link))), (x, 50))
    data = BytesIO()
    image.save(data, "PNG")
    with pytest.raises(ValueError, match="Parameterized QR"):
        check_qr({"two.png":data.getvalue()})
