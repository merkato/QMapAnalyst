"""
Okno „Rektyfikacja wydawnictwa”: wszystkie arkusze mapy jako jedna mozaika – zszycie (węzły siatki albo
wyrównanie blokowe), pole korekcji lokalnej w terenie, przycięcie do ramek, priorytet arkuszy i suwak
„przycinanie ↔ blendowanie” przy zakładkach, mozaika VRT, opcjonalnie mozaika COG z blendowaniem,
zapis siatki i zasięgów w bibliotece.
"""

import math
import os

import numpy as np
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
    QSlider, QVBoxLayout,
)
from qgis.core import QgsProject, QgsRasterLayer

from . import block as bk
from . import library as lb
from . import publication_rectify as pr
from . import rectify as rc
from . import uncertainty as un
from .block_panel import rigid_text
from .rectify_dialog import _m, format_labels, method_labels, nice_resolution
from .tasks import run_task


def tr(text):
    return QCoreApplication.translate("QMapAnalystLibrary", text)


class PublicationRectifyDialog(QDialog):
    def __init__(self, panel, sheets, map_info, unit_m=1.0, seam_weight=None, model="bilinear", parent=None):
        super().__init__(parent)
        self.panel = panel
        self.sheets = [s for s in sheets if s.key]          # bez niezapisanego stanu bieżącego
        self.map = map_info
        self.unit_m = unit_m
        self.seam_weight = seam_weight
        self.model = model
        self.plan = None
        self.outputs = []
        self.task = None
        self.background = True
        self.setWindowTitle(tr("Rektyfikacja wydawnictwa wieloarkuszowego"))
        self.resize(620, 640)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.recompute)
        self._build()
        self.recompute()

    # --- interfejs ---------------------------------------------------------------
    def _build(self):
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.cmb_stitch = QComboBox()
        self.cmb_stitch.addItem(tr("Węzły siatki – styki bez szczelin"), pr.STITCH_NODES)
        self.cmb_stitch.addItem(tr("Wyrównanie blokowe (suwak z zakładki) – arkusze zachodzące na siebie"), pr.STITCH_BLOCK)
        if any(s.grid is None for s in self.sheets):
            self.cmb_stitch.setCurrentIndex(1)
        self.cmb_stitch.currentIndexChanged.connect(lambda _i: self._timer.start())
        form.addRow(tr("Zszycie"), self.cmb_stitch)
        self.cmb_method = QComboBox()
        for key, label in method_labels().items():
            self.cmb_method.addItem(label, key)
        self.cmb_method.currentIndexChanged.connect(self.on_method_changed)
        form.addRow(tr("Korekcja"), self.cmb_method)
        row = QHBoxLayout()
        self.sld_smooth = QSlider(Qt.Orientation.Horizontal)
        self.sld_smooth.setRange(0, 100)
        self.sld_smooth.setValue(50)
        self.sld_smooth.setEnabled(False)
        self.sld_smooth.valueChanged.connect(lambda _v: self._timer.start())
        self.chk_auto = QCheckBox(tr("auto"))
        self.chk_auto.setChecked(True)
        self.chk_auto.toggled.connect(self.on_method_changed)
        row.addWidget(QLabel(tr("luźno")))
        row.addWidget(self.sld_smooth, 1)
        row.addWidget(QLabel(tr("sztywno")))
        row.addWidget(self.chk_auto)
        form.addRow(tr("Wygładzanie"), row)
        row = QHBoxLayout()
        self.sld_blend = QSlider(Qt.Orientation.Horizontal)
        self.sld_blend.setRange(0, 100)
        self.sld_blend.setValue(0)
        self.sld_blend.setToolTip(tr("Lewy koniec – strefa zakładki należy do arkusza o wyższym priorytecie; w prawo – "
                                     "szersze płynne przejście między arkuszami"))
        self.sld_blend.valueChanged.connect(self.on_blend_changed)
        self.lbl_blend = QLabel()
        self.lbl_blend.setMinimumWidth(90)
        row.addWidget(QLabel(tr("przycinanie")))
        row.addWidget(self.sld_blend, 1)
        row.addWidget(QLabel(tr("blendowanie")))
        row.addWidget(self.lbl_blend)
        form.addRow(tr("Zakładki"), row)
        self.lst_priority = QListWidget()
        self.lst_priority.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.lst_priority.setMaximumHeight(120)
        self.lst_priority.setToolTip(tr("Kolejność arkuszy przy zakładkach – przeciągnij; u góry arkusz najważniejszy"))
        for i in pr.priority_order(self.sheets, {s.key: getattr(s.analysis, "priority", None) for s in self.sheets}):
            it = QListWidgetItem(self.sheets[i].label)
            it.setData(Qt.ItemDataRole.UserRole, self.sheets[i].key)
            self.lst_priority.addItem(it)
        self.lst_priority.model().rowsMoved.connect(lambda *a: self._timer.start())
        form.addRow(tr("Priorytet"), self.lst_priority)
        self.lbl_stats = QLabel()
        self.lbl_stats.setWordWrap(True)
        form.addRow(tr("Wynik"), self.lbl_stats)
        self.spin_res = QDoubleSpinBox()
        self.spin_res.setDecimals(3)
        self.spin_res.setRange(0.001, 1e6)
        self.spin_res.setValue(self._default_resolution())
        self.spin_res.setSuffix(" /px")
        form.addRow(tr("Rozdzielczość"), self.spin_res)
        self.cmb_format = QComboBox()
        for key, label in format_labels().items():
            self.cmb_format.addItem(label, key)
        form.addRow(tr("Format"), self.cmb_format)
        row = QHBoxLayout()
        self.ed_dir = QLineEdit(self._default_dir())
        btn = QPushButton("…")
        btn.clicked.connect(self.browse)
        row.addWidget(self.ed_dir, 1)
        row.addWidget(btn)
        form.addRow(tr("Katalog wynikowy"), row)
        self.chk_add = QCheckBox(tr("Dodaj do projektu"))
        self.chk_add.setChecked(True)
        self.chk_composite = QCheckBox(tr("Zapisz też mozaikę COG z blendowaniem"))
        self.chk_uncert = QCheckBox(tr("Zapisz mapę niepewności położenia (σ, GeoTIFF)"))
        self.chk_uncert.setToolTip(tr("Średni błąd położenia punktu mozaiki [m]: niepewność transformacji arkuszy z wyrównania "
                                      "blokowego i interpolacji pola korekcji (kriging z wariogramu reszt). Warstwa "
                                      "„wiarygodność” – gdzie mozaice można ufać, a gdzie brakuje punktów dopasowania."))
        self.chk_save = QCheckBox(tr("Zapisz siatkę, priorytet i zasięgi arkuszy w bibliotece"))
        self.chk_save.setChecked(True)
        for c in (self.chk_add, self.chk_composite, self.chk_uncert, self.chk_save):
            form.addRow("", c)
        lay.addLayout(form)
        self.lbl_progress = QLabel()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        lay.addWidget(self.lbl_progress)
        lay.addWidget(self.progress)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.btn_run = bb.addButton(tr("Rektyfikuj"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_run.clicked.connect(self.run)
        self.btn_cancel = bb.addButton(tr("Przerwij"), QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_cancel.clicked.connect(self.cancel)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._set_running(False)

    def _default_resolution(self):
        vals = []
        for s in self.sheets:
            if len(s.src) >= 3:
                try:
                    f = np.linalg.lstsq(np.column_stack([np.ones(len(s.src)), s.src]), s.dst, rcond=None)[0]
                    vals.append(math.sqrt(abs(f[1, 0] * f[2, 1] - f[2, 0] * f[1, 1])))
                except np.linalg.LinAlgError:
                    continue
        return nice_resolution(float(np.median(vals))) if vals else 1.0

    def _default_dir(self):
        scans = [s.analysis.scan_path for s in self.sheets if s.analysis is not None and s.analysis.scan_path]
        base = os.path.dirname(scans[0]) if scans else os.path.expanduser("~")
        return os.path.join(base, pr.safe_name(self.map.title or "wydawnictwo") + "_rektyfikacja")

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, tr("Katalog wynikowy"), self.ed_dir.text())
        if path:
            self.ed_dir.setText(path)

    def on_method_changed(self, *_a):
        tps = self.cmb_method.currentData() == "tps"
        self.chk_auto.setEnabled(tps)
        self.sld_smooth.setEnabled(tps and not self.chk_auto.isChecked())
        self._timer.start()

    def blend_width(self):
        """Szerokość przejścia [jednostki układu]: suwak 0…100 → 0 … 10 % mediany szerokości arkusza."""
        if self.plan is None or not self.plan.sheets:
            return 0.0
        widths = [float(np.hypot(*(sp.ring[96] - sp.ring[0]))) for sp in self.plan.sheets]
        return self.sld_blend.value() / 100.0 * 0.1 * float(np.median(widths))

    def on_blend_changed(self, _v=None):
        w = self.blend_width()
        self.lbl_blend.setText(tr("przycięcie") if w <= 0 else f"{_m(w * self.unit_m)} m")
        self.chk_composite.setEnabled(w > 0 and bool(self.plan and self.plan.overlaps()))

    def priorities(self):
        return {self.lst_priority.item(k).data(Qt.ItemDataRole.UserRole): k for k in range(self.lst_priority.count())}

    # --- obliczenia --------------------------------------------------------------
    def recompute(self):
        method = self.cmb_method.currentData()
        lam = None if (method != "tps" or self.chk_auto.isChecked()) else rc.slider_to_lambda(self.sld_smooth.value())
        try:
            self.plan = pr.build_plan(self.sheets, method, lam, self.cmb_stitch.currentData(), self.model,
                                      self.seam_weight, self.priorities(), self.unit_m)
        except (bk.BlockError, rc.RectifyError) as e:
            self.plan = None
            self.lbl_stats.setText(tr("Nie można zbudować planu: {e}").format(e=e))
            self.btn_run.setEnabled(False)
            return
        self.btn_run.setEnabled(True)
        c = self.plan.correction
        if method == "tps" and c.auto:
            self.sld_smooth.blockSignals(True)
            self.sld_smooth.setValue(int(round(rc.lambda_to_slider(c.lam))))
            self.sld_smooth.blockSignals(False)
        f = self.unit_m
        lines = [tr("RMSE przed korekcją {a} m → po korekcji {b} m").format(a=_m(c.rmse_before * f), b=_m(c.rmse_after * f))]
        if math.isfinite(c.loo_rmse):
            lines.append(tr("walidacja krzyżowa {v} m").format(v=_m(c.loo_rmse * f)))
        ov = self.plan.overlaps()
        lines.append(tr("Zakładki arkuszy: {n} par.").format(n=len(ov)) if ov else tr("Arkusze stykają się bez zakładek."))
        if self.plan.block is not None and self.plan.block.rigid:
            lines.append(rigid_text([self.sheets[i].label for i in self.plan.block.rigid]))
        missing = [s.label for s in self.sheets if not (s.analysis and s.analysis.scan_path and os.path.exists(s.analysis.scan_path))]
        if missing:
            lines.append("<b>" + tr("Brak pliku skanu: {s} – arkusze zostaną pominięte.").format(s=", ".join(missing)) + "</b>")
        self.lbl_stats.setText("<br>".join(lines))
        self.sld_blend.setEnabled(bool(ov))
        self.on_blend_changed()

    # --- przetworzenie -----------------------------------------------------------
    def run(self):
        """Przetworzenie w tle (QgsTask) – okno i QGIS odpowiadają, pasek postępu, możliwość przerwania.
        background=False – od razu (testy); wtedy zwraca listę arkuszy."""
        if self.plan is None or self.task is not None:
            return []
        out_dir = self.ed_dir.text().strip()
        if not out_dir:
            return []
        scans = {s.key: s.analysis.scan_path for s in self.sheets if s.analysis is not None}
        crs = self.panel.library_crs()
        job = {"plan": self.plan, "scans": scans, "dir": out_dir, "crs": crs.authid() or crs.toWkt(),
               "res": self.spin_res.value(), "fmt": self.cmb_format.currentData(), "width": self.blend_width(),
               "composite": self.chk_composite.isEnabled() and self.chk_composite.isChecked(),
               "uncertainty": self.chk_uncert.isChecked(),
               "name": pr.safe_name(self.map.title or "mozaika")}
        self._set_running(True)
        self.task = run_task(tr("Rektyfikacja wydawnictwa"), lambda progress, canceled: _publication_job(job, progress),
                             self._done, self.background, self._on_progress)
        return self.outputs if not self.background else []

    def _set_running(self, on):
        self.progress.setVisible(on)
        self.lbl_progress.setVisible(on)
        self.progress.setValue(0)
        self.btn_run.setEnabled(not on)
        self.btn_cancel.setVisible(on)

    def _on_progress(self, frac, text):
        self.progress.setValue(int(1000 * frac))
        self.lbl_progress.setText(text)

    def cancel(self):
        if self.task is not None:
            self.task.cancel()

    def _done(self, result, error):
        self.task = None
        self._set_running(False)
        if error is not None:
            if not isinstance(error, InterruptedError):
                QMessageBox.warning(self, tr("Rektyfikacja wydawnictwa"), tr("Nie udało się przetworzyć arkuszy: {e}").format(e=error))
            else:
                self.lbl_stats.setText(self.lbl_stats.text() + "<br>" + tr("Przerwano."))
            return
        self.outputs = result["outputs"]
        if self.chk_save.isChecked():
            self._save_library()
        if self.chk_add.isChecked() and self.outputs:
            self._add_to_project(result["mosaic"], result["layers"], result["blended"], result.get("uncertainty"))
        self.lbl_stats.setText(self.lbl_stats.text() + "<br>" + tr("Zapisano {n} arkuszy w katalogu {d}.").format(
            n=len(self.outputs), d=result["dir"]))
        info = result.get("uncertainty_info")
        if info:
            self.lbl_stats.setText(self.lbl_stats.text() + "<br>" + tr(
                "Niepewność położenia σ: mediana {m} m, 95% obszaru poniżej {p} m.").format(
                m=_m(info["median"]), p=_m(info["p95"])))

    def reject(self):
        if self.task is not None and QMessageBox.question(
                self, tr("Rektyfikacja wydawnictwa"), tr("Przetwarzanie trwa. Przerwać?")) != QMessageBox.StandardButton.Yes:
            return
        self.cancel()
        super().reject()

    def _save_library(self):
        prio = self.priorities()
        layout = {s.key: (s.grid[0] if s.grid else None, s.grid[1] if s.grid else None, prio.get(s.key)) for s in self.sheets}
        label = self.cmb_method.currentData() + ("" if self.plan.stitch == pr.STITCH_NODES else f"+block:{self.model}")
        try:
            with self.panel.library() as lib:
                lib.set_sheet_layout(layout)
                lib.save_footprints(self.map.map_id, pr.footprints_items(self.plan, label))
        except lb.LibraryError as e:
            QMessageBox.warning(self, tr("Rektyfikacja wydawnictwa"), self.panel._library_error(e))

    def _add_to_project(self, mosaic, layers, blended, uncertainty=None):
        project = QgsProject.instance()
        root = project.layerTreeRoot()
        title = self.map.title or tr("wydawnictwo")
        group = root.insertGroup(0, tr("{t} – rektyfikacja").format(t=title))
        if uncertainty:
            lyr = QgsRasterLayer(uncertainty, tr("{t} – niepewność położenia σ [m]").format(t=title))
            if lyr.isValid():
                lyr.loadNamedStyle(os.path.splitext(uncertainty)[0] + ".qml")
                project.addMapLayer(lyr, False)
                group.addLayer(lyr)
                group.findLayer(lyr.id()).setItemVisibilityChecked(False)
        if blended:
            lyr = QgsRasterLayer(blended, tr("{t} – mozaika z blendowaniem").format(t=title))
            if lyr.isValid():
                project.addMapLayer(lyr, False)
                group.addLayer(lyr)
        if self.plan.overlaps() and self.blend_width() > 0:
            for path, sp in zip(layers, [sp for sp in self.plan.sheets if sp.output]):   # u góry – najważniejszy
                lyr = QgsRasterLayer(path, sp.sheet.label)
                if lyr.isValid():
                    project.addMapLayer(lyr, False)
                    group.addLayer(lyr)
        elif mosaic:
            lyr = QgsRasterLayer(mosaic, tr("{t} – mozaika").format(t=title))
            if lyr.isValid():
                project.addMapLayer(lyr, False)
                group.addLayer(lyr)


def _publication_job(job, progress):
    """Wątek roboczy: arkusze, mozaika, maski blendowania, mozaika z blendowaniem (tylko GDAL i numpy)."""
    plan = job["plan"]
    n = max(len(plan.sheets), 1)
    steps = 1.15 if job["composite"] else 1.0

    def sheet_progress(k, _n, frac):
        return progress((k + frac) / n / steps, tr("Arkusz {k} z {n}: {s}").format(
            k=k + 1, n=n, s=plan.sheets[k].sheet.label))
    outputs = pr.warp_sheets(plan, job["scans"], job["dir"], job["crs"], job["res"], job["fmt"], sheet_progress)
    progress(1.0 / steps, tr("Mozaika VRT…"))
    mosaic = pr.write_mosaic(plan, os.path.join(job["dir"], job["name"] + ".vrt"), job["res"]) if outputs else None
    layers = pr.write_blend_vrts(plan, job["width"]) if outputs else []
    blended = None
    if job["composite"] and layers:
        progress(1.0 / steps, tr("Mozaika z blendowaniem…"))
        blended = pr.composite(layers, os.path.join(job["dir"], job["name"] + "_blend.tif"), fmt=job["fmt"])
    unc = unc_info = None
    if job.get("uncertainty") and outputs:
        progress(1.0 / steps, tr("Mapa niepewności położenia…"))
        unc = os.path.join(job["dir"], job["name"] + "_sigma.tif")
        unc_info = un.write_uncertainty(plan, unc, job["crs"])
    progress(1.0, "")
    return {"outputs": outputs, "mosaic": mosaic, "layers": layers, "blended": blended, "dir": job["dir"],
            "uncertainty": unc, "uncertainty_info": unc_info}
