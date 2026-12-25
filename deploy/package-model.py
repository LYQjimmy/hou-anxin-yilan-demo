"""Create a private Render secret file from existing weights. Never trains."""
import argparse, base64, hashlib, io, json, zipfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--model-dir', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--manifest', type=Path, required=True)
args = parser.parse_args()
trusted = json.loads(args.manifest.read_text(encoding='utf-8'))
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
    for name, expected in sorted(trusted.items()):
        value = (args.model_dir / name).read_bytes()
        if hashlib.sha256(value).hexdigest() != expected:
            raise SystemExit('Model artifact differs from pinned Phase 2 release')
        info = zipfile.ZipInfo(name, date_time=(2026,11,7,0,0,0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info,value)
args.output.parent.mkdir(parents=True,exist_ok=True)
with args.output.open('xb') as file:
    file.write(base64.b64encode(buffer.getvalue()))
print(f'Private model package created ({args.output.stat().st_size} bytes). Keep out of Git and frontend assets.')
