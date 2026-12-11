"""
Estymacja odwzorowania kartograficznego mapy dawnej.

Idea (por. T. Bayer, "Estimation of an unknown cartographic projection and its
parameters from the map", GeoInformatica 18, 2014; B. Jenny, MapAnalyst):

Dla każdego odwzorowania-kandydata współrzędne geograficzne punktów
kontrolnych (λ, φ) są rzutowane na płaszczyznę (sfera jednostkowa), a następnie
dopasowywane do współrzędnych pikselowych skanu transformacją Helmerta
(lub afiniczną – uwzględnia nierównomierny skurcz papieru). Parametry kształtu
odwzorowania (południk osiowy, równoleżniki standardowe, środek odwzorowania)
są optymalizowane metodą najmniejszych kwadratów. Kandydaci są szeregowani
kryterium AICc, które karze za liczbę dopasowanych parametrów.

Reszty liczone są w pikselach mapy dawnej, dzięki czemu wszyscy kandydaci
(łącznie z układem odniesienia projektu) są porównywalni.

Moduł nie zależy od QGIS.
"""

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

try:
    from scipy.optimize import least_squares
except Exception:  # pragma: no cover
    least_squares = None
try:
    import scipy.sparse as sparse
    from scipy.sparse.linalg import splu
except Exception:  # pragma: no cover
    sparse = splu = None

from .lang import decimal_sep, num
from .math_engine import EngineError, aicc

EARTH_RADIUS_M = 6371008.8
INCH_M = 0.0254

# Historyczne południki zerowe (długość względem Greenwich, stopnie)
PRIME_MERIDIANS = [
    ("Ferro", -17.0 - 40.0 / 60.0),
    ("Paryż", 2.0 + 20.0 / 60.0 + 14.025 / 3600.0),
    ("Pułkowo", 30.0 + 19.0 / 60.0 + 42.09 / 3600.0),
    ("Warszawa", 21.0 + 0.0 / 60.0 + 42.0 / 3600.0),
]

_EPS = 1e-10
_QPI = math.pi / 4.0


def _wrap(dlam):
    return (dlam + np.pi) % (2.0 * np.pi) - np.pi


# ---------------------------------------------------------------------------
#  Formuły odwzorowań (sfera jednostkowa, argumenty w radianach)
# ---------------------------------------------------------------------------

def _plate(lam, phi, p):
    return _wrap(lam - p["lon0"]), phi


def _equirect(lam, phi, p):
    return _wrap(lam - p["lon0"]) * math.cos(p["lat1"]), phi


def _mercator(lam, phi, p):
    ph = np.clip(phi, -1.5, 1.5)
    return _wrap(lam - p["lon0"]), np.log(np.tan(_QPI + ph / 2.0))


def _cassini(lam, phi, p):
    d = _wrap(lam - p["lon0"])
    x = np.arcsin(np.clip(np.cos(phi) * np.sin(d), -1.0, 1.0))
    y = np.arctan2(np.tan(phi), np.cos(d))
    return x, y


def _tmerc(lam, phi, p):
    d = _wrap(lam - p["lon0"])
    B = np.clip(np.cos(phi) * np.sin(d), -1 + 1e-12, 1 - 1e-12)
    return np.arctanh(B), np.arctan2(np.tan(phi), np.cos(d))


def _sinusoidal(lam, phi, p):
    return _wrap(lam - p["lon0"]) * np.cos(phi), phi


def _bonne(lam, phi, p):
    p1 = p["lat1"]
    d = _wrap(lam - p["lon0"])
    if abs(p1) < 1e-6:
        return d * np.cos(phi), phi
    cot1 = 1.0 / math.tan(p1)
    rho = cot1 + p1 - phi
    with np.errstate(divide="ignore", invalid="ignore"):
        E = np.where(np.abs(rho) > _EPS, d * np.cos(phi) / rho, 0.0)
    return rho * np.sin(E), cot1 - rho * np.cos(E)


def _conic_xy(rho, theta):
    return rho * np.sin(theta), -rho * np.cos(theta)


def _eqdc(lam, phi, p):
    p1, p2 = p["lat1"], p["lat2"]
    d = _wrap(lam - p["lon0"])
    n = math.sin(p1) if abs(p1 - p2) < 1e-7 else (math.cos(p1) - math.cos(p2)) / (p2 - p1)
    if abs(n) < 1e-9:
        return d * math.cos(p1), phi
    G = math.cos(p1) / n + p1
    return _conic_xy(G - phi, n * d)


def _lcc(lam, phi, p):
    p1, p2 = p["lat1"], p["lat2"]
    d = _wrap(lam - p["lon0"])

    def t(f):
        return np.tan(_QPI + np.clip(f, -1.55, 1.55) / 2.0)

    if abs(p1 - p2) < 1e-7:
        n = math.sin(p1)
    else:
        n = math.log(math.cos(p1) / math.cos(p2)) / math.log(float(t(p2) / t(p1)))
    if abs(n) < 1e-9:
        return _mercator(lam, phi, p)
    F = math.cos(p1) * float(t(p1)) ** n / n
    return _conic_xy(F / t(phi) ** n, n * d)


def _albers(lam, phi, p):
    p1, p2 = p["lat1"], p["lat2"]
    d = _wrap(lam - p["lon0"])
    n = (math.sin(p1) + math.sin(p2)) / 2.0
    if abs(n) < 1e-9:
        return d, np.sin(phi)
    C = math.cos(p1) ** 2 + 2.0 * n * math.sin(p1)
    rho = np.sqrt(np.maximum(C - 2.0 * n * np.sin(phi), 0.0)) / n
    return _conic_xy(rho, n * d)


def _azimuthal(lam, phi, p, kind):
    p0 = p["lat0"]
    d = _wrap(lam - p["lon0"])
    cosc = np.clip(math.sin(p0) * np.sin(phi) + math.cos(p0) * np.cos(phi) * np.cos(d), -1.0, 1.0)
    if kind == "laea":
        k = np.sqrt(2.0 / np.maximum(1.0 + cosc, 1e-12))
    elif kind == "stere":
        k = 2.0 / np.maximum(1.0 + cosc, 1e-12)
    else:  # aeqd
        c = np.arccos(cosc)
        with np.errstate(divide="ignore", invalid="ignore"):
            k = np.where(c > 1e-9, c / np.sin(c), 1.0)
    x = k * np.cos(phi) * np.sin(d)
    y = k * (math.cos(p0) * np.sin(phi) - math.sin(p0) * np.cos(phi) * np.cos(d))
    return x, y


def _laea(lam, phi, p):
    return _azimuthal(lam, phi, p, "laea")


def _stere(lam, phi, p):
    return _azimuthal(lam, phi, p, "stere")


def _aeqd(lam, phi, p):
    return _azimuthal(lam, phi, p, "aeqd")


def _polyconic(lam, phi, p):
    d = _wrap(lam - p["lon0"])
    small = np.abs(phi) < 1e-10
    ph = np.where(small, 1e-10, phi)
    cot = 1.0 / np.tan(ph)
    E = d * np.sin(ph)
    x = np.where(small, d, cot * np.sin(E))
    y = np.where(small, phi, ph + cot * (1.0 - np.cos(E)))
    return x, y


def _trapezoidal(lam, phi, p):
    p1, p2 = p["lat1"], p["lat2"]
    d = _wrap(lam - p["lon0"])
    if abs(p2 - p1) < 1e-7:
        k = math.cos(p1)
    else:
        k = math.cos(p1) + (phi - p1) * (math.cos(p2) - math.cos(p1)) / (p2 - p1)
    return d * k, phi


@dataclass
class ProjectionDef:
    key: str
    name: str
    family: str
    era: str
    note: str
    func: object
    free: tuple            # parametry optymalizowane
    fixed: dict = field(default_factory=dict)  # parametry ustalone (np. lat1 = 0)


PROJECTIONS = [
    ProjectionDef("plate", "Plate carrée (walcowe równoodległościowe)", "walcowe", "XV–XVIII w.",
                  "‘Carte plate’ – siatka prostokątna o równych oczkach; mapy regionalne i morskie przed upowszechnieniem odwzorowania Mercatora.",
                  _plate, (), {"lon0": None}),
    ProjectionDef("equirect", "Walcowe równoodległościowe z równoleżnikiem standardowym", "walcowe", "XVI–XVIII w.",
                  "Odwzorowanie Marinusa z Tyru: prostokątna siatka ze skalą wierną na wybranym równoleżniku; częste na mapach krain i województw.",
                  _equirect, ("lat1",), {"lon0": None}),
    ProjectionDef("mercator", "Mercatora (walcowe wiernokątne)", "walcowe", "od 1569",
                  "Mapy morskie i atlasy; loksodromy jako linie proste.",
                  _mercator, (), {"lon0": None}),
    ProjectionDef("cassini", "Cassini–Soldnera (walcowe poprzeczne równoodległościowe)", "walcowe poprzeczne", "XVIII–XIX w.",
                  "Carte de Cassini (Francja, XVIII w.); katastry i mapy szczegółowe XIX w. (m.in. austriacki i pruski).",
                  _cassini, ("lon0",)),
    ProjectionDef("tmerc", "Gaussa–Krügera (walcowe poprzeczne wiernokątne)", "walcowe poprzeczne", "XIX–XX w.",
                  "Mapy topograficzne XX w. (m.in. układy 1942, 1992, 2000).",
                  _tmerc, ("lon0",)),
    ProjectionDef("sinusoidal", "Sansona–Flamsteeda (sinusoidalne)", "pseudowalcowe", "XVII–XVIII w.",
                  "Równopolowe; atlasy XVII–XVIII w., mapy kontynentów i krajów.",
                  _sinusoidal, ("lon0",)),
    ProjectionDef("bonne", "Bonne'a (pseudostożkowe równopolowe)", "pseudostożkowe", "XVIII–XIX w.",
                  "Bardzo popularne od końca XVIII w.: Carte de l'État-major (Francja), mapa Dufoura (Szwajcaria), Mapa Kwatermistrzowska (Królestwo Polskie, 1843).",
                  _bonne, ("lon0", "lat1")),
    ProjectionDef("eqdc", "Stożkowe równoodległościowe (De l'Isle'a)", "stożkowe", "XVIII–XIX w.",
                  "Stożek prosty z dwoma równoleżnikami wiernymi (Ptolemeusz, J.-N. De l'Isle 1745) – mapy krajów i regionów, np. Rosji.",
                  _eqdc, ("lat1", "lat2"), {"lon0": None}),
    ProjectionDef("lcc", "Lamberta stożkowe wiernokątne", "stożkowe", "od 1772, XIX–XX w.",
                  "Upowszechnione w XIX–XX w. (mapy przeglądowe, lotnicze, wojskowe).",
                  _lcc, ("lat1", "lat2"), {"lon0": None}),
    ProjectionDef("albers", "Albersa stożkowe równopolowe", "stożkowe", "od 1805",
                  "Mapy przeglądowe XIX–XX w.",
                  _albers, ("lat1", "lat2"), {"lon0": None}),
    ProjectionDef("laea", "Lamberta azymutalne równopolowe", "azymutalne", "od 1772",
                  "Mapy kontynentów i półkul.",
                  _laea, ("lon0", "lat0")),
    ProjectionDef("stere", "Stereograficzne (azymutalne wiernokątne)", "azymutalne", "XVII–XX w.",
                  "Mapy półkul XVII–XVIII w.; odmiany quasi-stereograficzne w XX w. (mapy WIG 1:100 000, układ 1965).",
                  _stere, ("lon0", "lat0")),
    ProjectionDef("aeqd", "Azymutalne równoodległościowe (Postela)", "azymutalne", "od XVI w.",
                  "Mapy półkul i okolic punktu centralnego.",
                  _aeqd, ("lon0", "lat0")),
    ProjectionDef("poly", "Wielostożkowe (Hasslera)", "polikoniczne", "XIX w.",
                  "Mapy topograficzne XIX w.; w zasięgu jednego arkusza bliskie odwzorowaniu poliedrycznemu (III zdjęcie wojskowe Austro-Węgier, pruskie Messtischblatt).",
                  _polyconic, ("lon0",)),
    ProjectionDef("trapez", "Trapezowe (Donisa)", "pseudocylindryczne", "XV–XVIII w.",
                  "Proste południki zbieżne ku biegunowi, dwa równoleżniki wierne; mapy regionalne w wydaniach Ptolemeusza i późniejszych.",
                  _trapezoidal, ("lon0", "lat1", "lat2")),
]

PROJECTIONS_BY_KEY = {p.key: p for p in PROJECTIONS}

PARAM_LABELS = {
    "lon0": "λ₀ (południk osiowy)",
    "lat0": "φ₀ (środek)",
    "lat1": "φ₁ (równoleżnik standardowy)",
    "lat2": "φ₂ (równoleżnik standardowy)",
}


# ---------------------------------------------------------------------------
#  Dopasowanie płaszczyzny odwzorowania do obserwacji (arkusz albo seria)
# ---------------------------------------------------------------------------

CHI2_95 = 3.841458820694124                    # χ²₁(0,95) – granica przedziału z profilu wiarygodności
BOOTSTRAP_RUNS = 100
_GRID_N = {1: 25, 2: 11, 3: 7}                 # przeszukanie globalne: węzły siatki na parametr


def _fit_plane(P: np.ndarray, Q: np.ndarray, mode: str, w=None):
    """Dopasowanie Q ≈ P·Aᵀ + t (w – wagi punktów, np. krotności w bootstrapie). Zwraca (A, t, reszty)."""
    w = np.ones(len(P)) if w is None else np.asarray(w, float)
    sw = float(w.sum()) or 1.0
    Pm = (P * w[:, None]).sum(axis=0) / sw
    Qm = (Q * w[:, None]).sum(axis=0) / sw
    Pc = P - Pm
    Qc = Q - Qm
    if mode == "affine":
        sq = np.sqrt(w)[:, None]
        M, *_ = np.linalg.lstsq(Pc * sq, Qc * sq, rcond=None)
        A = M.T
    else:
        den = float(np.sum(w * np.sum(Pc ** 2, axis=1)))
        if den <= 0:
            A = np.eye(2)
        else:
            a = float(np.sum(w * np.sum(Pc * Qc, axis=1))) / den
            b = float(np.sum(w * (Pc[:, 0] * Qc[:, 1] - Pc[:, 1] * Qc[:, 0]))) / den
            A = np.array([[a, -b], [b, a]])
    t = Qm - A @ Pm
    return A, t, Q - (P @ A.T + t)


class _SheetProblem:
    """Jeden arkusz: płaszczyzna odwzorowania → piksele skanu (Helmert albo afiniczna), reszty w pikselach."""
    unit = "px"
    metric = False

    def __init__(self, pixels, mode):
        self.pixels = np.asarray(pixels, float)
        self.mode = mode
        self.n_points = len(self.pixels)
        self.n_obs = 2 * self.n_points
        self.n_res = self.n_obs
        self.k_lin = 6 if mode == "affine" else 4
        spread = float(np.sqrt(np.mean(np.sum((self.pixels - self.pixels.mean(0)) ** 2, axis=1))))
        self.penalty = 10.0 * (spread or 1.0)

    def resid(self, P, w=None):
        _, _, r = _fit_plane(P, self.pixels, self.mode, w)
        if w is not None:
            r = r * np.sqrt(w)[:, None]
        return r.reshape(-1)

    def details(self, P):
        A, t, r = _fit_plane(P, self.pixels, self.mode)
        return A, t, r, {}


class SeriesProblem:
    """Seria arkuszy: każdy arkusz ma własną transformację skan → płaszczyzna odwzorowania (Helmert albo afiniczna),
    a wspólne narożniki ramek i punkty wiążące łączą arkusze jak w wyrównaniu blokowym. Płaszczyzna odwzorowania
    jest jedna dla całej serii, więc o kształcie siatki decyduje zasięg serii, a nie pojedynczego arkusza.
    Płaszczyzna jest przeskalowana do metrów w środku obszaru (R / k₀), więc reszty to metry w terenie."""
    unit = "m"
    metric = True

    def __init__(self, sheets, mode="affine", seam_weight=None, nodes=None, ties=None):
        from . import block as bk
        if mode not in ("helmert", "affine"):
            raise EngineError("Nieznany model arkusza: {m}", m=mode)
        seam_weight = bk.slider_to_weight(bk.SEAM_SLIDER_DEFAULT) if seam_weight is None else float(seam_weight)
        ties = bk.ties_from_uids(sheets) if ties is None else ties
        nodes = bk.corner_nodes(sheets) if nodes is None else nodes
        A, _b, p, tag, _offs, corners = bk._design(mode, sheets, ties, nodes, seam_weight, bk.TIE_WEIGHT)
        self.sheets, self.mode, self.seam_weight = sheets, mode, seam_weight
        self.n_ties, self.n_seams = len(ties), len(corners) if seam_weight > 0 else 0
        self.n_points = sum(len(s.src) for s in sheets)
        self.n_gcp_rows = 2 * self.n_points
        if any(kind != "gcp" for kind, _i, _j in tag[:self.n_gcp_rows]):
            raise EngineError("Seria arkuszy: nieoczekiwany układ obserwacji.")
        self.sheet_of = np.repeat(np.arange(len(sheets)), [len(s.src) for s in sheets])
        self.A, self.p = A, p
        self.n_obs = int((p > 0).sum())
        self.n_res = len(p)
        self.k_lin = A.shape[1]
        self.penalty = 1e7
        # układ jest rzadki (6 niewiadomych na arkusz + warunki zszycia): rzadkie równania normalne z kolumnami
        # przeskalowanymi do jednostkowej normy; gęsty QR tylko bez scipy
        norm = np.sqrt(((A ** 2) * p[:, None]).sum(axis=0))
        self._As = sparse.csr_matrix(A / np.where(norm > 0, norm, 1.0)) if sparse is not None else None
        self._base = self._projector(None)
        self._w, self._cur = None, self._base

    @staticmethod
    def _singular():
        return EngineError("Seria arkuszy: układ nieoznaczony – arkusz bez punktów dopasowania, "
                           "punktów wiążących i sąsiadów.")

    def _projector(self, w):
        p = self.p.copy()
        if w is not None:
            p[:self.n_gcp_rows] *= np.repeat(np.asarray(w, float), 2)
        sq = np.sqrt(p)
        if self._As is None:
            Q, R = np.linalg.qr(self.A * sq[:, None])
            d = np.abs(np.diag(R))
            if d.size == 0 or d.min() <= 1e-9 * d.max():
                raise self._singular()
            return sq, ("qr", Q)
        As = self._As
        N = (As.T @ sparse.diags(p) @ As).tocsc()
        try:
            lu = splu(N)
        except RuntimeError:
            raise self._singular()
        d = np.abs(lu.U.diagonal())
        if d.size == 0 or d.min() <= 1e-14 * d.max():
            raise self._singular()
        return sq, ("lu", p, lu)

    def _project(self, P, cur):
        """Reszty ważone sqrt(p)·(b − A·x̂) najmniejszych kwadratów przy danej płaszczyźnie P."""
        sq, fac = cur
        b = np.zeros(self.n_res)
        b[:self.n_gcp_rows] = np.asarray(P, float).reshape(-1)
        if fac[0] == "qr":
            wb = sq * b
            return wb - fac[1] @ (fac[1].T @ wb)
        _kind, p, lu = fac
        x = lu.solve(self._As.T @ (p * b))
        return sq * (b - self._As @ x)

    def resid(self, P, w=None):
        if w is None:
            cur = self._base
        else:
            if w is not self._w:
                self._w, self._cur = w, self._projector(w)
            cur = self._cur
        return self._project(P, cur)

    def details(self, P):
        sq = self._base[0]
        r = self._project(P, self._base)
        v = (r[:self.n_gcp_rows] / sq[:self.n_gcp_rows]).reshape(-1, 2)     # dst − T(src) [m]
        e2 = (v ** 2).sum(axis=1)
        sheet_rmse = [float(np.sqrt(e2[self.sheet_of == i].mean())) if np.any(self.sheet_of == i) else float("nan")
                      for i in range(len(self.sheets))]
        rmse = float(np.sqrt(e2.mean())) if len(e2) else float("nan")
        return None, None, v, {"rmse": rmse, "sheet_rmse": sheet_rmse}


def _scale_factor(func, p_rad, lon_deg, lat_deg) -> float:
    """Powierzchniowy współczynnik skali k = √(a·b) odwzorowania (sfera jednostkowa) w punkcie (λ, φ)."""
    h = 1e-4
    lam = np.radians([lon_deg - h, lon_deg + h, lon_deg, lon_deg])
    phi = np.radians([lat_deg, lat_deg, lat_deg - h, lat_deg + h])
    with np.errstate(all="ignore"):
        x, y = func(lam, phi, p_rad)
    x, y = np.broadcast_to(x, lam.shape), np.broadcast_to(y, lam.shape)
    hr = math.radians(h)
    d_lam = ((x[1] - x[0]) / (2 * hr), (y[1] - y[0]) / (2 * hr))
    d_phi = ((x[3] - x[2]) / (2 * hr), (y[3] - y[2]) / (2 * hr))
    det = abs(d_lam[0] * d_phi[1] - d_lam[1] * d_phi[0])
    cphi = math.cos(math.radians(lat_deg))
    if not np.isfinite(det) or cphi <= 0:
        return float("nan")
    return math.sqrt(det / cphi)


@dataclass
class Candidate:
    key: str
    name: str
    family: str
    era: str
    note: str
    params_deg: dict
    params_std_deg: dict
    n_free: int
    rss: float
    sigma0_px: float              # σ₀ w jednostkach `unit` (px – arkusz, m – seria)
    aicc: float
    residuals_px: np.ndarray
    A: np.ndarray
    t: np.ndarray
    is_reference: bool = False
    delta_aicc: float = float("nan")
    weight: float = float("nan")
    success: bool = True
    center: tuple = None          # (λ, φ) środka obszaru punktów [deg]
    is_hypothesis: bool = False   # parametry ustalone przez użytkownika (bez optymalizacji)
    unit: str = "px"
    theta: tuple = ()             # parametry swobodne [deg] w kolejności ProjectionDef.free
    rmse: float = float("nan")
    sheet_rmse: list = None       # seria: RMSE arkuszy [m]
    params_ci_deg: dict = field(default_factory=dict)   # 95 % z profilu: k -> (od, do, otwarty od, otwarty do)
    boot_share: float = float("nan")                    # udział zwycięstw w bootstrapie
    boot_ci_deg: dict = field(default_factory=dict)     # 95 % percentylowe z bootstrapu: k -> (od, do)
    alternatives: list = field(default_factory=list)    # inne minima o podobnym dopasowaniu: [(params_deg, ΔAICc)]

    @property
    def px_per_unit(self) -> float:
        if self.A is None:
            return float("nan")
        return math.sqrt(abs(float(np.linalg.det(self.A))))

    def principal_scale_denominator(self, dpi: float) -> float:
        """Skala główna odwzorowania (na liniach/punktach wiernych – np. równik dla Mercatora)."""
        s = self.px_per_unit
        if not np.isfinite(s) or s <= 0 or dpi <= 0:
            return float("nan")
        unit_m = 1.0 if self.is_reference else EARTH_RADIUS_M
        return unit_m / (s * INCH_M / dpi)

    def local_scale_factor(self) -> float:
        """Powierzchniowy współczynnik skali odwzorowania w środku obszaru punktów (k = √(a·b))."""
        if self.is_reference or self.center is None:
            return 1.0
        p = {k: math.radians(v) for k, v in self.params_deg.items()}
        try:
            return _scale_factor(PROJECTIONS_BY_KEY[self.key].func, p, *self.center)
        except Exception:  # noqa: BLE001
            return float("nan")

    def scale_denominator(self, dpi: float) -> float:
        """Skala mapy w środku obszaru punktów (porównywalna między odwzorowaniami)."""
        k = self.local_scale_factor()
        M = self.principal_scale_denominator(dpi)
        return M / k if np.isfinite(k) and k > 0 else float("nan")

    def project(self, lon_deg, lat_deg) -> np.ndarray:
        """Współrzędne płaskie (sfera jednostkowa) dla danych λ, φ [stopnie]."""
        proj = PROJECTIONS_BY_KEY[self.key]
        p = {k: math.radians(v) for k, v in self.params_deg.items()}
        x, y = proj.func(np.radians(np.asarray(lon_deg, float)), np.radians(np.asarray(lat_deg, float)), p)
        return np.column_stack([np.ravel(x), np.ravel(y)])

    def to_pixels(self, lon_deg, lat_deg) -> np.ndarray:
        if self.is_reference or self.A is None:
            raise EngineError("Kandydat referencyjny nie ma odwzorowania geograficznego.")
        P = self.project(lon_deg, lat_deg)
        return P @ self.A.T + self.t


@dataclass
class EstimationResult:
    candidates: list
    fit_mode: str
    n_points: int
    lon_range: tuple
    lat_range: tuple
    discriminable: bool
    spread_ratio: float
    messages: list = field(default_factory=list)   # lista (szablon, parametry) – tłumaczone w raporcie
    lonlat: np.ndarray = None     # dane wejściowe – potrzebne do oceny hipotez
    pixels: np.ndarray = None
    unit: str = "px"
    problem: object = None        # _SheetProblem | SeriesProblem
    ref_plane: np.ndarray = None  # współrzędne układu odniesienia (kandydat referencyjny)
    boot_runs: int = 0
    series: dict = None           # seria: {"sheets": [etykiety], "seam_weight": w, "ties": n, "seams": n}

    def free_fit(self, key):
        """Swobodnie dopasowany kandydat danego odwzorowania (bez hipotez)."""
        return next((c for c in self.candidates if c.key == key and not c.is_hypothesis and not c.is_reference), None)

    @property
    def best(self):
        for c in self.candidates:
            if not c.is_reference and c.success:
                return c
        return None

    def equivalent(self, threshold: float = 2.0) -> list:
        """Kandydaci równorzędni z najlepszym (ΔAICc < threshold)."""
        return [c for c in self.candidates if not c.is_reference and c.success
                and np.isfinite(c.delta_aicc) and c.delta_aicc < threshold]

    @property
    def conclusive(self) -> bool:
        """Czy wynik pozwala wskazać jedno odwzorowanie (także: stabilnie wygrywa w bootstrapie)."""
        b = self.best
        stable = b is not None and (not np.isfinite(b.boot_share) or b.boot_share >= 0.5)
        return b is not None and self.discriminable and len(self.equivalent()) == 1 and b.weight >= 0.5 and stable


def _initial_guesses(free, lon_c, lat_c, lat_min, lat_max, lon_span):
    span = max(lat_max - lat_min, 0.5)
    base = {
        "lon0": lon_c,
        "lat0": lat_c,
        "lat1": lat_min + span / 6.0,
        "lat2": lat_max - span / 6.0,
    }
    variants = [dict(base)]
    v = dict(base)
    v["lat1"], v["lat2"] = lat_c, lat_c
    variants.append(v)
    v = dict(base)
    v["lon0"] = lon_c + max(lon_span, 1.0)
    v["lat1"], v["lat2"] = lat_min, lat_max
    variants.append(v)
    v = dict(base)
    v["lon0"] = lon_c - max(lon_span, 1.0)
    v["lat0"] = lat_c + 0.5 * span
    variants.append(v)
    if "lat1" in free and "lat2" not in free:
        variants.append(dict(base, lat1=lat_c))
    return [[g[k] for k in free] for g in variants]


def _bounds(free, lon_c, lat_c, lon_span):
    lon_w = max(30.0, 3.0 * lon_span)
    lo, hi = [], []
    for k in free:
        if k == "lon0":
            lo.append(lon_c - lon_w)
            hi.append(lon_c + lon_w)
        else:
            lo.append(-85.0)
            hi.append(85.0)
    return np.array(lo), np.array(hi)


def _fixed_params(proj: ProjectionDef, lon_c: float) -> dict:
    fixed = {}
    for k, v in proj.fixed.items():
        fixed[k] = math.radians(lon_c if (k == "lon0" and v is None) else (v if v is not None else 0.0))
    if proj.key == "plate":
        fixed.setdefault("lat1", 0.0)
    return fixed


def _same_solution(a, b, free, tol=0.5):
    """Czy dwa wektory parametrów [deg] opisują to samo rozwiązanie (φ₁ i φ₂ stożka są zamienne)."""
    da, db = dict(zip(free, a)), dict(zip(free, b))
    if "lat1" in da and "lat2" in da:
        da["lat1"], da["lat2"] = sorted((da["lat1"], da["lat2"]))
        db["lat1"], db["lat2"] = sorted((db["lat1"], db["lat2"]))
    diff = [abs(_wrap_deg(da[k] - db[k])) if k == "lon0" else abs(da[k] - db[k]) for k in free]
    return max(diff) < tol


def _grid_starts(residuals, free, extent, lo, hi, keep=3):
    """Przeszukanie globalne: koszt w węzłach regularnej siatki parametrów; najlepsze (różne) węzły jako starty
    dopasowania lokalnego – chroni przed utknięciem w lokalnym minimum (np. stożek z dwoma równoleżnikami)."""
    lat_c = extent[1]
    n = _GRID_N.get(len(free), 5)
    axes = []
    for k, a, b in zip(free, lo, hi):
        if k != "lon0":
            a, b = max(a, lat_c - 40.0), min(b, lat_c + 40.0)
        axes.append(np.linspace(a + 1e-3, b - 1e-3, n))
    pts = np.array(list(itertools.product(*axes)))
    costs = []
    for x in pts:
        r = residuals(x)
        costs.append(float(r @ r))
    step = max(ax[1] - ax[0] for ax in axes) if n > 1 else 1.0
    out = []
    for i in np.argsort(costs):
        if all(not _same_solution(pts[i], o, free, tol=1.5 * step) for o in out):
            out.append(pts[i])
        if len(out) >= keep:
            break
    return out


def _optimize(residuals, free, extent):
    """Przeszukanie siatką + wielostartowe dopasowanie lokalne. Zwraca (theta [°], jakobian lub None, sukces,
    optima) – optima: lokalne minima [(theta, RSS)] od najlepszego."""
    if least_squares is None:
        raise EngineError("Brak scipy.optimize – estymacja odwzorowania niemożliwa.")
    lon_c, lat_c, lat_min, lat_max, lon_span = extent
    lo, hi = _bounds(free, lon_c, lat_c, lon_span)
    guesses = _initial_guesses(free, lon_c, lat_c, lat_min, lat_max, lon_span)
    starts = [np.array(g, float) for g in guesses] + _grid_starts(residuals, free, extent, lo, hi)
    sols = []
    for x0 in starts:
        x0 = np.clip(np.array(x0, float), lo + 1e-6, hi - 1e-6)
        try:
            sol = least_squares(residuals, x0, bounds=(lo, hi), x_scale=1.0,
                                diff_step=1e-6, max_nfev=400)
        except (ValueError, FloatingPointError, np.linalg.LinAlgError):
            continue  # start nie prowadzi do rozwiązania – kolejny punkt startowy
        sols.append(sol)
    if not sols:
        return np.array(guesses[0], dtype=float), None, False, []
    sols.sort(key=lambda s: s.cost)
    return sols[0].x, sols[0].jac, True, [(s.x, 2.0 * s.cost) for s in sols]


def _param_std(jac, free, sigma0, dof) -> dict:
    if jac is None or dof <= 0:
        return {}
    try:
        cov = np.linalg.pinv(jac.T @ jac) * sigma0 ** 2
    except np.linalg.LinAlgError:
        return {}
    return {k: float(math.sqrt(max(cov[i, i], 0.0))) for i, k in enumerate(free)}


def _project(proj: ProjectionDef, lam, phi, p_rad):
    with np.errstate(all="ignore"):
        x, y = proj.func(lam, phi, p_rad)
    return np.column_stack([np.broadcast_to(x, lam.shape), np.broadcast_to(y, lam.shape)])


def _wrap_deg(v):
    return (v + 180.0) % 360.0 - 180.0


class _ProjectionFit:
    """Odwzorowanie-kandydat dopasowywane do obserwacji problemu (arkusz albo seria)."""

    def __init__(self, proj: ProjectionDef, lonlat_deg, problem):
        lonlat_deg = np.asarray(lonlat_deg, float)
        self.proj, self.problem = proj, problem
        self.lam = np.radians(lonlat_deg[:, 0])
        self.phi = np.radians(lonlat_deg[:, 1])
        lon_c, lat_c = float(np.mean(lonlat_deg[:, 0])), float(np.mean(lonlat_deg[:, 1]))
        self.center = (lon_c, lat_c)
        self.extent = (lon_c, lat_c, float(lonlat_deg[:, 1].min()), float(lonlat_deg[:, 1].max()),
                       float(np.ptp(lonlat_deg[:, 0])))
        self.fixed = _fixed_params(proj, lon_c)
        self.free = proj.free
        self.bounds = _bounds(self.free, lon_c, lat_c, self.extent[4])
        self.penalty = np.full(problem.n_res, problem.penalty)

    def params_rad(self, theta_deg):
        p = dict(self.fixed)
        for k, v in zip(self.free, theta_deg):
            p[k] = math.radians(float(v))
        return p

    def plane(self, p_rad):
        P = _project(self.proj, self.lam, self.phi, p_rad)
        if not np.all(np.isfinite(P)) or np.ptp(P, axis=0).max() <= 0:
            return None
        if self.problem.metric:
            k = _scale_factor(self.proj.func, p_rad, *self.center)
            if not np.isfinite(k) or k <= 0:
                return None
            P = P * (EARTH_RADIUS_M / k)
        return P

    def residuals(self, theta_deg, w=None):
        P = self.plane(self.params_rad(theta_deg))
        if P is None:
            return self.penalty
        r = self.problem.resid(P, w)
        return r if np.all(np.isfinite(r)) else self.penalty


def _rmse(res):
    return float(np.sqrt(np.mean(np.sum(res ** 2, axis=1)))) if len(res) else float("nan")


def _alternatives(c, f, theta, optima):
    """Inne lokalne minima o prawie równie dobrym dopasowaniu (ΔAICc < 2) – parametry niejednoznaczne."""
    out = []
    if len(optima) < 2 or not c.rss > 0:
        return out
    for th, rss_o in optima[1:]:
        d = f.problem.n_obs * math.log(rss_o / c.rss) if rss_o > 0 else float("inf")
        if d >= 2.0 or _same_solution(th, theta, f.free) or \
                any(_same_solution(th, [a[k] for k in f.free], f.free) for a, _ in out):
            continue
        out.append(({k: (_wrap_deg(float(v)) if k == "lon0" else float(v)) for k, v in zip(f.free, th)}, d))
        if len(out) >= 2:
            break
    return out


def _candidate(f: _ProjectionFit, theta, jac=None, success=True, optima=(), hypothesis=False) -> Candidate:
    prob, proj = f.problem, f.proj
    theta = np.asarray(theta, float)
    r = f.residuals(theta)
    rss = float(r @ r)
    n_free = 0 if hypothesis else len(f.free)
    k_total = prob.k_lin + n_free
    dof = prob.n_obs - k_total
    sigma0 = math.sqrt(rss / dof) if dof > 0 else float("nan")
    std = {} if hypothesis else _param_std(jac, f.free, sigma0, dof)
    p_rad = f.params_rad(theta)
    params_deg = {k: math.degrees(v) for k, v in p_rad.items()}
    if "lon0" in params_deg:
        params_deg["lon0"] = _wrap_deg(params_deg["lon0"])
    P = f.plane(p_rad)
    extra = {}
    if P is not None:
        A, t, res, extra = prob.details(P)
    elif hypothesis:
        raise EngineError("Odwzorowanie nie jest określone dla tych parametrów w obszarze punktów.")
    else:
        A, t, res = np.eye(2), np.zeros(2), np.zeros((prob.n_points, 2))
        success = False
    c = Candidate(
        key=proj.key, name=proj.name, family=proj.family, era=proj.era, note=proj.note,
        params_deg=params_deg, params_std_deg=std, n_free=n_free, rss=rss,
        sigma0_px=sigma0, aicc=aicc(rss, prob.n_obs, k_total), residuals_px=res,
        A=A, t=t, success=success, center=f.center, is_hypothesis=hypothesis, unit=prob.unit,
        theta=tuple(float(v) for v in theta), rmse=extra.get("rmse", _rmse(res)),
        sheet_rmse=extra.get("sheet_rmse"),
    )
    c.alternatives = _alternatives(c, f, theta, optima)
    return c


def fit_projection(proj: ProjectionDef, lonlat_deg: np.ndarray, pixels: np.ndarray = None,
                   mode: str = "helmert", problem=None) -> Candidate:
    problem = problem if problem is not None else _SheetProblem(pixels, mode)
    f = _ProjectionFit(proj, lonlat_deg, problem)
    if f.free:
        theta, jac, success, optima = _optimize(f.residuals, f.free, f.extent)
    else:
        theta, jac, success, optima = np.array([], dtype=float), None, True, []
    return _candidate(f, theta, jac, success, optima)


def reference_candidate(ref_xy: np.ndarray, pixels: np.ndarray = None, label: str = "", mode: str = "helmert",
                        problem=None) -> Candidate:
    prob = problem if problem is not None else _SheetProblem(pixels, mode)
    P = np.asarray(ref_xy, float)
    r = prob.resid(P)
    rss = float(r @ r)
    k = prob.k_lin
    dof = prob.n_obs - k
    A, t, res, extra = prob.details(P)
    return Candidate(
        key="reference", name=label, family="układ odniesienia", era="współczesny",
        note="Układ współrzędnych projektu, w którym zebrano punkty referencyjne (punkt odniesienia porównania).",
        params_deg={}, params_std_deg={}, n_free=0, rss=rss,
        sigma0_px=math.sqrt(rss / dof) if dof > 0 else float("nan"),
        aicc=aicc(rss, prob.n_obs, k), residuals_px=res, A=A, t=t, is_reference=True, unit=prob.unit,
        rmse=extra.get("rmse", _rmse(res)), sheet_rmse=extra.get("sheet_rmse"),
    )


# ---------------------------------------------------------------------------
#  Niepewność: profil wiarygodności i bootstrap
# ---------------------------------------------------------------------------

def _gauss_newton(func, x0, lo, hi, iters=6, h=1e-5):
    """Kilka kroków Gaussa–Newtona z różnicowym jakobianem i połowieniem kroku – szybkie dopasowanie od punktu
    bliskiego optimum (bootstrap, profil wiarygodności). Zwraca (x, reszty)."""
    x = np.clip(np.asarray(x0, float), lo, hi)
    r = func(x)
    cost = float(r @ r)
    for _ in range(iters):
        J = np.empty((len(r), len(x)))
        for j in range(len(x)):
            xj = x.copy()
            xj[j] += h
            J[:, j] = (func(xj) - r) / h
        try:
            dx = np.linalg.lstsq(J, -r, rcond=None)[0]
        except np.linalg.LinAlgError:
            break
        improved = False
        for s in (1.0, 0.5, 0.25, 0.125):
            xn = np.clip(x + s * dx, lo, hi)
            rn = func(xn)
            cn = float(rn @ rn)
            if cn < cost:
                x, r, improved = xn, rn, True
                rel = (cost - cn) / cost if cost > 0 else 0.0
                cost = cn
                break
        if not improved or rel < 1e-9:
            break
    return x, r


def _profile_end(prof, stat, theta_i, start, step, edge, d, max_double, bisect):
    """Granica przedziału w jednym kierunku d: kroki podwajane aż do przekroczenia progu, potem bisekcja.
    Zwraca (wartość, otwarty) – otwarty: granica przeszukiwania osiągnięta bez przekroczenia progu."""
    v_in, st_in = theta_i, start
    s, v_out = step, None
    for _ in range(max_double):
        v = theta_i + d * s
        if (v - edge) * d >= 0:
            v = edge
        rss, st = prof(v, st_in)
        if stat(rss) > CHI2_95:
            v_out = v
            break
        v_in, st_in = v, st
        if v == edge:
            break
        s *= 2.0
    if v_out is None:
        return v_in, True
    a, b = v_in, v_out
    for _ in range(bisect):
        m = 0.5 * (a + b)
        rss, st = prof(m, st_in)
        if stat(rss) > CHI2_95:
            b = m
        else:
            a, st_in = m, st
    return 0.5 * (a + b), False


def profile_intervals(f: _ProjectionFit, cand: Candidate, max_double=12, bisect=8) -> dict:
    """95 % przedziały ufności parametrów z profilu funkcji wiarygodności: parametr ustalany w kolejnych punktach
    coraz dalej od optimum, pozostałe dopasowywane od nowa; granica tam, gdzie n·ln(RSS/RSS_min) = χ²₁(0,95).
    W przeciwieństwie do błędu z jakobianu uwzględnia nieliniowość i płaskie doliny funkcji celu.
    Zwraca {parametr: (od, do, otwarty od, otwarty do)} – „otwarty”: granica przeszukiwania bez przekroczenia progu."""
    free = f.free
    if not free or least_squares is None or not cand.theta or not cand.rss > 0:
        return {}
    theta = np.array(cand.theta, float)
    lo, hi = f.bounds
    n_obs, rss0 = f.problem.n_obs, cand.rss

    def stat(rss):
        return n_obs * math.log(rss / rss0) if rss > 0 and np.isfinite(rss) else float("inf")

    out = {}
    for i, key in enumerate(free):
        others = [j for j in range(len(free)) if j != i]

        def prof(v, start, i=i, others=others):
            th = theta.copy()
            th[i] = v
            if not others:
                r = f.residuals(th)
                return float(r @ r), start
            def res(th_o):
                th[others] = th_o
                return f.residuals(th)
            x, r = _gauss_newton(res, start, lo[others], hi[others], iters=8)
            return float(r @ r), x

        s0 = cand.params_std_deg.get(key, float("nan"))
        step = min(max(s0 if np.isfinite(s0) else 0.5, 0.02), 10.0)
        v_lo, o_lo = _profile_end(prof, stat, theta[i], theta[others], step, lo[i], -1.0, max_double, bisect)
        v_hi, o_hi = _profile_end(prof, stat, theta[i], theta[others], step, hi[i], 1.0, max_double, bisect)
        if key == "lon0":
            shift = _wrap_deg(theta[i]) - theta[i]
            v_lo, v_hi = v_lo + shift, v_hi + shift
        out[key] = (float(v_lo), float(v_hi), o_lo, o_hi)
    return out


def _boot_round(est, fits, cands, w):
    """Jedno losowanie bootstrapowe: (AICc kandydatów, parametry [deg] albo None)."""
    prob = est.problem
    scores, thetas = [], []
    for c in cands:
        if c.is_reference:
            r = prob.resid(est.ref_plane, w)
            k, th = prob.k_lin, None
        else:
            f = fits[c.key]
            if f.free:
                lo, hi = f.bounds
                th, r = _gauss_newton(lambda x, f=f: f.residuals(x, w), c.theta, lo, hi, iters=4)
            else:
                r, th = f.residuals(np.array([]), w), None
            k = prob.k_lin + len(f.free)
        a = aicc(float(r @ r), prob.n_obs, k)
        scores.append(a if np.isfinite(a) else np.inf)
        thetas.append(th)
    return np.array(scores), thetas


def _resample_weights(rng, n, groups=None, min_distinct=3):
    """Krotności punktów w losowaniu ze zwracaniem. Seria: losowanie warstwowe w obrębie każdego arkusza (arkusz
    zachowuje liczbę punktów), powtarzane, dopóki arkusz nie ma co najmniej min_distinct różnych punktów – inaczej
    arkusz bez zszycia z kilkoma punktami traci wyznaczalność transformacji (warunkowy bootstrap)."""
    if groups is None:
        return rng.multinomial(n, np.full(n, 1.0 / n)).astype(float)
    w = np.zeros(n)
    for g in np.unique(groups):
        idx = np.flatnonzero(groups == g)
        m = len(idx)
        need = min(min_distinct, m)
        for _try in range(100):
            draw = rng.multinomial(m, np.full(m, 1.0 / m))
            if np.count_nonzero(draw) >= need:
                break
        w[idx] = draw
    return w


def bootstrap_ranking(est: EstimationResult, fits: dict, runs=BOOTSTRAP_RUNS, seed=0, max_cands=6, delta=10.0):
    """Stabilność rankingu: punkty losowane ze zwracaniem (runs razy), czołowi kandydaci (ΔAICc < delta)
    dopasowywani od swoich optimów. Wynik: udział zwycięstw (boot_share) i 95 % przedziały percentylowe
    parametrów (boot_ci_deg)."""
    prob = est.problem
    cands = [c for c in est.candidates if c.success and not c.is_hypothesis and np.isfinite(c.delta_aicc)
             and c.delta_aicc < delta and (c.is_reference or c.key in fits)][:max_cands]
    if not cands or least_squares is None:
        return
    rng = np.random.default_rng(seed)
    groups = getattr(prob, "sheet_of", None)
    wins = np.zeros(len(cands))
    samples = [[] for _ in cands]
    done = 0
    for _ in range(runs):
        w = _resample_weights(rng, prob.n_points, groups, 2 if getattr(prob, "mode", "") == "helmert" else 3)
        if np.count_nonzero(w) < 5:
            continue
        try:
            scores, thetas = _boot_round(est, fits, cands, w)
        except (EngineError, ValueError, FloatingPointError, np.linalg.LinAlgError):
            continue                            # losowanie bez punktów któregoś arkusza – układ nieoznaczony
        if not np.isfinite(scores).any():
            continue
        wins[int(np.argmin(scores))] += 1
        for j, th in enumerate(thetas):
            if th is not None:
                samples[j].append(th)
        done += 1
    est.boot_runs = done
    if done:
        _store_bootstrap(cands, wins / done, samples, fits)


def _store_bootstrap(cands, shares, samples, fits):
    for c, share, smp in zip(cands, shares, samples):
        c.boot_share = float(share)
        if smp and not c.is_reference:
            arr = np.array(smp)
            for j, k in enumerate(fits[c.key].free):
                col = _wrap_deg(arr[:, j]) if k == "lon0" else arr[:, j]
                c.boot_ci_deg[k] = (float(np.percentile(col, 2.5)), float(np.percentile(col, 97.5)))


def _drop_alternatives_inside_ci(c):
    """Minimum wewnątrz przedziału z profilu to ta sama płaska dolina, a nie drugie rozwiązanie."""
    if not c.params_ci_deg:
        return
    c.alternatives = [(alt, d) for alt, d in c.alternatives
                      if not all(k in c.params_ci_deg and
                                 c.params_ci_deg[k][0] - 1e-6 <= v <= c.params_ci_deg[k][1] + 1e-6
                                 for k, v in alt.items())]


# ---------------------------------------------------------------------------
#  Komunikaty
# ---------------------------------------------------------------------------

def _discrimination_messages(ext, spread):
    msgs = []
    if ext < 2.0:
        msgs.append(("Zasięg punktów to tylko ~{ext}°. Na tak małym obszarze różnice między odwzorowaniami "
                     "są zwykle mniejsze niż błędy rysunku mapy – wynik ma charakter orientacyjny.",
                     {"ext": num(ext, 1)}))
    if spread < 0.10:
        msgs.append(("Błędy σ₀ wszystkich kandydatów różnią się o mniej niż {pct}% – "
                     "dane nie pozwalają wiarygodnie rozróżnić odwzorowań.", {"pct": f"{spread * 100:.0f}"}))
    return msgs, not msgs


def _anisotropy_messages(ref_xy, pixels):
    """Anizotropia skali (skurcz papieru): czy afiniczne dopasowanie układu odniesienia jest wyraźnie lepsze?"""
    n = len(pixels)
    _, _, rh = _fit_plane(ref_xy, pixels, "helmert")
    _, _, ra = _fit_plane(ref_xy, pixels, "affine")
    a_h = aicc(float(np.sum(rh ** 2)), 2 * n, 4)
    a_a = aicc(float(np.sum(ra ** 2)), 2 * n, 6)
    msgs = []
    if np.isfinite(a_h) and np.isfinite(a_a) and a_h - a_a > 10:
        msgs.append(("Dane wykazują anizotropię skali (nierównomierny skurcz papieru, ΔAICc = {d}). W trybie Helmerta "
                     "odwzorowania z parametrem zmieniającym proporcje siatki (np. walcowe z równoleżnikiem "
                     "standardowym) mogą wygrywać pozornie – użyj dopasowania afinicznego.", {"d": num(a_h - a_a, 1)}))
    return msgs


def _best_candidate_messages(b, labels):
    msgs = []
    e = np.hypot(b.residuals_px[:, 0], b.residuals_px[:, 1])
    if np.isfinite(b.sigma0_px) and b.sigma0_px > 0:
        suspects = [i for i in np.argsort(-e) if e[i] / b.sigma0_px > 3.0]
        if suspects:
            ids = ", ".join(f"#{labels[i] if labels else i + 1}" for i in suspects[:5])
            msgs.append(("Punkty o dużych resztach względem najlepszego odwzorowania: {ids}. "
                         "Błędy grube silnie zniekształcają parametry odwzorowania – sprawdź je w zakładce Analiza "
                         "i rozważ wyłączenie przed ponowną estymacją.", {"ids": ids}))
    open_ci = [k for k, ci in b.params_ci_deg.items() if ci[2] or ci[3]]
    undetermined = [k for k, s in b.params_std_deg.items() if s > 10.0 or k in open_ci]
    if undetermined:
        msgs.append(("Słabo wyznaczone parametry najlepszego kandydata: {params} (błąd > 10° albo przedział ufności "
                     "bez granicy). Prawdopodobnie nie mają wpływu na geometrię w tym zasięgu.",
                     {"params": [PARAM_LABELS.get(k, k) for k in undetermined]}))
    return msgs


def _uncertainty_messages(est):
    msgs = []
    b = est.best
    if b is None:
        return msgs
    if est.boot_runs and np.isfinite(b.boot_share) and b.boot_share < 0.5:
        rivals = sorted((c for c in est.candidates if c is not b and np.isfinite(c.boot_share) and c.boot_share >= 0.1),
                        key=lambda c: -c.boot_share)
        msgs.append(("Ranking niestabilny: w {n} losowaniach punktów (bootstrap) najlepsze odwzorowanie wygrywa tylko "
                     "w {pct}% przypadków. Często wygrywają też: {names}.",
                     {"n": str(est.boot_runs), "pct": f"{b.boot_share * 100:.0f}",
                      "names": [c.name for c in rivals[:3]] or ["–"]}))
    if b.alternatives:
        alt, d = b.alternatives[0]
        txt = ", ".join(f"{k} = {num(v, 2)}°" for k, v in alt.items())
        msgs.append(("Najlepsze odwzorowanie ma drugie, prawie równie dobre rozwiązanie ({alt}, ΔAICc = {d}) – "
                     "parametry siatki nie są jednoznaczne.", {"alt": txt, "d": num(d, 1)}))
    return msgs


# ---------------------------------------------------------------------------
#  Estymacja: arkusz i seria
# ---------------------------------------------------------------------------

def _fit_all(prob, lonlat_deg, keys, progress, steps):
    defs = [p for p in PROJECTIONS if keys is None or p.key in keys]
    fits, cands = {}, []
    for i, proj in enumerate(defs):
        if prob.n_obs - (prob.k_lin + len(proj.free)) <= 1:
            continue
        f = _ProjectionFit(proj, lonlat_deg, prob)
        fits[proj.key] = f
        if f.free:
            theta, jac, success, optima = _optimize(f.residuals, f.free, f.extent)
        else:
            theta, jac, success, optima = np.array([], dtype=float), None, True, []
        cands.append(_candidate(f, theta, jac, success, optima))
        if progress:
            progress(i + 1, steps)
    return fits, cands


def _uncertainty(est, fits, progress, steps):
    """Profil wiarygodności dla czołowych kandydatów (ΔAICc < 4) i bootstrap rankingu."""
    top = [c for c in est.candidates if c.success and not c.is_reference and c.n_free and np.isfinite(c.delta_aicc)
           and c.delta_aicc < 4.0][:3]
    for c in top:
        c.params_ci_deg = profile_intervals(fits[c.key], c)
        _drop_alternatives_inside_ci(c)
    if progress:
        progress(steps - 1, steps)
    bootstrap_ranking(est, fits)
    if progress:
        progress(steps, steps)


def _estimate(prob, lonlat_deg, ref_xy, ref_label, mode, keys, progress, labels, uncertainty):
    n_defs = sum(1 for p in PROJECTIONS if keys is None or p.key in keys)
    steps = n_defs + (2 if uncertainty else 0)
    fits, cands = _fit_all(prob, lonlat_deg, keys, progress, steps)
    ref_plane = None
    if ref_xy is not None:
        ref_plane = np.asarray(ref_xy, float)
        cands.append(reference_candidate(ref_plane, label=ref_label or "Układ odniesienia", problem=prob))

    _rank(cands)
    center = (float(np.mean(lonlat_deg[:, 0])), float(np.mean(lonlat_deg[:, 1])))
    for c in cands:
        c.center = center

    sig = [c.sigma0_px for c in cands if np.isfinite(c.sigma0_px) and not c.is_reference and c.success]
    spread = (max(sig) / min(sig) - 1.0) if sig and min(sig) > 0 else 0.0

    lon_rng = (float(lonlat_deg[:, 0].min()), float(lonlat_deg[:, 0].max()))
    lat_rng = (float(lonlat_deg[:, 1].min()), float(lonlat_deg[:, 1].max()))
    ext = max(lon_rng[1] - lon_rng[0], lat_rng[1] - lat_rng[0])
    msgs, discriminable = _discrimination_messages(ext, spread)
    est = EstimationResult(cands, mode, prob.n_points, lon_rng, lat_rng, discriminable, spread, msgs,
                           lonlat=lonlat_deg, pixels=getattr(prob, "pixels", None), unit=prob.unit, problem=prob,
                           ref_plane=ref_plane)
    if uncertainty:
        _uncertainty(est, fits, progress, steps)
    if mode == "helmert" and ref_xy is not None and prob.n_points >= 5 and isinstance(prob, _SheetProblem):
        msgs += _anisotropy_messages(np.asarray(ref_xy, float), prob.pixels)
    if prob.n_points < 15:
        msgs.append(("Mała liczba punktów (< 15) – parametry odwzorowania mogą być słabo wyznaczone.", {}))
    b = est.best
    if b is not None:
        msgs += _best_candidate_messages(b, labels)
        msgs += _uncertainty_messages(est)
    return est


def estimate_projections(lonlat_deg, pixels, ref_xy=None, ref_label=None,
                         mode: str = "helmert", keys=None, progress=None, labels=None,
                         uncertainty: bool = True) -> EstimationResult:
    lonlat_deg = np.asarray(lonlat_deg, dtype=float)
    pixels = np.asarray(pixels, dtype=float)
    n = len(pixels)
    min_pts = 5 if mode == "helmert" else 6
    if n < min_pts:
        raise EngineError("Estymacja odwzorowania wymaga minimum {k} aktywnych punktów (zalecane > 15).", k=min_pts)
    return _estimate(_SheetProblem(pixels, mode), lonlat_deg, ref_xy, ref_label, mode, keys, progress, labels,
                     uncertainty)


def estimate_series_projections(sheets, lonlat_deg, ref_xy_m=None, ref_label=None, mode: str = "affine",
                                seam_weight=None, keys=None, progress=None, uncertainty: bool = True,
                                nodes=None, ties=None) -> EstimationResult:
    """Odwzorowanie wspólne dla serii arkuszy (block.BlockSheet): jedna płaszczyzna odwzorowania, transformacja na
    arkusz, narożniki ramek i punkty wiążące wiążą arkusze. lonlat_deg – (λ, φ) punktów dopasowania wszystkich
    arkuszy po kolei (jak sheet.src), ref_xy_m – te same punkty w układzie biblioteki [m] (kandydat referencyjny)."""
    lonlat_deg = np.asarray(lonlat_deg, dtype=float)
    prob = SeriesProblem(sheets, mode, seam_weight, nodes=nodes, ties=ties)
    if len(lonlat_deg) != prob.n_points:
        raise EngineError("Liczba współrzędnych geograficznych nie zgadza się z liczbą punktów arkuszy.")
    if prob.n_points < 6:
        raise EngineError("Estymacja odwzorowania wymaga minimum {k} aktywnych punktów (zalecane > 15).", k=6)
    labels = [f"{s.label}/{(s.names[j] if j < len(s.names) and s.names[j] else j + 1)}"
              for s in sheets for j in range(len(s.src))]
    est = _estimate(prob, lonlat_deg, ref_xy_m, ref_label, mode, keys, progress, labels, uncertainty)
    est.series = {"sheets": [s.label for s in sheets], "seam_weight": prob.seam_weight,
                  "ties": prob.n_ties, "seams": prob.n_seams}
    return est


def _rank(cands):
    """ΔAICc, wagi Akaike i sortowanie kandydatów (w miejscu)."""
    finite = [c.aicc for c in cands if np.isfinite(c.aicc) and c.success]
    best = min(finite) if finite else float("nan")
    for c in cands:
        c.delta_aicc = c.aicc - best if np.isfinite(c.aicc) else float("nan")
    rel = np.array([math.exp(-0.5 * c.delta_aicc) if np.isfinite(c.delta_aicc) else 0.0 for c in cands])
    tot = rel.sum()
    for c, w in zip(cands, rel):
        c.weight = float(w / tot) if tot > 0 else float("nan")
    cands.sort(key=lambda c: (not c.success, c.aicc if np.isfinite(c.aicc) else float("inf")))


# ---------------------------------------------------------------------------
#  Test hipotezy: odwzorowanie z parametrami ustalonymi przez użytkownika
# ---------------------------------------------------------------------------

def hypothesis_params(key):
    """Parametry, które użytkownik może ustalić (wpływające na kształt siatki)."""
    return tuple(PROJECTIONS_BY_KEY[key].free)


def evaluate_hypothesis(key, params_deg, lonlat_deg, pixels=None, mode="helmert", problem=None) -> Candidate:
    """Ocena odwzorowania o ustalonych parametrach – dopasowywana jest tylko transformacja płaska
    (arkusz) albo transformacje arkuszy (seria – problem=SeriesProblem)."""
    proj = PROJECTIONS_BY_KEY[key]
    lonlat_deg = np.asarray(lonlat_deg, float)
    prob = problem if problem is not None else _SheetProblem(np.asarray(pixels, float), mode)
    f = _ProjectionFit(proj, lonlat_deg, prob)
    lon_c, lat_c = f.center
    defaults = {"lon0": lon_c, "lat0": lat_c, "lat1": lat_c, "lat2": lat_c}
    theta = []
    for k in proj.free:
        v = params_deg.get(k)
        theta.append(float(v) if v is not None and np.isfinite(v) else defaults[k])
    return _candidate(f, theta, hypothesis=True)


def add_hypothesis(est, key, params_deg) -> Candidate:
    """Dodaje (lub zastępuje) hipotezę danego odwzorowania w rankingu i przelicza wagi."""
    if est.lonlat is None or (est.pixels is None and est.problem is None):
        raise EngineError("Brak danych estymacji.")
    cand = evaluate_hypothesis(key, params_deg, est.lonlat, est.pixels, est.fit_mode, problem=est.problem)
    est.candidates = [c for c in est.candidates if not (c.is_hypothesis and c.key == key)]
    est.candidates.append(cand)
    _rank(est.candidates)
    return cand


# Historyczne środki odwzorowań – obserwatoria i punkty początkowe triangulacji (współrzędne przybliżone, ±1′).
# Odwzorowanie z ustalonym środkiem ma mniej parametrów, więc AICc je premiuje, jeśli hipoteza jest trafna.
HISTORICAL_CENTRES = [
    ("Paryż – Obserwatorium Paryskie", 2.3372, 48.8364),
    ("Greenwich – Obserwatorium Królewskie", 0.0, 51.4772),
    ("Berlin – obserwatorium (Encke, 1835)", 13.3947, 52.5036),
    ("Rauenberg – punkt początkowy triangulacji pruskiej", 13.3680, 52.4533),
    ("Wrocław – Wieża Matematyczna Uniwersytetu", 17.0344, 51.1139),
    ("Praga – obserwatorium Klementinum", 14.4167, 50.0864),
    ("Wiedeń – obserwatorium uniwersyteckie", 16.3819, 48.2097),
    ("Kraków – obserwatorium UJ", 19.9594, 50.0639),
    ("Warszawa – obserwatorium UW", 21.0283, 52.2183),
    ("Królewiec – obserwatorium Bessela", 20.4944, 54.7142),
    ("Wilno – obserwatorium uniwersyteckie", 25.2875, 54.6825),
    ("Pułkowo – obserwatorium", 30.3284, 59.7719),
    ("Kopenhaga – Rundetaarn", 12.5756, 55.6819),
    # punkty początkowe układów katastralnych i triangulacji (Wiedeń – EPSG:8045 St. Stephen Grid, λ 34°02′27,32″ Ferro;
    # Lwów – kopiec Unii Lubelskiej 49°50′53,95″ N 24°02′22,05″ E; Sucha Góra – Lamparska, Danch, Land 10(2):109, 2021)
    ("Wiedeń – katedra św. Szczepana (wieża południowa)", 16.3743, 48.2088),
    ("Lwów – kopiec Unii Lubelskiej", 24.0395, 49.8483),
    ("Budapeszt – Gellérthegy", 19.0486, 47.4860),
    ("Sucha Góra (Trockenberg) – Bytom, Tarnowskie Góry", 18.8772, 50.4122),
]

# parametry odwzorowania ustalane przez środek: (λ₀ ← długość, inny parametr ← szerokość)
CENTRE_PARAMS = {
    "cassini": ("lon0",), "tmerc": ("lon0",), "sinusoidal": ("lon0",), "poly": ("lon0",),
    "bonne": ("lon0", "lat1"), "laea": ("lon0", "lat0"), "stere": ("lon0", "lat0"), "aeqd": ("lon0", "lat0"),
}


def centre_params(key, lon, lat):
    keys = CENTRE_PARAMS[key]
    return {k: (lon if k == "lon0" else lat) for k in keys}


def centre_hypotheses(est, keys=None, centres=None, progress=None):
    """Ocena hipotez „odwzorowanie ze środkiem w historycznym obserwatorium”. Nie zmienia rankingu est.
    Zwraca listę słowników (centre, key, cand, delta – ΔAICc względem najlepszego, delta_free – względem
    swobodnego dopasowania tego odwzorowania) posortowaną wg AICc."""
    if est is None or est.best is None or est.lonlat is None:
        return []
    centres = HISTORICAL_CENTRES if centres is None else centres
    keys = [k for k in (keys or CENTRE_PARAMS) if k in CENTRE_PARAMS]
    best_aicc = min(c.aicc for c in est.candidates if c.success and np.isfinite(c.aicc))
    out, seen = [], {}
    total, i = len(centres) * len(keys), 0
    for name, lon, lat in centres:
        for key in keys:
            i += 1
            params = centre_params(key, lon, lat)
            sig = (key, tuple(round(v, 6) for v in params.values()))
            try:
                cand = seen[sig] if sig in seen else evaluate_hypothesis(
                    key, params, est.lonlat, est.pixels, est.fit_mode, problem=est.problem)
            except EngineError:
                continue
            seen[sig] = cand
            if not np.isfinite(cand.aicc):
                continue
            free = est.free_fit(key)
            out.append({"centre": name, "lon": lon, "lat": lat, "key": key, "cand": cand,
                        "delta": cand.aicc - best_aicc,
                        "delta_free": cand.aicc - free.aicc if free is not None and np.isfinite(free.aicc) else float("nan")})
            if progress is not None:
                progress(i, total)
    for r in out:                                   # przewaga nad innymi środkami w tym samym odwzorowaniu
        others = [q["cand"].aicc for q in out if q["key"] == r["key"] and q["centre"] != r["centre"]]
        r["margin"] = min(others) - r["cand"].aicc if others else float("inf")
    out.sort(key=lambda r: r["cand"].aicc)
    return out


def centre_verdict(rows):
    """(wiersz, status): "supported" – środek zgodny z danymi (ΔAICc < 2), lepszy od swobodnego dopasowania
    i wyraźnie (ΔAICc ≥ 2) lepszy od innych obserwatoriów w tym odwzorowaniu; "ambiguous" – zgodny, ale dane nie
    rozróżniają środków (mały zasięg – każdy pobliski środek pasuje); "none" – żaden nie pasuje."""
    ok = [r for r in rows if r["delta"] < 2 and r["delta_free"] < 0]
    if not ok:
        return None, "none"
    top = [r for r in ok if r["margin"] >= 2]
    return (top[0], "supported") if top else (ok[0], "ambiguous")


def candidate_params_text(c) -> str:
    """Parametry kandydata do CSV: k=wartość±błąd CI95[od;do] (* – przedział bez granicy), [deg]."""
    out = []
    for k, v in c.params_deg.items():
        t = f"{k}={v:.4f}"
        s = c.params_std_deg.get(k)
        if s is not None:
            t += f"±{s:.4f}"
        ci = c.params_ci_deg.get(k)
        if ci:
            t += f" CI95[{ci[0]:.4f};{ci[1]:.4f}]" + ("*" if ci[2] or ci[3] else "")
        out.append(t)
    return "; ".join(out)


# Zestawy parametrów znanych map (λ₀ podana względem wskazanego południka zerowego).
PRESETS = [
    {"id": "tkkp", "name": "Topograficzna Karta Królestwa Polskiego (1843)", "key": "bonne",
     "params": {"lon0": "38°42′30″", "lat1": "52°"}, "meridian": "Ferro",
     "source": "Bonne; południk warszawski 38°42′30″ E Ferro (= 21°02′30″ E Gr.), φ₁ = 52° N. "
               "Kuna, Panecki, Zawadzki 2024, IJGI 13(7):249; Olszewicz."},
    {"id": "etatmajor", "name": "Carte de l'État-major (1:80 000)", "key": "bonne",
     "params": {"lon0": "0°", "lat1": "45°"}, "meridian": "Paryż",
     "source": "Bonne; południk paryski, równoleżnik 50 gradów (45° N)."},
    {"id": "dufour", "name": "Mapa Dufoura (Szwajcaria, 1:100 000)", "key": "bonne",
     "params": {"lon0": "7°26′22.5″", "lat1": "46°57′08.66″"}, "meridian": "Greenwich",
     "source": "Bonne; środek w dawnym obserwatorium w Bernie."},
    {"id": "cassini", "name": "Carte de Cassini (XVIII w.)", "key": "cassini",
     "params": {"lon0": "0°"}, "meridian": "Paryż",
     "source": "Cassini–Soldner; południk paryski."},
]


def meridian_offset(name):
    """Długość południka zerowego względem Greenwich [deg] (Greenwich = 0)."""
    for n, off in PRIME_MERIDIANS:
        if n == name:
            return off
    return 0.0


_ANGLE_ALLOWED = set("0123456789 .,°º'′\"″")


def parse_angle(text) -> float:
    """Kąt w stopniach: 21.0417, -17.6667, 38°42′30″, 38 42 30, 52°30'N, 17°40′ W, 21,5."""
    import re
    if text is None:
        raise ValueError("pusty kąt")
    t = str(text).strip().upper()
    if not t:
        raise ValueError("pusty kąt")
    sign = 1.0
    if t[-1] in "NSEW":
        if t[-1] in "SW":
            sign = -1.0
        t = t[:-1].strip()
    if t.startswith("-"):
        sign = -sign
        t = t[1:].strip()
    elif t.startswith("+"):
        t = t[1:].strip()
    if not t or any(ch not in _ANGLE_ALLOWED for ch in t):
        raise ValueError(f"niepoprawny zapis kąta: {text}")
    nums = re.findall(r"\d+(?:[.,]\d+)?", t)
    if not nums or len(nums) > 3:
        raise ValueError(f"niepoprawny zapis kąta: {text}")
    vals = [float(x.replace(",", ".")) for x in nums]
    if len(vals) > 1 and (vals[1] >= 60 or (len(vals) > 2 and vals[2] >= 60)):
        raise ValueError(f"minuty/sekundy poza zakresem: {text}")
    deg = vals[0] + (vals[1] / 60.0 if len(vals) > 1 else 0.0) + (vals[2] / 3600.0 if len(vals) > 2 else 0.0)
    return sign * deg


def prime_meridian_variants(lon_greenwich: float) -> list:
    """Długość λ₀ wyrażona względem historycznych południków zerowych."""
    out = []
    for name, off in PRIME_MERIDIANS:
        v = (lon_greenwich - off + 180.0) % 360.0 - 180.0
        out.append((name, v))
    return out


def format_dms(value: float, pos: str = "E", neg: str = "W") -> str:
    if not np.isfinite(value):
        return "–"
    hemi = pos if value >= 0 else neg
    v = abs(value)
    d = int(v)
    m_f = (v - d) * 60.0
    m = int(m_f)
    s = (m_f - m) * 60.0
    if s >= 59.95:
        s = 0.0
        m += 1
    if m >= 60:
        m = 0
        d += 1
    sec = f"{s:04.1f}".replace(".", decimal_sep())
    return f"{d}°{m:02d}′{sec}″ {hemi}"


def graticule_lines(cand: Candidate, lon_range, lat_range, step_deg: float, samples: int = 60) -> list:
    """Linie siatki geograficznej (południki i równoleżniki) w pikselach mapy dawnej.

    Zwraca listę (typ, wartość [deg], tablica (m, 2)).
    """
    lo0 = math.floor(lon_range[0] / step_deg) * step_deg
    lo1 = math.ceil(lon_range[1] / step_deg) * step_deg
    la0 = math.floor(lat_range[0] / step_deg) * step_deg
    la1 = math.ceil(lat_range[1] / step_deg) * step_deg
    la0, la1 = max(la0, -89.0), min(la1, 89.0)
    lines = []
    lats = np.linspace(la0, la1, samples)
    for lon in np.arange(lo0, lo1 + step_deg * 0.5, step_deg):
        xy = cand.to_pixels(np.full_like(lats, lon), lats)
        if np.all(np.isfinite(xy)):
            lines.append(("meridian", float(lon), xy))
    lons = np.linspace(lo0, lo1, samples)
    for lat in np.arange(la0, la1 + step_deg * 0.5, step_deg):
        xy = cand.to_pixels(lons, np.full_like(lons, lat))
        if np.all(np.isfinite(xy)):
            lines.append(("parallel", float(lat), xy))
    return lines


def graticule_label(value: float, pos: str, neg: str) -> str:
    """Etykieta linii siatki, np. 52°30′N (sekundy tylko gdy niezerowe)."""
    hemi = pos if value >= 0 else neg
    total = round(abs(value) * 3600)
    d, rem = divmod(total, 3600)
    m, sec = divmod(rem, 60)
    out = f"{d}°"
    if m or sec:
        out += f"{m:02d}′"
    if sec:
        out += f"{sec:02d}″"
    return out + hemi


def step_label(step: float) -> str:
    return graticule_label(step, "", "")


def auto_graticule_step(lon_range, lat_range) -> float:
    span = max(lon_range[1] - lon_range[0], lat_range[1] - lat_range[0], 1e-6)
    for s in (1 / 60, 2 / 60, 5 / 60, 10 / 60, 15 / 60, 20 / 60, 0.5, 1, 2, 5, 10, 15, 30):
        if span / s <= 8:
            return s
    return 30.0
