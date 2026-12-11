"""
Analiza kształtu siatki kartograficznej (graticule.analyze) na siatkach syntetycznych – bez GUI QGIS.

Uruchomienie (OSGeo4W):  python-qgis.bat tests/test_graticule.py
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
PKG = os.path.basename(PLUGIN_DIR)

gr = __import__(f"{PKG}.graticule", fromlist=["*"])
pj = __import__(f"{PKG}.projections", fromlist=["*"])


def _lines(key, params, lons, lats, scale=20000.0, rot=0.07, noise=0.6, seed=1, samples=12, labels=True,
           flip_y=True):
    """Linie siatki odwzorowania w „pikselach skanu”: skala, obrót, odbicie osi y (jak w skanie) i szum."""
    proj = pj.PROJECTIONS_BY_KEY[key]
    p = {k: math.radians(v) for k, v in params.items()}
    rng = np.random.default_rng(seed)
    c, s = math.cos(rot), math.sin(rot)

    def to_px(lon, lat):
        x, y = proj.func(np.radians(lon), np.radians(lat), p)
        x, y = np.broadcast_to(x, np.shape(lon)) * scale, np.broadcast_to(y, np.shape(lon)) * scale
        if flip_y:
            y = -y
        P = np.column_stack([c * x - s * y + 5000, s * x + c * y + 8000])
        return P + rng.normal(0, noise, P.shape)
    out = []
    for lat in lats:
        lon = np.linspace(lons[0], lons[-1], samples)
        out.append({"kind": "parallel", "value": lat if labels else None, "pts": to_px(lon, np.full(samples, lat))})
    for lon in lons:
        lat = np.linspace(lats[0], lats[-1], samples)
        out.append({"kind": "meridian", "value": lon if labels else None, "pts": to_px(np.full(samples, lon), lat)})
    return out


LONS = [10.0, 14.0, 18.0, 22.0, 26.0]
LATS = [46.0, 49.0, 52.0, 55.0]


def test_bonne_recognised_and_lat1_recovered():
    r = gr.analyze(_lines("bonne", {"lon0": 18.0, "lat1": 52.0}, LONS, LATS))
    assert r.cls == "bonne", (r.cls, r.parallels.layout, r.meridians.shape)
    assert abs(r.params["lat1"] - 52.0) < 0.5, r.params
    assert r.params.get("central_meridian") == 18.0, r.params


def test_conic_two_parallels_and_cone_constant():
    r = gr.analyze(_lines("eqdc", {"lon0": 18.0, "lat1": 47.0, "lat2": 55.0}, LONS, LATS))
    assert r.cls == "conic" and r.candidates[0] == "eqdc", r.cls
    n = (math.cos(math.radians(47)) - math.cos(math.radians(55))) / math.radians(8)
    assert abs(r.params["n"] - n) < 0.01, r.params
    assert abs(r.params["lat1"] - 47.0) < 1.0 and abs(r.params["lat2"] - 55.0) < 1.0, r.params
    assert r.params["apex_gap"] < 0.02


def test_lambert_unequal_spacing_detected():
    """Szeroki zasięg: nierówne odstępy równoleżników Lamberta wykluczają stożek równoodległościowy."""
    r = gr.analyze(_lines("lcc", {"lon0": 18.0, "lat1": 40.0, "lat2": 65.0}, LONS, [30.0, 40.0, 50.0, 60.0, 70.0]))
    assert r.cls == "conic" and r.params["equal_spacing"] is False and r.candidates == ["lcc", "albers"], r.params
    assert "lat1" not in r.params


def test_cylindrical_spacing_laws():
    r = gr.analyze(_lines("mercator", {"lon0": 0.0}, LONS, [40.0, 46.0, 52.0, 58.0, 64.0]))
    assert r.cls == "cylindrical" and r.params["spacing"] == "mercator" and r.candidates[0] == "mercator", r.params
    r = gr.analyze(_lines("equirect", {"lon0": 0.0, "lat1": 50.0}, LONS, [40.0, 46.0, 52.0, 58.0, 64.0]))
    assert r.params["spacing"] == "equidistant" and abs(r.params["lat1"] - 50.0) < 1.0, r.params


def test_trapezoidal_and_sinusoidal():
    r = gr.analyze(_lines("trapez", {"lon0": 18.0, "lat1": 46.0, "lat2": 55.0}, LONS, LATS))
    assert r.cls == "trapezoidal", (r.parallels.layout, r.meridians.layout)
    r = gr.analyze(_lines("sinusoidal", {"lon0": 18.0}, [-10.0, 10.0, 30.0, 50.0], [30.0, 45.0, 60.0]))
    assert r.cls == "pseudocylindrical", (r.parallels.shape, r.meridians.shape)


def test_polyconic_and_unlabelled_bonne():
    r = gr.analyze(_lines("poly", {"lon0": 18.0}, [0.0, 9.0, 18.0, 27.0, 36.0], [40.0, 50.0, 60.0]))
    assert r.cls == "polyconic", (r.parallels.layout, r.meridians.shape)
    r = gr.analyze(_lines("bonne", {"lon0": 18.0, "lat1": 52.0}, LONS, LATS, labels=False))
    assert r.cls == "bonne" and "lat1" not in r.params


def test_small_extent_looks_straight():
    """Mały arkusz Bonne'a: krzywizna poniżej błędu digitalizacji – siatka wygląda na walcową, z ostrzeżeniem."""
    r = gr.analyze(_lines("bonne", {"lon0": 18.0, "lat1": 52.0}, [17.9, 18.0, 18.1], [51.95, 52.0, 52.05],
                          scale=200000.0, noise=1.0))
    assert r.cls in ("cylindrical", "unknown") and any(k == "small_extent" for k, _ in r.notes), (r.cls, r.notes)


def test_one_family_only():
    r = gr.analyze([ln for ln in _lines("bonne", {"lon0": 18.0, "lat1": 52.0}, LONS, LATS) if ln["kind"] == "parallel"])
    assert r.cls == "unknown" and r.parallels.layout == "concentric"
    assert any(k == "one_family" for k, _ in r.notes)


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
