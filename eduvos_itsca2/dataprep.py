"""
eduvos_itsca2.dataprep — data-preparation helpers for the Mutuka vehicle dataset.

Spec-similarity imputation used in the Q1.2 data-quality work: where a categorical
field is missing, infer it from the most similar vehicles (by normalised numeric +
categorical specifications) but only commit the value when the nearest neighbours
agree strongly and are genuinely close.

    from eduvos_itsca2.dataprep import spec_scale, infer_from_similar_specs, grouped_mode_fill

    scale = spec_scale(df, spec_numeric)
    value = infer_from_similar_specs(df, row_index, "make", spec_numeric, spec_category, scale)

The numeric / categorical feature lists and the field-handling decisions stay in the
notebook (they are analytical choices); this module holds the reusable mechanics.
"""
from __future__ import annotations
import numpy as np
import pandas as pd


def spec_scale(frame, numeric_cols):
    """Robust per-feature scale (IQR, falling back to std, never zero) for distances."""
    scale = frame[numeric_cols].quantile(0.75) - frame[numeric_cols].quantile(0.25)
    return scale.replace(0, np.nan).fillna(frame[numeric_cols].std()).replace(0, 1)


def spec_distance(candidates, row, numeric_cols, category_cols, scale, decimals=1):
    """Mean specification distance from ``row`` to every candidate row.

    Numeric columns contribute the scaled absolute difference (each divided by its
    robust ``scale`` so engine size and bore ratio carry comparable weight, and
    optionally rounded to ``decimals`` first so sub-precision wobble counts as noise);
    categorical columns contribute a 0/1 mismatch rate. The numeric and categorical
    parts are averaged so neither side dominates by sheer column count. Returns a
    float Series indexed like ``candidates``. The two callers (single-field inference
    and the leave-one-out price check) differ only in which columns they pass, so the
    distance maths lives here once.
    """
    parts, distance = 0, None
    if numeric_cols:
        cand = candidates[numeric_cols].apply(pd.to_numeric, errors="coerce")
        row_num = pd.to_numeric(row[numeric_cols], errors="coerce")
        if decimals is not None:
            cand, row_num = cand.round(decimals), row_num.round(decimals)
        distance = (cand - row_num).abs().div(scale[numeric_cols], axis=1).mean(axis=1).astype(float)
        parts += 1
    if category_cols:
        mismatch = (candidates[category_cols] != row[category_cols]).mean(axis=1).astype(float)
        distance = mismatch if distance is None else distance + mismatch
        parts += 1
    return (distance / max(parts, 1)).astype(float)


def infer_from_similar_specs(frame, row_index, target_col, numeric_cols, category_cols, scale,
                             k=5, max_distance=0.45, min_agreement=0.60, decimals=1):
    """Infer ``target_col`` for one row from its k most spec-similar complete rows.

    Numeric features are compared as scaled absolute differences; categorical features
    as a mismatch rate. The two parts are averaged into a distance. The value is only
    returned when the nearest neighbours agree at least ``min_agreement`` of the time and
    the closest neighbour is within ``max_distance``; otherwise ``np.nan`` (leave it to a
    later, coarser fill).

    ``decimals`` rounds the numeric specifications before the distance is computed, so that
    measurement precision below that level is treated as noise (the dimension columns are
    already in inches at 1 decimal; this mainly coarsens the ratio fields). Pass
    ``decimals=None`` to compare at full precision.
    """
    row = frame.loc[row_index]
    candidates = frame[frame[target_col].notna()].drop(index=row_index, errors='ignore')
    numeric_available = [c for c in numeric_cols if pd.notna(row.get(c))]
    categorical_available = [c for c in category_cols if pd.notna(row.get(c))]
    if candidates.empty or (not numeric_available and not categorical_available):
        return np.nan

    # rank the complete rows by how closely their specs match this row's known fields
    nearest = spec_distance(candidates, row, numeric_available, categorical_available,
                             scale, decimals).nsmallest(min(k, len(candidates)))
    values = candidates.loc[nearest.index, target_col]
    counts = values.value_counts(dropna=True)
    if counts.empty:
        return np.nan
    agreement = counts.iloc[0] / len(values)
    if agreement >= min_agreement and float(nearest.iloc[0]) <= max_distance:
        return counts.index[0]
    return np.nan


def grouped_mode_fill(frame, group_col, value_col):
    """Fill ``value_col`` with the per-group mode (``np.nan`` where a group has none)."""
    return frame.groupby(group_col)[value_col].transform(
        lambda s: s.mode(dropna=True).iloc[0] if not s.mode(dropna=True).empty else np.nan
    )


# --------------------------------------------------------------------------- #
#  make + model reference database  (Q1.2 lookup-based recovery)
# --------------------------------------------------------------------------- #
# Manufacturer spelling in CarName is inconsistent (e.g. "maxda", "toyouta", "porcshce",
# "vokswagen", "vw"). Instead of hard-coding every correction, we canonicalise the make
# *fuzzily*: rare spellings are snapped to the most similar frequent make. Abbreviations that
# are not spelling-similar to the full name (e.g. "vw" -> "volkswagen") cannot be matched by
# similarity, so the few of those are supplied explicitly as aliases.
DEFAULT_MAKE_ALIASES = {"vw": "volkswagen"}


def normalize_makes(make, min_anchor_count=3, cutoff=0.8, aliases=None):
    """Canonicalise manufacturer names with fuzzy string matching (stdlib ``difflib``).

    Why fuzzy rather than a fixed lookup table: it self-corrects typos we did not anticipate,
    and it is transparent about *why* a spelling was changed (similarity to a known make).

    Method:
      * a make that occurs at least ``min_anchor_count`` times is treated as correct (an
        "anchor" — a real, frequent manufacturer);
      * every other spelling is snapped to the most similar anchor when the similarity ratio
        is at least ``cutoff`` (so "maxda"->"mazda", "toyouta"->"toyota", "vokswagen"->
        "volkswagen"); a genuinely distinct rare make (e.g. "mercury", "renault") has no
        close anchor and is therefore left unchanged;
      * ``aliases`` is applied first, for abbreviations similarity cannot catch
        (default ``{"vw": "volkswagen"}``).

    Returns ``(normalised_make_series, mapping_dict)`` so the corrections can be inspected.
    """
    import difflib
    aliases = DEFAULT_MAKE_ALIASES if aliases is None else aliases
    s = make.astype("string").str.lower().str.strip().replace(aliases)
    counts = s.value_counts()
    anchors = counts[counts >= min_anchor_count].index.tolist()
    mapping = {}
    for name in counts.index:
        if name in anchors:
            mapping[name] = name                            # frequent spelling = assumed correct
        else:
            match = difflib.get_close_matches(name, anchors, n=1, cutoff=cutoff)
            mapping[name] = match[0] if match else name     # snap to nearest anchor, else keep
    return s.map(mapping), mapping


def make_model_keys(frame, name_col="CarName", make_fixes=None):
    """Split ``CarName`` into (make, model) Series.

    The make is the first token, canonicalised by :func:`normalize_makes` (fuzzy matching plus
    the abbreviation aliases passed via ``make_fixes``); the model is the remainder of the name.
    Rows with no ``CarName`` yield <NA> for both.
    """
    base = frame[name_col].astype("string").str.lower().str.strip()
    make = normalize_makes(base.str.split().str[0], aliases=make_fixes)[0]
    model = base.str.split(n=1).str[1]
    return make, model


def build_make_model_db(frame, attribute_cols, name_col="CarName",
                        make_fixes=None, variant_cols=None):
    """Build a make+model reference table of canonical attribute values.

    Rows are grouped by (make, model). Within a model, each distinct combination of the
    available ``variant_cols`` is treated as a separate variant and numbered 1..n (most
    common first). Each variant's attributes are consolidated — median for numeric columns,
    mode for categorical — so the database is a clean per-variant specification sheet that
    missing rows can simply be looked up against. Returns a tidy DataFrame with columns
    ``make, model, variant, n_sources, <attribute_cols...>``.
    """
    variant_cols = list(variant_cols or [])
    make, model = make_model_keys(frame, name_col, make_fixes)
    work = frame.copy()
    work["make_key"], work["model_key"] = make, model
    work = work[work["make_key"].notna() & work["model_key"].notna()]

    records = []
    for (mk, md), grp in work.groupby(["make_key", "model_key"]):
        if variant_cols:
            sig = grp[variant_cols].astype("string").fillna("?").agg("|".join, axis=1)
        else:
            sig = pd.Series(["all"] * len(grp), index=grp.index)
        for variant_no, signature in enumerate(sig.value_counts().index, start=1):
            sub = grp[sig == signature]
            rec = {"make": mk, "model": md, "variant": variant_no,
                   "signature": signature, "n_sources": len(sub)}
            for col in attribute_cols:
                vals = sub[col].dropna()
                if vals.empty:
                    rec[col] = np.nan
                elif pd.api.types.is_numeric_dtype(sub[col]):
                    rec[col] = vals.median()
                else:
                    rec[col] = vals.mode().iloc[0]
            records.append(rec)
    return pd.DataFrame(records)


def nearest_recovery_error(frame, target="price", id_cols=("car_ID",),
                           name_col="CarName", max_distance=None, decimals=1):
    """Estimate price risk from nearest-neighbour recovery.

    Uses complete rows as a validation set. For each complete row, the function hides its
    target price and estimates that price from the most similar *other* row using the same
    scaled numeric and categorical distance idea as the recovery logic. The resulting error
    is a proxy for the risk of choosing the wrong neighbour when filling missing values.

    Returns ``(summary, detail)`` where ``summary`` is a compact report table and
    ``detail`` contains one row per validation vehicle.
    """
    id_cols = list(id_cols)
    predictor_cols = [c for c in frame.columns if c not in id_cols + [target, name_col]]
    validation_mask = frame[predictor_cols + [target]].notna().all(axis=1)
    work = frame.loc[validation_mask].copy()
    numeric_cols = [c for c in predictor_cols if pd.api.types.is_numeric_dtype(work[c])]
    category_cols = [c for c in predictor_cols if c not in numeric_cols]
    scale = spec_scale(work, numeric_cols)

    rows = []
    for idx, row in work.iterrows():
        candidates = work.drop(index=idx)
        if candidates.empty:
            continue

        # hide this row's price and find its single nearest neighbour on specs alone
        nearest = spec_distance(candidates, row, numeric_cols, category_cols,
                                 scale, decimals).nsmallest(1)
        if nearest.empty:
            continue
        if max_distance is not None and float(nearest.iloc[0]) > max_distance:
            continue
        nearest_idx = nearest.index[0]
        actual = float(row[target])
        predicted = float(candidates.at[nearest_idx, target])
        abs_error = abs(predicted - actual)
        rows.append({
            "actual_price": actual,
            "nearest_price": predicted,
            "abs_error": abs_error,
            "abs_pct_error": abs_error / actual,
            "within_10_pct": abs_error <= 0.10 * actual,
            "nearest_distance": float(nearest.iloc[0]),
        })

    detail = pd.DataFrame(rows)
    if detail.empty:
        summary = pd.DataFrame({
            "metric": ["Complete rows tested", "Rows with nearest-neighbour estimate"],
            "value": [len(work), 0],
        })
        return summary, detail

    summary = pd.DataFrame({
        "metric": [
            "Complete rows tested",
            "Rows with nearest-neighbour estimate",
            "Mean absolute error",
            "Median absolute error",
            "Mean absolute percentage error",
            "Median absolute percentage error",
            "90th percentile absolute percentage error",
            "Predictions within 10%",
            "Predictions within 20%",
        ],
        "value": [
            len(work),
            len(detail),
            "R" + f"{detail['abs_error'].mean():,.0f}".replace(",", " "),
            "R" + f"{detail['abs_error'].median():,.0f}".replace(",", " "),
            f"{detail['abs_pct_error'].mean() * 100:.1f}%",
            f"{detail['abs_pct_error'].median() * 100:.1f}%",
            f"{detail['abs_pct_error'].quantile(0.90) * 100:.1f}%",
            f"{detail['within_10_pct'].mean() * 100:.1f}%",
            f"{(detail['abs_pct_error'] <= 0.20).mean() * 100:.1f}%",
        ],
    })
    return summary, detail


# --------------------------------------------------------------------------- #
#  one-call cleaner (run before Q2/Q3 analysis)
# --------------------------------------------------------------------------- #
DEFAULT_VARIANT_COLS = ["fueltype", "aspiration", "carbody", "doornumber", "cylindernumber"]


def assign_variant(frame, db, name_col="CarName", make_fixes=None, variant_cols=None):
    """Tag each row with its (make, model, variant) number from the database.

    A row's variant is the database variant whose signature matches the row's
    ``variant_cols`` values; rows whose signature isn't in the database fall back to the
    model's most common variant (1)."""
    variant_cols = list(variant_cols or DEFAULT_VARIANT_COLS)
    make, model = make_model_keys(frame, name_col, make_fixes)
    sig = frame[variant_cols].astype("string").fillna("?").agg("|".join, axis=1)
    key = pd.DataFrame({"make": make, "model": model, "signature": sig.to_numpy()},
                       index=frame.index)
    lut = db[["make", "model", "signature", "variant"]].drop_duplicates()
    merged = key.reset_index().merge(lut, on=["make", "model", "signature"], how="left").set_index("index")
    return merged["variant"].reindex(frame.index).fillna(1).astype(int).to_numpy()


DEFAULT_SPEC_NUMERIC = [
    "wheelbase", "carlength", "carwidth", "carheight", "curbweight",
    "enginesize", "boreratio", "stroke", "compressionratio",
    "horsepower", "peakrpm", "citympg", "highwaympg",
]
DEFAULT_SPEC_CATEGORY = [
    "aspiration", "drivewheel", "enginelocation", "enginetype",
    "cylindernumber", "fuelsystem",
]
DEFAULT_GROUPING_COLS = ["make", "fueltype", "doornumber", "carbody"]


def clean_vehicles(frame, target="price", id_col="car_ID", name_fix=None,
                   spec_numeric=None, spec_category=None, grouping_cols=None,
                   carname_match=None, variant_cols=None, return_report=False):
    """Clean the data AND build the make+model+variant catalogue, in one call.

    Cleaning reproduces the validated Q1.2 pipeline exactly: derive ``make`` from ``CarName``
    (spelling fixed); infer a missing ``CarName`` from a single very-close specification match
    and flag it; fill fuel/door/body from the now-known model; infer any remaining grouping
    fields from similar specs; drop rows whose required grouping fields are still unresolved;
    then fill remaining specification gaps hierarchically (model group -> make -> overall).

    The cleaned rows are then rolled up into a **make+model+variant** table (one consolidated
    record per variant, median price included) — handy later for price comparison. Each cleaned
    row is tagged with ``make`` / ``model`` / ``variant`` (plus ``carname_inferred`` and
    ``model_group``).

        df, mmv_db = ev.clean_vehicles(raw)                                       # Q2/Q3
        df, mmv_db, cleaning_summary, quality_audit = ev.clean_vehicles(raw, return_report=True)  # Q1.2
    """
    name_fix = DEFAULT_MAKE_ALIASES if name_fix is None else name_fix   # fuzzy + abbreviation aliases
    spec_numeric = DEFAULT_SPEC_NUMERIC if spec_numeric is None else spec_numeric
    spec_category = DEFAULT_SPEC_CATEGORY if spec_category is None else spec_category
    grouping_cols = DEFAULT_GROUPING_COLS if grouping_cols is None else grouping_cols
    variant_cols = DEFAULT_VARIANT_COLS if variant_cols is None else variant_cols
    carname_match = (dict(k=1, max_distance=0.15, min_agreement=1.00, decimals=None)
                     if carname_match is None else carname_match)
    raw = frame

    df = raw.copy()
    df["make"] = normalize_makes(df["CarName"].str.lower().str.split().str[0], aliases=name_fix)[0]
    df["carname_inferred"] = False
    scale = spec_scale(df, spec_numeric)

    similarity_fills = {}
    carname_before = int(df["CarName"].isna().sum())
    for row_index in df[df["CarName"].isna()].index:
        inferred_name = infer_from_similar_specs(
            df, row_index, "CarName", spec_numeric, spec_category, scale, **carname_match)
        if pd.notna(inferred_name):
            df.loc[row_index, "CarName"] = inferred_name
            df.loc[row_index, "carname_inferred"] = True
    similarity_fills["CarName"] = carname_before - int(df["CarName"].isna().sum())
    df["make"] = normalize_makes(df["CarName"].str.lower().str.split().str[0], aliases=name_fix)[0].fillna(df["make"])

    # once an exact CarName is known, take that model's existing categories first
    for col in ["fueltype", "doornumber", "carbody"]:
        model_lookup = df.groupby("CarName")[col].agg(
            lambda s: s.dropna().mode().iloc[0] if not s.dropna().mode().empty else np.nan)
        mask = df[col].isna() & df["CarName"].notna()
        df.loc[mask, col] = df.loc[mask, "CarName"].map(model_lookup)

    # infer any remaining grouping fields from similar specs
    for col in grouping_cols:
        for row_index in df[df[col].isna()].index:
            inferred_value = infer_from_similar_specs(df, row_index, col, spec_numeric, spec_category, scale)
            if pd.notna(inferred_value):
                df.loc[row_index, col] = inferred_value

    rows_discarded_grouping = int(df[grouping_cols].isna().any(axis=1).sum())
    df = df.dropna(subset=grouping_cols).copy()
    df["model_group"] = df["CarName"].fillna("inferred_" + df["make"] + "_spec_group")

    # fill remaining specification gaps: model group -> make -> overall
    fill_cols = [c for c in df.columns if c not in [target, id_col, "model_group", "carname_inferred"]]
    for col in fill_cols:
        if not df[col].isna().any():
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            df[col] = df[col].fillna(df.groupby("model_group")[col].transform("median"))
            df[col] = df[col].fillna(df.groupby("make")[col].transform("median"))
            df[col] = df[col].fillna(df[col].median())
        else:
            df[col] = df[col].fillna(grouped_mode_fill(df, "model_group", col))
            df[col] = df[col].fillna(grouped_mode_fill(df, "make", col))
            df[col] = df[col].fillna(df[col].mode(dropna=True).iloc[0])

    # derive the model from CarName; any row whose model cannot be derived (no recoverable
    # CarName) is removed — every retained vehicle must map to a make+model+variant.
    model = make_model_keys(df, "CarName", name_fix)[1]
    df["model"] = model.to_numpy()
    rows_discarded_no_model = int(df["model"].isna().sum())
    df = df[df["model"].notna()].copy()
    rows_discarded = rows_discarded_grouping + rows_discarded_no_model

    # --- data-quality stats on the cleaned frame (computed BEFORE catalogue columns are
    #     added, so model/variant never count as predictors) ---
    raw_predictors = raw.drop(columns=[target, id_col], errors="ignore")
    clean_predictors = df.drop(columns=[target, id_col, "model"], errors="ignore")
    raw_incomplete_rows = int(raw_predictors.isna().any(axis=1).sum())
    raw_empty_cells = int(raw_predictors.isna().sum().sum())
    clean_incomplete_rows = int(clean_predictors.isna().any(axis=1).sum())
    clean_empty_cells = int(clean_predictors.isna().sum().sum())
    rows_incomplete_and_retained = int(raw_predictors.loc[df.index].isna().any(axis=1).sum())
    rows_recovered_reliably = rows_incomplete_and_retained - clean_incomplete_rows

    # --- roll the cleaned rows up into the make+model+variant catalogue (median price
    #     included for later price comparison) and tag each row with its variant ---
    catalogue_cols = [c for c in raw.columns if c not in [id_col, "CarName"]]   # keeps price
    mmv_db = build_make_model_db(df, catalogue_cols, name_col="CarName",
                                 make_fixes=name_fix, variant_cols=variant_cols)
    df["variant"] = assign_variant(df, mmv_db, name_col="CarName",
                                   make_fixes=name_fix, variant_cols=variant_cols)
    # recover the few missing identifiers by interpolation (the last remaining gap)
    if id_col in df.columns:
        df[id_col] = df[id_col].interpolate(limit_direction="both").round().astype("Int64")

    if not return_report:
        return df, mmv_db

    cleaning_summary = pd.DataFrame([
        ['Total rows available', len(raw), len(df), f'{len(df) - len(raw):+}', 'Rows with unresolved grouping fields or no derivable model were removed'],
        ['Incomplete predictor rows', raw_incomplete_rows, clean_incomplete_rows, f'{clean_incomplete_rows - raw_incomplete_rows:+}', 'Predictors exclude price and car_ID'],
        ['Empty predictor cells', raw_empty_cells, clean_empty_cells, f'{clean_empty_cells - raw_empty_cells:+}', 'All retained predictor gaps were filled'],
        ['Rows recovered for analysis', 0, rows_recovered_reliably, f'{rows_recovered_reliably:+}', 'Previously incomplete rows saved through reliable inference/imputation'],
        ['Missing exact CarName cells', int(raw['CarName'].isna().sum()), int(df['CarName'].isna().sum()), f"{int(df['CarName'].isna().sum()) - int(raw['CarName'].isna().sum()):+}", f"{similarity_fills['CarName']} inferred from close specification matches; unresolved rows removed"],
        ['Missing fuel/door/body cells', int(raw[['fueltype', 'doornumber', 'carbody']].isna().sum().sum()), int(df[['fueltype', 'doornumber', 'carbody']].isna().sum().sum()), f"{int(df[['fueltype', 'doornumber', 'carbody']].isna().sum().sum()) - int(raw[['fueltype', 'doornumber', 'carbody']].isna().sum().sum()):+}", 'Filled from inferred/existing model or similar specs; unresolved rows removed'],
        ['Rows discarded', 0, rows_discarded, f'{rows_discarded:+}', 'Rows with unresolved grouping fields or no derivable model'],
        ['Missing target prices', int(raw['price'].isna().sum()), int(df['price'].isna().sum()), '+0', 'Target was complete before and after cleanup']
    ], columns=['quality_measure', 'raw_data_before_cleanup', 'analysis_data_after_cleanup', 'improvement', 'meaning'])

    missing = raw.isna().sum().sort_values(ascending=False)
    missing_pct = (missing / len(raw) * 100).round(1)
    quality_audit = pd.DataFrame({
        'missing_n': missing, 'missing_pct': missing_pct, 'dtype': raw.dtypes.astype(str)
    }).query('missing_n > 0')

    return df, mmv_db, cleaning_summary, quality_audit
