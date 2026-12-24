"""Thin entrypoint for Railway / local serving."""

from __future__ import annotations

import os

import uvicorn

from enzokro.app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    reload_enabled = os.getenv("RELOAD", "false").lower() == "true"
    print(f"Starting enzokro.dev on http://0.0.0.0:{port} (reload={reload_enabled})", flush=True)
    if reload_enabled:
        uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
    else:
        uvicorn.run(app, host="0.0.0.0", port=port)
