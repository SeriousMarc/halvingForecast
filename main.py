import asyncio
import importlib
import sys
from pathlib import Path

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

# Streamlit Community Cloud installs only the dependencies from uv.lock, not this project, so src/ isn't
# importable there; locally `uv sync` installs it editable and this line is a no-op duplicate.
sys.path.insert(0, str(Path(__file__).parent / 'src'))

st.set_page_config(page_title='Crypto Halvings & Inflation', layout='wide')

# (tab label, package with a dashboard.py exposing `async get_figure()`, data source shown while loading)
COINS = [
    ('Bitcoin', 'bitcoin', 'mempool.space'),
    ('Chia (XCH)', 'chia', 'Spacescan'),  # first load of the day ~1-2 min: rate-limited free API
    ('Bittensor (TAO)', 'bittensor', 'the Bittensor archive node'),
    ('Polkadot (DOT)', 'polkadot', 'Polkadot Asset Hub'),
    ('Kaspa (KAS)', 'kaspa', 'api.kaspa.org'),
    ('Solana (SOL)', 'solana', 'Solana mainnet RPC'),
]


async def render(tab: DeltaGenerator, label: str, package: str, source: str) -> None:
    # Streamlit keeps the active container in a ContextVar, so each task draws into its own tab.
    with tab:
        try:
            with st.spinner(f'Loading {label} data from {source}…'):
                fig = await importlib.import_module(f'coins.{package}.dashboard').get_figure()
        except Exception as error:  # one coin's API being down shouldn't break the other tabs
            st.error(f'Could not load {label} data: {error}')
            return
        st.plotly_chart(fig, width='stretch', key=package)


async def main() -> None:
    tabs = st.tabs([coin[0] for coin in COINS])
    # All coins load concurrently; each tab fills in as soon as its own data is ready.
    async with asyncio.TaskGroup() as group:
        for tab, coin in zip(tabs, COINS):
            group.create_task(render(tab, *coin))


asyncio.run(main())
