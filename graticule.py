"""
Analiza kształtu siatki kartograficznej narysowanej na mapie (bez punktów GCP).

Użytkownik digitalizuje na skanie kilka południków i równoleżników (polilinie w pikselach skanu, opcjonalnie
z wartością w stopniach). Kształt linii rozstrzyga o rodzinie odwzorowania – metoda klasyczna (Bayer 2008/2014,
Kočandrlová): równoleżniki proste i równoległe → walcowe, koncentryczne łuki → stożkowe albo Bonne'a,
łuki niekoncentryczne → wielostożkowe lub poprzeczne/ukośne; południki proste zbieżne → stożkowe / trapezowe,
zakrzywione → pseudostożkowe i pseudowalcowe. Z promieni łuków i odstępów równoleżników wynika równoleżnik
styczności, ze zbieżności południków – stała stożka.

Testy kształtu są statystyczne: błąd digitalizacji σ² szacowany łącznie z dopasowań okręgów (z dolnym
ograniczeniem sigma_floor px), modele zagnieżdżone porównywane testem χ² na poziomie 0,999.
Równoległość i współbieżność prostych nie zmieniają się przy przekształceniu afinicznym (skurcz papieru),
łuki okręgów – w przybliżeniu (anizotropia papieru rzędu 0,5 %).
"""

import math
from dataclasses import dataclass, field

import numpy as np

Z_999 = 3.0902                                    # kwantyl rozkładu normalnego 0,999
SIGMA_FLOOR = 1.0                                 # [px] – dokładność digitalizacji przyjmowana co najmniej


def chi2_quantile(df, z=Z_999):
    """Kwantyl χ² (przybliżenie Wilsona–Hilfertyego; wystarczające dla testu)."""
    if df <= 0:
        return float("inf")
    a = 2.0 / (9.0 * df)
    return df * (1.0 - a + z * math.sqrt(a)) ** 3


# ---------------------------------------------------------------------------
#  Dopasowania pojedynczych linii
# ---------------------------------------------------------------------------
def fit_line(P):
    """Prosta ortogonalna: (punkt, kierunek jednostkowy, normalna, rss)."""
    P = np.asarray(P, float)
    c = P.mean(axis=0)
    _u, _s, vt = np.linalg.svd(P - c, full_matrices=False)
    d = vt[0]
    nrm = np.array([-d[1], d[0]])
    r = (P - c) @ nrm
    return c, d, nrm, float(r @ r)


def fit_circle(P, iters=20):
    """Okrąg geometryczny (start algebraiczny Kåsy, Gauss–Newton): (środek, promień, rss)."""
    P = np.asarray(P, float)
    m = P.mean(axis=0)
    s = max(float(np.abs(P - m).max()), 1e-9)
    Q = (P - m) / s
    A = np.column_stack([Q[:, 0], Q[:, 1], np.ones(len(Q))])
    b = -(Q ** 2).sum(axis=1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = np.array([-sol[0] / 2.0, -sol[1] / 2.0])
    r2 = c @ c - sol[2]
    if not np.isfinite(r2) or r2 <= 0 or math.sqrt(r2) > 1e6:
        return None
    r = math.sqrt(r2)
    for _ in range(iters):
        d = Q - c
        dist = np.hypot(d[:, 0], d[:, 1])
        if np.any(dist < 1e-12):
            break
        res = dist - r
        J = np.column_stack([-d[:, 0] / dist, -d[:, 1] / dist, -np.ones(len(Q))])
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        c, r = c + step[:2], r + step[2]
        if np.abs(step).max() < 1e-12:
            break
    d = Q - c
    res = np.hypot(d[:, 0], d[:, 1]) - r
    if not np.isfinite(r) or r <= 0 or r > 1e6:
        return None
    return c * s + m, float(r * s), float(res @ res) * s * s


@dataclass
class LineFit:
    kind: str                     # "meridian" | "parallel"
    value: float                  # wartość [deg] albo nan
    pts: np.ndarray
    rss_line: float = float("nan")
    rss_circle: float = float("nan")
    centre: np.ndarray = None
    radius: float = float("nan")
    sagitta: float = float("nan")  # maks. odchyłka od cięciwy [px]
    curved: bool = False
    testable: bool = False
    delta: float = float("nan")    # (rss prosta − rss okrąg) / σ²
    direction: np.ndarray = None
    point: np.ndarray = None


def _fit_lines(lines):
    out = []
    for ln in lines:
        P = np.asarray(ln["pts"], float).reshape(-1, 2)
        if len(P) < 2:
            continue
        v = ln.get("value")
        f = LineFit(ln["kind"], float(v) if v is not None and np.isfinite(v) else float("nan"), P)
        f.point, f.direction, _n, f.rss_line = fit_line(P)
        f.sagitta = float(np.abs((P - f.point) @ _n).max())
        if len(P) >= 4:
            circ = fit_circle(P)
            if circ is not None:
                f.centre, f.radius, f.rss_circle = circ
                # prosta to granica okręgu (r → ∞): zdegenerowane dopasowanie nie może być gorsze od prostej
                f.rss_circle = min(f.rss_circle, f.rss_line)
                f.testable = True
        out.append(f)
    return out


def _sigma2(fits, sigma_floor):
    num = sum(f.rss_circle for f in fits if f.testable)
    den = sum(len(f.pts) - 3 for f in fits if f.testable)
    s2 = num / den if den > 0 else 0.0
    return max(s2, sigma_floor ** 2)


# ---------------------------------------------------------------------------
#  Modele łączne rodzin linii
# ---------------------------------------------------------------------------
def _common_direction_rss(fits):
    """Proste o wspólnym kierunku (równoległe): minimalny rss; kierunek z łącznej macierzy kowariancji."""
    C = sum(((f.pts - f.pts.mean(axis=0)).T @ (f.pts - f.pts.mean(axis=0))) for f in fits)
    w, V = np.linalg.eigh(C)
    return float(w[0]), V[:, 1]


def _concurrent_rss(fits, iters=200):
    """Proste przechodzące przez wspólny punkt (wierzchołek): naprzemiennie wierzchołek i kierunki."""
    # start: punkt najbliższy wszystkim prostym swobodnym
    M, rhs = np.zeros((2, 2)), np.zeros(2)
    for f in fits:
        n = np.array([-f.direction[1], f.direction[0]])
        M += np.outer(n, n)
        rhs += np.outer(n, n) @ f.point
    try:
        apex = np.linalg.solve(M, rhs)
    except np.linalg.LinAlgError:
        return float("inf"), None, None
    dirs = [f.direction for f in fits]
    prev = float("inf")
    for _ in range(iters):
        rss = 0.0
        new_dirs = []
        for f in fits:
            D = f.pts - apex
            _w, V = np.linalg.eigh(D.T @ D)
            new_dirs.append(V[:, 1])
            rss += float(_w[0])
        dirs = new_dirs
        M, rhs = np.zeros((2, 2)), np.zeros(2)
        for f, d in zip(fits, dirs):
            n = np.array([-d[1], d[0]])
            nn = np.outer(n, n)
            M += nn * len(f.pts)
            rhs += nn @ f.pts.sum(axis=0)
        try:
            apex = np.linalg.solve(M, rhs)
        except np.linalg.LinAlgError:
            break
        if abs(prev - rss) <= 1e-12 * max(prev, 1.0):
            break
        prev = rss
    rss = sum(float(((f.pts - apex) @ np.array([-d[1], d[0]])) @ ((f.pts - apex) @ np.array([-d[1], d[0]])))
              for f, d in zip(fits, dirs))
    return rss, apex, dirs


def _concentric_rss(fits, iters=50):
    """Okręgi o wspólnym środku: Gauss–Newton po (środek, promienie)."""
    c = np.mean([f.centre for f in fits], axis=0)
    radii = np.array([f.radius for f in fits])
    P = np.vstack([f.pts for f in fits])
    idx = np.concatenate([np.full(len(f.pts), i) for i, f in enumerate(fits)])
    m = len(fits)
    for _ in range(iters):
        d = P - c
        dist = np.hypot(d[:, 0], d[:, 1])
        res = dist - radii[idx]
        J = np.zeros((len(P), 2 + m))
        J[:, 0], J[:, 1] = -d[:, 0] / dist, -d[:, 1] / dist
        J[np.arange(len(P)), 2 + idx] = -1.0
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        c, radii = c + step[:2], radii + step[2:]
        if np.abs(step).max() < 1e-9 * max(1.0, float(np.abs(radii).max())):
            break
    d = P - c
    res = np.hypot(d[:, 0], d[:, 1]) - radii[idx]
    return float(res @ res), c, radii


@dataclass
class Family:
    kind: str
    n_lines: int = 0
    shape: str = ""            # "straight" | "arcs" | "" (brak linii)
    layout: str = ""           # straight: "parallel" | "concurrent" | "irregular" | "single";
                               # arcs: "concentric" | "nonconcentric" | "single"
    curved_lines: int = 0
    testable_lines: int = 0
    delta: float = float("nan")      # statystyka testu układu
    threshold: float = float("nan")
    apex: np.ndarray = None          # wierzchołek prostych zbieżnych
    centre: np.ndarray = None        # wspólny środek łuków
    radii: np.ndarray = None
    straight_values: list = field(default_factory=list)   # wartości linii prostych wśród zakrzywionych


def _family(fits, kind, s2):
    fam = Family(kind)
    fl = [f for f in fits if f.kind == kind]
    fam.n_lines = len(fl)
    if not fl:
        return fam, fl
    for f in fl:
        if f.testable:
            f.delta = (f.rss_line - f.rss_circle) / s2
            f.curved = f.delta > chi2_quantile(1)
    fam.testable_lines = sum(f.testable for f in fl)
    fam.curved_lines = sum(f.curved for f in fl)
    fam.shape = "arcs" if fam.testable_lines and fam.curved_lines * 2 >= fam.testable_lines else "straight"
    fam.straight_values = [f.value for f in fl if f.testable and not f.curved and np.isfinite(f.value)]
    if len(fl) < 2:
        fam.layout = "single"
        return fam, fl
    if fam.shape == "straight":
        _straight_layout(fam, fl, s2)
    else:
        _arc_layout(fam, fl, s2)
    return fam, fl


def _straight_layout(fam, fl, s2):
    m = len(fl)
    free = sum(f.rss_line for f in fl)
    rss_par, _d = _common_direction_rss(fl)
    fam.delta = (rss_par - free) / s2
    fam.threshold = chi2_quantile(m - 1)
    if fam.delta <= fam.threshold:
        fam.layout = "parallel"
        return
    if m < 3:
        fam.layout = "concurrent"            # dwie nierównoległe proste zawsze się przecinają
        _rss, fam.apex, _dirs = _concurrent_rss(fl)
        return
    rss_con, apex, _dirs = _concurrent_rss(fl)
    d_con = (rss_con - free) / s2
    if d_con <= chi2_quantile(m - 2):
        fam.layout, fam.apex = "concurrent", apex
        fam.delta, fam.threshold = d_con, chi2_quantile(m - 2)
    else:
        fam.layout = "irregular"


def _arc_layout(fam, fl, s2):
    arcs = [f for f in fl if f.testable]
    if len(arcs) < 2:
        fam.layout = "single"
        if arcs:
            fam.centre, fam.radii = arcs[0].centre, np.array([arcs[0].radius])
        return
    free = sum(f.rss_circle for f in arcs)
    rss_c, centre, radii = _concentric_rss(arcs)
    fam.delta = (rss_c - free) / s2
    fam.threshold = chi2_quantile(2 * (len(arcs) - 1))
    fam.centre, fam.radii = centre, radii
    fam.layout = "concentric" if fam.delta <= fam.threshold else "nonconcentric"


# ---------------------------------------------------------------------------
#  Klasyfikacja i parametry
# ---------------------------------------------------------------------------
CLASSES = {
    # (równoleżniki, południki) → (klasa, kandydaci – klucze projections.PROJECTIONS)
    ("straight/parallel", "straight/parallel"): ("cylindrical", ["plate", "equirect", "mercator"]),
    ("straight/parallel", "straight/concurrent"): ("trapezoidal", ["trapez"]),
    ("straight/parallel", "arcs"): ("pseudocylindrical", ["sinusoidal"]),
    ("arcs/concentric", "straight/concurrent"): ("conic", ["eqdc", "lcc", "albers"]),
    ("arcs/concentric", "arcs"): ("bonne", ["bonne"]),
    ("arcs/nonconcentric", "arcs"): ("polyconic", ["poly", "cassini", "tmerc", "stere", "aeqd", "laea"]),
}


def _key(fam):
    if fam.shape == "arcs":
        return "arcs" if fam.kind == "meridian" else f"arcs/{fam.layout}"
    return f"straight/{fam.layout}"


@dataclass
class GraticuleResult:
    lines: list
    sigma: float
    parallels: Family
    meridians: Family
    cls: str = "unknown"              # cylindrical / trapezoidal / pseudocylindrical / conic / bonne / polyconic
    candidates: list = field(default_factory=list)
    params: dict = field(default_factory=dict)    # lat1, lat2 [deg], n (stała stożka), spacing (model odstępów)
    notes: list = field(default_factory=list)     # kody uwag: (kod, {parametry})
    lat_range: tuple = None
    lon_range: tuple = None


def _solve_monotone(f, target, lo, hi, iters=80):
    """x z f(x) = target dla f monotonicznej na [lo, hi] (bisekcja); None – poza zakresem."""
    flo, fhi = f(lo) - target, f(hi) - target
    if not (np.isfinite(flo) and np.isfinite(fhi)) or flo * fhi > 0:
        return None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        fm = f(mid) - target
        if flo * fm <= 0:
            hi = mid
        else:
            lo, flo = mid, fm
    return 0.5 * (lo + hi)


def _radius_law(par_fits, fam, sigma):
    """Promienie łuków koncentrycznych względem szerokości: ρ = s·(G − φ) (równe odstępy równoleżników).
    Zwraca (s [px/rad], G [rad], równe odstępy: True/False/None, maks. odchyłka [px])."""
    arcs = [f for f in par_fits if f.testable]
    rows = [(math.radians(f.value), r, len(f.pts)) for f, r in zip(arcs, fam.radii) if np.isfinite(f.value)]
    if len(rows) < 2:
        return None
    phi = np.array([r[0] for r in rows])
    rho = np.array([r[1] for r in rows])
    npts = np.array([r[2] for r in rows], float)
    A = np.column_stack([np.ones_like(phi), phi])
    (a, b), *_ = np.linalg.lstsq(A, rho, rcond=None)
    if abs(b) < 1e-12:
        return None
    s = -b
    equal, dev = None, float("nan")
    if len(rows) >= 3:
        r = rho - A @ np.array([a, b])
        dev = float(np.abs(r).max())
        stat = float((r ** 2 * npts).sum()) / sigma ** 2        # promień łuku z n punktów: wariancja ≈ σ²/n
        equal = stat <= chi2_quantile(len(rows) - 2)
    return float(s), float(a / s), equal, dev


def _cone_constant(mer_fits, apex):
    """Stała stożka n z kątów prostych południków wokół wierzchołka: θ = n·λ + c."""
    pts = [(math.radians(f.value), f.pts.mean(axis=0) - apex) for f in mer_fits if np.isfinite(f.value)]
    if len(pts) < 2:
        return None
    lam = np.array([p[0] for p in pts])
    th = np.unwrap(np.array([math.atan2(v[0], -v[1]) for _l, v in pts]))
    A = np.column_stack([lam, np.ones_like(lam)])
    (n, _c), *_ = np.linalg.lstsq(A, th, rcond=None)
    return abs(float(n))


def _conic_params(res, par_fits, mer_fits):
    p = res.params
    law = _radius_law(par_fits, res.parallels, res.sigma) if res.parallels.layout == "concentric" else None
    south, Gs = False, None
    if law is not None:
        s, G, equal, dev = law
        south = s < 0
        Gs = -G if south else G
        p["apex_lat"] = math.degrees(G)
        if equal is not None:
            p["equal_spacing"], p["spacing_dev_px"] = equal, dev
    equidistant = law is not None and p.get("equal_spacing") is not False
    sg = -1 if south else 1
    if res.cls == "bonne" and equidistant:
        lat1 = _solve_monotone(lambda x: 1.0 / math.tan(x) + x, Gs, 1e-4, math.pi / 2)
        if lat1 is not None:
            p["lat1"] = sg * math.degrees(lat1)
    if res.cls != "conic":
        return
    if p.get("equal_spacing") is False:
        res.candidates = ["lcc", "albers"]           # nierówne odstępy – nie stożek równoodległościowy
    _cone_params(p, res, mer_fits, equidistant, Gs, south)


def _cone_params(p, res, mer_fits, equidistant, Gs, south):
    """Stała stożka z kątów między południkami i równoleżniki standardowe (stożek równoodległościowy)."""
    sg = -1 if south else 1
    n = _cone_constant(mer_fits, res.meridians.apex) if res.meridians.apex is not None else None
    if n is not None and 0 < n < 1:
        p["n"] = n
        p["lat1_tangent"] = math.degrees(math.asin(n))
        if equidistant:
            _eqdc_parallels(p, n, Gs, south)
    elif equidistant:
        lat1 = _solve_monotone(lambda x: 1.0 / math.tan(x) + x, Gs, 1e-4, math.pi / 2)
        if lat1 is not None:
            p["lat1_tangent"] = sg * math.degrees(lat1)


def _eqdc_parallels(p, n, G, south):
    """Stożek równoodległościowy siecznie: n = (cos φ₁ − cos φ₂)/(φ₂ − φ₁), G = cos φ₁/n + φ₁."""
    lat1 = _solve_monotone(lambda x: math.cos(x) / n + x, G, 1e-4, math.asin(min(n, 1.0)))
    if lat1 is None:
        return
    target = math.cos(lat1) + n * lat1           # cos φ₂ + n·φ₂ = cos φ₁ + n·φ₁

    def f2(x):
        return math.cos(x) + n * x
    lat2 = _solve_monotone(f2, target, math.asin(min(n, 1.0)), math.pi / 2 - 1e-6)
    if lat2 is None:
        return
    sg = -1 if south else 1
    p["lat1"], p["lat2"] = sg * math.degrees(lat1), sg * math.degrees(lat2)


def _cylinder_params(res, par_fits, mer_fits):
    """Walcowe: odstępy równoleżników (równe / Mercator / równopolowe) i φ₁ ze stosunku oczek."""
    p = res.params
    nrm = None
    lab = [f for f in par_fits if np.isfinite(f.value)]
    if len(lab) >= 3:
        _rss, d = _common_direction_rss(par_fits)
        nrm = np.array([-d[1], d[0]])
        y = np.array([f.pts.mean(axis=0) @ nrm for f in lab])
        phi = np.radians([f.value for f in lab])
        laws = {"equidistant": phi, "mercator": np.log(np.tan(math.pi / 4 + phi / 2)), "equal_area": np.sin(phi)}
        fitq = {}
        for name, g in laws.items():
            A = np.column_stack([np.ones_like(g), g])
            sol, *_ = np.linalg.lstsq(A, y, rcond=None)
            r = y - A @ sol
            fitq[name] = (float(r @ r), float(sol[1]))
        best = min(fitq, key=lambda k: fitq[k][0])
        p["spacing"] = best
        p["spacing_rss"] = {k: v[0] for k, v in fitq.items()}
        by = abs(fitq[best][1])
        mlab = [f for f in mer_fits if np.isfinite(f.value)]
        if len(mlab) >= 2 and by > 0:
            _r, dm = _common_direction_rss(mer_fits) if len(mer_fits) >= 2 else (0, mlab[0].direction)
            nm = np.array([-dm[1], dm[0]])
            x = np.array([f.pts.mean(axis=0) @ nm for f in mlab])
            lam = np.radians([f.value for f in mlab])
            A = np.column_stack([np.ones_like(lam), lam])
            sol, *_ = np.linalg.lstsq(A, x, rcond=None)
            ratio = abs(float(sol[1])) / by
            p["aspect"] = ratio
            if best == "equidistant" and ratio <= 1.0 + 1e-3:
                p["lat1"] = math.degrees(math.acos(min(ratio, 1.0)))


def analyze(lines, sigma_floor=SIGMA_FLOOR) -> GraticuleResult:
    """lines – lista {"kind": "meridian"|"parallel", "value": stopnie albo None, "pts": [(x, y), …] (piksele)}."""
    fits = _fit_lines(lines)
    s2 = _sigma2(fits, sigma_floor)
    par, par_fits = _family(fits, "parallel", s2)
    mer, mer_fits = _family(fits, "meridian", s2)
    res = GraticuleResult(fits, math.sqrt(s2), par, mer)
    vals = [f.value for f in par_fits if np.isfinite(f.value)]
    res.lat_range = (min(vals), max(vals)) if vals else None
    vals = [f.value for f in mer_fits if np.isfinite(f.value)]
    res.lon_range = (min(vals), max(vals)) if vals else None
    if par.n_lines and mer.n_lines:
        hit = CLASSES.get((_key(par), _key(mer)))
        if hit:
            res.cls, res.candidates = hit[0], list(hit[1])
    _notes(res, par_fits, mer_fits)
    if res.cls in ("conic", "bonne"):
        _conic_params(res, par_fits, mer_fits)
    elif res.cls == "cylindrical":
        _cylinder_params(res, par_fits, mer_fits)
        if res.params.get("spacing") == "mercator":
            res.candidates = ["mercator"] + [c for c in res.candidates if c != "mercator"]
    return res


def _notes(res, par_fits, mer_fits):
    par, mer = res.parallels, res.meridians
    if not par.n_lines or not mer.n_lines:
        res.notes.append(("one_family", {}))
    if par.testable_lines + mer.testable_lines == 0:
        res.notes.append(("untestable", {}))
    if res.cls == "unknown" and par.n_lines and mer.n_lines:
        res.notes.append(("unknown", {}))
    if res.cls == "conic" and par.centre is not None and mer.apex is not None and par.radii is not None:
        gap = float(np.hypot(*(par.centre - mer.apex)))
        rel = gap / float(np.mean(par.radii))
        res.params["apex_gap"] = rel
        if rel > 0.05:
            res.notes.append(("apex_mismatch", {"pct": rel * 100}))
    if res.cls == "bonne" and mer.straight_values:
        res.params["central_meridian"] = mer.straight_values[0]
    ext = []
    if res.lat_range:
        ext.append(res.lat_range[1] - res.lat_range[0])
    if res.lon_range:
        ext.append(res.lon_range[1] - res.lon_range[0])
    if ext and max(ext) < 2.0 and res.cls in ("cylindrical", "unknown", "trapezoidal"):
        res.notes.append(("small_extent", {"ext": max(ext)}))
