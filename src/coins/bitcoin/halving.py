from datetime import UTC, datetime, timedelta
from typing import Self

import polars as pl

from coins.bitcoin.api import Client

HALVING_PERIOD = 210_000
MINUTES_PER_BLOCK = 10


class HalvingForecast:
    def __init__(self, client: Client, last_block: int, now: datetime) -> None:
        self.client = client
        self.last_block = last_block
        self.halving_blocks = list(range(0, last_block + 1, HALVING_PERIOD))
        self.next_halving_block = self.halving_blocks[-1] + HALVING_PERIOD
        self.next_forecast = now + timedelta(minutes=(self.next_halving_block - last_block) * MINUTES_PER_BLOCK)

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch the chain tip, then build the forecast."""
        return cls(client, last_block=await client.get_last_block_height(), now=datetime.now(UTC).replace(tzinfo=None))

    async def get_halving_data(self) -> pl.DataFrame:
        blocks = await self.client.get_blocks_info(self.halving_blocks)
        return pl.DataFrame({
            'date': [datetime.fromtimestamp(b['timestamp'], UTC).replace(tzinfo=None) for b in blocks] + [self.next_forecast],
            'block': [b['height'] for b in blocks] + [self.next_halving_block],
        })
