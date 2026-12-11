"""
Generowanie raportów HTML (panel wtyczki i eksport PDF).
"""

import math
import re
import textwrap
from html import escape
from html.parser import HTMLParser

import numpy as np
from qgis.PyQt.QtCore import QCoreApplication

from .lang import num
from . import theme
from .math_engine import MODELS, OUTLIER_THRESHOLD, scale_denominator
from .projections import PARAM_LABELS, format_dms, hypothesis_params, prime_meridian_variants


def tr(text):
    return QCoreApplication.translate("QMapAnalystReport", text)


LIGHT = {
    "font_pt": 9,
    "text": "#1f2328", "muted": "#59636e", "accent": "#2b579a", "border": "#d0d7de",
    "head": "#eef2f7", "good": "#1a7f37", "warn": "#9a6700", "bad": "#cf222e",
}


def message_text(msg) -> str:
    """Komunikat estymatora: (szablon, parametry) -> przetłumaczony tekst."""
    if isinstance(msg, str):
        return tr(msg)
    template, params = msg
    params = {k: (", ".join(tr(x) for x in v) if isinstance(v, list) else v) for k, v in params.items()}
    return tr(template).format(**params)


def palette_colors(widget):
    """Kolory raportu dopasowane do rzeczywistego tła widżetu (motyw jasny / ciemny / szary)."""
    widget.ensurePolished()
    pal = widget.palette()
    bg = pal.color(pal.ColorRole.Base).name()
    text = pal.color(pal.ColorRole.Text).name()
    return theme.report_palette(bg, text, LIGHT["font_pt"])


def fmt(v, digits=2, unit=""):
    if v is None or not np.isfinite(v):
        return "–"
    s = num(v, digits)
    return f"{s}\u00a0{unit}" if unit else s


def fmt_pm(v, s, digits=3, unit=""):
    if not np.isfinite(v):
        return "–"
    base = fmt(v, digits)
    if s is not None and np.isfinite(s):
        base += f" ± {fmt(s, digits)}"
    return f"{base} {unit}" if unit else base


def fmt_scale(m):
    if not np.isfinite(m) or m <= 0:
        return "–"
    mag = 10 ** max(0, int(math.floor(math.log10(m))) - 2)
    return "1\u00a0:\u00a0" + num(round(m / mag) * mag, 0)


def _css(c):
    return f"""
    <style>
      body {{ color:{c['text']}; font-size:{c.get('font_pt', 9)}pt; }}
      h2 {{ color:{c['accent']}; font-size:12pt; margin:2px 0 4px 0; }}
      h3 {{ color:{c['accent']}; font-size:10pt; margin:10px 0 3px 0; border-bottom:1px solid {c['border']}; }}
      table {{ border-collapse:collapse; margin:2px 0; }}
      td, th {{ padding:2px 6px; border-bottom:1px solid {c['border']}; vertical-align:top; color:{c['text']}; }}
      th {{ background:{c['head']}; color:{c['text']}; text-align:left; font-weight:600; }}
      td.k {{ color:{c['muted']}; }}
      td.n {{ text-align:right; white-space:nowrap; }}
      .muted {{ color:{c['muted']}; }}
      .good {{ color:{c['good']}; font-weight:600; }}
      .warn {{ color:{c['warn']}; font-weight:600; }}
      .bad {{ color:{c['bad']}; font-weight:600; }}
      .note {{ color:{c['muted']}; font-size:8pt; }}
    </style>"""


def _kv(rows):
    out = ["<table width='100%'>"]
    for k, v in rows:
        out.append(f"<tr><td class='k'>{k}</td><td class='n'>{v}</td></tr>")
    out.append("</table>")
    return "".join(out)


def _quality_badge(sigma_mm):
    """Ocena dokładności graficznej (błąd średni na papierze)."""
    if not np.isfinite(sigma_mm):
        return ""
    if sigma_mm <= 0.5:
        return f"<span class='good'>{tr('wysoka dokładność graficzna')}</span>"
    if sigma_mm <= 1.5:
        return f"<span class='warn'>{tr('umiarkowana dokładność graficzna')}</span>"
    return f"<span class='bad'>{tr('niska dokładność graficzna')}</span>"


def _accuracy_section(fit, unit, labels, loo_rmse, dpi, sigma_mm, rmse_mm):
    st = fit.stats
    h = [f"<h3>{tr('Dokładność dopasowania')}</h3>"]
    rows = [
        (tr("Liczba obserwacji nadliczbowych (r)"), f"{st['redundancy']}"),
        (tr("Błąd średni jednostkowy σ₀"), fmt(st["sigma0"], 2, unit)),
        (tr("Średni błąd położenia punktu m<sub>p</sub> = σ₀·√2"), fmt(st["mean_position_error"], 2, unit)),
        (tr("RMSE całkowity / X / Y"), f"{fmt(st['rmse'], 2)} / {fmt(st['rmse_x'], 2)} / {fmt(st['rmse_y'], 2)} {unit}"),
        (tr("Błąd średni / mediana / odch. std."), f"{fmt(st['mean'], 2)} / {fmt(st['median'], 2)} / {fmt(st['std'], 2)} {unit}"),
        (tr("Błąd min / max"), f"{fmt(st['min'], 2)} / {fmt(st['max'], 2)} {unit} "
                                f"<span class='muted'>(#{escape(str(labels[st['max_index']]))})</span>"),
        (tr("CE90 / CE95 (percentyle błędu)"), f"{fmt(st['p90'], 2)} / {fmt(st['p95'], 2)} {unit}"),
        (tr("RMSE walidacji krzyżowej (LOO)"), fmt(loo_rmse, 2, unit)),
        (tr("σ₀ / RMSE na papierze") + f" ({num(dpi, 0)} DPI)", f"{fmt(sigma_mm, 2)} / {fmt(rmse_mm, 2)} mm"),
    ]
    h.append(_kv(rows))
    return h


def _parameters_section(fit, unit):
    d = fit.derived
    h = [f"<h3>{tr('Parametry transformacji')} <span class='note'>({tr('wartość ± błąd średni')})</span></h3>"]
    rows = []
    if fit.model == "helmert":
        rows.append((tr("Skala pikselowa"), fmt_pm(d["scale"], d["scale_std"], 4, f"{unit}/px")))
    else:
        rows.append((tr("Skala X / Y"), f"{fmt_pm(d['scale_x'], d['scale_x_std'], 4)} / "
                                       f"{fmt_pm(d['scale_y'], d['scale_y_std'], 4)} {unit}/px"))
        ratio = d["scale_x"] / d["scale_y"] if d["scale_y"] else float("nan")
        rows.append((tr("Stosunek skal X/Y (skurcz papieru?)"), f"{fmt(ratio, 4)} "
                     f"<span class='muted'>({fmt((ratio - 1) * 100, 2)} %)</span>"))
        rows.append((tr("Skos osi (shear)"), fmt_pm(d["shear_deg"], d["shear_deg_std"], 3, "°")))
    rows.append((tr("Kąt obrotu arkusza"), fmt_pm(d["rotation_deg"], d["rotation_deg_std"], 3, "°")))
    if fit.model == "poly2":
        rows.append((tr("Uwaga"), f"<span class='muted'>{tr('parametry liczone w centroidzie punktów')}</span>"))
    h.append(_kv(rows))
    return h


def _scale_section(fit, dpi, mpu):
    d = fit.derived
    h = [f"<h3>{tr('Szacowana skala mianowana mapy')}</h3>"]
    rows = []
    for v in sorted({150, 300, 600, int(dpi)}):
        m = scale_denominator(d["scale"] * mpu, v)
        ms = scale_denominator(d["scale_std"] * mpu, v) if np.isfinite(d["scale_std"]) else float("nan")
        mark = " ◂" if v == int(dpi) else ""
        rows.append((f"{v} DPI{mark}", f"{fmt_scale(m)} <span class='muted'>(± {fmt(ms, 0)})</span>"))
    h.append(_kv(rows))
    return h


def _outliers_section(fit, unit, labels):
    h = [f"<h3>{tr('Punkty odstające')}</h3>"]
    w = fit.std_residuals
    if w is None or not np.any(np.isfinite(w)):
        h.append(f"<div class='muted'>{tr('Za mało obserwacji nadliczbowych do testu.')}</div>")
        return h
    idx = [i for i in np.argsort(-np.nan_to_num(w, nan=-1)) if np.isfinite(w[i]) and w[i] > OUTLIER_THRESHOLD]
    if not idx:
        h.append(f"<div class='good'>{tr('Brak punktów odstających')} "
                 f"<span class='muted'>(|w| ≤ {num(OUTLIER_THRESHOLD, 2)})</span></div>")
        return h
    h.append("<table width='100%'><tr>"
             f"<th>#</th><th>{tr('Błąd')}</th><th>{tr('Błąd LOO')}</th><th>w</th><th>{tr('nadwyżkowość')}</th></tr>")
    for i in idx[:15]:
        h.append(f"<tr><td>{escape(str(labels[i]))}</td><td class='n'>{fmt(fit.errors[i], 2, unit)}</td>"
                 f"<td class='n'>{fmt(fit.loo_errors[i], 2, unit)}</td>"
                 f"<td class='n bad'>{fmt(w[i], 2)}</td>"
                 f"<td class='n'>{fmt(fit.redundancy_numbers[i], 2)}</td></tr>")
    h.append("</table>")
    h.append(f"<div class='note'>{escape(tr('Test Baardy: reszta standaryzowana w > 3,29 (α = 0,001). Sprawdź identyfikację punktu lub wyłącz go i przelicz.'))}</div>")
    return h


def _comparison_section(cmp):
    if len(cmp) <= 1:
        return []
    h = [f"<h3>{tr('Porównanie modeli transformacji')}</h3>",
         "<table width='100%'><tr>"
         f"<th>{tr('Model')}</th><th>p</th><th>σ₀</th><th>RMSE</th><th>LOO</th><th>ΔAICc</th></tr>"]
    for c in cmp:
        best = np.isfinite(c["delta_aicc"]) and c["delta_aicc"] == 0
        cls = " class='good'" if best else ""
        h.append(f"<tr><td{cls}>{escape(tr(c['name']))}</td><td class='n'>{c['n_params']}</td>"
                 f"<td class='n'>{fmt(c['sigma0'], 2)}</td><td class='n'>{fmt(c['rmse'], 2)}</td>"
                 f"<td class='n'>{fmt(c['loo_rmse'], 2)}</td><td class='n'>{fmt(c['delta_aicc'], 1)}</td></tr>")
    h.append("</table>")
    h.append(f"<div class='note'>{escape(tr('ΔAICc < 2 – modele równorzędne; > 10 – model wyraźnie gorszy. Niższy błąd LOO oznacza lepszą zdolność predykcji.'))}</div>")
    return h


def _distortion_section(dist, dpi, mpu):
    if not dist:
        return []
    a = dist["area_scale"]
    rows = [
        (tr("Skala lokalna (5–95 percentyl)") + f" @ {num(dpi, 0)} DPI",
         f"{fmt_scale(scale_denominator(a['p05'] * mpu, dpi))} … {fmt_scale(scale_denominator(a['p95'] * mpu, dpi))}"),
        (tr("Zmienność skali (p95/p05)"), fmt(dist["scale_variation_pct"], 1, "%")),
        (tr("Zakres rotacji lokalnej (p05–p95)"), f"{fmt(dist['rotation_deg']['p05'], 2)}° … {fmt(dist['rotation_deg']['p95'], 2)}° "
                                               f"<span class='muted'>(Δ {fmt(dist['rotation_range_deg'], 2)}°)</span>"),
        (tr("Zniekształcenie kątowe 2ω średnie / maks."), f"{fmt(dist['omega_deg']['mean'], 2)}° / {fmt(dist['omega_deg']['max'], 2)}°"),
        (tr("Anizotropia skali a/b średnia / maks."), f"{fmt(dist['anisotropy']['mean'], 3)} / {fmt(dist['anisotropy']['max'], 3)}"),
    ]
    return [f"<h3>{tr('Zniekształcenia lokalne (TPS, wewnątrz otoczki punktów)')}</h3>", _kv(rows)]


def _moran_section(moran):
    if not moran:
        return []
    rows = []
    significant = False
    for lab, res in (("vX", moran.get("x")), ("vY", moran.get("y")), ("|v|", moran.get("abs"))):
        if not res:
            continue
        value, expected, p = res
        sig = p < 0.05 and value > expected
        significant |= sig
        cls = "warn" if sig else "muted"
        rows.append((f"I({lab})", f"{fmt(value, 3)} <span class='{cls}'>(E = {fmt(expected, 3)}, p = {fmt(p, 3)})</span>"))
    h = [f"<h3>{tr('Autokorelacja przestrzenna reszt (Moran I)')}</h3>", _kv(rows)]
    if significant:
        h.append(f"<div class='note'>{tr('Reszty sąsiednich punktów są podobne – błędy mają charakter systematyczny (lokalne zniekształcenia, łączenie arkuszy, różne źródła pomiarów). Rozważ model wyższego rzędu lub analizę siatki zniekształceń.')}</div>")
    else:
        h.append(f"<div class='note'>{tr('Brak istotnej autokorelacji – reszty mają charakter losowy.')}</div>")
    return h


def _variogram_text(kind):
    if kind == "random":
        return tr("Błąd głównie losowy (duży efekt samorodka) – typowy dla szkicu ze stolika i odczytu położeń; "
                  "model wyższego rzędu niewiele da.")
    if kind == "systematic":
        return tr("Błąd skorelowany przestrzennie – sąsiednie punkty przesunięte podobnie (zniekształcone bloki, "
                  "różne źródła kompilacji, deformacja papieru). Korekcja lokalna (TPS) i rekonstrukcja kompilacji "
                  "mają sens; zasięg wskazuje wielkość takich bloków.")
    return tr("Błąd częściowo losowy, częściowo skorelowany przestrzennie.")


def variogram_section(vg, unit="m"):
    """Wariogram reszt: samorodek, próg, zasięg, interpretacja."""
    if not vg:
        return []
    rows = [
        (tr("Efekt samorodka c₀ / próg c₀ + c₁"), f"{fmt(math.sqrt(vg['nugget']), 1, unit)} / {fmt(math.sqrt(vg['sill']), 1, unit)} "
         f"<span class='muted'>({tr('jako odchylenie na składową')})</span>"),
        (tr("Udział samorodka"), f"{fmt(vg['nugget_ratio'] * 100, 0)} %"),
        (tr("Zasięg praktyczny"), fmt(vg["range"], 0, unit) if vg["psill"] > 0 else "–"),
        (tr("Mediana odległości do najbliższego punktu"), fmt(vg["nn_dist"], 0, unit)),
    ]
    cls = "warn" if vg["kind"] == "systematic" else "note"
    return [f"<h3>{tr('Wariogram reszt')}</h3>", _kv(rows),
            f"<div class='{cls}'>{escape(_variogram_text(vg['kind']))}</div>"]


def analysis_html(ctx: dict, colors: dict) -> str:
    """ctx: fit, comparison, distortion, moran, n_total, crs_label, dpi, labels (id punktów)."""
    fit = ctx["fit"]
    st = fit.stats
    dpi = ctx["dpi"]
    labels = ctx["labels"]
    unit = ctx.get("unit", "m")

    mpu = ctx.get("m_per_unit", 1.0)
    M = scale_denominator(fit.derived["scale"] * mpu, dpi)
    ok_scale = np.isfinite(M) and M > 0
    sigma_mm = st["sigma0"] / M * 1000.0 if ok_scale else float("nan")
    rmse_mm = st["rmse"] / M * 1000.0 if ok_scale else float("nan")
    loo_rmse = float(np.sqrt(np.nanmean(fit.loo_errors ** 2))) if np.any(np.isfinite(fit.loo_errors)) else float("nan")

    h = [_css(colors)] if ctx.get("with_css", True) else []
    h.append(f"<h2>{escape(tr(MODELS[fit.model]['name']))}</h2>")
    h.append(f"<div class='muted'>{tr('Aktywne punkty')}: <b>{st['n']}</b> / {ctx['n_total']} · "
             f"{tr('układ odniesienia')}: <b>{escape(ctx['crs_label'])}</b> · {_quality_badge(sigma_mm)}</div>")
    h += _accuracy_section(fit, unit, labels, loo_rmse, dpi, sigma_mm, rmse_mm)
    h += _parameters_section(fit, unit)
    h += _scale_section(fit, dpi, mpu)
    h += _outliers_section(fit, unit, labels)
    h += _comparison_section(ctx.get("comparison") or [])
    h += _distortion_section(ctx.get("distortion"), dpi, mpu)
    h += _moran_section(ctx.get("moran"))
    h += variogram_section(ctx.get("variogram"))
    if ctx.get("compilation") is not None:
        from .compilation import REGION_COLORS
        h.append(compilation_html(ctx["compilation"], colors, "m", REGION_COLORS, with_css=False))
    if ctx.get("projection_html"):
        h.append(ctx["projection_html"])
    return "".join(h)


def _unit_label(est_or_c):
    return "m" if getattr(est_or_c, "unit", "px") == "m" else "px"


def _series_rows(est):
    s = est.series
    if not s:
        return []
    return [(tr("Seria"), tr("{n} arkuszy, warunki zszycia narożników: {seams}, punkty wiążące: {ties}, waga zszycia w = {w}").format(
        n=len(s["sheets"]), seams=s["seams"], ties=s["ties"], w=num(s["seam_weight"], 3)))]


def projection_summary_html(est, dpi: float, colors: dict, with_css=False) -> str:
    h = [_css(colors)] if with_css else []
    h.append(f"<h3>{tr('Estymacja odwzorowania kartograficznego')}</h3>")
    best = est.best
    if best is None:
        h.append(f"<div class='bad'>{tr('Nie udało się dopasować żadnego odwzorowania.')}</div>")
        return "".join(h)
    conf = best.weight
    if est.conclusive:
        cls = "good" if conf > 0.6 else "warn"
        h.append(f"<div>{tr('Najlepiej dopasowane')}: <b>{escape(tr(best.name))}</b> "
                 f"<span class='{cls}'>({tr('waga Akaike')} {fmt(conf * 100, 0)} %)</span></div>")
    else:
        names = ", ".join(escape(tr(c.name)) for c in est.equivalent()) or escape(tr(best.name))
        h.append(f"<div class='warn'>{escape(tr('Wynik nierozstrzygnięty – odwzorowania równorzędne (ΔAICc < 2)'))}: </div>"
                 f"<div><b>{names}</b></div>"
                 f"<div class='note'>{tr('Kolejność w rankingu nie przesądza o odwzorowaniu. Proste odwzorowania bez dopasowywanych parametrów wygrywają, gdy dane nie wnoszą dodatkowej informacji. Porównaj siatkę geograficzną kandydatów z siatką (lub ramką z podziałką) narysowaną na mapie.')}</div>")
    rows = [(tr("Zasięg punktów"),
             f"λ {fmt(est.lon_range[0], 2)}° … {fmt(est.lon_range[1], 2)}°, φ {fmt(est.lat_range[0], 2)}° … {fmt(est.lat_range[1], 2)}°"),
            (tr("Dopasowanie"), tr("afiniczne (z anizotropią papieru)") if est.fit_mode == "affine" else tr("Helmerta (przez podobieństwo)"))]
    rows += _series_rows(est)
    if est.boot_runs:
        rows.append((tr("Bootstrap"), tr("{n} losowań punktów ze zwracaniem").format(n=est.boot_runs)))
    h.append(_kv(rows))
    metric = est.unit == "m"
    h.append("<table width='100%'><tr>"
             f"<th>{tr('Odwzorowanie')}</th><th>σ₀ [{_unit_label(est)}]</th><th>ΔAICc</th><th>{tr('waga')}</th>"
             + (f"<th>{tr('bootstrap')}</th>" if est.boot_runs else "")
             + ("" if metric else f"<th>{tr('skala')}</th>") + "</tr>")
    for c in est.candidates[:8]:
        cls = " class='good'" if c is best else ""
        label = escape(tr(c.name)) + (f" <i>{tr('(hipoteza)')}</i>" if c.is_hypothesis else "")
        boot = (f"<td class='n'>{fmt(c.boot_share * 100, 0)}%</td>" if np.isfinite(c.boot_share) else "<td class='n'>–</td>") \
            if est.boot_runs else ""
        scale = "" if metric else f"<td class='n'>{fmt_scale(c.scale_denominator(dpi))}</td>"
        h.append(f"<tr><td{cls}>{label}</td><td class='n'>{fmt(c.sigma0_px, 2)}</td>"
                 f"<td class='n'>{fmt(c.delta_aicc, 1)}</td><td class='n'>{fmt(c.weight * 100, 1)}%</td>{boot}{scale}</tr>")
    h.append("</table>")
    for m in est.messages:
        h.append(f"<div class='warn'>⚠ {escape(message_text(m))}</div>")
    return "".join(h)


def _candidate_summary(c, dpi):
    if c.unit == "m":
        rows = [(tr("Błąd średni σ₀"), fmt(c.sigma0_px, 1, "m")),
                (tr("RMSE punktów dopasowania"), fmt(c.rmse, 1, "m")),
                ("ΔAICc / " + tr("waga Akaike"), f"{fmt(c.delta_aicc, 2)} / {fmt(c.weight * 100, 1)} %")]
    else:
        sig_mm = c.sigma0_px * 25.4 / dpi if dpi > 0 else float("nan")
        rows = [
            (tr("Błąd średni σ₀"), f"{fmt(c.sigma0_px, 2)} px · {fmt(sig_mm, 2)} mm @ {num(dpi, 0)} DPI"),
            ("ΔAICc / " + tr("waga Akaike"), f"{fmt(c.delta_aicc, 2)} / {fmt(c.weight * 100, 1)} %"),
            (tr("Skala w środku obszaru punktów"), fmt_scale(c.scale_denominator(dpi))),
        ]
    if np.isfinite(c.boot_share):
        rows.append((tr("Zwycięstwa w bootstrapie"), f"{fmt(c.boot_share * 100, 0)} %"))
    if not c.is_reference and c.A is not None:
        k = c.local_scale_factor()
        if np.isfinite(k) and abs(k - 1.0) > 0.005:
            rows.append((tr("Skala główna odwzorowania") + f" <span class='muted'>(k = {fmt(k, 4)})</span>",
                         fmt_scale(c.principal_scale_denominator(dpi))))
        rot = math.degrees(math.atan2(c.A[1, 0], c.A[0, 0]))
        rows.append((tr("Obrót siatki względem skanu"), fmt(rot, 3, "°")))
    return [_kv(rows)]


def _param_value(k, v, s):
    val = format_dms(v, "E", "W") if k == "lon0" else format_dms(v, "N", "S")
    if s is not None and np.isfinite(s):
        cls = "bad" if s > 10 else ("warn" if s > 2 else "muted")
        val += f" <span class='{cls}'>± {fmt(s, 2)}°</span>"
    return val


def _interval_text(c, k):
    """Przedziały 95 %: z profilu wiarygodności i percentylowy z bootstrapu."""
    parts = []
    ci = c.params_ci_deg.get(k)
    if ci:
        lo, hi, o_lo, o_hi = ci
        a = ("≤ " if o_lo else "") + fmt(lo, 2) + "°"
        b = ("≥ " if o_hi else "") + fmt(hi, 2) + "°"
        cls = "bad" if (o_lo or o_hi) else "muted"
        parts.append(f"<span class='{cls}'>{tr('profil')} 95 %: {a} … {b}</span>")
    bc = c.boot_ci_deg.get(k)
    if bc:
        parts.append(f"<span class='muted'>{tr('bootstrap')} 95 %: {fmt(bc[0], 2)}° … {fmt(bc[1], 2)}°</span>")
    return ("<br>" + " · ".join(parts)) if parts else ""


def _candidate_params(c):
    # tylko parametry wpływające na kształt siatki: dopasowane albo ustalone w hipotezie
    keys = list(hypothesis_params(c.key)) if c.is_hypothesis else list(c.params_std_deg)
    shown = {k: c.params_deg[k] for k in keys if k in c.params_deg}
    if not shown:
        return []
    rows = []
    for k, v in shown.items():
        s = c.params_std_deg.get(k)
        label = tr(PARAM_LABELS.get(k, k))
        if s is None:
            label += f" <span class='muted'>({tr('ustalony')})</span>"
        rows.append((label, _param_value(k, v, s) + _interval_text(c, k)))
    h = [f"<h3>{tr('Parametry odwzorowania')}</h3>", _kv(rows)]
    if c.params_ci_deg or c.boot_ci_deg:
        h.append(f"<div class='note'>{tr('Przedział z profilu wiarygodności: wartości parametru, przy których dopasowanie (z pozostałymi parametrami dobranymi na nowo) nie jest istotnie gorsze od najlepszego. Uwzględnia nieliniowość, więc bywa niesymetryczny; „≤”/„≥” – brak granicy w zakresie przeszukiwania, parametr praktycznie niewyznaczony. Przedział z bootstrapu: rozrzut parametru przy losowaniu punktów ze zwracaniem.')}</div>")
    if c.alternatives:
        alts = "; ".join(", ".join(f"{escape(tr(PARAM_LABELS.get(k, k)))} = {fmt(v, 2)}°" for k, v in alt.items())
                         + f" (ΔAICc {fmt(d, 1)})" for alt, d in c.alternatives)
        h.append(f"<div class='warn'>{tr('Inne, prawie równie dobre rozwiązanie')}: {alts}</div>")
    if "lon0" in c.params_deg and ("lon0" in c.params_std_deg or c.is_hypothesis):
        pm = prime_meridian_variants(c.params_deg["lon0"])
        txt = ", ".join(f"{escape(tr(n))}: {fmt(v, 2)}°" for n, v in pm)
        h.append(f"<div class='note'>{tr('λ₀ względem historycznych południków zerowych')}: {txt}</div>")
    return h


def _sheet_section(c, est):
    """Seria: arkusze najgorzej pasujące do odwzorowania."""
    if not est or not est.series or not c.sheet_rmse:
        return []
    pairs = sorted(((r, lab) for r, lab in zip(c.sheet_rmse, est.series["sheets"]) if np.isfinite(r)), reverse=True)
    if not pairs:
        return []
    rows = "".join(f"<tr><td>{escape(str(lab))}</td><td class='n'>{fmt(r, 1)}</td></tr>" for r, lab in pairs)
    return [f"<h3>{tr('RMSE arkuszy')}</h3>",
            f"<table><tr><th>{tr('Arkusz')}</th><th>RMSE [m]</th></tr>{rows}</table>"]


def _hypothesis_verdict(delta):
    if np.isfinite(delta) and delta < 2:
        return f"<div class='good'>{escape(tr('Hipoteza jest zgodna z danymi (ΔAICc < 2 względem najlepszego modelu).'))}</div>"
    if np.isfinite(delta) and delta < 10:
        return f"<div class='warn'>{escape(tr('Hipoteza słabiej wspierana przez dane (2 ≤ ΔAICc < 10) – sprawdź parametry i punkty odstające.'))}</div>"
    return f"<div class='bad'>{tr('Hipoteza wyraźnie gorsza od najlepszego modelu (ΔAICc ≥ 10).')}</div>"


def _hypothesis_section(c, est):
    free = est.free_fit(c.key)
    rows = []
    if free is not None and np.isfinite(free.sigma0_px):
        rows.append((tr("σ₀ swobodnego dopasowania tego odwzorowania"), f"{fmt(free.sigma0_px, 2)} {_unit_label(free)}"))
        rows.append((tr("ΔAICc hipoteza − swobodne dopasowanie"), fmt(c.aicc - free.aicc, 1)))
        if free.params_deg:
            txt = ", ".join(f"{escape(tr(PARAM_LABELS.get(k, k)))} = {_param_value(k, v, None)}"
                            for k, v in free.params_deg.items() if k in free.params_std_deg)
            rows.append((tr("Parametry swobodnego dopasowania"), txt or "–"))
    note = tr("Parametry ustalone – dopasowano tylko transformacje arkuszy do wspólnej siatki odwzorowania.") if est.series \
        else tr("Parametry ustalone – dopasowano tylko położenie, skalę i obrót siatki względem skanu. Porównaj siatkę hipotezy z podziałką ramki mapy.")
    return [f"<h3>{tr('Ocena hipotezy')}</h3>", _kv(rows), _hypothesis_verdict(c.delta_aicc),
            f"<div class='note'>{note}</div>"]


def candidate_html(c, est, dpi: float, colors: dict, with_css=True, show_messages=True) -> str:
    h = [_css(colors)] if with_css else []
    h.append(f"<h2>{escape(tr(c.name))}" + (f" <i>{tr('(hipoteza)')}</i>" if c.is_hypothesis else "") + "</h2>")
    h.append(f"<div class='muted'>{escape(tr(c.family))} · {escape(tr(c.era))}</div>")
    h.append(f"<p>{escape(tr(c.note))}</p>")
    h += _candidate_summary(c, dpi)
    h += _candidate_params(c)
    if c.is_hypothesis and est is not None:
        h += _hypothesis_section(c, est)
    if show_messages and est and est.messages and c is est.best:
        h += [f"<div class='warn'>⚠ {escape(message_text(m))}</div>" for m in est.messages]
    h += _sheet_section(c, est)
    if est is not None and est.series:
        h.append(f"<div class='note'>{tr('Seria: jedna siatka odwzorowania dla wszystkich arkuszy, każdy arkusz z własną transformacją, sąsiednie arkusze związane wspólnymi narożnikami ramek i punktami wiążącymi. Reszty w metrach w terenie.')}</div>")
    h.append(f"<div class='note'>{tr('Obliczenia na sferze; współrzędne geograficzne punktów wyznaczone z układu odniesienia projektu.')}</div>")
    return "".join(h)


# ---------------------------------------------------------------------------
#  Kształt siatki narysowanej na mapie (graticule.analyze)
# ---------------------------------------------------------------------------
def _graticule_class(cls):
    return {
        "cylindrical": tr("walcowe – południki i równoleżniki to proste równoległe"),
        "trapezoidal": tr("trapezowe – równoleżniki proste równoległe, południki zbieżne"),
        "pseudocylindrical": tr("pseudowalcowe – równoleżniki proste równoległe, południki zakrzywione"),
        "conic": tr("stożkowe – równoleżniki to łuki współśrodkowe, południki proste zbieżne w ich środku"),
        "bonne": tr("Bonne'a (pseudostożkowe) – równoleżniki to łuki współśrodkowe, południki zakrzywione"),
        "polyconic": tr("wielostożkowe lub poprzeczne – równoleżniki to łuki niewspółśrodkowe"),
    }.get(cls, tr("nierozpoznany układ linii"))


def _family_text(fam):
    if not fam.n_lines:
        return "–"
    if fam.shape == "straight":
        lay = {"parallel": tr("proste równoległe"), "concurrent": tr("proste zbieżne"),
               "irregular": tr("proste o nieregularnym układzie"), "single": tr("jedna prosta")}.get(fam.layout, fam.layout)
    else:
        lay = {"concentric": tr("łuki współśrodkowe"), "nonconcentric": tr("łuki niewspółśrodkowe"),
               "single": tr("jeden łuk")}.get(fam.layout, fam.layout)
    return tr("{n} linii: {lay} (zakrzywionych {c} z {t} testowalnych)").format(
        n=fam.n_lines, lay=lay, c=fam.curved_lines, t=fam.testable_lines)


def _graticule_note(code, p):
    if code == "one_family":
        return tr("Narysuj linie obu rodzin – południki i równoleżniki.")
    if code == "untestable":
        return tr("Żadnej linii nie da się sprawdzić pod kątem krzywizny – wskaż co najmniej 4 punkty na linii, rozłożone na całej jej długości.")
    if code == "unknown":
        return tr("Układ linii nie pasuje do żadnej klasy odwzorowań – sprawdź oznaczenia linii lub dodaj dłuższe linie.")
    if code == "apex_mismatch":
        return tr("Wierzchołek południków nie pokrywa się ze środkiem łuków równoleżników ({p} % promienia) – możliwe odwzorowanie pseudostożkowe lub niedokładny rysunek.").format(p=fmt(p["pct"], 0))
    if code == "small_extent":
        return tr("Mały zasięg siatki ({e}°) – krzywizna linii może być niewidoczna; klasyfikacja jako proste jest niepewna.").format(e=fmt(p["ext"], 1))
    return code


def _spacing_text(name):
    return {"equidistant": tr("równe (walcowe równoodległościowe)"), "mercator": tr("rosnące ku biegunom (Mercator)"),
            "equal_area": tr("malejące ku biegunom (walcowe równopolowe)")}.get(name, name)


def _graticule_params(p):
    rows = []
    if "lat1" in p:
        rows.append((tr("Równoleżnik standardowy φ₁"), f"{fmt(p['lat1'], 2)}°"))
    if "lat2" in p:
        rows.append((tr("Drugi równoleżnik standardowy φ₂"), f"{fmt(p['lat2'], 2)}°"))
    if "n" in p:
        rows.append((tr("Stała stożka n"), fmt(p["n"], 3)))
    if "lat1_tangent" in p:
        rows.append((tr("Równoleżnik styczności (stożek styczny)"), f"{fmt(p['lat1_tangent'], 2)}°"))
    if "equal_spacing" in p:
        rows.append((tr("Odstępy równoleżników"), tr("równe – odwzorowanie równoodległościowe wzdłuż południków")
                     if p["equal_spacing"] else tr("nierówne – stożek wiernokątny lub równopolowy")))
    if "spacing" in p:
        rows.append((tr("Odstępy równoleżników"), _spacing_text(p["spacing"])))
    if "aspect" in p:
        rows.append((tr("Stosunek boków oczka (Δx/Δy)"), fmt(p["aspect"], 3)))
    if "central_meridian" in p:
        rows.append((tr("Południk osiowy (prosty)"), f"{fmt(p['central_meridian'], 2)}°"))
    return rows


def graticule_html(res, colors, names=None) -> str:
    """Wynik analizy kształtu siatki narysowanej na skanie. names: klucz odwzorowania → nazwa."""
    names = names or {}
    h = [_css(colors), f"<h2>{tr('Kształt siatki narysowanej na mapie')}</h2>"]
    rows = [(tr("Klasa odwzorowania"), f"<b>{escape(_graticule_class(res.cls))}</b>"),
            (tr("Równoleżniki"), escape(_family_text(res.parallels))),
            (tr("Południki"), escape(_family_text(res.meridians))),
            (tr("Dokładność rysunku linii σ"), fmt(res.sigma, 1, "px"))]
    if res.candidates:
        rows.append((tr("Odwzorowania zgodne z kształtem"),
                     escape(", ".join(tr(names.get(k, k)) for k in res.candidates))))
    h.append(_kv(rows + [(escape(k), v) for k, v in _graticule_params(res.params)]))
    for code, p in res.notes:
        cls = "note" if code in ("small_extent",) else "warn"
        h.append(f"<div class='{cls}'>⚠ {escape(_graticule_note(code, p))}</div>")
    h.append(f"<div class='note'>{tr('Kształt linii badany testem χ² (poziom 0,999): prosta vs łuk okręgu, wspólny kierunek, wspólny wierzchołek, wspólny środek łuków. Parametry z promieni łuków i kątów między południkami – wymagają oznaczenia wartości linii (stopnie).')}</div>")
    return "".join(h)


# ---------------------------------------------------------------------------
#  Hipotezy historycznych środków odwzorowania
# ---------------------------------------------------------------------------
def centres_html(rows, colors) -> str:
    """rows – wynik projections.centre_hypotheses; w tabeli najlepsze odwzorowanie każdego środka."""
    h = [_css(colors), f"<h2>{tr('Hipotezy środka odwzorowania (obserwatoria i punkty początkowe)')}</h2>"]
    if not rows:
        h.append(f"<p>{tr('Brak odwzorowań, dla których środek ustala parametry.')}</p>")
        return "".join(h)
    unit = "m" if rows[0]["cand"].unit == "m" else "px"
    body = []
    seen = set()
    for r in rows:
        if r["centre"] in seen:
            continue
        seen.add(r["centre"])
        c = r["cand"]
        good = r["delta"] < 2 and r["delta_free"] < 0 and r["margin"] >= 2
        cls = "good" if good else ("warn" if r["delta"] < 10 else "muted")
        body.append(f"<tr><td class='{cls}'>{escape(tr(r['centre']))}</td><td>{escape(tr(c.name))}</td>"
                    f"<td class='n'>{fmt(c.sigma0_px, 2)}</td><td class='n'>{fmt(r['delta'], 1)}</td>"
                    f"<td class='n'>{fmt(r['delta_free'], 1)}</td></tr>")
    h.append(f"<table width='100%'><tr><th>{tr('Środek')}</th><th>{tr('Odwzorowanie')}</th><th>σ₀ [{unit}]</th>"
             f"<th>ΔAICc</th><th>{tr('Δ wzgl. swobodnego')}</th></tr>{''.join(body)}</table>")
    from .projections import centre_verdict
    best, status = centre_verdict(rows)
    if status == "supported":
        h.append(f"<div class='good'>{escape(tr('Hipoteza „{c}” ({p}) jest zgodna z danymi, prostsza od swobodnego dopasowania i wyraźnie lepsza od innych obserwatoriów.').format(c=tr(best['centre']), p=tr(best['cand'].name)))}</div>")
    elif status == "ambiguous":
        h.append(f"<div class='warn'>{tr('Kilka środków pasuje równie dobrze – dane nie rozróżniają obserwatoriów (zbyt mały zasięg lub zbyt mało punktów). Ustalony środek wygrywa tu samą mniejszą liczbą parametrów; nie jest to dowód na konkretne obserwatorium.')}</div>")
    else:
        h.append(f"<div class='note'>{tr('Żaden historyczny środek nie wyjaśnia danych lepiej niż swobodne dopasowanie – środek mógł być inny lub odwzorowanie nie ma środka w obserwatorium.')}</div>")
    h.append(f"<div class='note'>{tr('ΔAICc – względem najlepszego odwzorowania rankingu; Δ wzgl. swobodnego < 0 – ustalony środek wyjaśnia dane równie dobrze mniejszą liczbą parametrów. Dla każdego środka pokazano najlepiej pasujące odwzorowanie. Współrzędne obserwatoriów przybliżone (±1′).')}</div>")
    return "".join(h)


# ---------------------------------------------------------------------------
#  Rekonstrukcja kompilacji
# ---------------------------------------------------------------------------
def _compilation_verdict(v):
    if v == "single":
        return tr("Mapa geometrycznie jednolita – jedna transformacja wyjaśnia wszystkie punkty w granicach szumu.")
    if v == "weak":
        return tr("Podział na obszary słabo uzasadniony – różnice mogą wynikać z rozkładu punktów.")
    if v == "paper":
        return tr("Obszary różnią się skalą i obrotem w granicach deformacji papieru i skanu (< 1,5 %, < 0,75°) – raczej lokalne zniekształcenia niż różne źródła.")
    return tr("Obszary różnią się wyraźnie skalą lub obrotem – mapa zestawiona prawdopodobnie z różnych źródeł lub zdjęć.")


def compilation_html(res, colors, unit="m", palette=None, with_css=True) -> str:
    h = ([_css(colors)] if with_css else []) + [f"<h3>{tr('Rekonstrukcja kompilacji – obszary o jednolitej geometrii')}</h3>"]
    if res is None:
        h.append(f"<p>{tr('Za mało punktów (potrzeba co najmniej 8).')}</p>")
        return "".join(h)
    ds, dr = res.spread()
    h.append(_kv([(tr("Liczba obszarów"), str(res.n_regions)),
                  (tr("Szum (z dopasowań lokalnych)"), fmt(res.sigma, 1, unit)),
                  (tr("RMSE jednej transformacji"), fmt(res.global_rmse, 1, unit)),
                  (tr("Rozrzut skali / obrotu obszarów"), f"{fmt(ds * 100, 2)} % / {fmt(dr, 2)}°"),
                  (tr("Przewaga podziału (kryterium BIC)"), fmt(res.delta_criterion, 1))]))
    if res.regions:
        body = []
        for g in res.regions:
            sw = ""
            if palette:
                col = palette[g.label % len(palette)]
                sw = f"<span style='color:{col}'>■</span> "
            body.append(f"<tr><td>{sw}{g.label + 1}</td><td class='n'>{len(g.members)}</td>"
                        f"<td class='n'>{fmt((g.scale / res.global_scale - 1) * 100, 2)} %</td>"
                        f"<td class='n'>{fmt(g.rotation - res.global_rotation, 2)}°</td>"
                        f"<td class='n'>{fmt(g.rmse, 1)}</td></tr>")
        h.append(f"<table width='100%'><tr><th>{tr('Obszar')}</th><th>{tr('Punkty')}</th><th>{tr('Skala')}</th>"
                 f"<th>{tr('Obrót')}</th><th>RMSE [{unit}]</th></tr>{''.join(body)}</table>")
    left = int((res.labels < 0).sum())
    if left:
        h.append(f"<div class='warn'>{escape(tr('Punkty niepasujące do żadnego obszaru: {n} – sprawdź je (pomyłki identyfikacji lub obiekty z innego źródła).').format(n=left))}</div>")
    cls = "warn" if res.verdict == "sources" else "note"
    h.append(f"<div class='{cls}'>{escape(_compilation_verdict(res.verdict))}</div>")
    h.append(f"<div class='note'>{tr('Sąsiednie (triangulacja Delaunaya) obszary łączone kolejno wg najmniejszego przyrostu sumy kwadratów reszt Helmerta; liczba obszarów z kryterium BIC przy szumie oszacowanym z dopasowań lokalnych. Skala i obrót względem jednej transformacji dla całej mapy.')}</div>")
    return "".join(h)


# ---------------------------------------------------------------------------
#  Pełny raport (eksport): metadane, analiza, odwzorowanie, tabela punktów
# ---------------------------------------------------------------------------

def meta_html(rows) -> str:
    """rows: lista (etykieta, wartość) – wartości zwykłym tekstem."""
    return f"<h3>{tr('Dane wejściowe')}</h3>" + _kv([(escape(k), escape(str(v))) for k, v in rows])


def gcp_table_html(rows, unit: str) -> str:
    """rows: lista słowników id, name, enabled, ox, oy, rx, ry, vx, vy, err, loo, w (None gdy brak)."""
    named = any(r.get("name") for r in rows)
    name_th = f"<th>{tr('Nazwa')}</th>" if named else ""
    h = [f"<h3>{tr('Punkty kontrolne i reszty')}</h3>",
         "<table width='100%'><tr>"
         f"<th>#</th>{name_th}<th>{tr('Akt.')}</th><th>{tr('X dawna')}</th><th>{tr('Y dawna')}</th>"
         f"<th>{tr('X ref.')}</th><th>{tr('Y ref.')}</th><th>vX</th><th>vY</th>"
         f"<th>{tr('Błąd')}</th><th>LOO</th><th>w</th></tr>"]
    for r in rows:
        w = r.get("w")
        out = w is not None and np.isfinite(w) and w > OUTLIER_THRESHOLD
        wcell = f"<td class='n bad'>{fmt(w, 2)}</td>" if out else f"<td class='n'>{fmt(w, 2) if w is not None else '–'}</td>"
        cells = [fmt(r.get(k), d) if r.get(k) is not None else "–"
                 for k, d in (("ox", 1), ("oy", 1), ("rx", 2), ("ry", 2), ("vx", 2), ("vy", 2), ("err", 2), ("loo", 2))]
        name_td = f"<td>{escape(r.get('name') or '')}</td>" if named else ""
        h.append(f"<tr><td>{r['id']}</td>{name_td}<td>{'✓' if r['enabled'] else '–'}</td>"
                 + "".join(f"<td class='n'>{c}</td>" for c in cells) + wcell + "</tr>")
    h.append("</table>")
    h.append(f"<div class='note'>{tr('Reszty v = współrzędne referencyjne − transformowane, w jednostkach układu odniesienia')} ({escape(unit)}).</div>")
    return "".join(h)


def full_report_html(sections, colors) -> str:
    """Złożenie sekcji (gotowe fragmenty HTML bez CSS) w jeden dokument."""
    return _css(colors) + "".join(x for x in sections if x)


# ---------------------------------------------------------------------------
#  HTML raportu -> czytelny tekst (TXT)
# ---------------------------------------------------------------------------

class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._skip = 0
        self._cur = None          # [typ, tekst]
        self._table = None
        self._row = None
        self._cell = None         # [tekst, liczba?, nagłówek?]

    def _flush(self):
        if self._cur is not None and self._cur[1].strip():
            self.blocks.append((self._cur[0], self._cur[1]))
        self._cur = None

    def handle_starttag(self, tag, attrs):
        if tag == "style":
            self._skip += 1
        elif tag in ("h2", "h3"):
            self._flush()
            self._cur = [tag, ""]
        elif tag in ("div", "p") and self._table is None:
            self._flush()
            self._cur = ["p", ""]
        elif tag == "table":
            self._flush()
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            cls = (dict(attrs).get("class") or "").split()
            self._cell = ["", "n" in cls, tag == "th"]
        elif tag == "br":
            self.handle_data("\n")
        elif tag == "sub":
            self.handle_data("_")

    def handle_endtag(self, tag):
        if tag == "style":
            self._skip = max(0, self._skip - 1)
        elif tag in ("h2", "h3"):
            self._flush()
        elif tag in ("div", "p") and self._table is None:
            self._flush()
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(tuple(self._cell))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.blocks.append(("table", self._table))
            self._table = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._cell is not None:
            self._cell[0] += data
        elif self._table is not None:
            return
        elif self._cur is not None:
            self._cur[1] += data
        elif data.strip():
            self._cur = ["p", data]

    def close(self):
        super().close()
        self._flush()


def _clean(t: str) -> str:
    t = t.replace("\u202f", " ").replace("\u00a0", " ").replace("◂", "*")
    return re.sub(r"[ \t]+", " ", t).strip()


def _kv_text(rows):
    kw = min(max(len(r[0][0]) for r in rows), 56)
    out = []
    for r in rows:
        key = r[0][0]
        val = r[1][0] if len(r) > 1 else ""
        if len(key) > kw:
            out += [key, " " * (kw + 2) + val]
        else:
            out.append(key.ljust(kw) + "  " + val)
    return out


def _table_text(rows, ncol):
    widths = [0] * ncol
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c[0]))
    out = []
    for r in rows:
        cells = []
        for i in range(ncol):
            txt, numc, _head = r[i] if i < len(r) else ("", False, False)
            cells.append(txt.rjust(widths[i]) if numc else txt.ljust(widths[i]))
        out.append("  ".join(cells).rstrip())
        if all(c[2] for c in r):
            out.append("  ".join("-" * w for w in widths))
    return out


def html_to_text(html: str, width: int = 100) -> str:
    """Konwersja raportu HTML do tekstu z wyrównanymi kolumnami."""
    p = _TextParser()
    p.feed(html)
    p.close()
    out = []
    for kind, content in p.blocks:
        if kind in ("h2", "h3"):
            t = _clean(content)
            out += ["", t, ("=" if kind == "h2" else "-") * len(t)]
        elif kind == "p":
            out += textwrap.wrap(_clean(content), width) or [""]
        else:
            rows = [[(_clean(c[0]), c[1], c[2]) for c in r] for r in content]
            ncol = max(len(r) for r in rows)
            is_kv = ncol == 2 and not any(c[2] for r in rows for c in r)
            out += _kv_text(rows) if is_kv else _table_text(rows, ncol)
            out.append("")
    # bez wielokrotnych pustych linii
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return text.strip() + "\n"
