"""python -m support_app [--demo]  (serves on 127.0.0.1:8001 unless told otherwise)"""
import argparse
import os

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(description="Internal Support Copilot demo server")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8001")))
    p.add_argument("--bind", default=os.environ.get("BIND", "127.0.0.1"), help="address to listen on")
    p.add_argument("--demo", action="store_true", help="enable the demo controls (clock, sweep)")
    args = p.parse_args()
    if args.demo:
        os.environ["DEMO_MODE"] = "1"
    uvicorn.run("support_app.server:create_app", factory=True, host=args.bind, port=args.port)


if __name__ == "__main__":
    main()
