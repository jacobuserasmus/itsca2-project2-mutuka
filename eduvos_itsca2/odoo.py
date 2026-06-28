"""
eduvos_itsca2.odoo — push analysis outputs into Odoo (Mutuka dashboard).

Uses Odoo's External API over XML-RPC (stdlib `xmlrpc.client`, nothing to install).
Runs in **dry_run** mode by default: every call records the payload it *would* send and
returns a summary, so the whole pipeline is usable offline until the live instance exists.
Flip `dry_run=False` once you have a reachable Odoo + credentials (see
`Project 2 - Templates/Odoo-Dashboard-Specification.md`).

    odoo = ev.Odoo(url, db, user, api_key, dry_run=True)
    odoo.load_vehicles(df_clean)        # L1
    odoo.push_segments(df_seg)          # L2
    odoo.push_predictions(df_pred)      # L3
    odoo.push_metrics({...})            # L3
    odoo.push_model_params({...})       # L4
    odoo.create_scenario(horsepower=120, body_style="sedan")  # L4 -> estimate/band/flag
"""
from __future__ import annotations
import xmlrpc.client

# CSV column -> mutuka.vehicle technical field (only mapped/present columns are sent)
VEHICLE_MAP = {
    "car_ID": "car_id", "CarName": "name", "make": "make",
    "fueltype": "fuel_type", "aspiration": "aspiration", "carbody": "body_style",
    "drivewheel": "drive_wheel", "enginelocation": "engine_location",
    "wheelbase": "wheelbase", "carlength": "car_length", "carwidth": "car_width",
    "carheight": "car_height", "curbweight": "curb_weight", "enginesize": "engine_size",
    "horsepower": "horsepower", "citympg": "city_mpg", "highwaympg": "highway_mpg",
    "price": "price", "quality_flag": "quality_flag", "quality_note": "quality_note",
}


class Odoo:
    def __init__(self, url=None, db=None, username=None, api_key=None,
                 dry_run=True, vehicle_model="mutuka.vehicle"):
        self.url, self.db, self.username, self.api_key = url, db, username, api_key
        self.dry_run = dry_run
        self.vehicle_model = vehicle_model
        self.log = []            # payloads recorded in dry_run
        self._uid = None
        self._models = None
        self._params = {}        # linear what-if coefficients (push_model_params)

    # -- connection ---------------------------------------------------------- #
    def connect(self):
        if self.dry_run:
            return True
        if not all([self.url, self.db, self.username, self.api_key]):
            raise ValueError("Odoo(url, db, username, api_key) required for live mode")
        common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self._uid = common.authenticate(self.db, self.username, self.api_key, {})
        if not self._uid:
            raise PermissionError("Odoo authentication failed — check db/user/api_key")
        self._models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
        return True

    def _exec(self, model, method, *args, **kw):
        if self.dry_run:
            self.log.append({"model": model, "method": method, "args": args, "kwargs": kw})
            return None
        if self._models is None:
            self.connect()
        return self._models.execute_kw(self.db, self._uid, self.api_key, model, method, list(args), kw)

    # -- L1: vehicles -------------------------------------------------------- #
    def load_vehicles(self, df, key="car_ID"):
        """Upsert vehicle rows (keyed by car_id). Returns count."""
        cols = [c for c in df.columns if c in VEHICLE_MAP]
        n = 0
        for _, row in df.iterrows():
            vals = {VEHICLE_MAP[c]: _clean(row[c]) for c in cols}
            cid = vals.get("car_id")
            if self.dry_run:
                self.log.append({"model": self.vehicle_model, "method": "upsert", "vals": vals})
            else:
                found = self._exec(self.vehicle_model, "search", [["car_id", "=", cid]])
                if found:
                    self._exec(self.vehicle_model, "write", found, vals)
                else:
                    self._exec(self.vehicle_model, "create", vals)
            n += 1
        return {"loaded": n, "model": self.vehicle_model, "dry_run": self.dry_run}

    # -- L2: segments / bands ------------------------------------------------ #
    def push_segments(self, df, key="car_ID",
                      fields=("segment", "price_band", "decision_category")):
        return self._update_by_key(df, key, fields, label="segments")

    # -- L3: predictions ----------------------------------------------------- #
    def push_predictions(self, df, key="car_ID",
                         fields=("predicted_price", "abs_error", "pct_error",
                                 "within_band", "model_name", "confidence")):
        return self._update_by_key(df, key, fields, label="predictions")

    def push_metrics(self, metrics: dict, model="mutuka.metric"):
        """One record per KPI: {'MAE': 2800, 'RMSE': 4100, 'R2': 0.89, 'pct_within': 0.74}."""
        for k, v in metrics.items():
            self._exec(model, "create", {"name": str(k), "value": float(v)})
        return {"metrics": dict(metrics), "model": model, "dry_run": self.dry_run}

    # -- L4: what-if --------------------------------------------------------- #
    def push_model_params(self, params: dict):
        """Linear what-if: {'intercept': .., 'coef': {feature: weight, ...}, 'scale': {...}}."""
        self._params = dict(params)
        self._exec("mutuka.model_param", "create",
                   {"name": params.get("model_name", "linear"),
                    "payload": _json(params)})
        return {"stored": list(params.get("coef", {}).keys()), "dry_run": self.dry_run}

    def create_scenario(self, **specs):
        """Compute a live valuation from the stored linear params (offline-capable)."""
        est = self._score(specs)
        band = _band(est)
        flag = _review_flag(specs, est, self._params)
        result = {"estimate": est, "price_band": band, "review_flag": flag, "inputs": specs}
        self._exec("mutuka.scenario", "create",
                   {k: v for k, v in {**specs, "estimate": est,
                                      "price_band": band, "review_flag": flag}.items()})
        return result

    # -- helpers ------------------------------------------------------------- #
    def _update_by_key(self, df, key, fields, label):
        flds = [f for f in fields if f in df.columns]
        n = 0
        for _, row in df.iterrows():
            cid = _clean(row[key])
            vals = {f: _clean(row[f]) for f in flds}
            if self.dry_run:
                self.log.append({"model": self.vehicle_model, "method": "update",
                                 "car_id": cid, "vals": vals})
            else:
                found = self._exec(self.vehicle_model, "search", [["car_id", "=", cid]])
                if found:
                    self._exec(self.vehicle_model, "write", found, vals)
            n += 1
        return {label: n, "fields": flds, "dry_run": self.dry_run}

    def _score(self, specs):
        p = self._params
        if not p or "coef" not in p:
            return None
        scale = p.get("scale", {})
        total = float(p.get("intercept", 0.0))
        for feat, w in p["coef"].items():
            x = float(specs.get(feat, 0) or 0)
            if feat in scale:                      # (mean, std) standardisation
                mean, std = scale[feat]
                x = (x - mean) / std if std else 0.0
            total += w * x
        return round(total, 2)


def _clean(v):
    try:
        import pandas as pd
        if pd.isna(v):
            return False
    except Exception:
        pass
    if hasattr(v, "item"):       # numpy scalar -> python
        v = v.item()
    return v

def _json(o):
    import json
    return json.dumps(o)

def _band(est):
    if est is None:
        return False
    if est < 150000:  return "budget"
    if est < 300000:  return "mid"
    if est < 500000:  return "high"
    return "premium"

def _review_flag(specs, est, params):
    """Q4.3 rules: out-of-range / rare / high-value -> manual or inspect."""
    if est is None:
        return "manual-review"
    rng = (params or {}).get("train_range", {})
    for feat, (lo, hi) in rng.items():
        x = specs.get(feat)
        if x is not None and (x < lo or x > hi):
            return "manual-review"        # outside the training data range
    if est >= 500000:
        return "inspect"                  # high-value -> physical inspection
    return "auto-estimate"
