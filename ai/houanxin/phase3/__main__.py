import argparse
from pathlib import Path

from .app import create_app
from .config import AI_ROOT, Settings


def main():
    parser = argparse.ArgumentParser(description="HouAnxin synthetic local-only API")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=AI_ROOT / "data" / "phase3")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Port must be 1024-65535")
    data_dir = args.data_dir.resolve()
    if not data_dir.is_relative_to((AI_ROOT / "data" / "phase3").resolve()):
        parser.error("Local demo storage must remain inside HouAnxin-AI/data/phase3")
    import uvicorn
    print(f"HouAnxin local API: http://127.0.0.1:{args.port}", flush=True)
    print(f"Local credentials file: {data_dir / 'credentials.json'} (never publish this file)", flush=True)
    uvicorn.run(create_app(Settings(data_dir=data_dir)), host="127.0.0.1", port=args.port,
                workers=1, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
