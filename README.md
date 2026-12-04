# TQF - Test Quality Framework

Analyzes the quality of the tests themselves (static rules today; dynamic signals and an LLM judge later).

## Development

```bash
uv sync                      # create .venv and install everything
uv run tqf analyze examples/bad_tests
uv run tqf rules
uv run pytest
uv run ruff check . && uv run mypy
```

## Status

Phase 1 (core): pytest/unittest discovery via `ast`, rules TQ001 (no assertion), TQ002 (trivial assertion),
TQ004 (skip/xfail without reason), console reporter. `examples/bad_tests` is the demo target.
