"""Deployment adapter; imports the canonical Phase 3 model and event system."""
from dataclasses import replace
import os
from pathlib import Path
import uvicorn
from houanxin.phase3.app import create_app
from houanxin.phase3.prediction import Predictor
from houanxin.phase3.staging import settings_from_env, unpack_model
from reviewer_boundary import gateway_token, install_guard


def main():
    settings = replace(settings_from_env(), management_enabled=True)
    unpack_model(Path(os.environ["HOUANXIN_MODEL_SECRET"]), settings.model_dir)
    predictor = Predictor(settings.model_dir, settings.model_names, settings.model_threads)
    if predictor.status["lightgbm"]["status"] != "loaded":
        raise RuntimeError("Pinned LightGBM unavailable")
    app = install_guard(create_app(settings, predictor), gateway_token(settings.credentials["simulation"]))
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "10000")), workers=1,
                proxy_headers=False, access_log=False, limit_concurrency=16,
                timeout_keep_alive=5, timeout_graceful_shutdown=20)


if __name__ == "__main__":
    try:
        main()
    except Exception as problem:
        print(f"Public demonstration startup refused ({type(problem).__name__}).", flush=True)
        raise SystemExit(1) from None
