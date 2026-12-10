from datetime import datetime
from typing import cast

import plotly.graph_objects as go
import polars as pl


def build_figure(halving_data: pl.DataFrame, title: str, y: str = 'block', y_title: str = 'Block Height') -> go.Figure:
    """Plot halvings over time; expects a `date` column and the `y` column."""
    fig = go.Figure()
    # polars can't type a column's values statically; `y` is numeric by contract.
    y_max = cast(float, halving_data[y].max())

    # Add line trace
    fig.add_trace(go.Scatter(
        x=halving_data['date'],
        y=halving_data[y],
        mode='lines',
        name=y_title,
    ))

    # Add markers for each date
    fig.add_trace(go.Scatter(
        x=halving_data['date'],
        y=halving_data[y],
        mode='markers',
        name='Halving Date',
        marker=dict(color='red', size=8),
    ))

    # Add vertical dotted lines for each date
    for date in halving_data['date']:
        # Add shape for line
        fig.add_shape(
            type='line',
            x0=date,
            y0=0,
            x1=date,
            y1=y_max,
            line=dict(color='red', width=1, dash='dot'),
        )

        # Add annotation for date
        fig.add_annotation(
            x=date,
            y=-0.1 * y_max,
            text=date.strftime('%b %d, %Y'),
            showarrow=False,
        )

    # Set layout
    fig.update_layout(title=title, xaxis_title='', yaxis_title=y_title)
    fig.update_xaxes(showticklabels=False)

    return fig


# Label layout for build_inflation_figure; widths are estimates since the real
# plot width depends on the browser.
CHAR_WIDTH = 6.5  # px per character at font size 11
ASSUMED_PLOT_WIDTH = 650  # px; conservative so labels stay apart on narrow screens too
LABEL_GAP = 8  # px between labels in the same row
ROW_HEIGHT = 0.11  # paper fraction between label rows


def build_inflation_figure(data: pl.DataFrame, title: str, unit: str, line_shape: str = 'hv') -> go.Figure:
    """Plot annual inflation over time for coins with an emission schedule.

    Expects columns: `date`, `rate` (annual inflation, %), `annual` (coins
    issued per year), `projected` (bool) and `label` (text for rows marking an
    adjustment; empty otherwise).
    """
    fig = go.Figure()
    hover = '%{x|%b %d, %Y}<br>%{y:.2f}% / yr<br>%{customdata:,.0f} ' + unit + ' / yr<extra></extra>'

    actual = data.filter(~pl.col('projected'))
    # Start the projected line at the last actual point so the two connect.
    projected = pl.concat([actual.tail(1), data.filter(pl.col('projected'))])

    for part, name, dash in ((actual, 'Actual', 'solid'), (projected, 'Projected', 'dash')):
        fig.add_trace(go.Scatter(
            x=part['date'],
            y=part['rate'],
            customdata=part['annual'],
            mode='lines',
            name=name,
            line=dict(color='#1f77b4', dash=dash, shape=line_shape),
            hovertemplate=hover,
        ))

    # Empty labels come back from the CSV cache as nulls.
    labelled = data.filter(pl.col('label').fill_null('') != '')
    is_today = pl.col('label').str.starts_with('Today')
    events, today = labelled.filter(~is_today).sort('date'), labelled.filter(is_today)

    # Markers carry the full detail in their hover; on-chart text stays short.
    fig.add_trace(go.Scatter(
        x=events['date'],
        y=events['rate'],
        customdata=events.select('annual', 'label').rows(),
        mode='markers',
        name='Adjustment',
        marker=dict(color='red', size=8),
        hovertemplate='<b>%{customdata[1]}</b><br>' + hover.replace('customdata', 'customdata[0]'),
    ))

    # Adjustment labels sit above the plot. Each goes in the first row where it
    # doesn't collide with the previous label (widths estimated from text length).
    x_min, x_max = cast(datetime, data['date'].min()), cast(datetime, data['date'].max())
    row_right_edges: list[float] = []
    for event in events.iter_rows(named=True):
        text = f"{event['label']}<br>{event['date']:%b %Y} · {event['rate']:.2f}%"
        half_width = max(len(line) for line in text.split('<br>')) * CHAR_WIDTH / 2
        center = (event['date'] - x_min) / (x_max - x_min) * ASSUMED_PLOT_WIDTH
        row = next((i for i, right in enumerate(row_right_edges) if center - half_width > right + LABEL_GAP), None)
        if row is None:
            row = len(row_right_edges)
            row_right_edges.append(0)
        row_right_edges[row] = center + half_width

        fig.add_vline(x=event['date'], line=dict(color='red', width=1, dash='dot'))
        fig.add_annotation(
            x=event['date'], xref='x',
            y=1 + 0.02 + row * ROW_HEIGHT, yref='paper', yanchor='bottom',
            text=text, showarrow=False, font=dict(size=11),
        )

    # "Today" is a separate grey line labelled along the bottom, so it never
    # competes with adjustment labels.
    for now in today.iter_rows(named=True):
        fig.add_vline(x=now['date'], line=dict(color='grey', width=1, dash='dash'))
        fig.add_annotation(
            x=now['date'], xref='x', y=0, yref='paper', yanchor='bottom',
            text=f"{now['label']} · {now['rate']:.2f}%", showarrow=False,
            font=dict(size=11, color='grey'), bgcolor='rgba(255,255,255,0.8)', xanchor='left',
        )

    rows = max(len(row_right_edges), 1)
    fig.update_layout(
        title=dict(text=title, y=0.98, yanchor='top'),
        xaxis_title='',
        yaxis_title='Annual Inflation (%)',
        margin=dict(t=70 + rows * 40),
        legend=dict(orientation='h', yanchor='top', y=-0.08, x=0),
    )
    fig.update_yaxes(rangemode='tozero')

    return fig
