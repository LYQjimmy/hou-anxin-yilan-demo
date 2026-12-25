"""Package canonical runtime source without copying training data or Git metadata."""
import base64
import hashlib
import io
import json
from pathlib import Path
import secrets
import zipfile

ROOT = Path(__file__).resolve().parents[2]
AI = Path(r"C:\Users\user\HouAnxin-AI")
OUT = ROOT / "outputs/p0-sites-20261130/private"
OUT.mkdir(parents=True, exist_ok=True)
content = {}
for path in sorted((AI / "houanxin").rglob("*")):
    if path.is_file() and path.suffix in {".py", ".json"} and "__pycache__" not in path.parts:
        if "phase4" in path.parts:
            continue
        content["ai/" + path.relative_to(AI).as_posix()] = path.read_bytes()
content["deploy/requirements.lock"] = (ROOT / "deploy/requirements-staging.lock").read_bytes()
content["frontend/index.html"] = b'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>HouAnxin API</title><body><p>HouAnxin synthetic demonstration API.</p></body></html>'
content["frontend/assets/.keep"] = b""
for module in ("public_entry.py", "reviewer_boundary.py"):
    content["ai/" + module] = (ROOT / "deploy/p0" / module).read_bytes()
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for name, data in sorted(content.items()):
        info = zipfile.ZipInfo(name, (2026, 11, 30, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, data)
raw = buffer.getvalue()
digest = hashlib.sha256(raw).hexdigest()
(OUT / "houanxin-source.b64").write_bytes(base64.b64encode(raw))
template = (ROOT / "deploy/p0/houanxin_bootstrap.py").read_text(encoding="utf-8")
model = (ROOT / "outputs/staging-20261123/private/houanxin-model.b64").read_text(encoding="ascii").strip()
(OUT / "houanxin_bootstrap.py").write_text(template.replace("__SOURCE_SHA256__", digest)
    .replace("__SOURCE_B64__", base64.b64encode(raw).decode("ascii")).replace("__MODEL_B64__", model), encoding="utf-8")
config = OUT / "runtime-config.json"
if not config.exists():
    config.write_text(json.dumps({"HOUANXIN_HOSPITAL_TOKEN": secrets.token_urlsafe(48),
                                 "HOUANXIN_SIMULATION_TOKEN": secrets.token_urlsafe(48)}), encoding="utf-8")
(OUT.parent / "source-manifest.json").write_text(json.dumps({"source_root": str(AI), "archive_sha256": digest,
    "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(content.items())}}, indent=2), encoding="utf-8")
print(json.dumps({"files": len(content), "encoded_bytes": len(base64.b64encode(raw)), "sha256": digest}))
