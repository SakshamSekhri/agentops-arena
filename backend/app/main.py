"""Cloud entrypoint: uvicorn backend.app.main:app."""

import logging

from workflowbench.api import create_app

logging.basicConfig(level=logging.INFO, format="%(message)s")
app = create_app(arena=True)
