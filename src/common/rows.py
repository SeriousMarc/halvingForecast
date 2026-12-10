"""Row shapes of the DataFrames the forecasts return (one TypedDict per chart type)."""
from datetime import datetime
from typing import TypedDict


class EmissionRow(TypedDict):
    """One point of an inflation chart (`build_inflation_figure`)."""
    date: datetime
    rate: float  # annual inflation, %
    annual: float  # coins issued per year
    projected: bool
    label: str  # non-empty marks an adjustment or the "Today" row
