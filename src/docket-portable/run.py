"""Uvicorn entry point for Docket — Portable Stack (Python / FastAPI)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from dotenv import load_dotenv

load_dotenv()

import uvicorn

from docket.api.app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "57528"))
    uvicorn.run(app, host="0.0.0.0", port=port)
