from pathlib import Path

import plotly.graph_objects as go
import polars as pl

from coins.polkadot.api import Client
from coins.polkadot.emission import EmissionForecast
from common.cache import get_cached_data
from common.chart import build_inflation_figure


async def fetch() -> pl.DataFrame:
    async with Client() as client:
        forecast = await EmissionForecast.from_client(client)
    return forecast.get_emission_data()


async def get_figure() -> go.Figure:
    emission_data = await get_cached_data(Path(__file__).parent / 'csv', fetch)
    return build_inflation_figure(emission_data, 'Polkadot (DOT) Inflation Schedule', 'DOT')
