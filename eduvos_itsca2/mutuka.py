"""
eduvos_itsca2.mutuka — the MutukaProject "data" class.

One object that runs the shared pipeline ONCE and holds the results, so every question reuses
the same cleaned data, catalogue, economic segments, price bands and use-case segments instead
of recomputing them (which is what caused the Q2/Q3 duplication). Utility functions stay in the
library (``dataprep``, ``plotting``, ``weave`` …); this class is the stateful glue that stores
what is computed once and shared across the questions.

    import eduvos_itsca2 as ev
    proj = ev.MutukaProject(raw)        # one call: clean + catalogue + segments + bands + use case
    df   = proj.df                      # cleaned, with make/model/variant, segment, price_band, use_case
    proj.catalogue                      # make+model+variant table (median price per variant)
    proj.band_edges                     # e.g. [165000, 265000, 520000]
    proj.to_band(prices)               # map any price(s) -> economy/mid-range/upper/premium
    X_tr, X_te, y_tr, y_te = proj.features()   # model-ready matrix for Q3 (target = price)

Everything is deterministic (fixed ``random_state``), so each notebook builds an identical
project from ``raw`` — no cross-notebook state needed.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import dataprep as D

# economic-segmentation inputs (Q2.1) and the price-ordered band names
ECONOMIC_FEATURES = ["price", "horsepower", "enginesize", "vehicle_size", "citympg"]
SEGMENT_NAMES = ["economy", "mid-range", "upper", "premium"]

# Q3 model feature lists (Q3.1): continuous specs + one-hot categoricals (make/model excluded)
MODEL_NUMERIC = ["symboling", "wheelbase", "carlength", "carwidth", "carheight", "curbweight",
                 "enginesize", "boreratio", "stroke", "compressionratio", "horsepower",
                 "peakrpm", "citympg", "highwaympg"]
MODEL_CATEGORICAL = ["fueltype", "aspiration", "doornumber", "carbody", "drivewheel",
                     "enginelocation", "enginetype", "cylindernumber", "fuelsystem"]


class MutukaProject:
    """Clean the data and derive the shared segments/bands once; expose them to every question."""

    def __init__(self, raw, k_economic=4):
        from sklearn.preprocessing import StandardScaler
        from sklearn.cluster import KMeans
        from sklearn.decomposition import PCA
        from sklearn.metrics import silhouette_score

        self.raw = raw
        self.segment_names = list(SEGMENT_NAMES)
        self.model_numeric = list(MODEL_NUMERIC)
        self.model_categorical = list(MODEL_CATEGORICAL)

        # --- 1. clean + catalogue + Q1.2 audit (ev.clean_vehicles) -------------------------
        df, catalogue, cleaning_summary, quality_audit = D.clean_vehicles(raw, return_report=True)
        # dimensions are in inches -> bounding-box volume in cubic feet (divide by 12^3 = 1728)
        df["vehicle_size"] = df["carlength"] * df["carwidth"] * df["carheight"] / 1728
        self.catalogue = catalogue
        self.cleaning_summary = cleaning_summary
        self.quality_audit = quality_audit

        # --- 2. economic segmentation: StandardScaler + KMeans on the value dimensions ------
        X = StandardScaler().fit_transform(df[ECONOMIC_FEATURES])
        ks = list(range(2, 9))
        inertia, silhouette = [], []
        for k in ks:
            km = KMeans(n_clusters=k, random_state=42, n_init=10).fit(X)
            inertia.append(km.inertia_)
            silhouette.append(round(silhouette_score(X, km.labels_), 3))
        labels = KMeans(n_clusters=k_economic, random_state=42, n_init=10).fit_predict(X)
        # name the clusters by median price (cheapest -> economy, dearest -> premium)
        order = list(pd.DataFrame({"l": labels, "p": df["price"].values})
                     .groupby("l")["p"].median().sort_values().index)
        df["segment"] = pd.Categorical([SEGMENT_NAMES[order.index(l)] for l in labels],
                                       categories=SEGMENT_NAMES, ordered=True)
        pca = PCA(n_components=2, random_state=42).fit(X)
        self.economic = {"features": ECONOMIC_FEATURES, "X": X, "ks": ks, "inertia": inertia,
                         "silhouette": silhouette, "pca_coords": pca.transform(X),
                         "pca_var": pca.explained_variance_ratio_}

        # --- 3. price bands: the line between adjacent segments = midpoint of their medians --
        seg_median = df.groupby("segment", observed=True)["price"].median().reindex(SEGMENT_NAMES)
        self.band_edges = [round(((seg_median.iloc[i] + seg_median.iloc[i + 1]) / 2) / 5000) * 5000
                           for i in range(len(SEGMENT_NAMES) - 1)]
        df["price_band"] = self.to_band(df["price"])

        # --- 4. use-case segmentation: interpretable rules on body / drivetrain cues --------
        df["use_case"] = self.classify_use_case(df)
        df["doors_n"] = df["doornumber"].map({"two": 2, "four": 4})
        cue = StandardScaler().fit_transform(df[["vehicle_size", "horsepower", "citympg", "doors_n"]])
        self.usecase = {
            "cross_tab": pd.crosstab(df["use_case"], df["segment"]),
            "silhouette": silhouette_score(cue, df["use_case"]),
            "named_share": float((df["use_case"] != "other").mean()),
        }

        self.df = df

        # --- handy pre-built profile tables (Q2.1 / Q2.3) ----------------------------------
        self.segment_profile = (df.groupby("segment", observed=True)
                                .agg(vehicles=("price", "size"), median_price=("price", "median"),
                                     median_horsepower=("horsepower", "median"),
                                     median_enginesize=("enginesize", "median"),
                                     median_vehicle_size=("vehicle_size", "median"),
                                     median_citympg=("citympg", "median"))
                                .round(1).reset_index())
        self.usecase_profile = (df.groupby("use_case")
                                .agg(vehicles=("price", "size"), median_size=("vehicle_size", "median"),
                                     median_hp=("horsepower", "median"), median_citympg=("citympg", "median"),
                                     median_price=("price", "median"))
                                .round(0).reset_index())

    # -- price -> band -------------------------------------------------------------------- #
    def to_band(self, prices):
        """Map a price (or Series of prices) to its economic band using the derived lines."""
        return pd.cut(prices, bins=[0] + self.band_edges + [np.inf],
                      labels=SEGMENT_NAMES, include_lowest=True)

    # -- use-case rules (Q2.1) ------------------------------------------------------------ #
    def classify_use_case(self, df):
        hp_top_quartile = df["horsepower"].quantile(0.75)
        size_median = df["vehicle_size"].median()
        mpg_median = df["citympg"].median()

        def rule(r):
            performance = (r["doornumber"] == "two") and (
                r["carbody"] in ("convertible", "hardtop") or r["horsepower"] >= hp_top_quartile)
            family = (r["doornumber"] == "four") and (r["carbody"] in ("sedan", "wagon")) and (
                r["vehicle_size"] >= size_median)
            commuter = (r["carbody"] == "hatchback") or (
                r["vehicle_size"] < size_median and r["citympg"] >= mpg_median)
            if performance:
                return "performance"
            if family:
                return "family"
            if commuter:
                return "commuter"
            return "other"

        return df.apply(rule, axis=1)

    # -- model feature matrix (Q3.1) ------------------------------------------------------ #
    def features(self, test_size=0.25, random_state=42, split=True):
        """Build the regression feature matrix (scaled numerics handled per-model in Q3.2;
        here numerics are passed through and categoricals one-hot encoded). Returns a
        ``(X_train, X_test, y_train, y_test)`` split by default, or ``(X, y)`` if ``split=False``."""
        from sklearn.model_selection import train_test_split
        X = pd.get_dummies(self.df[MODEL_NUMERIC + MODEL_CATEGORICAL],
                           columns=MODEL_CATEGORICAL, drop_first=True)
        y = self.df["price"]
        if not split:
            return X, y
        return train_test_split(X, y, test_size=test_size, random_state=random_state)

    def __repr__(self):
        return (f"MutukaProject(rows={len(self.df)}, segments={self.segment_names}, "
                f"band_edges={self.band_edges})")
