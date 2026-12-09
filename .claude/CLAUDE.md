# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A Streamlit app that charts past Bitcoin halving dates (block heights 0, 210000, 420000, …) and forecasts the next halving, rendered as a Plotly figure.

## Commands

```bash
uv sync                          # create .venv (Python 3.15, pinned in .python-version) from uv.lock
uv run streamlit run main.py     # serves on port 8501
uv add <pkg> / uv lock --upgrade # manage deps; pyproject.toml + uv.lock are the source of truth (no requirements.txt)
```

There are no tests, linter, or build step configured. To smoke-test the app headlessly (catches exceptions and Streamlit deprecation warnings):

```bash
uv run python -c "from streamlit.testing.v1 import AppTest; at=AppTest.from_file('main.py', default_timeout=60).run(); print([e.value for e in at.exception])"
```

The dev container (`.devcontainer/devcontainer.json`, `python:3.15-bookworm`) installs uv, runs `uv sync --frozen`, and auto-starts the app via `uv run streamlit run main.py`.

## Architecture

The data flow runs at **import time**, not inside functions called by Streamlit:

`main.py` → imports `fig` from `bitcoin/dashboard.py` → which calls `bitcoin/utils.get_cached_data()` at module level → which, on cache miss, builds `bitcoin/halving.HalvingForecast` → which calls `bitcoin/api.Client` (mempool.space public API, `https://mempool.space/api`, no key).

Key behaviors to be aware of:

- **Daily CSV cache** (`bitcoin/utils.py`): data is cached as `bitcoin/csv/MM-DD-YYYY.csv`. On a cache miss it fetches fresh data, **deletes every other file in `bitcoin/csv/`**, then writes today's file (including the committed CSV, which shows up as deleted in `git status`). The path is resolved from `Path.cwd()`, so the app must be run from the repo root.
- **Network calls in the constructor**: `HalvingForecast.__init__` hits the API for the tip height. `get_halving_data()` then fetches each halving block (two requests per block: height → hash → block JSON) and appends a forecast row.
- The original data source, btc.com (`chain.api.btc.com`), was shut down and its domain no longer resolves; do not switch back to it.
- **Forecast method**: next halving date = now + (blocks remaining × 10 minutes). It is a simple constant-block-time estimate.
- DataFrame columns are normalized to `date` (datetime) and `block` (int); `dashboard.py` depends on these names.
- `mina/` is an empty placeholder package.
