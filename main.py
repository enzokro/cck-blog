"""Thin entrypoint for Railway / local serving."""

from __future__ import annotations

import os

from fasthtml.common import serve

from enzokro.app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    reload_enabled = os.getenv("RELOAD", "false").lower() == "true"
    serve(port=port, reload=reload_enabled)
