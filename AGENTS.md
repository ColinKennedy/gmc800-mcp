# GMC-800 MCP

Whenever writing a new feature, look at documentation/ first. Follow its
AGENTS.md files and keep the feature plan and design current.

Run `uv run deadcode .`, `uv run privata .`, `uv run mypy --strict .`,
`uv run ruff check .` and `uv run pytest`. Keep unit tests offline. Only run
`uv run smoke.py` with a connected GMC-800. It calls the read tools only.
