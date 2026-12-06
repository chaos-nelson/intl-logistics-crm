#!/usr/bin/env python3
"""International Logistics CRM entry point.

Usage:
    python3 app.py [--host 0.0.0.0] [--port 8000] [--reset]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from server.config import HOST, PORT  # noqa: E402
from server.http import run  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="国际物流CRM")
    parser.add_argument("--host", default=os.environ.get("CRM_HOST", HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CRM_PORT", PORT)))
    parser.add_argument("--reset", action="store_true", help="危险：删除现有数据库并重新初始化演示数据")
    args = parser.parse_args()
    run(host=args.host, port=args.port, reset=args.reset)


if __name__ == "__main__":
    main()
