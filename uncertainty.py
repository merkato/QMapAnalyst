"""
Mapa niepewności położenia po rektyfikacji wydawnictwa (raster „wiarygodność”).

Średni błąd położenia punktu mozaiki (promieniowy, σ_r = √(σx² + σy²), metry):

    σ_r²(x) = σ²_param(x) + 2·[c₀ + σ²_krig(x)]

* σ²_param – propagacja kowariancji parametrów transformacji arkusza z wyrównania blokowego, c₀·tr(B·Q·Bᵀ);
  rośnie w arkuszach słabo wyznaczonych i przy ekstrapolacji poza punkty dopasowania. Wariancja jednostkowa
  to samorodek c₀, nie σ₀²: σ₀ zawiera też składową skorelowaną, którą opisuje już człon krigingu;
* c₀ – efekt samorodka wariogramu reszt (błąd losowy rysunku, nieusuwalny korekcją);
* σ²_krig – wariancja krigingu zwykłego składowej skorelowanej przestrzennie pola reszt (model wykładniczy
  z wariogramu, samorodek traktowany jako błąd pomiaru). Korekcja (TPS) interpoluje to pole – σ²_krig to
  niepewność tej interpolacji: małe przy punktach, rośnie do progu c₁ z dala od nich.
  Bez korekcji (metoda „none”) pole nie jest usuwane: σ²_krig = c₁.

Siatka obliczeniowa jest zgrubna (domyślnie ≤ 400 komórek na dłuższy bok) – niepewność zmienia się powoli.
Poza liniami cięcia arkuszy – nodata.
"""

import math
import os

import numpy as np

from . import math_engine as me
from . import rectify as rc

NODATA = -9999.0
MAX_CELLS = 400


def _variogram(plan):
    """(c₀, c₁, zasięg) wariogramu reszt w metrach; przy zbyt małej liczbie punktów – sam samorodek."""
    P = np.asarray(plan.gcp_pos, float) * plan.unit_m
    E = np.asarray(plan.gcp_err, float) * plan.unit_m
    vg = me.residual_variogram(P, E)
    if vg is None:
        return float(np.mean(E ** 2)) if len(E) else 0.0, 0.0, 0.0, None
    return vg["nugget"], vg["psill"], vg["range"], vg


def kriging_variance(P, Q, nugget, psill, rng, chunk=2000):
    """Wariancja krigingu zwykłego składowej gładkiej (bez samorodka) w punktach Q, dane w P.
    Kowariancja C(h) = c₁·exp(−3h/a); na przekątnej danych + c₀ (błąd pomiaru)."""
    P, Q = np.asarray(P, float), np.asarray(Q, float)
    n = len(P)
    if psill <= 0 or rng <= 0 or n == 0:
        return np.zeros(len(Q))
    d = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1])
    K = np.empty((n + 1, n + 1))
    K[:n, :n] = psill * np.exp(-3.0 * d / rng) + nugget * np.eye(n)
    K[n, :n] = K[:n, n] = 1.0
    K[n, n] = 0.0
    Kinv = np.linalg.pinv(K)
    out = np.empty(len(Q))
    for a in range(0, len(Q), chunk):
        q = Q[a:a + chunk]
        dq = np.hypot(P[:, None, 0] - q[None, :, 0], P[:, None, 1] - q[None, :, 1])
        k = np.vstack([psill * np.exp(-3.0 * dq / rng), np.ones((1, len(q)))])
        sol = Kinv @ k                                   # [λ; μ]
        out[a:a + chunk] = psill - (sol * k).sum(axis=0)
    return np.clip(out, 0.0, psill)


def _param_variance(plan, sp, cells, inside, nugget, samples=21):
    """σ²_param w komórkach wewnątrz arkusza: próbkowanie siatką (u, v) ramki w skanie i interpolacja liniowa."""
    from scipy.interpolate import griddata
    blk = plan.block
    if blk is None or not blk.qxx:
        return np.zeros(int(inside.sum()))
    i = blk.sheets.index(sp.sheet) if sp.sheet in blk.sheets else None
    if i is None:
        return np.zeros(int(inside.sum()))
    u, v = np.meshgrid(np.linspace(0, 1, samples), np.linspace(0, 1, samples))
    src = rc.bilinear(np.asarray(sp.sheet.frame, float), u.ravel(), v.ravel())
    s0 = blk.sigma0
    var = blk.position_variance(i, src) * (nugget / s0 ** 2 if s0 and math.isfinite(s0) else 0.0)
    pos = sp.func(src) * plan.unit_m
    q = cells[inside]
    out = griddata(pos, var, q, method="linear")
    bad = ~np.isfinite(out)
    if bad.any():
        out[bad] = griddata(pos, var, q[bad], method="nearest")
    return out


def uncertainty_grid(plan, max_cells=MAX_CELLS):
    """Raster σ_r [m]: (tablica H×W z NODATA poza arkuszami, geotransformacja w jednostkach układu, opis)."""
    rings = [np.asarray(sp.ring, float) for sp in plan.sheets]
    allr = np.vstack(rings)
    x0, y0 = allr.min(axis=0)
    x1, y1 = allr.max(axis=0)
    res = max(x1 - x0, y1 - y0) / max_cells
    W, H = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    xs = x0 + (np.arange(W) + 0.5) * res
    ys = y1 - (np.arange(H) + 0.5) * res
    X, Y = np.meshgrid(xs, ys)
    cells = np.column_stack([X.ravel(), Y.ravel()])
    out = np.full(len(cells), NODATA)
    taken = np.zeros(len(cells), bool)
    nugget, psill, rng, vg = _variogram(plan)
    cm = cells * plan.unit_m
    for sp, ring in zip(plan.sheets, rings):            # kolejność priorytetu – jak przycięcie mozaiki
        inside = _inside(cells, ring) & ~taken
        if not inside.any():
            continue
        taken |= inside
        out[inside] = _param_variance(plan, sp, cm, inside, nugget)
    mask = taken
    if plan.correction.method == "none":
        smooth = np.full(int(mask.sum()), psill)
    else:
        smooth = kriging_variance(np.asarray(plan.gcp_pos, float) * plan.unit_m, cm[mask], nugget, psill, rng)
    out[mask] = np.sqrt(out[mask] + 2.0 * (nugget + smooth))
    info = {"nugget": nugget, "psill": psill, "range": rng, "variogram": vg,
            "median": float(np.median(out[mask])) if mask.any() else float("nan"),
            "p95": float(np.percentile(out[mask], 95)) if mask.any() else float("nan")}
    return out.reshape(H, W), (x0, res, 0.0, y1, 0.0, -res), info


def _inside(cells, ring):
    from .publication_rectify import _point_in_poly
    return _point_in_poly(cells[:, 0], cells[:, 1], ring)


def write_uncertainty(plan, path, crs_text, max_cells=MAX_CELLS):
    """GeoTIFF Float32 (σ_r w metrach, nodata −9999) i styl QML obok. Zwraca info (mediana, p95, wariogram)."""
    from osgeo import gdal, osr
    grid, gt, info = uncertainty_grid(plan, max_cells)
    H, W = grid.shape
    ds = gdal.GetDriverByName("GTiff").Create(path, W, H, 1, gdal.GDT_Float32, ["COMPRESS=DEFLATE", "TILED=YES"])
    ds.SetGeoTransform(gt)
    srs = osr.SpatialReference()
    srs.SetFromUserInput(crs_text)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.SetDescription("sigma_r [m]")
    band.WriteArray(grid.astype(np.float32))
    ds = None
    with open(os.path.splitext(path)[0] + ".qml", "w", encoding="utf-8") as f:
        f.write(qml_style(info))
    return info


def _breaks(info, n=6):
    hi = info["p95"] if np.isfinite(info["p95"]) else 1.0
    lo = 0.0
    step = _nice((hi - lo) / n)
    return [lo + step * k for k in range(n + 1)]


def _nice(x):
    if x <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(x))
    for m in (1, 2, 2.5, 5, 10):
        if x <= m * e:
            return m * e
    return 10 * e


# sekwencyjna skala jednego odcienia (jasny → ciemny): mała niepewność jasna, duża ciemna
RAMP = ["#fff1e0", "#fdd3a8", "#f9ad6c", "#ec8236", "#cf5a17", "#a23d0b", "#6e2806"]


def qml_style(info):
    """Styl QGIS: pseudokolor, klasy co „ładny” krok do p95, półprzezroczysty – do nałożenia na mozaikę."""
    br = _breaks(info, len(RAMP) - 1)
    items = "\n".join(
        f'          <item alpha="255" value="{v:g}" label="{v:g} m" color="{c}"/>' for v, c in zip(br, RAMP))
    return f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.34" styleCategories="Symbology">
  <pipe>
    <rasterrenderer type="singlebandpseudocolor" band="1" opacity="0.75" alphaBand="-1"
                    classificationMin="{br[0]:g}" classificationMax="{br[-1]:g}">
      <rastershader>
        <colorrampshader colorRampType="INTERPOLATED" classificationMode="1" clip="0"
                         minimumValue="{br[0]:g}" maximumValue="{br[-1]:g}">
{items}
        </colorrampshader>
      </rastershader>
    </rasterrenderer>
  </pipe>
</qgis>
"""
