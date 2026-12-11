"""
Okno „Odwzorowanie serii”: estymacja odwzorowania kartograficznego wspólnego dla wszystkich arkuszy wydawnictwa
(projections.estimate_series_projections) – ranking kandydatów, przedziały ufności z profilu wiarygodności,
stabilność rankingu z bootstrapu, test hipotezy o znanych parametrach i eksport CSV.
"""

import math

import numpy as np
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QTextBrowser, QVBoxLayout, QWidget,
)

from . import export as ex
from . import library as lb
from . import projections as pj
from . import report
from .lang import num
from .math_engine import EngineError


def tr(text):
    return QCoreApplication.translate("QMapAnalystLibrary", text)


def series_lonlat(sheets, lib_crs, unit_m):
    """(λ, φ) punktów dopasowania wszystkich arkuszy po kolei oraz te same punkty w układzie biblioteki [m]
    (None – układ biblioteki geograficzny albo o nieznanych jednostkach)."""
    dst = np.vstack([s.dst for s in sheets if len(s.dst)]) if any(len(s.dst) for s in sheets) else np.zeros((0, 2))
    to_ll = lb.crs_transformer(lib_crs, "EPSG:4326")
    ll = np.array([to_ll(x, y) for x, y in dst], float).reshape(-1, 2) if to_ll else dst.copy()
    ref = dst * unit_m if unit_m and math.isfinite(unit_m) else None
    return ll, ref


def _num_item(value, digits):
    it = QTableWidgetItem("–" if value is None or not math.isfinite(value) else num(value, digits, group=False))
    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return it


class SeriesProjectionDialog(QDialog):
    def __init__(self, sheets, lib_crs, unit_m, seam_weight, crs_label="", parent=None):
        super().__init__(parent)
        self.sheets, self.lib_crs, self.unit_m, self.seam_weight = sheets, lib_crs, unit_m, seam_weight
        self.crs_label = crs_label
        self.est = None
        self.setWindowTitle(tr("Odwzorowanie serii"))
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        info = QLabel(tr("Jedna siatka odwzorowania dla wszystkich arkuszy: każdy arkusz ma własną transformację "
                         "(skan, skurcz papieru), a sąsiednie arkusze wiążą wspólne narożniki ramek i punkty wiążące. "
                         "O kształcie siatki decyduje zasięg całej serii, a nie pojedynczego arkusza."))
        info.setWordWrap(True)
        lay.addWidget(info)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Model arkusza:")))
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem(tr("Afiniczny (skurcz papieru)"), "affine")
        self.cmb_mode.addItem(tr("Helmert (podobieństwo)"), "helmert")
        top.addWidget(self.cmb_mode)
        top.addWidget(QLabel(tr("zszycie narożników: w = {w}").format(w=f"{seam_weight:.3g}")))
        top.addStretch()
        self.btn_run = QPushButton(tr("Szacuj odwzorowanie serii"))
        self.btn_run.clicked.connect(self.run)
        top.addWidget(self.btn_run)
        lay.addLayout(top)
        self.progress = QProgressBar()
        self.progress.hide()
        lay.addWidget(self.progress)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels([tr("Odwzorowanie"), "σ₀ [m]", "RMSE [m]", "ΔAICc", tr("Waga"),
                                            tr("Bootstrap")])
        self.tbl.horizontalHeaderItem(5).setToolTip(tr("Odsetek losowań punktów ze zwracaniem (bootstrap), w których "
                                                       "odwzorowanie wygrywa – stabilność rankingu"))
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 6):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.verticalHeader().setDefaultSectionSize(22)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.itemSelectionChanged.connect(self.on_selected)
        split.addWidget(self.tbl)
        self.txt = QTextBrowser()
        split.addWidget(self.txt)
        split.setSizes([260, 340])
        lay.addWidget(split, 1)
        lay.addWidget(self._build_hypothesis_box())

        row = QHBoxLayout()
        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        row.addWidget(self.lbl_status, 1)
        self.btn_csv = QPushButton(tr("Eksport CSV…"))
        self.btn_csv.clicked.connect(self.export_csv)
        row.addWidget(self.btn_csv)
        close = QPushButton(tr("Zamknij"))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)
        self._update_enabled()

    # --- hipoteza ------------------------------------------------------------------
    def _build_hypothesis_box(self):
        box = QGroupBox(tr("Test hipotezy – znane parametry odwzorowania"))
        form = QFormLayout(box)
        self.cmb_preset = QComboBox()
        self.cmb_preset.addItem(tr("— własne parametry —"), None)
        for pr in pj.PRESETS:
            self.cmb_preset.addItem(QCoreApplication.translate("QMapAnalystReport", pr["name"]), pr["id"])
        self.cmb_preset.currentIndexChanged.connect(self.apply_preset)
        form.addRow(tr("Mapa:"), self.cmb_preset)
        self.cmb_proj = QComboBox()
        for proj in pj.PROJECTIONS:
            if proj.free:
                self.cmb_proj.addItem(QCoreApplication.translate("QMapAnalystReport", proj.name), proj.key)
        self.cmb_proj.currentIndexChanged.connect(self.update_fields)
        form.addRow(tr("Odwzorowanie:"), self.cmb_proj)
        self.edits = {}
        for key in ("lon0", "lat0", "lat1", "lat2"):
            ed = QLineEdit()
            ed.setPlaceholderText(tr("np. 17°02′ E, 17 2 0 lub 17,033") if key == "lon0" else tr("np. 51° N lub 51,0"))
            ed.returnPressed.connect(self.run_hypothesis)
            label = QCoreApplication.translate("QMapAnalystReport", pj.PARAM_LABELS[key]) + ":"
            if key == "lon0":
                w = QWidget()
                h = QHBoxLayout(w)
                h.setContentsMargins(0, 0, 0, 0)
                self.cmb_meridian = QComboBox()
                self.cmb_meridian.addItem("Greenwich", "Greenwich")
                for name, _off in pj.PRIME_MERIDIANS:
                    self.cmb_meridian.addItem(QCoreApplication.translate("QMapAnalystReport", name), name)
                h.addWidget(ed, 1)
                h.addWidget(QLabel(tr("od")))
                h.addWidget(self.cmb_meridian)
                form.addRow(label, w)
            else:
                form.addRow(label, ed)
            self.edits[key] = ed
        self.btn_hyp = QPushButton(tr("Testuj hipotezę"))
        self.btn_hyp.clicked.connect(self.run_hypothesis)
        form.addRow(self.btn_hyp)
        self.btn_centres = QPushButton(tr("Sprawdź historyczne środki (obserwatoria)"))
        self.btn_centres.setToolTip(tr("Odwzorowania ze środkiem w znanych obserwatoriach – ustalony środek to mniej parametrów, "
                                       "AICc go premiuje, jeśli hipoteza jest trafna."))
        self.btn_centres.clicked.connect(self.run_centres)
        form.addRow(self.btn_centres)
        self.update_fields()
        return box

    def update_fields(self, *_a):
        used = pj.hypothesis_params(self.cmb_proj.currentData()) if self.cmb_proj.currentData() else ()
        for k, ed in self.edits.items():
            ed.setEnabled(k in used)
        self.cmb_meridian.setEnabled("lon0" in used)

    def apply_preset(self, *_a):
        pr = next((p for p in pj.PRESETS if p["id"] == self.cmb_preset.currentData()), None)
        if pr is None:
            return
        self.cmb_proj.setCurrentIndex(max(0, self.cmb_proj.findData(pr["key"])))
        for k, ed in self.edits.items():
            ed.setText(pr["params"].get(k, ""))
        self.cmb_meridian.setCurrentIndex(max(0, self.cmb_meridian.findData(pr["meridian"])))

    def hypothesis_values(self):
        key = self.cmb_proj.currentData()
        params = {}
        for k in pj.hypothesis_params(key):
            text = self.edits[k].text().strip()
            label = QCoreApplication.translate("QMapAnalystReport", pj.PARAM_LABELS[k])
            if not text:
                raise ValueError(tr("Podaj wartość parametru: {p}").format(p=label))
            try:
                v = pj.parse_angle(text)
            except ValueError:
                raise ValueError(tr("Niepoprawny zapis kąta „{t}” ({p}).").format(t=text, p=label))
            if k == "lon0":
                v = (v + pj.meridian_offset(self.cmb_meridian.currentData()) + 180.0) % 360.0 - 180.0
            elif not -90.0 <= v <= 90.0:
                raise ValueError(tr("Szerokość poza zakresem ±90°: {p}").format(p=label))
            params[k] = v
        return key, params

    def run_hypothesis(self):
        try:
            key, params = self.hypothesis_values()
        except ValueError as e:
            self.lbl_status.setText(str(e))
            return
        if self.est is None:
            self.run()
            if self.est is None:
                return
        try:
            cand = pj.add_hypothesis(self.est, key, params)
        except EngineError as e:
            self.lbl_status.setText(str(e))
            return
        self.fill()
        self.tbl.selectRow(self.est.candidates.index(cand))
        self.lbl_status.setText(tr("Hipoteza: σ₀ = {s} m, ΔAICc = {d}, miejsce w rankingu: {r}.").format(
            s=num(cand.sigma0_px, 1), d=num(cand.delta_aicc, 1), r=self.est.candidates.index(cand) + 1))

    def run_centres(self):
        if self.est is None:
            self.run()
            if self.est is None:
                return
        rows = pj.centre_hypotheses(self.est)
        self.txt.setHtml(report.centres_html(rows, report.palette_colors(self.txt)))
        best, status = pj.centre_verdict(rows)
        if status == "supported":
            self.lbl_status.setText(tr("Zgodna hipoteza środka: {c} – {p}.").format(
                c=report.tr(best["centre"]), p=report.tr(best["cand"].name)))
        elif status == "ambiguous":
            self.lbl_status.setText(tr("Dane nie rozróżniają historycznych środków – pasuje kilka obserwatoriów (szczegóły w raporcie)."))
        else:
            self.lbl_status.setText(tr("Żaden historyczny środek nie wyjaśnia danych lepiej niż swobodne dopasowanie."))

    # --- estymacja -----------------------------------------------------------------
    def _update_enabled(self):
        self.btn_csv.setEnabled(self.est is not None)

    def run(self):
        ll, ref = series_lonlat(self.sheets, self.lib_crs, self.unit_m)
        self.progress.setRange(0, len(pj.PROJECTIONS) + 2)
        self.progress.setValue(0)
        self.progress.show()

        def progress(i, n):
            self.progress.setRange(0, n)
            self.progress.setValue(i)
            QApplication.processEvents()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            label = tr("Układ biblioteki ({crs})").format(crs=self.crs_label) if self.crs_label else tr("Układ biblioteki")
            self.est = pj.estimate_series_projections(self.sheets, ll, ref_xy_m=ref, ref_label=label,
                                                      mode=self.cmb_mode.currentData(),
                                                      seam_weight=self.seam_weight, progress=progress)
        except EngineError as e:
            self.est = None
            self.lbl_status.setText(str(e))
        finally:
            QApplication.restoreOverrideCursor()
            self.progress.hide()
        self.fill()
        self._update_enabled()
        b = self.est.best if self.est is not None else None
        if b is None:
            return
        if self.est.conclusive:
            self.lbl_status.setText(tr("Najlepsze dopasowanie: {name} (σ₀ = {s} m, waga {w}%, bootstrap {b}%).").format(
                name=QCoreApplication.translate("QMapAnalystReport", b.name), s=num(b.sigma0_px, 1),
                w=num(b.weight * 100, 0), b=num(b.boot_share * 100, 0) if math.isfinite(b.boot_share) else "–"))
        else:
            self.lbl_status.setText(tr("Wynik nierozstrzygnięty – odwzorowania równorzędne albo ranking niestabilny "
                                       "w bootstrapie. Szczegóły pod tabelą."))

    def fill(self):
        t = self.tbl
        t.blockSignals(True)
        t.setRowCount(0)
        est = self.est
        if est is None:
            t.blockSignals(False)
            self.txt.clear()
            return
        best = est.best
        highlight = [best] if est.conclusive else est.equivalent()
        t.setRowCount(len(est.candidates))
        for r, c in enumerate(est.candidates):
            name = QTableWidgetItem(QCoreApplication.translate("QMapAnalystReport", c.name)
                                    + (tr(" (hipoteza)") if c.is_hypothesis else ""))
            if any(c is h for h in highlight):
                f = name.font()
                f.setBold(True)
                name.setFont(f)
            if c.is_hypothesis:
                f = name.font()
                f.setItalic(True)
                name.setFont(f)
            t.setItem(r, 0, name)
            t.setItem(r, 1, _num_item(c.sigma0_px, 1))
            t.setItem(r, 2, _num_item(c.rmse, 1))
            t.setItem(r, 3, _num_item(c.delta_aicc, 1))
            t.setItem(r, 4, _num_item(c.weight * 100, 1))
            t.setItem(r, 5, _num_item(c.boot_share * 100, 0))
        t.blockSignals(False)
        if best is not None:
            t.selectRow(est.candidates.index(best))
        self.on_selected()

    def selected(self):
        if self.est is None:
            return None
        rows = sorted({i.row() for i in self.tbl.selectedIndexes()})
        return self.est.candidates[rows[0]] if rows and rows[0] < len(self.est.candidates) else self.est.best

    def on_selected(self):
        c = self.selected()
        if c is None:
            return
        colors = report.palette_colors(self.txt)
        html = report.candidate_html(c, self.est, 300.0, colors)
        html += report.projection_summary_html(self.est, 300.0, colors)
        self.txt.setHtml(html)

    def export_csv(self):
        if self.est is None:
            return None
        path, _f = QFileDialog.getSaveFileName(self, tr("Eksport CSV"), "odwzorowanie_serii.csv", "CSV (*.csv)")
        if not path:
            return None
        return self.write_csv(path)

    def write_csv(self, path):
        rows = []
        for r, c in enumerate(self.est.candidates, 1):
            rows.append([r, c.key, c.name, f"{c.sigma0_px:.3f}", f"{c.rmse:.3f}", f"{c.delta_aicc:.3f}",
                         f"{c.weight:.4f}", f"{c.boot_share:.3f}", pj.candidate_params_text(c)])
        return ex.write_csv(path, ["rank", "key", "name", "sigma0_m", "rmse_m", "delta_aicc", "weight",
                                   "bootstrap_share", "params_deg"], rows)
