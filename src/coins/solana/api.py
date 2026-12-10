import asyncio
from datetime import UTC, datetime
from typing import ClassVar, TypedDict

from common.http import ApiClient, RpcError

LAMPORTS = 1e9  # 1 SOL = 1e9 lamports
SKIPPED_SLOT = -32009  # 'Slot ... was skipped, or missing in long-term storage'
SLOT_SEARCH = 50  # skipped slots have no block time; try the next few
CONCURRENT_BLOCK_TIMES = 4  # getBlockTime is rate limited per method


class InflationGovernor(TypedDict):
    """getInflationGovernor result: annual rates as fractions."""
    initial: float
    terminal: float
    taper: float  # yearly reduction of the rate
    foundation: float
    foundationTerm: float


class EpochInfo(TypedDict):
    """The fields of getEpochInfo that we use."""
    absoluteSlot: int
    slotIndex: int  # slot within the current epoch
    slotsInEpoch: int


class Client(ApiClient):
    # The public endpoint rate limits per method (HTTP 429); ApiClient retries with backoff.
    BASE_URL: ClassVar[str] = 'https://api.mainnet-beta.solana.com'
    TIMEOUT: ClassVar[float] = 20

    def __init__(self) -> None:
        super().__init__()
        self._block_time_slots = asyncio.Semaphore(CONCURRENT_BLOCK_TIMES)

    async def get_inflation_governor(self) -> InflationGovernor:
        return await self._rpc('getInflationGovernor')

    async def get_inflation_rate(self) -> float:
        """Current total annual inflation rate (fraction)."""
        return (await self._rpc('getInflationRate'))['total']

    async def get_epoch_info(self) -> EpochInfo:
        return await self._rpc('getEpochInfo')

    async def get_recent_slot_seconds(self, samples: int = 60) -> float:
        """Average seconds per slot over the last `samples` performance samples (~1 min each)."""
        data = await self._rpc('getRecentPerformanceSamples', samples)
        return sum(s['samplePeriodSecs'] for s in data) / sum(s['numSlots'] for s in data)

    async def get_total_supply(self) -> float:
        """Current total SOL supply."""
        return (await self._rpc('getSupply', {'excludeNonCirculatingAccountsList': True}))['value']['total'] / LAMPORTS

    async def get_block_time(self, slot: int) -> datetime:
        """Naive UTC time of `slot`, or of the next produced slot if it was skipped."""
        async with self._block_time_slots:
            for candidate in range(slot, slot + SLOT_SEARCH):
                try:
                    timestamp = await self._rpc('getBlockTime', candidate)
                except RpcError as error:
                    if error.code == SKIPPED_SLOT:
                        continue
                    raise
                if timestamp:
                    return datetime.fromtimestamp(timestamp, UTC).replace(tzinfo=None)
        raise LookupError(f'No block time near slot {slot}')

    async def get_block_times(self, slots: list[int]) -> list[datetime]:
        return list(await asyncio.gather(*(self.get_block_time(slot) for slot in slots)))
