from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from backend import config
from tests.planner_fixture import app


def jpeg(image, quality=95):
    stream = BytesIO()
    image.save(stream,"JPEG",quality=quality)
    return stream.getvalue()


@pytest.fixture
def isolated(monkeypatch):
    folder = Path(tempfile.mkdtemp(prefix="saig28-unit-"))
    monkeypatch.setattr(config,"DATA",folder)
    try:
        yield folder
    finally:
        subprocess.run(["/usr/bin/trash",str(folder)],check=True)


@pytest.fixture
def client(isolated):
    with TestClient(app) as session:
        yield session


@pytest.fixture
def sample():
    def get(case="pass", venue="bagong"):
        return (ROOT/f"data/fixtures/{venue}_{case}.jpg").read_bytes()
    return get


@pytest.fixture
def submit(client,sample):
    def upload(case="pass",point="bagong-26-P01",demo=True,venue="bagong",data=None):
        return client.post("/api/checkins",params=dict(point_id=point,worker="施工小周",note="现场验收",is_demo=int(demo)),
                           content=data or sample(case,venue),headers={"Content-Type":"image/jpeg"}).raise_for_status().json()
    return upload


@pytest.fixture
def synthetic():
    im = Image.new("RGB",(768,576),(45,82,127))
    d = ImageDraw.Draw(im)
    for i in range(12):
        for j in range(9):
            x,y = i*64,j*64
            d.rectangle((x,y,x+63,y+63),fill=(44+8*i,68+12*j,183-3*j))
            d.rectangle((x+5,y+7,x+51,y+53),fill=(208,56+3*i,34+j))
            if i in (1,5,9) and j in (2,6):
                for k in range(7):
                    d.line((x+4+k*8,y+3,x+58-k*7,y+58),width=3,fill=(15,237,85))
                d.ellipse((x+20,y+21,x+44,y+43),fill="black")
            else:
                d.ellipse((x+15,y+14,x+44,y+44),fill=(53,118,221))
    return im
