"""Loopback-only, isolated acceptance runtime using the real pinned Phase 2 model."""
import os
from pathlib import Path
import sys
import uvicorn

sys.path.insert(0, r"C:\Users\user\HouAnxin-AI")
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings
from houanxin.phase3.prediction import Predictor
from reviewer_boundary import gateway_token, install_guard

def main():
    folder = Path(os.environ["HOUANXIN_ACCEPTANCE_DATA"])
    settings = Settings(data_dir=folder, background_clock=True, model_names=("lightgbm",), model_threads=1,
        origins=("http://127.0.0.1:4300", "http://127.0.0.1:18765"),
        credentials={"hospital":"local-acceptance-hospital-" * 3,"simulation":"local-acceptance-simulation-" * 3})
    model = Predictor(settings.model_dir, settings.model_names, settings.model_threads)
    if model.status["lightgbm"]["status"] != "loaded":
        raise RuntimeError("Real fixed model required")
    app = install_guard(create_app(settings, model), gateway_token(settings.credentials["simulation"]))
    uvicorn.run(app, host="127.0.0.1", port=18765, access_log=False)

if __name__ == "__main__":
    main()
