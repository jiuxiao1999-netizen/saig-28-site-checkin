#!/bin/bash
# Only package known source, public demo inputs and the reviewed handout/screenshots.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${PYTHON_BIN:-.venv/bin/python}"
if [[ -z "${PYTHON_BIN:-}" && ! -x "$python_bin" ]]; then
  python_bin="$(command -v python3.12 || command -v python3)"
fi
"$python_bin" -B - "$@" <<'PY'
from io import BytesIO
from pathlib import Path
import argparse
import re
import stat
import subprocess
import tarfile
import zipfile
from scripts.release_scan import check_paths, check_qr

parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true", help="scan and verify archives in memory only")
check = parser.parse_args().check
root = Path.cwd()
name = "saig28-site-checkin-v1.0"
paths = set()
missing_screenshots = []

def include(relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise SystemExit("Invalid release path")
    for parent in (path, *path.parents):
        if parent.is_symlink():
            raise SystemExit(f"Refusing symlink: {parent}")
    if path.is_file():
        paths.add(path)
    else:
        raise SystemExit(f"Missing release file: {path}")

for path in (".gitignore", "README.md", "backend/requirements.txt", "tests/run_all.sh", "tests/e2e/test_flow.py",
             "tests/planner_fixture.py", "tests/fixtures/blind1.jpg", "tests/fixtures/blind2.jpg"):
    include(path)
for module in "__init__ app config db privacy vision mm_hook ingest26 seed qr export_xlsx export_pdf report".split():
    include(f"backend/{module}.py")
for script in "setup-venv.sh start.sh dev.sh make_fixtures.py build_doc_pdf.py capture_screenshots.mjs package_release.sh release_scan.py".split():
    include(f"scripts/{script}")
for page in "index mobile admin privacy".split():
    include(f"frontend/{page}.html")
for module in "api planmap dashboard mobile admin privacy ui".split():
    include(f"frontend/static/js/{module}.js")
include("frontend/static/css/app.css")
for path in Path("tests/unit").glob("*.py"):
    if path.name in ("__init__.py", "conftest.py") or re.fullmatch(r"test_[a-z0-9_]+\.py", path.name):
        include(path)
include("data/seed/manifest.json")
for key in ("bagong", "saig"):
    include(f"data/seed/projects/{key}-26/project.json")
    include(f"data/seed/projects/{key}-26/target/{key}.jpg")
    for case in ("pass", "empty", "hue", "missing_part", "blurry_dark"):
        include(f"data/fixtures/{key}_{case}.jpg")
for doc in ("ONE_PAGE_GUIDE.md", "SAIG_28_一页交付说明.pdf", "DEMO_SCRIPT_5MIN.md", "FEISHU_SUBMISSION.md"):
    include(f"deliverables/doc/{doc}")
for sample in ("wechat_report_sample.txt", "progress_sample.xlsx", "progress_sample.pdf"):
    include(f"deliverables/demo/{sample}")
for shot in ("01_mobile_step1_select", "02_mobile_step2_upload", "03_mobile_step3_mismatch_diff",
             "04_mobile_qr_2step", "05_dashboard_overview_planmap", "06_dashboard_drawer_wechat",
             "07_admin_backend", "08_privacy_redline_purge", "06b_dashboard_wechat",
             "07b_admin_audit", "08b_privacy_policy"):
    screenshot = Path(f"deliverables/screenshots/{shot}.png")
    if check and not screenshot.is_file():
        missing_screenshots.append(screenshot)
    else:
        include(screenshot)

# No recursive project archive. Files outside this manifest are never opened by the scanner.
secret = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-[a-zA-Z0-9_-]{24,}|gh[pousr]_[a-zA-Z0-9]{30,}|AKIA[A-Z0-9]{16})\b"
    rb"|(?:password|passwd|api[_-]?key|access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*[\"'][^\s\"']{8,}"
    rb"|\bBearer\s+[\w.-]{12,}|https?://[^\s/@:]+:[^\s/@]+@", re.I)
forbidden = re.compile(rb"(?:private-vault/|personal-kb/auth/|04-student-ledger/|\.config/orca-pocket/|/\.(?:ssh|aws|gnupg)/)")
payload = {}
images = {}
for path in sorted(paths):
    if path.stat().st_nlink != 1 or not stat.S_ISREG(path.stat().st_mode):
        raise SystemExit(f"Refusing linked or non-regular file: {path}")
    data = path.read_bytes()
    check_paths(path, data)
    if secret.search(data):
        raise SystemExit(f"Review sensitive content in {path} (value redacted)")
    if path.suffix == ".xlsx":
        with zipfile.ZipFile(BytesIO(data)) as workbook:
            members = workbook.namelist()
            if workbook.testzip() or sum(bool(re.fullmatch(r"xl/worksheets/sheet\d+\.xml", f)) for f in members) != 5:
                raise SystemExit(f"Invalid five-sheet sample workbook: {path}")
            for member in members:
                part = workbook.read(member)
                check_paths(path, part)
                if (secret.search(part) or forbidden.search(part) or b'TargetMode="External"' in part
                        or member.endswith(".bin") or member.startswith("xl/externalLinks/")):
                    raise SystemExit(f"Review workbook content in {path} (value redacted)")
    elif path.suffix in (".jpg", ".png", ".pdf"):
        signature = {".jpg": b"\xff\xd8", ".png": b"\x89PNG\r\n\x1a\n", ".pdf": b"%PDF-"}[path.suffix]
        if not data.startswith(signature):
            raise SystemExit(f"Invalid image/document: {path}")
        if path.suffix == ".png":
            images[path.name] = data
    else:
        data.decode("utf-8")
        if path != Path("scripts/package_release.sh") and forbidden.search(data):
            raise SystemExit(f"Review sensitive content in {path} (value redacted)")
        if path.parts[0] == "frontend" and re.search(rb"""(?:src|href)\s*=\s*["'](?:https?:)?//|@import\s+["']?https?://""",data,re.I):
            raise SystemExit(f"External resource reference: {path}")
    payload[f"{name}/{path.as_posix()}"] = data
if missing_screenshots:
    raise SystemExit(f"Incomplete release: {len(missing_screenshots)} of 11 screenshots missing")
counts = check_qr(images)
print(f"Home paths: 0. Decoded {sum(counts.values())} QR across {len(images)} PNG. Parameterized QR: 0")
print(f"Scanned {len(payload)} allowlisted files")
bundles = {}
buf = BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
    for key, data in payload.items():
        info = zipfile.ZipInfo(key)
        info.external_attr = (0o100755 if key.endswith(".sh") else 0o100644) << 16
        archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(buf) as check_zip:
    assert set(check_zip.namelist()) == payload.keys()
    assert all(check_zip.read(key) == data for key, data in payload.items())
bundles[".zip"] = buf.getvalue()
buf = BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as archive:
    for key, data in payload.items():
        info = tarfile.TarInfo(key)
        info.mode = 0o755 if key.endswith(".sh") else 0o644
        info.size = len(data)
        archive.addfile(info, BytesIO(data))
buf.seek(0)
with tarfile.open(fileobj=buf, mode="r:gz") as check_tar:
    assert set(check_tar.getnames()) == payload.keys()
    assert all(check_tar.extractfile(key).read() == data for key, data in payload.items())
bundles[".tar.gz"] = buf.getvalue()
print("ZIP and TAR.GZ members match scanned bytes")
if not check:
    out = root / "dist"
    if out.is_symlink():
        raise SystemExit("Refusing linked dist directory")
    out.mkdir(exist_ok=True)
    for suffix, data in bundles.items():
        target = out / (name + suffix)
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise SystemExit("Refusing linked or invalid release target")
        if target.exists():
            subprocess.run(["/usr/bin/trash", str(target)], check=True)
        with target.open("xb") as handle:
            handle.write(data)
        print(f"{target.relative_to(root)}  {len(data)} bytes")
PY
