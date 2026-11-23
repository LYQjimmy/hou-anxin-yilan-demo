"""Explicit Render staging entry point. Local CLI and research remain unchanged."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile

from .config import Settings


def unpack_model(secret_file: Path, destination: Path):
    """Accept only the pinned owner's Phase 2 package, never uploaded pickles."""
    trusted = json.loads(Path(__file__).with_name("model_manifest.json").read_text(encoding="utf-8"))
    if secret_file.stat().st_size > 2_000_000:
        raise ValueError("Model secret exceeds size limit")
    raw = base64.b64decode(secret_file.read_bytes().strip(), validate=True)
    contents = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) != len(trusted) or set(archive.namelist()) != set(trusted):
            raise ValueError("Unexpected model package contents")
        for entry in archive.infolist():
            if entry.file_size > 1_000_000:
                raise ValueError("Model entry exceeds size limit")
            value = archive.read(entry)
            if hashlib.sha256(value).hexdigest() != trusted[entry.filename]:
                raise ValueError("Model package does not match pinned Phase 2 artifacts")
            contents[entry.filename] = value
    destination.mkdir(parents=True, exist_ok=True)
    for name, value in contents.items():
        (destination / name).write_bytes(value)
    return destination


def settings_from_env(environ=None):
    env = os.environ if environ is None else environ
    if env.get("HOUANXIN_ENV") != "staging":
        raise ValueError("This entry point requires HOUANXIN_ENV=staging")
    # Render's server environment is trusted; never derive this from a request.
    origin = env.get("HOUANXIN_PUBLIC_ORIGIN") or env.get("RENDER_EXTERNAL_URL", "")
    return Settings(
        environment="staging", data_dir=Path("/tmp/houanxin-staging"),
        model_dir=Path("/tmp/houanxin-staging/model"),
        database_url=env.get("DATABASE_URL"), public_origin=origin, origins=(origin,),
        static_dir=Path(env.get("HOUANXIN_STATIC_DIR", "/app/frontend")),
        credentials={"hospital":env.get("HOUANXIN_HOSPITAL_TOKEN", ""),
                     "simulation":env.get("HOUANXIN_SIMULATION_TOKEN", "")},
        management_enabled=env.get("HOUANXIN_ENABLE_MANAGEMENT") == "true",
        model_names=("lightgbm",), model_threads=1,
        tick_seconds=5, stale_seconds=30, max_sessions=12, max_running=1, max_predictions=25000,
    )


def main():
    import uvicorn
    settings = settings_from_env()
    unpack_model(Path(os.environ.get("HOUANXIN_MODEL_SECRET", "/etc/secrets/houanxin-model.b64")), settings.model_dir)
    from .prediction import Predictor
    predictor = Predictor(settings.model_dir, settings.model_names, settings.model_threads)
    if predictor.status["lightgbm"]["status"] != "loaded":
        raise RuntimeError("Pinned LightGBM could not load; staging startup refused")
    from .app import create_app
    uvicorn.run(create_app(settings, predictor), host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                workers=1, proxy_headers=False, access_log=False, limit_concurrency=16,
                timeout_keep_alive=5, timeout_graceful_shutdown=20)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # No DSN, secret values or serialized model payloads in deploy logs.
        print(f"Staging startup refused ({type(error).__name__}). Check private configuration and database connectivity.", flush=True)
        raise SystemExit(1) from None
