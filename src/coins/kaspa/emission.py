import asyncio
from datetime import UTC, datetime, timedelta
from typing import Self

import polars as pl

from coins.kaspa.api import Client
from common.rows import EmissionRow

BLOCKS_PER_SECOND = 10  # since the Crescendo hard fork (May 2025)

# Chromatic phase: the block reward drops every month by a factor of (1/2)^(1/12),
# halving once a year in twelve small steps. Emission per second is what matters
# (Crescendo cut the per-block reward 10x while making blocks 10x faster).
MONTHLY_FACTOR = 0.5 ** (1 / 12)
MONTH = timedelta(days=365.25 / 12)
YEAR_SECONDS = 365.25 * 24 * 3600
HISTORY_MONTHS = 36
HORIZON_MONTHS = 72


class EmissionForecast:
    def __init__(
        self,
        reward: float,
        supply_now: float,
        max_supply: float,
        next_step: datetime,
        next_reward: float,
        now: datetime,
    ) -> None:
        self.reward = reward
        self.supply_now = supply_now
        self.max_supply = max_supply
        self.next_step = next_step
        self.next_reward = next_reward
        self.now = now
        self.per_second = reward * BLOCKS_PER_SECOND

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch today's reward, supply and next reduction, then build the forecast."""
        reward, (supply_now, max_supply), (next_step, next_reward) = await asyncio.gather(
            client.get_block_reward(),
            client.get_supply(),
            client.get_next_reduction(),
        )
        return cls(
            reward=reward,
            supply_now=supply_now,
            max_supply=max_supply,
            next_step=next_step,
            next_reward=next_reward,
            now=datetime.now(UTC).replace(tzinfo=None),
        )

    def _row(self, date: datetime, per_second: float, supply: float, label: str = '') -> EmissionRow:
        annual = per_second * YEAR_SECONDS
        return {
            'date': date,
            'rate': annual / supply * 100,
            'annual': annual,
            'projected': date > self.now,
            'label': label,
        }

    def _past_rows(self) -> list[EmissionRow]:
        """Monthly steps before today, oldest first, walked back from today's supply."""
        supply = self.supply_now - self.per_second * (self.now - (self.next_step - MONTH)).total_seconds()
        rate = self.per_second
        rows: list[EmissionRow] = []
        for k in range(1, HISTORY_MONTHS + 1):
            rows.append(self._row(self.next_step - k * MONTH, rate, supply))
            rate /= MONTHLY_FACTOR
            supply -= rate * MONTH.total_seconds()
        return rows[::-1]

    def _future_rows(self) -> list[EmissionRow]:
        """Monthly steps from the next reduction on, walked forward from today's supply."""
        supply = self.supply_now + self.per_second * (self.next_step - self.now).total_seconds()
        rate = self.per_second
        rows: list[EmissionRow] = []
        for k in range(HORIZON_MONTHS):
            rate *= MONTHLY_FACTOR
            label = f'Next cut: {self.next_reward:.4f} KAS/block' if k == 0 else ''
            rows.append(self._row(self.next_step + k * MONTH, rate, min(supply, self.max_supply), label))
            supply += rate * MONTH.total_seconds()
        return rows

    def get_emission_data(self) -> pl.DataFrame:
        today = self._row(self.now, self.per_second, self.supply_now, f'Today: {self.reward:.4f} KAS/block')
        return pl.DataFrame(self._past_rows() + [today] + self._future_rows())
