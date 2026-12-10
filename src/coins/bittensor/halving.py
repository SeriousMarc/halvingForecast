import asyncio
from datetime import datetime, timedelta
from typing import Self, TypedDict

import polars as pl

from coins.bittensor.api import Client

# https://www.bittensor.com/docs/concepts/emissions : like Bitcoin's 21M cap, but
# halvings trigger on total issuance thresholds (10.5M, 15.75M, 18.375M, ...),
# not block heights. Recycled registration fees delay issuance, so the forecast
# uses the chain's real issuance pace since the last halving.
MAX_SUPPLY = 21_000_000
SECONDS_PER_BLOCK = 12
INITIAL_REWARD = 1  # TAO per block before the first halving


class HalvingRow(TypedDict):
    date: datetime
    issuance: float  # TAO issued when the halving happens


def halving_threshold(index: int) -> float:
    """Issuance at which halving `index` (1-based) happens."""
    return MAX_SUPPLY * (1 - 0.5 ** index)


class HalvingForecast:
    def __init__(self, client: Client, last_block: int, issuance: float, now: datetime) -> None:
        self.client = client
        self.last_block = last_block
        self.issuance = issuance
        self.now = now
        self.past_halvings: list[int] = []
        index = 1
        while halving_threshold(index) <= self.issuance:
            self.past_halvings.append(index)
            index += 1
        self.next_halving = index

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch the head block's issuance and time, then build the forecast."""
        last_block = await client.get_head_number()
        issuance, now = await asyncio.gather(client.get_issuance(last_block), client.get_block_time(last_block))
        return cls(client, last_block=last_block, issuance=issuance, now=now)

    async def _find_crossing_block(self, threshold: float) -> int:
        """Binary search for the first block whose issuance reaches `threshold`."""
        low, high = 1, self.last_block
        while low < high:
            mid = (low + high) // 2
            if await self.client.get_issuance(mid) >= threshold:
                high = mid
            else:
                low = mid + 1
        return low

    async def _halving_row(self, index: int) -> HalvingRow:
        threshold = halving_threshold(index)
        block = await self._find_crossing_block(threshold)
        return {'date': await self.client.get_block_time(block), 'issuance': threshold}

    async def get_halving_data(self) -> pl.DataFrame:
        rows = list(await asyncio.gather(*(self._halving_row(index) for index in self.past_halvings)))

        if rows:
            last = rows[-1]
            per_second = (self.issuance - last['issuance']) / (self.now - last['date']).total_seconds()
        else:
            per_second = INITIAL_REWARD / SECONDS_PER_BLOCK

        next_threshold = halving_threshold(self.next_halving)
        rows.append({
            'date': self.now + timedelta(seconds=(next_threshold - self.issuance) / per_second),
            'issuance': next_threshold,
        })

        return pl.DataFrame(rows)
