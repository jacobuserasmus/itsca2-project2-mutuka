"""
eduvos_itsca2.plotting — small Matplotlib helpers for the Mutuka figures.

    import eduvos_itsca2 as ev
    ev.money_ticks(ax, "x")          # R100k / R0.9M tick labels, no overlap
"""
from __future__ import annotations


def money_ticks(ax, axis="x", currency="R", max_ticks=6):
    """Format a large-value money axis compactly so the labels stop overlapping.

    Turns 100000, 300000, … into ``R100k``, ``R300k`` (and ``R1.2M`` past a million) and
    thins the number of ticks. ``axis`` is ``"x"``, ``"y"`` or ``"both"``. Returns ``ax``.
    """
    import matplotlib.ticker as mticker

    def fmt(value, pos):
        sign = "-" if value < 0 else ""
        value = abs(value)
        if value >= 1e6:
            return f"{sign}{currency}{value / 1e6:.1f}M"
        if value >= 1e3:
            return f"{sign}{currency}{value / 1e3:.0f}k"
        return f"{sign}{currency}{value:.0f}"

    for a in (("x", "y") if axis == "both" else (axis,)):
        target = getattr(ax, f"{a}axis")
        target.set_major_formatter(mticker.FuncFormatter(fmt))
        target.set_major_locator(mticker.MaxNLocator(nbins=max_ticks))
    return ax


def rand(value, dash="-"):
    """Format a number as South African Rand with space thousands separators (e.g. 'R165 000').

    Non-numeric input is returned unchanged; NaN becomes ``dash``."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    if v != v:          # NaN
        return dash
    return "R" + f"{v:,.0f}".replace(",", " ")


ACRONYMS = {"Mpg": "MPG", "Mae": "MAE", "Rmse": "RMSE", "Mape": "MAPE", "R2": "R-squared",
             "Hp": "HP", "Id": "ID", "Pct": "%", "Citympg": "City MPG", "Highwaympg": "Highway MPG",
             "Carname": "CarName", "Lwh": "L x W x H"}


def pretty(df, money=()):
    """Return a display copy of a DataFrame with report-ready headings and Rand-formatted money.

    Money columns are formatted with :func:`rand` (e.g. 'R165 000'); every column name is
    Title-Cased with spaces ('median_price' -> 'Median Price'), with common acronyms restored.
    Use at display time so the captured table reads cleanly: ``display(ev.pretty(df, money=['price']))``.
    """
    out = df.copy()
    for c in money:
        if c in out.columns:
            out[c] = out[c].map(rand)

    def fix(name):
        words = str(name).replace("_", " ").split()
        return " ".join(ACRONYMS.get(w.title(), w.title()) for w in words)

    out.columns = [fix(c) for c in out.columns]
    return out


def confidence_ellipse(ax, x, y, n_std=2.0, facecolor="none", **kwargs):
    """Draw an ``n_std`` covariance ("estimation cloud") ellipse around a group of points.

    Fits a 2-D Gaussian to (x, y) and draws the ellipse at ``n_std`` standard deviations, so each
    cluster gets a soft cloud showing its spread and orientation. Needs >= 3 points; returns the
    patch (or None). Extra kwargs (edgecolor, alpha, lw, …) pass through to the ellipse.
    """
    import numpy as np
    from matplotlib.patches import Ellipse
    import matplotlib.transforms as transforms

    x = np.asarray(x, dtype=float); y = np.asarray(y, dtype=float)
    if len(x) < 3:
        return None
    cov = np.cov(x, y)
    pearson = cov[0, 1] / np.sqrt(cov[0, 0] * cov[1, 1])
    rx, ry = np.sqrt(1 + pearson), np.sqrt(1 - pearson)
    ell = Ellipse((0, 0), width=rx * 2, height=ry * 2, facecolor=facecolor, **kwargs)
    transf = (transforms.Affine2D()
              .rotate_deg(45)
              .scale(np.sqrt(cov[0, 0]) * n_std, np.sqrt(cov[1, 1]) * n_std)
              .translate(np.mean(x), np.mean(y)))
    ell.set_transform(transf + ax.transData)
    return ax.add_patch(ell)
