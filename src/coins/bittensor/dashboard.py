from pathlib import Path

import plotly.graph_objects as go
import polars as pl

from coins.bittensor.api import Client
from coins.bittensor.halving import HalvingForecast
from common.cache import get_cached_data
from common.chart import build_figure


async def fetch() -> pl.DataFrame:
    async with Client() as client:
        forecast = await HalvingForecast.from_client(client)
        return await forecast.get_halving_data()


async def get_figure() -> go.Figure:
    halving_data = await get_cached_data(Path(__file__).parent / 'csv', fetch)
    return build_figure(halving_data, 'Bittensor (TAO) Halving Forecast', y='issuance', y_title='Total Issuance (TAO)')
