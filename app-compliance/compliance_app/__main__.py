"""python -m compliance_app [--demo]  (serves on 127.0.0.1:8000 unless told otherwise)"""
import argparse
import os

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(description="Compliance Assistant demo server")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    p.add_argument("--bind", default=os.environ.get("BIND", "127.0.0.1"), help="address to listen on")
    p.add_argument("--demo", action="store_true", help="enable the demo controls (spend, clock, sweep)")
    args = p.parse_args()
    if args.demo:
        os.environ["DEMO_MODE"] = "1"
    uvicorn.run("compliance_app.server:create_app", factory=True, host=args.bind, port=args.port)


if __name__ == "__main__":
    main()
