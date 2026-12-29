# GMC-800 MCP

Whenever writing a new feature, look at documentation/ first. Follow its
AGENTS.md files and keep the feature plan and design current.

Run `uv run deadcode .`, `uv run privata .`, `uv run mypy --strict .`,
`uv run ruff format --check .`, `uv run ruff check .`, `uv run wanna-split .`,
`uv run make-space check .` and `uv run pytest`. Once deadcode and privata
pass, run `uv run colint .`. The public interface is the MCP tool set.
Keep unit tests offline. Only run
`uv run smoke.py` with a connected GMC-800. It calls the read tools only.
