import asyncio
from datetime import UTC, datetime, timedelta
from typing import Self

import polars as pl

from coins.chia.api import Client

# https://docs.chia.net/block-rewards/ : the reward halves every 3 years, 4 times,
# at heights 32 * 6 * 24 * 365 * 3 * x, then stays at 0.125 XCH forever.
BLOCKS_PER_YEAR = 32 * 6 * 24 * 365  # 1,681,920
HALVING_PERIOD = 3 * BLOCKS_PER_YEAR  # 5,045,760
HALVING_COUNT = 4


class HalvingForecast:
    def __init__(self, client: Client, last_block: int, now: datetime) -> None:
        self.client = client
        self.last_block = last_block
        self.now = now
        self.halving_blocks = list(range(0, min(last_block, HALVING_PERIOD * HALVING_COUNT) + 1, HALVING_PERIOD))
        next_block = self.halving_blocks[-1] + HALVING_PERIOD
        # None after the last halving: there is nothing left to forecast.
        self.next_halving_block = next_block if next_block <= HALVING_PERIOD * HALVING_COUNT else None

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch the peak height, then build the forecast."""
        return cls(client, last_block=await client.get_peak_height(), now=datetime.now(UTC).replace(tzinfo=None))

    async def get_halving_data(self) -> pl.DataFrame:
        dates = list(await asyncio.gather(*(self.client.get_block_time(block) for block in self.halving_blocks)))
        blocks = list(self.halving_blocks)

        if self.next_halving_block is not None:
            # Estimate block time from the chain's real pace since the last halving.
            seconds_per_block = (self.now - dates[-1]).total_seconds() / (self.last_block - self.halving_blocks[-1])
            dates.append(self.now + timedelta(seconds=(self.next_halving_block - self.last_block) * seconds_per_block))
            blocks.append(self.next_halving_block)

        return pl.DataFrame({'date': dates, 'block': blocks})
