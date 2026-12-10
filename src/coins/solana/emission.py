import asyncio
import bisect
import math
from datetime import datetime, timedelta
from typing import Self

import polars as pl

from coins.solana.api import Client, EpochInfo, InflationGovernor

# Solana's inflation tapers by `taper` per "year" of slots, from `initial` down to
# `terminal`; all three come live from getInflationGovernor, so a governance change
# (e.g. SIMD-0411/0550 doubling the taper) shows up automatically once activated.
# The protocol's year assumes 400 ms slots; real slots are slower, so slot-years are
# mapped to dates using measured slot times.
SLOTS_PER_YEAR = 365.242199 * 24 * 3600 / 0.4
ANCHOR_SPACING = 40_000_000  # slots between sampled block times (~3-5 months)
EXTRA_YEARS_AFTER_TERMINAL = 1
YEAR = timedelta(days=365.25)


def taper_slot(rate: float, rate_now: float, taper: float, epoch_start_slot: int) -> int:
    """Slot at which the tapering inflation equals `rate` (earlier slots for higher rates)."""
    return int(epoch_start_slot + math.log(rate / rate_now) / math.log(1 - taper) * SLOTS_PER_YEAR)


def anchor_slots(start_slot: int, slot_now: int) -> list[int]:
    """Slots whose real block times are sampled to date the past (see EmissionForecast)."""
    return sorted(set(range(start_slot, slot_now, ANCHOR_SPACING)) | {slot_now})


class EmissionForecast:
    def __init__(
        self,
        governor: InflationGovernor,
        rate_now: float,
        epoch_info: EpochInfo,
        recent_slot_seconds: float,
        supply_now: float,
        block_times: dict[int, datetime],
    ) -> None:
        self.initial, self.taper, self.terminal = governor['initial'], governor['taper'], governor['terminal']
        self.rate_now = rate_now
        self.slot_now = epoch_info['absoluteSlot']
        self.epoch_start_slot = self.slot_now - epoch_info['slotIndex']
        self.slots_per_epoch = epoch_info['slotsInEpoch']
        self.recent_slot_seconds = recent_slot_seconds
        self.supply_now = supply_now

        # Slot where the taper started (rate == initial) and where it reaches terminal.
        self.start_slot = taper_slot(self.initial, rate_now, self.taper, self.epoch_start_slot)
        self.terminal_slot = taper_slot(self.terminal, rate_now, self.taper, self.epoch_start_slot)
        self.end_slot = self.terminal_slot + int(EXTRA_YEARS_AFTER_TERMINAL * SLOTS_PER_YEAR)

        # Slot times have changed a lot (≈0.44 s in 2021 → ≈0.21 s in late 2026), so past
        # slots are dated by interpolating real block times sampled along the chain
        # (`block_times`: slot → time), and future slots use the current measured pace.
        self.anchor_slots = sorted(block_times)
        self.anchor_times = [block_times[slot] for slot in self.anchor_slots]
        self.now = block_times[self.slot_now]

    @classmethod
    async def from_client(cls, client: Client) -> Self:
        """Fetch the inflation parameters, supply and sampled block times, then build the forecast."""
        governor, rate_now, epoch_info, recent_slot_seconds, supply_now = await asyncio.gather(
            client.get_inflation_governor(),
            client.get_inflation_rate(),
            client.get_epoch_info(),
            client.get_recent_slot_seconds(),
            client.get_total_supply(),
        )
        slot_now = epoch_info['absoluteSlot']
        epoch_start_slot = slot_now - epoch_info['slotIndex']
        slots = anchor_slots(taper_slot(governor['initial'], rate_now, governor['taper'], epoch_start_slot), slot_now)
        times = await client.get_block_times(slots)
        return cls(
            governor=governor,
            rate_now=rate_now,
            epoch_info=epoch_info,
            recent_slot_seconds=recent_slot_seconds,
            supply_now=supply_now,
            block_times=dict(zip(slots, times)),
        )

    def _rate_at(self, slot: int) -> float:
        # The rate is fixed for a whole epoch, so taper from the epoch's first slot.
        epochs = (slot - self.epoch_start_slot) // self.slots_per_epoch
        years = epochs * self.slots_per_epoch / SLOTS_PER_YEAR
        return min(self.initial, max(self.terminal, self.rate_now * (1 - self.taper) ** years))

    def _slot_to_date(self, slot: int) -> datetime:
        if slot >= self.slot_now:
            return self.now + timedelta(seconds=(slot - self.slot_now) * self.recent_slot_seconds)
        i = bisect.bisect_right(self.anchor_slots, slot) - 1
        (s0, t0), (s1, t1) = (self.anchor_slots[i], self.anchor_times[i]), (self.anchor_slots[i + 1], self.anchor_times[i + 1])
        return t0 + (t1 - t0) * ((slot - s0) / (s1 - s0))

    def _labels(self) -> dict[int, str]:
        return {
            self.start_slot: f'{self.initial:.0%} start (back-calculated)',
            self.slot_now: 'Today',
            self.terminal_slot: f'Terminal {self.terminal:.1%} reached',
        }

    def get_emission_data(self) -> pl.DataFrame:
        labels = self._labels()
        step = int(SLOTS_PER_YEAR / 12)
        slots = sorted(set(range(self.start_slot, self.end_slot, step)) | set(labels))
        dates = [self._slot_to_date(slot) for slot in slots]
        rates = [self._rate_at(slot) for slot in slots]

        # Supply is only known today; integrate the rate backwards/forwards from it
        # (ignores fee burns, which are small next to issuance).
        supply = [0.0] * len(slots)
        today = slots.index(self.slot_now)
        supply[today] = self.supply_now
        for i in range(today + 1, len(slots)):
            supply[i] = supply[i - 1] * (1 + rates[i - 1] * ((dates[i] - dates[i - 1]) / YEAR))
        for i in range(today - 1, -1, -1):
            supply[i] = supply[i + 1] / (1 + rates[i] * ((dates[i + 1] - dates[i]) / YEAR))

        return pl.DataFrame({
            'date': dates,
            'rate': [rate * 100 for rate in rates],
            'annual': [rate * total for rate, total in zip(rates, supply)],
            'projected': [slot > self.slot_now for slot in slots],
            'label': [labels.get(slot, '') for slot in slots],
        })
