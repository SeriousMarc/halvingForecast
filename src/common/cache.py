from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path

import httpx2
import polars as pl

type Fetch = Callable[[], Awaitable[pl.DataFrame]]


def _read(file_path: Path) -> pl.DataFrame:
    return pl.read_csv(file_path, try_parse_dates=True)


async def get_cached_data(folder: Path, fetch: Fetch) -> pl.DataFrame:
    """Return a coin's data, awaiting `fetch()` at most once per day.

    Data is cached as ``<folder>/MM-DD-YYYY.csv``; older files are removed when a
    new day's data is written. If fetching fails (e.g. the API is down or rate
    limited) the most recent stale file is used instead, if there is one.
    """
    folder.mkdir(parents=True, exist_ok=True)
    file_path = folder / f'{date.today():%m-%d-%Y}.csv'

    if file_path.exists():
        return _read(file_path)

    try:
        data = await fetch()
    except httpx2.HTTPError:
        stale = sorted(folder.glob('*.csv'), key=lambda p: p.stat().st_mtime)
        if not stale:
            raise
        return _read(stale[-1])

    for old in folder.glob('*.csv'):
        old.unlink()
    data.write_csv(file_path)

    return data
