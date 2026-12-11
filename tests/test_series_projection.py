"""
Odwzorowanie wspólne dla serii arkuszy (projections.estimate_series_projections) oraz niepewność estymacji
(profil wiarygodności, bootstrap) – bez GUI QGIS.

Uruchomienie (OSGeo4W):  python-qgis.bat tests/test_series_projection.py
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
PKG = os.path.basename(PLUGIN_DIR)

bk = __import__(f"{PKG}.block", fromlist=["*"])
pj = __import__(f"{PKG}.projections", fromlist=["*"])

R = pj.EARTH_RADIUS_M


def _plane(key, params, ll):
    proj = pj.PROJECTIONS_BY_KEY[key]
    p = {k: math.radians(v) for k, v in params.items()}
    x, y = proj.func(np.radians(ll[:, 0]), np.radians(ll[:, 1]), p)
    return np.column_stack([np.broadcast_to(x, ll[:, 0].shape), np.broadcast_to(y, ll[:, 0].shape)]) * R


def _library_xy(ll):
    """„Układ biblioteki” – inny niż odwzorowanie mapy (Mercator przeskalowany do środka obszaru)."""
    lat_c = math.radians(51.0)
    lam, phi = np.radians(ll[:, 0]), np.radians(ll[:, 1])
    return np.column_stack([lam, np.log(np.tan(math.pi / 4 + phi / 2))]) * R * math.cos(lat_c)


def _series(key="cassini", params=None, rows=3, cols=4, n=260, noise_px=1.0, seed=3,
            lon=(14.0, 21.0), lat=(49.6, 52.4)):
    """Seria arkuszy wyciętych z jednej płaszczyzny odwzorowania; każdy arkusz zeskanowany z inną skalą, obrotem
    i przesunięciem. Zwraca (arkusze, λφ punktów po kolei, współrzędne biblioteki [m])."""
    params = params or {"lon0": 17.5}
    rng = np.random.default_rng(seed)
    ll = np.column_stack([rng.uniform(*lon, n * 3), rng.uniform(*lat, n * 3)])
    P = _plane(key, params, ll)
    corners_ll = np.array([[lon[0] + 0.4, lat[1] - 0.25], [lon[1] - 0.4, lat[0] + 0.25]])
    C = _plane(key, params, corners_ll)
    x0, y0 = C[0, 0], C[0, 1]
    W, H = (C[1, 0] - x0) / cols, (y0 - C[1, 1]) / rows
    px_per_m = 1.0 / 4.23
    sheets, sll, slib = [], [], []
    for r in range(rows):
        for c in range(cols):
            tl = np.array([x0 + c * W, y0 - r * H])
            frame_m = np.array([tl, tl + [W, 0], tl + [W, -H], tl + [0, -H]])
            inside = np.where((P[:, 0] >= tl[0]) & (P[:, 0] < tl[0] + W) & (P[:, 1] <= tl[1]) & (P[:, 1] > tl[1] - H))[0]
            inside = inside[:max(8, n // (rows * cols))]
            ang = math.radians(rng.uniform(-1.5, 1.5))
            s = px_per_m * rng.uniform(0.98, 1.02)
            Rm = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]]) * s
            off = rng.uniform(100, 300, 2)

            def scan(m, Rm=Rm, off=off, tl=tl):
                return (m - tl) @ Rm.T + off
            src = scan(P[inside]) + rng.normal(0, noise_px, (len(inside), 2))
            sheets.append(bk.BlockSheet(len(sheets), f"{r}-{c}", scan(frame_m).tolist(), src,
                                        _library_xy(ll[inside])))
            sll.append(ll[inside])
            slib.append(_library_xy(ll[inside]))
    return sheets, np.vstack(sll), np.vstack(slib)


def test_series_identifies_projection_single_sheet_does_not():
    sheets, ll, lib = _series()
    est = pj.estimate_series_projections(sheets, ll, ref_xy_m=lib, ref_label="biblioteka", mode="helmert",
                                         seam_weight=bk.slider_to_weight(90))
    ranking = [(c.key, round(c.delta_aicc, 1), round(c.sigma0_px, 1)) for c in est.candidates[:5]]
    assert est.unit == "m" and est.series and len(est.series["sheets"]) == 12
    assert est.best.key == "cassini", ranking
    assert est.conclusive, ranking
    assert abs(est.best.params_deg["lon0"] - 17.5) < 0.5, est.best.params_deg
    lo, hi, o_lo, o_hi = est.best.params_ci_deg["lon0"]
    assert lo < 17.5 < hi and not (o_lo or o_hi), est.best.params_ci_deg
    assert est.best.boot_share > 0.8, est.best.boot_share
    assert est.best.sigma0_px < 20.0                          # metry; szum 1 px ≈ 4 m
    assert len(est.best.sheet_rmse) == 12
    ref = next(c for c in est.candidates if c.is_reference)
    assert ref.delta_aicc > 10
    # pojedynczy arkusz z tej samej serii nie rozstrzyga
    s = sheets[5]
    i0 = sum(len(x.src) for x in sheets[:5])
    one = pj.estimate_projections(ll[i0:i0 + len(s.src)], s.src, mode="helmert")
    assert not one.conclusive


def test_series_hypothesis_and_bootstrap_ci():
    sheets, ll, lib = _series(seed=7)
    est = pj.estimate_series_projections(sheets, ll, ref_xy_m=lib, mode="helmert",
                                         seam_weight=bk.slider_to_weight(90))
    good = pj.add_hypothesis(est, "cassini", {"lon0": 17.5})
    bad = pj.add_hypothesis(est, "cassini", {"lon0": 12.0})
    assert good.unit == "m" and good.delta_aicc < 2, good.delta_aicc
    assert bad.delta_aicc > 10, bad.delta_aicc
    b = est.free_fit("cassini")
    lo, hi = b.boot_ci_deg["lon0"]
    assert lo < 17.5 < hi, b.boot_ci_deg


def test_profile_interval_matches_grid_scan():
    """Przedział z profilu = zakres λ₀, dla którego n·ln(RSS/RSS_min) ≤ χ²₁(0,95) przy optymalnym φ₁."""
    rng = np.random.default_rng(4)
    ll = np.column_stack([rng.uniform(14.5, 24.0, 40), rng.uniform(49.0, 54.8, 40)])
    P = _plane("bonne", {"lon0": 19.0, "lat1": 52.0}, ll) / R * 60000.0
    px = P + rng.normal(0, 1.5, P.shape)
    est = pj.estimate_projections(ll, px)
    b = est.free_fit("bonne")
    lo, hi, _a, _b = b.params_ci_deg["lon0"]
    f = pj._ProjectionFit(pj.PROJECTIONS_BY_KEY["bonne"], ll, pj._SheetProblem(px, "helmert"))

    def prof(v):
        return min(float(r @ r) for r in (f.residuals(np.array([v, l1])) for l1 in np.linspace(48, 56, 161)))
    for v, inside in ((lo + 0.1, True), (hi - 0.1, True), (lo - 0.3, False), (hi + 0.3, False)):
        stat = 80 * math.log(prof(v) / b.rss)
        assert (stat <= pj.CHI2_95 + 0.3) == inside, (v, stat, lo, hi)


def test_conic_two_parallels_recovered():
    """Stożek z dwoma równoleżnikami (wielostart + przeszukanie siatką): oba równoleżniki odtworzone."""
    rng = np.random.default_rng(12)
    ll = np.column_stack([rng.uniform(10, 40, 60), rng.uniform(42, 62, 60)])
    P = _plane("eqdc", {"lon0": 25.0, "lat1": 47.0, "lat2": 58.0}, np.column_stack([ll[:, 0], ll[:, 1]])) / R * 40000
    px = P + rng.normal(0, 1.0, P.shape)
    c = pj.fit_projection(pj.PROJECTIONS_BY_KEY["eqdc"], ll, px)
    l1, l2 = sorted((c.params_deg["lat1"], c.params_deg["lat2"]))
    assert abs(l1 - 47.0) < 1.0 and abs(l2 - 58.0) < 1.0, c.params_deg


def test_historical_centre_hypothesis():
    """Bonne ze środkiem we Wrocławiu: najlepsza hipoteza środka to Wrocław, lepsza od swobodnego dopasowania."""
    rng = np.random.default_rng(5)
    ll = np.column_stack([rng.uniform(12, 23, 80), rng.uniform(48.5, 54.5, 80)])
    wro = next(c for c in pj.HISTORICAL_CENTRES if c[0].startswith("Wrocław"))
    P = _plane("bonne", {"lon0": wro[1], "lat1": wro[2]}, ll) / R * 30000
    px = P + rng.normal(0, 1.0, P.shape)
    est = pj.estimate_projections(ll, px, mode="helmert", uncertainty=False)
    rows = pj.centre_hypotheses(est)
    top = rows[0]
    assert top["centre"] == wro[0] and top["key"] == "bonne", [(r["centre"], r["key"], r["delta"]) for r in rows[:4]]
    assert top["delta_free"] < 0 and top["delta"] < 2, top
    best, status = pj.centre_verdict(rows)
    assert status == "supported" and best["centre"] == wro[0], (status, best and best["centre"])
    kra = next(r for r in rows if r["key"] == "bonne" and r["centre"].startswith("Kraków"))
    assert kra["delta"] > 10, kra["delta"]


if __name__ == "__main__":
    import time
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            t = time.perf_counter()
            try:
                fn()
                print(f"OK    {name}  ({time.perf_counter() - t:.2f}s)")
            except Exception as e:  # noqa
                failed += 1
                import traceback
                print(f"FAIL  {name}: {e!r}")
                traceback.print_exc()
    sys.exit(1 if failed else 0)
