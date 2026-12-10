from datetime import UTC, datetime, timedelta
from typing import Self

import polars as pl

from coins.polkadot.api import Client
from common.rows import EmissionRow

# Referendum 1710 (https://forum.polkadot.network/t/changes-on-polkadot-in-march-2026/17101):
# 2.1B DOT cap; from 2026-03-14 issuance drops from 120M DOT/yr, and every two years
# the yearly issuance is reset to 13.14% of the supply still left to mint.
SUPPLY_CAP = 2_100_000_000
STEP_RATE = 0.1314
FIRST_STEP = datetime(2026, 3, 14)
STEP_YEARS = 2
OLD_ANNUAL = 120_000_000
YEAR = timedelta(days=365.25)
HISTORY = 2 * YEAR
HORIZON = 14 * YEAR


def years(delta: timedelta) -> float:
    return delta / YEAR


def step_start(index: int) -> datetime:
    """Date of step `index` (0 = FIRST_STEP); steps fall on the same calendar day."""
    return FIRST_STEP.replace(year=FIRST_STEP.year + index * STEP_YEARS)


def step_index(date: datetime) -> int:
    """Index of the step that `date` falls in (dates before FIRST_STEP give 0)."""
    index = 0
    while step_start(index + 1) <= date:
        index += 1
    return index


class EmissionForecast:
    def __init__(self, supply_now: float, now: datetime) -> None:
        self.now = now

        # Remaining-to-mint shrinks by (1 - r*t) within a step and by (1 - 2r) per full
        # step; solve backwards for the remaining amount at the first step.
        current_step = step_index(self.now)
        into_step = years(self.now - step_start(current_step))
        self.remaining_first = (SUPPLY_CAP - supply_now) / (
            (1 - STEP_YEARS * STEP_RATE) ** current_step * (1 - STEP_RATE * into_step)
        )
        self.supply_first = SUPPLY_CAP - self.remaining_first

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch today's total supply, then build the forecast."""
        return cls(supply_now=await client.get_total_issuance(), now=datetime.now(UTC).replace(tzinfo=None))

    def _annual_at_step(self, step: int) -> float:
        return STEP_RATE * self.remaining_first * (1 - STEP_YEARS * STEP_RATE) ** step

    def _supply_and_annual(self, date: datetime) -> tuple[float, float]:
        if date < FIRST_STEP:
            return self.supply_first - OLD_ANNUAL * years(FIRST_STEP - date), OLD_ANNUAL
        step = step_index(date)
        annual = self._annual_at_step(step)
        remaining = annual / STEP_RATE
        return SUPPLY_CAP - remaining + annual * years(date - step_start(step)), annual

    def _labels(self) -> dict[datetime, str]:
        labels: dict[datetime, str] = {}
        for step in range(int(years(HORIZON) // STEP_YEARS) + 1):
            prefix = f'{OLD_ANNUAL / 1e6:.0f}M → ' if step == 0 else ''
            labels[step_start(step)] = f'{prefix}{self._annual_at_step(step) / 1e6:.1f}M DOT/yr'
        labels[self.now] = 'Today'
        return labels

    def get_emission_data(self) -> pl.DataFrame:
        labels = self._labels()
        start = FIRST_STEP - HISTORY
        first_month = (start.replace(day=1) + timedelta(days=32)).replace(day=1)  # next month start, same time of day
        months = pl.datetime_range(first_month, FIRST_STEP + HORIZON, '1mo', eager=True).to_list()

        rows: list[EmissionRow] = []
        for date in sorted(set(months) | set(labels)):
            supply, annual = self._supply_and_annual(date)
            rows.append({
                'date': date,
                'rate': annual / supply * 100,
                'annual': annual,
                'projected': date > self.now,
                'label': labels.get(date, ''),
            })
        return pl.DataFrame(rows)
