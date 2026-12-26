"""ASGI entrypoint for `uvicorn backend.main:app`."""

from backend.composition_root import create_application

app = create_application()
