"""
Rekonstrukcja kompilacji mapy (compilation.reconstruct) na danych syntetycznych – bez GUI QGIS.

Uruchomienie (OSGeo4W):  python-qgis.bat tests/test_compilation.py
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
PKG = os.path.basename(PLUGIN_DIR)

cp = __import__(f"{PKG}.compilation", fromlist=["*"])


def _helmert(P, scale, rot_deg, t):
    a = math.radians(rot_deg)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]) * scale
    return P @ R.T + t


def test_helmert_stats_match_lstsq():
    rng = np.random.default_rng(0)
    s = rng.uniform(0, 1000, (30, 2))
    d = _helmert(s, 12.5, 3.0, [500.0, 900.0]) + rng.normal(0, 2.0, s.shape)
    sc, ro, rss = cp.helmert_fit(s, d)
    A = np.zeros((60, 4))
    A[0::2] = np.column_stack([s[:, 0], -s[:, 1], np.ones(30), np.zeros(30)])
    A[1::2] = np.column_stack([s[:, 1], s[:, 0], np.zeros(30), np.ones(30)])
    x, *_ = np.linalg.lstsq(A, d.reshape(-1), rcond=None)
    r = A @ x - d.reshape(-1)
    assert abs(sc - math.hypot(x[0], x[1])) < 1e-9 and abs(rss - r @ r) < 1e-6 * (r @ r)
    assert abs(ro - 3.0) < 0.05


def test_two_sources_recovered():
    """Lewa połowa mapy z jednego źródła, prawa z innego (skala +4 %, obrót 2°): dwa obszary."""
    rng = np.random.default_rng(1)
    s = rng.uniform(0, 4000, (120, 2))
    left = s[:, 0] < 2000
    d = np.where(left[:, None], _helmert(s, 10.0, 0.0, [0, 0]), _helmert(s, 10.4, 2.0, [-500.0, 300.0]))
    d = d + rng.normal(0, 8.0, d.shape)
    r = cp.reconstruct(s, d)
    assert r.n_regions == 2, (r.n_regions, [len(g.members) for g in r.regions])
    agree = max(np.mean((r.labels == 0) == left), np.mean((r.labels == 0) == ~left))
    assert agree > 0.95, agree
    scales = sorted(g.scale for g in r.regions)
    assert abs(scales[0] - 10.0) < 0.05 and abs(scales[1] - 10.4) < 0.05, scales
    assert r.delta_criterion > 0


def test_homogeneous_map_single_region():
    rng = np.random.default_rng(2)
    s = rng.uniform(0, 4000, (100, 2))
    d = _helmert(s, 10.0, 1.0, [0, 0]) + rng.normal(0, 8.0, s.shape)
    r = cp.reconstruct(s, d)
    assert r.n_regions == 1 and len(r.regions[0].members) >= 95, [len(g.members) for g in r.regions]
    assert abs(r.sigma - 8.0) < 3.0, r.sigma


def test_too_few_points():
    assert cp.reconstruct(np.zeros((5, 2)), np.zeros((5, 2))) is None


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
