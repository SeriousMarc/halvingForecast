# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A Streamlit app with one tab per coin, rendered as Plotly figures. Two chart types:

- **Halving charts** (Bitcoin, Chia/XCH, Bittensor/TAO): past halving dates plus a forecast of the next one.
- **Inflation charts** (Polkadot/DOT, Kaspa/KAS, Solana/SOL): annual inflation % over time from the coin's emission schedule, actual vs. projected, with labelled adjustment dates.

## Commands

```bash
uv sync                          # create .venv (Python 3.15, pinned in .python-version) from uv.lock; also installs this project editable so src/ is importable
uv run streamlit run main.py     # serves on port 8501
uv add <pkg> / uv lock --upgrade # manage deps; pyproject.toml + uv.lock are the source of truth (no requirements.txt)
```

```bash
uv run ruff check                # typing rules only (pyproject [tool.ruff.lint]): ANN = every signature annotated, UP = modern syntax
uv run ty check                  # type checker (Astral); must pass with zero diagnostics, like ruff
uv run prek install              # once per clone (the dev container does it): git hooks from prek.toml
uv run prek run --all-files      # run the hooks by hand
```

Git hooks (prek's native `prek.toml`, validated by the SchemaStore `prek.json` schema; not pre-commit-compatible because of `repo = "builtin"`), on **pre-commit** and **pre-push**: prek's Rust built-ins (`check-toml`/`check-yaml`/`check-jsonc`, merge-conflict markers, large files, private keys; `end-of-file-fixer`, `trailing-whitespace`, `mixed-line-ending --fix=lf` fix files in place, so re-stage and commit again), then `uv lock --check` (when pyproject.toml/uv.lock change) and `ruff check` + `ty check` on the whole project (when Python files change). Local tools run via `uv run --frozen`, so versions come from uv.lock; the daily CSV caches are excluded. Hooks check what is staged (unstaged changes are set aside), and `prek run --all-files` only covers tracked files. Don't bypass with `--no-verify`: CI (`.github/workflows/checks.yml`: setup-uv, `uv sync --frozen`, `prek run --all-files`) runs the same hooks on every push and pull request.

`.gitattributes` stores and checks out text files with LF everywhere (`* text=auto eol=lf`, overriding Windows `core.autocrlf`) and marks `uv.lock` and the CSV caches `linguist-generated` (collapsed in GitHub diffs).

There are no tests or build step. To smoke-test the app headlessly (catches exceptions and Streamlit deprecation warnings):

```bash
uv run python -c "from streamlit.testing.v1 import AppTest; at=AppTest.from_file('main.py', default_timeout=600).run(); print([e.value for e in at.exception])"
```

The dev container (`.devcontainer/devcontainer.json`, `python:3.15-bookworm`) installs uv, runs `uv sync --frozen`, and auto-starts the app via `uv run streamlit run main.py`.

## Architecture

src layout: shared code in `src/common/`, one package per coin in `src/coins/<coin>/`, imported as `common.*` and `coins.<coin>.*`. Locally they resolve because `uv sync` installs the project editable (build backend `uv_build`, `[tool.uv.build-backend] module-name` in `pyproject.toml`; a new top-level package under `src/` must be added to that list). Streamlit Community Cloud installs only the dependencies from `uv.lock`, not the project, so `main.py` also puts `src/` on `sys.path` itself; don't remove that line. A green Cloud redeploy proves nothing here: `render`'s try/except turns import errors into per-tab `st.error`s. `main.py` stays at the repo root as the Streamlit entry point.

Data frames are **polars**, not pandas (pandas is still installed, but only as a Streamlit dependency; do not import it). Plotly accepts polars Series directly.

Everything that touches the network is **async on httpx2** (Pydantic's httpx fork, `import httpx2`); `requests` is installed only as a Streamlit dependency, do not import it. `main.py` runs one `asyncio.TaskGroup` task per coin, so all tabs load concurrently; Streamlit keeps the active container in a ContextVar, so `with tab:` inside each task draws into the right tab. An exception shows `st.error` in that tab only.

Every coin package follows the same pattern:

- `api.py`: `Client(ApiClient)` (or `SubstrateClient`), used as `async with Client() as client:`. Only network calls, each `get_*` coroutine returning whole coins / naive UTC dates; no maths.
- `halving.py` `HalvingForecast` (BTC, XCH, TAO) or `emission.py` `EmissionForecast` (DOT, KAS, SOL): built with the async factory `await X.from_client(client)`, which fetches live state (`asyncio.gather` for independent calls) and passes the finished values to a plain `__init__`. `__init__` only assigns and derives (no I/O), so an instance is always complete and can be built from made-up values in tests; don't set attributes outside `__init__`. Private methods do the maths. `async get_halving_data()` still calls the client (block dates); `get_emission_data()` is plain `def` (emission forecasts keep no client). Module-level constants and pure helpers (e.g. `halving_threshold`, Solana's `taper_slot`) stay outside the class. Errors propagate out of factories; the cache and `main.py` handle them.
- `dashboard.py`: `async fetch()` (opens the client, builds the forecast with `from_client`, returns its data) and `async get_figure()` (`get_cached_data(..., fetch)` then the chart builder). No work at import time.

Typing (Rust-style: types on boundaries, inference inside; dev tools are in the `dev` dependency group, incl. `plotly-stubs`):

- **Annotate**: every function's parameters and return (private methods too, `-> None` on `__init__`, `-> Self` on factories/`__aenter__`); `ClassVar` client settings (`BASE_URL`, `TIMEOUT`, …); `@override` on overridden methods (ty enforces it); `TypedDict` for JSON that leaves `api.py` as a dict (`Block`, `EpochInfo`, `InflationGovernor`) and for row shapes (`common/rows.py` `EmissionRow`, Bittensor's `HalvingRow`); empty containers (`rows: list[EmissionRow] = []`); values that are legitimately `None` (`int | None`); aliases with `type X = ...`.
- **Don't annotate**: locals whose value shows the type, attributes assigned from typed `__init__` parameters, module constants, loop variables, comprehensions, lambdas, `self`/`cls`.
- `Any` only at the raw-JSON boundary (`ApiClient._get_json`/`_rpc`, with `# noqa: ANN401`); `get_*` methods give it a real type. polars can't type column values, so where code needs one it states it with `typing.cast` (see `common/chart.py`).
- Python ≥3.14 evaluates annotations lazily: no `from __future__ import annotations`; use `datetime.UTC`, `X | None`, built-in generics, `collections.abc`.

Data contracts and shared code:

- **Halving data**: `date` (naive UTC) and a y column (`block`, or `issuance` for TAO); last row = forecast. Chart: `src/common/chart.py` `build_figure(data, title, y=..., y_title=...)`.
- **Emission data**: `date`, `rate` (annual %), `annual` (coins/yr), `projected` (bool), `label` (non-empty marks an adjustment/"Today" row). Chart: `build_inflation_figure(data, title, unit, line_shape='hv'|'linear')`.
- `src/common/http.py` `ApiClient`: owns one `httpx2.AsyncClient(base_url=BASE_URL)`; `_request` retries HTTP 429 (`RETRY_DELAY * 2**attempt`, or Retry-After), plus `_get_text`, `_get_json`, `_rpc` (JSON-RPC 2.0; an error reply raises `RpcError` with `.code`). `ApiError`/`RpcError` subclass `httpx2.HTTPError`.
- `src/common/cache.py` `async get_cached_data(folder, fetch)`: daily CSV cache at `src/coins/<coin>/csv/MM-DD-YYYY.csv`. On a cache miss it awaits `fetch()`, **deletes every other CSV in that folder**, then writes today's (so committed CSVs show up as replaced in `git status`). If `fetch` raises any `httpx2.HTTPError` it falls back to the newest stale CSV. CSVs are read with `try_parse_dates=True`; empty `label` cells come back as null, so filter with `fill_null('')`. Delete a coin's CSV to force a refetch after changing its code.
- `src/common/substrate.py` `SubstrateClient(ApiClient)`: Substrate JSON-RPC (Polkadot, Bittensor `Client`s subclass it and set `BASE_URL`). Storage keys are `twox128(pallet)+twox128(item)`, precomputed and hardcoded (no xxhash dependency).

To add a coin: copy the closest existing package under `src/coins/`, then add it to `COINS` in `main.py`. Mina was checked and has neither a halving nor a dated inflation schedule (fixed per-block reward, changed only by governance: Berkeley Jun 2024 removed supercharged rewards; Mesa Sep 2026 halved reward and slot time, emission-neutral), so it is deliberately not included.

### Bitcoin
- mempool.space public API (`https://mempool.space/api`, no key); two requests per block (height → hash → block JSON). The original source, btc.com (`chain.api.btc.com`), was shut down; do not switch back.
- Halving every 210,000 blocks; forecast = now + remaining blocks × 10 min.

### Chia (XCH)
- Spacescan free API (`https://api.spacescan.io`, no key): `block/peak`, `block/{height}`, `block/timestamp/{unix}`, `block/transactions/{height}`. Rate limited to roughly one request per ~10 s, so `src/coins/chia/api.py` serialises requests behind an `asyncio.Lock` `MIN_INTERVAL` apart (concurrency doesn't help here) and retries 429s; an uncached first load takes ~1–2 min. Don't add requests casually.
- Only transaction blocks (~1 in 3) have a `timestamp`; `get_block_time` walks forward to the next transaction block. Spacescan has no block 0 (404); genesis is dated by block 1.
- Halving every 3 years by height: `32*6*24*365*3 = 5,045,760` blocks, 4 halvings total (last at 20,183,040), then none: `next_halving_block` becomes `None` and no forecast row is added. The forecast uses the chain's actual average block time since the last halving (~18.7 s).

### Bittensor (TAO)
- Archive node `https://archive.chain.opentensor.ai` (JSON-RPC over HTTPS, no key); the public entrypoint node is pruned and can't serve old state.
- Halvings trigger on `SubtensorModule.TotalIssuance` thresholds `21M × (1 − 0.5^k)` (10.5M, 15.75M, …), not block heights. Each past halving's block is found by binary search over issuance (~23 lookups); first was Dec 15, 2025 (~block 7,103,975). Forecast uses the real issuance pace since the last halving (recycled registration fees slow it below 0.5 TAO/block).

### Polkadot (DOT)
- Supply from `Balances.TotalIssuance` on **Asset Hub** (`https://polkadot-asset-hub-rpc.polkadot.io`); balances migrated off the relay chain, whose value is now tiny.
- Referendum 1710: 2.1B cap; 120M DOT/yr until 2026-03-14, then every 2 years (on Mar 14) yearly issuance resets to 13.14% of the remaining-to-mint supply. The first-step supply is solved backwards from today's supply; it reproduces the reported ~55.9M DOT/yr.

### Kaspa (KAS)
- `https://api.kaspa.org`: `info/blockreward`, `info/coinsupply` (sompi, 1e8), `info/halving` (next monthly reduction date/amount).
- Chromatic schedule: reward × (1/2)^(1/12) every month; computed per second (10 blocks/s since Crescendo) so the 2025 BPS change doesn't create a jump. History/projection is extrapolated from today's API values.

### Solana (SOL)
- `https://api.mainnet-beta.solana.com`: `getInflationGovernor` (initial/taper/terminal, live — a governance change such as SIMD-0550's 30% taper appears automatically once activated), `getInflationRate`, `getEpochInfo`, `getSupply`, `getBlockTime`, `getRecentPerformanceSamples`. Per-method rate limits (429) are retried with backoff, and `getBlockTime` runs at most `CONCURRENT_BLOCK_TIMES` at once; `RpcError.code` −32009 = skipped slot.
- Taper is per slot-year assuming 400 ms slots, but real slots are ~0.21 s since mid-2026, so inflation falls ~2× faster in calendar time. Past slots are dated by interpolating sampled block times; future slots use the current measured pace. The 8% start is back-calculated from today's rate (lands ~May 2021, not the real Feb 2021 activation).

## To do

Caching/loading problems found after deploying to Streamlit Community Cloud (approach still open; problems only):

- **Server date is UTC on Cloud**: the daily cache key uses the server's date, so committed CSVs named after the local date can already count as stale there, and a cold load fetches every coin.
- **Cache stampede**: every visitor session runs `get_cached_data` on its own; on a cache miss, simultaneous visitors each fetch every coin (per-session `Client`s, so Chia's throttle isn't global) and can trip API rate limits.
- **File races**: concurrent sessions delete old CSVs and write today's at the same time, so a reader can see a half-written or just-deleted file.
- **Failures aren't remembered**: when `fetch` fails (e.g. Solana's `getBlockTime` timeouts) nothing is written, so every visit retries and waits for the timeout before falling back to the stale CSV.
- **History refetched daily**: past halving dates (BTC, XCH ~100 s, TAO's binary search) and Solana's old block times never change but are fetched again on every cache miss.
- Cloud's disk is ephemeral: a restart/redeploy resets the caches to the committed CSVs.
