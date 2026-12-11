"""
Analiza kształtu siatki narysowanej na mapie – panel w zakładce Odwzorowanie.

Użytkownik obrysowuje na skanie kilka południków i równoleżników (kliknięcia – wierzchołki linii, prawy
przycisk – koniec linii), opcjonalnie podając ich wartość w stopniach. graticule.analyze rozpoznaje klasę
odwzorowania (walcowe, stożkowe, Bonne'a…) i jego parametry. Linie zapisywane są w pliku obok skanu
(<skan>.qma_graticule.json) i wczytywane razem ze skanem.

Domieszka (mixin) panelu QMapAnalystDockWidget – korzysta z jego pól (old_canvas, old_raster_layer, txt_proj,
cmb_hyp_proj, hyp_edits…) i metod (set_status, tr…).
"""

import json
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout
from qgis.core import Qgis, QgsGeometry, QgsMessageLog, QgsPointXY
from qgis.gui import QgsCollapsibleGroupBox, QgsRubberBand

from . import graticule as gr
from . import projections as pj
from . import report

SUFFIX = ".qma_graticule.json"
COLORS = {"meridian": QColor(200, 40, 160), "parallel": QColor(20, 150, 90)}


def sidecar_path(layer):
    if layer is None:
        return None
    src = layer.source().split("|")[0]
    return src + SUFFIX if os.path.isfile(src) else None


def load_lines(path):
    """Linie z pliku obok skanu: lista {"kind", "value" (stopnie albo None), "pts"}; [] – brak pliku."""
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for ln in data.get("lines", []):
        if ln.get("kind") in COLORS and len(ln.get("pts", [])) >= 2:
            out.append({"kind": ln["kind"], "value": ln.get("value"), "pts": [tuple(p) for p in ln["pts"]]})
    return out


def save_lines(path, lines):
    if not path:
        return
    if not lines:
        if os.path.isfile(path):
            os.remove(path)
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "lines": [{"kind": ln["kind"], "value": ln["value"], "pts": [list(p) for p in ln["pts"]]}
                                           for ln in lines]}, f, ensure_ascii=False, indent=1)


class GraticuleTraceMixin:
    """Wymaga w __init__: self.grat_lines = [], self._grat_current = None, self._grat_bands = [],
    self.graticule_result = None."""

    def _build_graticule_box(self):
        box = QgsCollapsibleGroupBox(self.tr("Analiza kształtu siatki narysowanej na mapie"))
        box.setCollapsed(True)
        box.setToolTip(self.tr("Obrysuj na skanie kilka południków i równoleżników siatki geograficznej mapy. Kształt linii "
                               "(proste, łuki, zbieżność) wskazuje klasę odwzorowania, a promienie łuków – równoleżnik standardowy."))
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.cmb_grat_kind = QComboBox()
        self.cmb_grat_kind.addItem(self.tr("Południk"), "meridian")
        self.cmb_grat_kind.addItem(self.tr("Równoleżnik"), "parallel")
        self.ed_grat_value = QLineEdit()
        self.ed_grat_value.setPlaceholderText(self.tr("wartość, np. 20° lub 52°30′ (opcjonalnie)"))
        self.ed_grat_value.setToolTip(self.tr("Długość (południk) lub szerokość (równoleżnik) z opisu siatki na mapie. "
                                              "Bez wartości rozpoznawana jest tylko klasa odwzorowania."))
        row.addWidget(self.cmb_grat_kind)
        row.addWidget(self.ed_grat_value, 1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.btn_grat_draw = QPushButton(self.tr("Rysuj linię"))
        self.btn_grat_draw.setCheckable(True)
        self.btn_grat_draw.setToolTip(self.tr("Klikaj na skanie punkty wzdłuż linii siatki (co najmniej 4 na całej długości); "
                                              "prawy przycisk myszy kończy linię."))
        self.btn_grat_draw.toggled.connect(self.on_graticule_draw_toggled)
        self.btn_grat_undo = QPushButton(self.tr("Usuń ostatnią"))
        self.btn_grat_undo.clicked.connect(self.remove_last_graticule_line)
        self.btn_grat_clear = QPushButton(self.tr("Wyczyść"))
        self.btn_grat_clear.clicked.connect(self.clear_graticule_lines)
        for b in (self.btn_grat_draw, self.btn_grat_undo, self.btn_grat_clear):
            row.addWidget(b)
        lay.addLayout(row)
        self.lbl_grat = QLabel()
        self.lbl_grat.setWordWrap(True)
        lay.addWidget(self.lbl_grat)
        row = QHBoxLayout()
        self.btn_grat_analyze = QPushButton(self.tr("Analizuj kształt siatki"))
        self.btn_grat_analyze.clicked.connect(self.analyze_graticule)
        self.btn_grat_hyp = QPushButton(self.tr("Użyj jako hipotezy"))
        self.btn_grat_hyp.setToolTip(self.tr("Wpisuje pierwsze zgodne odwzorowanie i odczytane parametry do testu hipotezy"))
        self.btn_grat_hyp.clicked.connect(self.graticule_to_hypothesis)
        row.addWidget(self.btn_grat_analyze, 1)
        row.addWidget(self.btn_grat_hyp)
        lay.addLayout(row)
        self._update_graticule_label()
        return box

    # --- rysowanie ---------------------------------------------------------------------
    def on_graticule_draw_toggled(self, on):
        if on:
            if self.old_raster_layer is None:
                self.btn_grat_draw.setChecked(False)
                self.set_status(self.tr("Najpierw wczytaj skan mapy dawnej."), "warn")
                return
            if not self.btn_capture.isChecked():
                self.btn_capture.setChecked(True)
            self._grat_current = []
            self.set_status(self.tr("Linia siatki: klikaj punkty wzdłuż linii na skanie, prawy przycisk – koniec linii."))
        else:
            self._finish_graticule_line()
        self._draw_graticule_bands()

    def graticule_click(self, point, button):
        """Kliknięcie na mapie dawnej podczas rysowania linii siatki; True – obsłużone."""
        if self._grat_current is None:
            return False
        if button == Qt.MouseButton.RightButton:
            self.btn_grat_draw.setChecked(False)          # → _finish_graticule_line
            return True
        if button != Qt.MouseButton.LeftButton:
            return True
        self._grat_current.append((point.x(), point.y()))
        self._draw_graticule_bands()
        return True

    def _finish_graticule_line(self):
        pts, self._grat_current = self._grat_current, None
        if not pts:
            return
        if len(pts) < 2:
            self.set_status(self.tr("Linia siatki wymaga co najmniej 2 punktów – pominięto."), "warn")
            return
        value = None
        text = self.ed_grat_value.text().strip()
        if text:
            try:
                value = pj.parse_angle(text)
            except ValueError:
                self.set_status(self.tr("Niepoprawny zapis kąta „{t}” – linia zapisana bez wartości.").format(t=text), "warn")
        self.grat_lines.append({"kind": self.cmb_grat_kind.currentData(), "value": value, "pts": pts})
        self._save_graticule()
        self._update_graticule_label()
        msg = self.tr("Dodano linię siatki ({n} punktów).").format(n=len(pts))
        if len(pts) < 4:
            msg += " " + self.tr("Przy mniej niż 4 punktach nie da się sprawdzić krzywizny.")
        self.set_status(msg, "ok" if len(pts) >= 4 else "warn")

    def remove_last_graticule_line(self):
        if self.grat_lines:
            self.grat_lines.pop()
            self._save_graticule()
        self._update_graticule_label()
        self._draw_graticule_bands()

    def clear_graticule_lines(self):
        self.grat_lines = []
        self.graticule_result = None
        self._save_graticule()
        self._update_graticule_label()
        self._draw_graticule_bands()

    def _update_graticule_label(self):
        n_m = sum(1 for ln in self.grat_lines if ln["kind"] == "meridian")
        n_p = len(self.grat_lines) - n_m
        self.lbl_grat.setText(self.tr("Linie: {m} południków, {p} równoleżników.").format(m=n_m, p=n_p))
        self.btn_grat_analyze.setEnabled(n_m + n_p >= 2)
        self.btn_grat_hyp.setEnabled(self.graticule_result is not None and bool(self.graticule_result.candidates))

    # --- pasma na mapie dawnej ---------------------------------------------------------
    def _drop_graticule_bands(self):
        for band in self._grat_bands:
            try:
                band.reset(Qgis.GeometryType.Line)
                if band.scene() is not None:
                    band.scene().removeItem(band)
            except RuntimeError:
                pass
        self._grat_bands = []

    def _draw_graticule_bands(self):
        self._drop_graticule_bands()
        lines = list(self.grat_lines)
        if self._grat_current:
            lines.append({"kind": self.cmb_grat_kind.currentData(), "pts": self._grat_current, "current": True})
        for ln in lines:
            band = QgsRubberBand(self.old_canvas, Qgis.GeometryType.Line)
            band.setStrokeColor(COLORS[ln["kind"]])
            band.setWidth(3 if ln.get("current") else 2)
            if ln.get("current"):
                band.setLineStyle(Qt.PenStyle.DashLine)
            band.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in ln["pts"]]), None)
            self._grat_bands.append(band)

    # --- zapis obok skanu --------------------------------------------------------------
    def _save_graticule(self):
        try:
            save_lines(sidecar_path(self.old_raster_layer), self.grat_lines)
        except OSError as e:
            self.set_status(self.tr("Nie udało się zapisać linii siatki: {e}").format(e=e), "warn")

    def load_graticule_lines(self):
        """Po wczytaniu skanu: linie siatki z pliku obok skanu."""
        self._grat_current = None
        self.graticule_result = None
        try:
            self.grat_lines = load_lines(sidecar_path(self.old_raster_layer))
        except (OSError, ValueError, TypeError) as e:
            QgsMessageLog.logMessage(f"graticule sidecar: {e}", "QMapAnalyst", Qgis.MessageLevel.Warning)
            self.grat_lines = []
        if hasattr(self, "lbl_grat"):
            self._update_graticule_label()
        self._draw_graticule_bands()

    # --- analiza -------------------------------------------------------------------------
    def analyze_graticule(self):
        if len(self.grat_lines) < 2:
            return
        res = gr.analyze(self.grat_lines)
        self.graticule_result = res
        names = {p.key: p.name for p in pj.PROJECTIONS}
        self.txt_proj.setHtml(report.graticule_html(res, report.palette_colors(self.txt_proj), names))
        self._update_graticule_label()
        if res.candidates:
            self.set_status(self.tr("Kształt siatki: {c}. Zgodne odwzorowania: {k}.").format(
                c=self._graticule_class_name(res.cls), k=", ".join(self.tr(names.get(k, k)) for k in res.candidates)), "ok")
        else:
            self.set_status(self.tr("Nie rozpoznano klasy odwzorowania – zobacz uwagi w raporcie."), "warn")

    def _graticule_class_name(self, cls):
        return {"cylindrical": self.tr("walcowe"), "trapezoidal": self.tr("trapezowe"),
                "pseudocylindrical": self.tr("pseudowalcowe"), "conic": self.tr("stożkowe"),
                "bonne": self.tr("Bonne'a"), "polyconic": self.tr("wielostożkowe lub poprzeczne")}.get(cls, cls)

    def graticule_to_hypothesis(self):
        res = self.graticule_result
        if res is None or not res.candidates:
            return
        free = [k for k in res.candidates if pj.hypothesis_params(k)]
        if not free:
            self.set_status(self.tr("Zgodne odwzorowania nie mają parametrów do testu hipotezy."), "warn")
            return
        key = free[0]
        i = self.cmb_hyp_proj.findData(key)
        if i >= 0:
            self.cmb_hyp_proj.setCurrentIndex(i)
        p = res.params
        values = {"lat1": p.get("lat1", p.get("lat1_tangent")), "lat2": p.get("lat2"),
                  "lon0": p.get("central_meridian")}
        for k, ed in self.hyp_edits.items():
            v = values.get(k)
            ed.setText("" if v is None else f"{v:.4f}")
        j = self.cmb_hyp_meridian.findData("Greenwich")
        if j >= 0:
            self.cmb_hyp_meridian.setCurrentIndex(j)
        self.set_status(self.tr("Parametry z siatki wpisane do testu hipotezy – uzupełnij brakujące i uruchom test."), "ok")
