"""Private Render image bootstrap; does not alter archived research or model weights.

Deploy only the generated, digest-pinned copy as a Render secret file. Source and
model archives are private mounts, never public images or website assets.
"""
import base64
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import zipfile

SOURCE_SHA256 = "__SOURCE_SHA256__"
SOURCE_B64 = "__SOURCE_B64__"
MODEL_B64 = "__MODEL_B64__"


def unpack_source(encoded, expected, destination):
    if len(encoded) > 3_000_000:
        raise ValueError("Source package too large")
    raw = base64.b64decode(encoded.strip(), validate=True)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Source digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 150 or sum(x.file_size for x in entries) > 8_000_000:
            raise ValueError("Unexpected source package size")
        names = [x.filename for x in entries]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate source entry")
        for entry in entries:
            name = PurePosixPath(entry.filename)
            if (name.is_absolute() or ".." in name.parts or "\\" in entry.orig_filename
                    or entry.is_dir() or entry.file_size > 1_000_000
                    or (entry.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError("Unsafe source entry")
            if not (entry.filename.startswith("ai/houanxin/") and name.suffix in {".py", ".json"}
                    or entry.filename in {"ai/public_entry.py", "ai/reviewer_boundary.py", "deploy/requirements.lock", "frontend/index.html", "frontend/assets/.keep"}):
                raise ValueError("Unexpected source entry")
        for entry in entries:
            target = destination / entry.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(entry))


def main():
    secret = Path("/etc/secrets")
    root = Path("/app")
    unpack_source(SOURCE_B64.encode("ascii"), SOURCE_SHA256, root)
    private = Path("/tmp/houanxin-private")
    private.mkdir(mode=0o700, exist_ok=True)
    model_secret = private / "houanxin-model.b64"
    model_secret.write_text(MODEL_B64, encoding="ascii")
    model_secret.chmod(0o600)
    if os.getuid() == 0:
        os.chown(private, 10001, 1000)
        os.chown(model_secret, 10001, 1000)
    settings = json.loads((secret / "runtime-config.json").read_text())
    if set(settings) != {"HOUANXIN_HOSPITAL_TOKEN", "HOUANXIN_SIMULATION_TOKEN"}:
        raise ValueError("Unexpected configuration keys")
    if any(not isinstance(v, str) or len(v) < 48 for v in settings.values()):
        raise ValueError("Invalid private role credentials")
    os.environ.update(settings)
    os.environ.update({
        "DATABASE_URL": (secret / "database-url").read_text().strip(),
        "HOUANXIN_ENV": "staging", "HOUANXIN_STATIC_DIR": str(root / "frontend"),
        "HOUANXIN_MODEL_SECRET": str(model_secret),
        "PYTHONPATH": str(root / "ai") + ":/tmp/houanxin-deps",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
        "PGSSLROOTCERT": "/etc/ssl/certs/ca-certificates.crt",
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
    })
    ctypes.CDLL("libgomp.so.1")
    print("Installing hash-locked inference dependencies (no training).", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
                    "--only-binary=:all:", "--require-hashes", "--no-compile", "--target", "/tmp/houanxin-deps",
                    "-r", str(root / "deploy/requirements.lock")], check=True)
    os.chdir(root)
    if os.getuid() == 0:
        os.setgroups([1000])
        os.setgid(1000)
        os.setuid(10001)
    print("Starting pinned LightGBM with PostgreSQL persistence.", flush=True)
    os.execve(sys.executable, [sys.executable, "-B", "-m", "public_entry"], os.environ)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Private bootstrap failed ({type(error).__name__}); no credentials logged.", flush=True)
        raise SystemExit(1) from None
