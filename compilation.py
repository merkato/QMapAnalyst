"""
Rekonstrukcja kompilacji mapy: obszary o jednolitej geometrii (skala, obrót, przesunięcie).

Mapa dawna bywa zestawiona z wielu zdjęć i źródeł – każdy fragment ma nieco inną skalę i orientację. Punkty
dopasowania dzielone są na spójne przestrzennie obszary, z których każdy ma własną transformację Helmerta:

1. lokalny Helmert z k najbliższych sąsiadów każdego punktu – lokalna skala i obrót (podgląd, kolorowanie);
2. aglomeracja ograniczona przestrzennie (sąsiedztwo z triangulacji Delaunaya na skanie): łączone są
   sąsiednie obszary o najmniejszym przyroście sumy kwadratów reszt (jak metoda Warda, model – Helmert);
   statystyki dostateczne Helmerta pozwalają łączyć obszary w czasie stałym;
3. liczba obszarów z kryterium typu BIC przy znanej wariancji: Σv²/σ² + ln(2n)·4m, σ² – wariancja reszt
   lokalnych dopasowań (poziom szumu rysunku i odczytu).

Obszary z mniej niż MIN_REGION punktami to punkty niepasujące do żadnego obszaru (pomyłki, pojedyncze obiekty
z innego źródła).
"""

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

MIN_REGION = 4
PAPER_SCALE = 0.015          # różnice skali obszarów poniżej 1,5 %…
PAPER_ROT = 0.75             # …i obrotu poniżej 0,75° mieszczą się w deformacji papieru i skanu
# kolory obszarów (raport i warstwa punktów); szary – punkty niepasujące
REGION_COLORS = ["#2a6fdb", "#e0782b", "#2f9e5a", "#c23b8e", "#8a6bd1", "#b58b16", "#1aa3b5", "#d14545"]
UNASSIGNED_COLOR = "#8c8c8c"
STRONG = 10.0                # przewaga kryterium nad jednym obszarem: < 10 – słaby dowód


# ---------------------------------------------------------------------------
#  Helmert ze statystyk dostatecznych
# ---------------------------------------------------------------------------
def _stats(src, dst):
    """Statystyki dostateczne Helmerta (podobieństwa) dla zbioru par punktów."""
    s, d = np.asarray(src, float), np.asarray(dst, float)
    return np.array([len(s), s[:, 0].sum(), s[:, 1].sum(), d[:, 0].sum(), d[:, 1].sum(),
                     (s ** 2).sum(), (d ** 2).sum(),
                     (s[:, 0] * d[:, 0] + s[:, 1] * d[:, 1]).sum(),
                     (s[:, 0] * d[:, 1] - s[:, 1] * d[:, 0]).sum()])


def _helmert(st):
    """(rss, a, b, tx, ty) z statystyk; d = [[a, −b], [b, a]]·s + t."""
    n, sx, sy, dx, dy, ss, dd, sd, sxd = st
    if n < 2:
        return 0.0, float("nan"), float("nan"), float("nan"), float("nan")
    mx, my, nx, ny = sx / n, sy / n, dx / n, dy / n
    Sxx = ss - n * (mx * mx + my * my)
    A = sd - n * (mx * nx + my * ny)
    B = sxd - n * (mx * ny - my * nx)
    Sdd = dd - n * (nx * nx + ny * ny)
    if Sxx <= 0:
        return max(Sdd, 0.0), float("nan"), float("nan"), float("nan"), float("nan")
    a, b = A / Sxx, B / Sxx
    rss = max(Sdd - (A * A + B * B) / Sxx, 0.0)
    return rss, a, b, nx - (a * mx - b * my), ny - (b * mx + a * my)


def helmert_fit(src, dst):
    """Helmert: (skala [jednostki dst na jednostkę src], obrót [deg], rss)."""
    rss, a, b, _tx, _ty = _helmert(_stats(src, dst))
    return math.hypot(a, b), math.degrees(math.atan2(b, a)), rss


# ---------------------------------------------------------------------------
#  Lokalne parametry
# ---------------------------------------------------------------------------
def local_helmert(src, dst, k=None):
    """Lokalna skala i obrót z k najbliższych sąsiadów (na skanie) oraz poziom szumu σ² [na składową].
    σ² – odporna ocena z predykcji punktu z jego sąsiadów bez niego (leave-one-out): mediana |r|² = 2σ²·ln 2
    (rozkład χ²₂), poprawiona o niepewność predykcji (1 + 2/k). Dopasowania lokalne z punktem zaniżałyby szum."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    n = len(src)
    k = k or int(min(12, max(6, n // 10)))
    k = min(k, n - 1)
    d = np.hypot(src[:, None, 0] - src[None, :, 0], src[:, None, 1] - src[None, :, 1])
    order = np.argsort(d, axis=1)
    scale, rot, r2 = np.zeros(n), np.zeros(n), np.zeros(n)
    for i in range(n):
        sc, ro, _rss = helmert_fit(src[order[i, :k]], dst[order[i, :k]])
        scale[i], rot[i] = sc, ro
        others = order[i, 1:k + 1]
        _rss, a, b, tx, ty = _helmert(_stats(src[others], dst[others]))
        x, y = src[i]
        r2[i] = (a * x - b * y + tx - dst[i, 0]) ** 2 + (b * x + a * y + ty - dst[i, 1]) ** 2
    s2 = float(np.median(r2)) / (2.0 * math.log(2.0)) / (1.0 + 2.0 / k) if n > 2 else float("nan")
    return scale, rot, s2


# ---------------------------------------------------------------------------
#  Aglomeracja
# ---------------------------------------------------------------------------
def _adjacency(src):
    from .rectify import delaunay
    n = len(src)
    adj = [set() for _ in range(n)]
    if n == 2:
        adj[0].add(1)
        adj[1].add(0)
    for a, b, c in delaunay(src):
        for i, j in ((a, b), (b, c), (c, a)):
            adj[i].add(j)
            adj[j].add(i)
    return adj


@dataclass
class Region:
    label: int
    members: list
    scale: float = float("nan")      # dst / src (np. m na piksel)
    rotation: float = float("nan")  # [deg]
    rmse: float = float("nan")
    centroid: tuple = None


@dataclass
class CompilationResult:
    labels: np.ndarray                  # numer obszaru na punkt (0 – największy), −1 – punkt niepasujący
    regions: list
    sigma: float                        # szum (σ na składową) z dopasowań lokalnych
    global_scale: float
    global_rotation: float
    global_rmse: float
    local_scale: np.ndarray
    local_rotation: np.ndarray
    curve: list = field(default_factory=list)    # (liczba obszarów, kryterium)
    delta_criterion: float = float("nan")        # kryterium modelu globalnego − wybranego (> 0 – obszary lepsze)

    @property
    def n_regions(self):
        return len(self.regions)

    def spread(self):
        """Największe różnice między obszarami: (skala – względna, obrót [deg])."""
        if len(self.regions) < 2:
            return 0.0, 0.0
        sc = [g.scale for g in self.regions]
        ro = [g.rotation for g in self.regions]
        return (max(sc) - min(sc)) / float(np.mean(sc)), max(ro) - min(ro)

    @property
    def verdict(self):
        """"single" – jeden obszar; "weak" – podział słabo uzasadniony; "paper" – różnice na poziomie deformacji papieru; "sources" – różne źródła."""
        if len(self.regions) < 2:
            return "single"
        if not self.delta_criterion >= STRONG:
            return "weak"
        ds, dr = self.spread()
        return "sources" if ds >= PAPER_SCALE or dr >= PAPER_ROT else "paper"


def _merge_sequence(src, dst, adj):
    """Kolejne połączenia sąsiednich obszarów o najmniejszym przyroście rss. Zwraca listę (i, j, przyrost)."""
    n = len(src)
    st = [_stats(src[i:i + 1], dst[i:i + 1]) for i in range(n)]
    rss = [0.0] * n
    nb = [set(a) for a in adj]
    alive = [True] * n
    ver = [0] * n
    heap = []

    def push(i, j):
        r, *_ = _helmert(st[i] + st[j])
        heapq.heappush(heap, (r - rss[i] - rss[j], i, j, ver[i], ver[j]))

    for i in range(n):
        for j in nb[i]:
            if i < j:
                push(i, j)
    seq = []
    while heap:
        cost, i, j, vi, vj = heapq.heappop(heap)
        if not (alive[i] and alive[j]) or vi != ver[i] or vj != ver[j]:
            continue
        st[i] = st[i] + st[j]
        rss[i] = rss[i] + rss[j] + cost
        alive[j] = False
        ver[i] += 1
        nb[i] = (nb[i] | nb[j]) - {i, j}
        for k in nb[j]:
            if k != i:
                nb[k].discard(j)
                nb[k].add(i)
        nb[j] = set()
        seq.append((i, j, cost))
        for k in nb[i]:
            push(i, k)
    return seq


def _labels_after(n, seq, steps):
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for i, j, _c in seq[:steps]:
        parent[find(j)] = find(i)
    return np.array([find(a) for a in range(n)])


def reconstruct(src, dst, k=None, min_region=MIN_REGION, sigma=None) -> CompilationResult:
    """src – piksele skanu (n×2), dst – współrzędne w terenie [m] (n×2). sigma – szum na składową [m]
    (None – z lokalnych dopasowań Helmerta)."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    n = len(src)
    if n < 2 * min_region:
        return None
    lsc, lrot, s2_loc = local_helmert(src, dst, k)
    s2 = sigma ** 2 if sigma is not None else s2_loc
    g_scale, g_rot, g_rss = helmert_fit(src, dst)
    if not (np.isfinite(s2) and s2 > 0):
        s2 = max(g_rss / max(2 * n - 4, 1), 1e-12)
    seq = _merge_sequence(src, dst, _adjacency(src))
    penalty = 4.0 * math.log(2 * n)
    total, curve = 0.0, []
    best = None
    for step, (_i, _j, cost) in enumerate(seq, 1):
        total += cost
        m = n - step
        crit = total / s2 + penalty * m
        curve.append((m, crit))
        if m <= n // min_region and (best is None or crit < best[1]):
            best = (step, crit)
    steps = best[0] if best else len(seq)
    raw = _labels_after(n, seq, steps)
    res = CompilationResult(np.full(n, -1), [], math.sqrt(s2), g_scale, g_rot,
                            math.sqrt(g_rss / n), lsc, lrot, curve)
    groups = sorted((np.flatnonzero(raw == r) for r in np.unique(raw)), key=len, reverse=True)
    for g in groups:
        if len(g) < min_region:
            continue
        sc, ro, rss = helmert_fit(src[g], dst[g])
        reg = Region(len(res.regions), g.tolist(), sc, ro, math.sqrt(rss / len(g)),
                     tuple(dst[g].mean(axis=0)))
        res.labels[g] = reg.label
        res.regions.append(reg)
    crit_global = g_rss / s2 + penalty
    res.delta_criterion = crit_global - (best[1] if best else crit_global)
    return res
