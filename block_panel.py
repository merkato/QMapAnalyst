"""
Zakładka „Wyrównanie blokowe” okna wydawnictwa wieloarkuszowego (#8): model arkusza, suwak
„niezależne ↔ zszyte”, σ₀ i RMSE arkuszy, przesunięcie arkusza względem sąsiadów, arkusz odstający,
szczeliny na stykach, krzywa RMSE ↔ szczelina i warstwy (zasięgi po wyrównaniu, wektory szczelin).
"""

import math

from qgis.PyQt.QtCore import QCoreApplication, Qt, QTimer
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QSplitter, QVBoxLayout, QWidget,
)
from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsFeature, QgsField, QgsFillSymbol, QgsGeometry, QgsMarkerSymbol,
    QgsPalLayerSettings, QgsPointXY, QgsProject, QgsRendererCategory, QgsSingleSymbolRenderer, QgsTextFormat,
    QgsVectorLayer, QgsVectorLayerSimpleLabeling,
)

from . import block as bk
from . import charts as ch
from . import compilation as cp
from . import library as lb
from . import series_report as srep
from .layers import replace_features, tag_layer, tagged_layer
from .series_dialog import _INT, _REAL, _STR, _item, _num, _table, row_index, sorted_fill


def tr(text):
    return QCoreApplication.translate("QMapAnalystLibrary", text)


FREE_COLUMN = 7


def rigid_text(labels):
    return tr("Arkusze liczone afinicznie – za mało lub źle rozmieszczone punkty, ramka w modelu biliniowym "
              "wywijała się albo była rozciągnięta: {s}.").format(
        s=", ".join(labels))


def model_labels():
    return {"bilinear": tr("Biliniowa w ramce (8 parametrów)"), "affine": tr("Afiniczna (6 parametrów)"),
            "helmert": tr("Helmert (4 parametry)")}


class BlockPanel(QWidget):
    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.sheets, self.skipped, self.result, self.curve = [], [], None, []
        self._comp_key, self._comp = None, None
        self.lib_crs, self._projection_dialog = None, None
        self.unit_m, self.chart_svg, self.map_id, self._pending = 1.0, None, None, False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.recompute)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Model arkusza:")))
        self.cmb_model = QComboBox()
        for key, label in model_labels().items():
            self.cmb_model.addItem(label, key)
        self.cmb_model.currentIndexChanged.connect(self.on_model_changed)
        top.addWidget(self.cmb_model)
        top.addSpacing(16)
        top.addWidget(QLabel(tr("niezależne")))
        self.sld_seam = QSlider(Qt.Orientation.Horizontal)
        self.sld_seam.setRange(0, 100)
        self.sld_seam.setValue(bk.SEAM_SLIDER_DEFAULT)
        self.sld_seam.setToolTip(tr("Waga warunków zgodności wspólnych narożników ramek względem punktów dopasowania: "
                                    "w lewo – arkusze wpasowane osobno, w prawo – styki domknięte"))
        self.sld_seam.valueChanged.connect(lambda _v: self._timer.start())
        top.addWidget(self.sld_seam, 1)
        top.addWidget(QLabel(tr("zszyte")))
        self.lbl_weight = QLabel()
        self.lbl_weight.setMinimumWidth(70)
        top.addWidget(self.lbl_weight)
        lay.addLayout(top)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.tbl = _table([tr("Arkusz"), tr("Siatka"), tr("Punkty"), "σ₀ [m]", "RMSE [m]",
                           tr("Przesunięcie wzgl. sąsiadów [m]"), tr("Odstający"), tr("Bez zszycia")])
        self.tbl.itemChanged.connect(self.on_item_changed)
        self._filling = False
        split.addWidget(self.tbl)
        self.chart = srep.SvgChart()
        self.chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        split.addWidget(self.chart)
        split.setSizes([520, 380])
        lay.addWidget(split, 1)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        lay.addWidget(self.lbl_info)
        row = QHBoxLayout()
        self.btn_layers = QPushButton(tr("Zasięgi i szczeliny na mapie"))
        self.btn_layers.setToolTip(tr("Warstwy: zasięgi arkuszy po wyrównaniu blokowym i wektory szczelin na stykach "
                                      "oraz w punktach wiążących"))
        self.btn_layers.clicked.connect(self.add_layers)
        row.addWidget(self.btn_layers)
        self.btn_save_grid = QPushButton(tr("Zapisz układ siatki"))
        self.btn_save_grid.setToolTip(tr("Zapisz w bibliotece położenie arkuszy w siatce (wiersz, kolumna) – "
                                         "wykryte po wpasowaniu albo poprawione w kolumnie „Siatka”"))
        self.btn_save_grid.clicked.connect(self.save_grid)
        row.addWidget(self.btn_save_grid)
        self.btn_regions = QPushButton(tr("Obszary kompilacji"))
        self.btn_regions.setToolTip(tr("Punkty dopasowania wszystkich arkuszy pokolorowane wg obszarów o jednolitej skali "
                                       "i obrocie w nominalnym układzie ramek (deformacja papieru arkuszy usunięta) – "
                                       "obszary przekraczające granice arkuszy wskazują różne źródła kompilacji"))
        self.btn_regions.clicked.connect(self.add_regions_layer)
        row.addWidget(self.btn_regions)
        self.btn_projection = QPushButton(tr("Odwzorowanie serii…"))
        self.btn_projection.setToolTip(tr("Odwzorowanie kartograficzne wspólne dla wszystkich arkuszy: jedna siatka, "
                                          "transformacja na arkusz, arkusze związane narożnikami ramek – rozróżnia "
                                          "odwzorowania, których pojedynczy arkusz nie rozróżni"))
        self.btn_projection.clicked.connect(self.open_projection)
        row.addWidget(self.btn_projection)
        row.addStretch()
        lay.addLayout(row)

    # --- dane --------------------------------------------------------------------
    def load(self, lib, map_id, current=None):
        self.map_id = map_id
        self.sheets, self.skipped = bk.sheets_from_library(lib, map_id, current)
        self.lib_crs = lib.crs_wkt
        self.unit_m = lb.crs_metres_per_unit(lib.crs_wkt)
        self.curve = []
        self._pending = True
        if self.isVisible():                            # zakładka otwarta – od razu; inaczej przy pierwszym pokazaniu
            self.recompute()

    def ensure(self):
        """Wyniki policzone (zakładka liczy się leniwie – okno wydawnictwa otwiera się od razu)."""
        if self._pending:
            self.recompute()
        return self.result

    def showEvent(self, event):
        super().showEvent(event)
        if self._pending:
            self.recompute()

    def model(self):
        return self.cmb_model.currentData()

    def on_model_changed(self, _i=None):
        self.curve = []
        self.recompute()

    def recompute(self):
        self._pending = False
        w = bk.slider_to_weight(self.sld_seam.value())
        self.lbl_weight.setText("w = 0" if w == 0 else f"w = {w:.3g}")
        self.result = None
        if not self.sheets:
            self.tbl.setRowCount(0)
            self.lbl_info.setText(tr("Brak arkuszy z ramką mapy – wyrównanie blokowe wymaga ramek (Zasięg mapy w panelu GCP)."))
            self.btn_layers.setEnabled(False)
            return
        try:
            self.result = bk.adjust(self.sheets, self.model(), w, unit_m=self.unit_m)
        except bk.BlockError as e:
            self.tbl.setRowCount(0)
            self.lbl_info.setText(tr("Nie można wyrównać: {e}").format(e=e))
            self.btn_layers.setEnabled(False)
            return
        if not self.curve:
            self.curve = bk.tradeoff(self.sheets, self.model(), positions=(0, 25, 40, 50, 60, 75, 90, 100), unit_m=self.unit_m)
        self.btn_layers.setEnabled(True)
        sorted_fill(self.tbl, self._fill_table)
        self._fill_info()
        self._draw_chart()
        self.refresh_layers()

    def _fill_table(self):
        r = self.result
        t = self.tbl
        self._filling = True
        t.setRowCount(len(self.sheets))
        for k, s in enumerate(self.sheets):
            out = k in r.outlier_sheets
            grid = f"{s.grid[0] + 1}, {s.grid[1] + 1}" if s.grid else "–"
            cells = [_item(s.label, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), _item(grid),
                     _item(str(len(s.src))), _item(_num(r.sheet_sigma0[k])), _item(_num(r.sheet_rmse[k])),
                     _item(_num(r.sheet_offset[k]) if r.sheet_offset else "–"), _item("!" if out else "")]
            if out:
                for it in cells:
                    it.setBackground(QBrush(QColor(220, 50, 50, 60)))
            cells[1].setToolTip(tr("wiersz, kolumna w siatce arkuszy – zapisane w bibliotece") if s.grid_saved else
                                tr("wiersz, kolumna w siatce arkuszy – wykryte po wstępnym wpasowaniu; "
                                   "dwuklik – popraw (np. „2, 3”)"))
            cells[1].setFlags(cells[1].flags() | Qt.ItemFlag.ItemIsEditable)
            free = _item("")
            free.setFlags((free.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable)
            free.setCheckState(Qt.CheckState.Checked if s.free else Qt.CheckState.Unchecked)
            free.setToolTip(tr("Arkusz spoza cięcia arkuszowego (np. w innej skali, arkusz pośredni): jego narożniki "
                               "nie są zszywane z sąsiadami. Zapisywane w bibliotece."))
            cells.append(free)
            cells[0].setData(Qt.ItemDataRole.UserRole, k)
            for c, it in enumerate(cells):
                t.setItem(k, c, it)
        self._filling = False

    def on_item_changed(self, item):
        k = row_index(self.tbl, item.row())
        if self._filling or not 0 <= k < len(self.sheets):
            return
        if item.column() == FREE_COLUMN:
            self.set_free(k, item.checkState() == Qt.CheckState.Checked)
            return
        if item.column() != 1:
            return
        parts = [p for p in item.text().replace(";", ",").split(",") if p.strip()]
        try:
            row, col = (int(p) - 1 for p in parts)
        except ValueError:
            self.recompute()
            return
        s = self.sheets[k]
        s.grid, s.grid_saved = (row, col), False
        self.curve = []
        self._timer.start()

    def set_free(self, k, free):
        """Arkusz k bez zszywania narożników – zapis w bibliotece i ponowne wyrównanie."""
        s = self.sheets[k]
        if s.free == bool(free):
            return True
        if s.key:
            try:
                with self.panel.library() as lib:
                    lib.set_free_corners(s.key, free)
            except lb.LibraryError as e:
                self.lbl_info.setText(self.panel._library_error(e))
                return False
        s.free = bool(free)
        if s.analysis is not None:
            s.analysis.free_corners = 1 if free else None
        self.curve = []
        self._timer.start()
        return True

    def open_projection(self):
        """Okno estymacji odwzorowania wspólnego dla serii (bieżące arkusze, flagi „Bez zszycia” i waga zszycia)."""
        if not self.sheets:
            return None
        from .series_projection_dialog import SeriesProjectionDialog
        crs = self.panel.library_crs()
        label = crs.authid() or crs.description() if crs.isValid() else ""
        dlg = SeriesProjectionDialog(self.sheets, self.lib_crs, self.unit_m, bk.slider_to_weight(self.sld_seam.value()),
                                     label, self)
        dlg.show()
        self._projection_dialog = dlg
        return dlg

    def save_grid(self):
        if not self.sheets:
            return False
        layout = {s.key: (s.grid[0] if s.grid else None, s.grid[1] if s.grid else None,
                          getattr(s.analysis, "priority", None)) for s in self.sheets if s.key}
        try:
            with self.panel.library() as lib:
                lib.set_sheet_layout(layout)
        except lb.LibraryError as e:
            self.lbl_info.setText(self.panel._library_error(e))
            return False
        for s in self.sheets:
            s.grid_saved = s.grid is not None
        sorted_fill(self.tbl, self._fill_table)
        self.lbl_info.setText(tr("Zapisano układ siatki arkuszy w bibliotece."))
        return True

    def _fill_info(self):
        r = self.result
        g_mean, g_max = r.gap_stats()
        lines = [tr("σ₀ = {s} m, RMSE punktów = {r} m, liczba nadwyżkowa {f}.").format(
            s=_num(r.sigma0), r=_num(r.rmse), f=r.redundancy)]
        if math.isfinite(g_mean):
            lines.append(tr("Szczeliny na stykach (narożniki ramek): średnio {a} m, maks. {b} m.").format(
                a=_num(g_mean * self.unit_m), b=_num(g_max * self.unit_m)))
        nodes = bk.corner_nodes(self.sheets)
        linked = {i for owners in nodes.values() for i, _k in owners}
        lines.append(tr("Zszyte narożniki: {n} węzłów (narożniki odległe po wstępnym wpasowaniu nie są łączone).").format(n=len(nodes)))
        lonely = [s.label for i, s in enumerate(self.sheets) if i not in linked and not s.free]
        free = [s.label for s in self.sheets if s.free]
        if free:
            lines.append(tr("Arkusze bez zszywania narożników: {s}.").format(s=", ".join(free)))
        suspect = bk.suspect_corner_links(self.sheets, nodes)
        if suspect:
            pairs = ", ".join(f"{self.sheets[a].label}–{self.sheets[b].label}" for a, b, _g in suspect[:6])
            lines.append(tr("Podejrzanie odległe zszyte narożniki: {s} – jeśli arkusz jest spoza cięcia "
                            "arkuszowego (inna skala), zaznacz „Bez zszycia”.").format(s=pairs))
        if lonely and len(self.sheets) > 1:
            lines.append(tr("Arkusze bez wspólnych narożników z sąsiadami: {s}.").format(s=", ".join(lonely)))
        if r.ties:
            bad = sum(1 for w in r.tie_std if w > 3.29)
            lines.append(tr("Punkty wiążące (ten sam obiekt na dwóch arkuszach): {n}, odstające {k}.").format(n=len(r.ties), k=bad))
        if r.outlier_sheets:
            lines.append(tr("Arkusz odstający: {s} – jego punkty są systematycznie przesunięte względem sąsiadów.").format(
                s=", ".join(self.sheets[i].label for i in r.outlier_sheets)))
        if r.rigid:
            lines.append(rigid_text([self.sheets[i].label for i in r.rigid]))
        vg = r.residual_variogram(self.unit_m)
        if vg is not None:
            kinds = {"random": tr("błąd głównie losowy"), "systematic": tr("błąd skorelowany przestrzennie"),
                     "mixed": tr("błąd częściowo skorelowany")}
            lines.append(tr("Wariogram reszt: samorodek {p}% progu, zasięg {d} km – {k}.").format(
                p=_num(vg["nugget_ratio"] * 100), d=_num(vg["range"] / 1000.0), k=kinds[vg["kind"]]))
        lines += self._compilation_line()
        if self.skipped:
            lines.append(tr("Pominięte arkusze bez ramki mapy: {s}.").format(
                s=", ".join(a.sheet or f"#{a.analysis_id}" for a in self.skipped)))
        self.lbl_info.setText(" ".join(lines))

    def _compilation_line(self):
        comp = self.compilation()
        if comp is None:
            return []
        from . import report
        res = comp[0]
        ds, dr = res.spread()
        out = [tr("Kompilacja (układ ramek, {n} arkuszy): obszarów {k}, rozrzut skali {ds}%, obrotu {dr}° – {v}").format(
            n=len(set(comp[1].tolist())), k=res.n_regions, ds=_num(ds * 100), dr=_num(dr),
            v=report._compilation_verdict(res.verdict))]
        same = bk.shared_cells(self.sheets)
        if same:
            out.append(tr("Arkusze w tym samym polu siatki: {s} – popraw kolumnę „Siatka”, bo błędne położenie arkusza "
                          "udaje odrębny obszar kompilacji.").format(s="; ".join(", ".join(g) for g in same)))
        return out

    def compilation(self):
        """Rekonstrukcja kompilacji serii w nominalnym układzie ramek: (CompilationResult, arkusz, punkt) albo None.
        Nie zależy od modelu ani wagi zszycia – liczona ponownie tylko po zmianie siatki, flag „Bez zszycia” lub punktów."""
        key = tuple((s.grid, s.free, len(s.src), tuple(map(tuple, s.frame))) for s in self.sheets)
        if key != self._comp_key:
            self._comp_key, self._comp = key, None
            src, dst, si, pi = bk.paper_points(self.sheets)
            if len(set(si.tolist())) >= 2:
                res = cp.reconstruct(src, dst * self.unit_m)
                if res is not None:
                    self._comp = (res, si, pi)
        return self._comp

    def _region_features(self, layer):
        res, si, pi = self.compilation()
        feats = []
        for k, (i, j) in enumerate(zip(si, pi)):
            s = self.sheets[int(i)]
            x, y = s.dst[int(j)]
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(x), float(y))))
            f.setAttributes([s.label, s.names[int(j)] if int(j) < len(s.names) else "", int(res.labels[k]) + 1,
                             _finite(float(res.local_scale[k] / res.global_scale)),
                             _finite(float(res.local_rotation[k] - res.global_rotation))])
            feats.append(f)
        return feats

    def add_regions_layer(self):
        """Warstwa punktów serii pokolorowanych wg obszarów kompilacji (odświeżana, jeśli już jest w projekcie)."""
        comp = self.compilation()
        if comp is None:
            self.lbl_info.setText(tr("Rekonstrukcja kompilacji serii wymaga co najmniej 2 arkuszy w siatce i 8 punktów dopasowania."))
            return None
        lyr = tagged_layer("block_regions", self.map_id)
        if lyr is None:
            lyr = QgsVectorLayer("Point", tr("Wydawnictwo – obszary kompilacji"), "memory")
            crs = self.panel.library_crs()
            if crs.isValid():
                lyr.setCrs(crs)
            lyr.dataProvider().addAttributes([QgsField("sheet", _STR), QgsField("name", _STR), QgsField("region", _INT),
                                              QgsField("local_scale", _REAL), QgsField("local_rot", _REAL)])
            lyr.updateFields()
            tag_layer(lyr, "block_regions", self.map_id)
            QgsProject.instance().addMapLayer(lyr)
        replace_features(lyr, self._region_features(lyr))
        cats = []
        for reg in sorted({int(v) for v in comp[0].labels}):
            color = cp.UNASSIGNED_COLOR if reg < 0 else cp.REGION_COLORS[reg % len(cp.REGION_COLORS)]
            sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": color, "outline_color": "white", "size": "2.6"})
            label = tr("niepasujące") if reg < 0 else tr("obszar {n}").format(n=reg + 1)
            cats.append(QgsRendererCategory(reg + 1, sym, label))
        lyr.setRenderer(QgsCategorizedSymbolRenderer("region", cats))
        lyr.triggerRepaint()
        return lyr

    def _draw_chart(self):
        svg = ch.tradeoff_curve(self.curve, self._nearest_curve_pos(), srep.chart_texts())
        self.chart.set_svg(svg)
        self.chart_svg = svg

    def _nearest_curve_pos(self):
        if not self.curve:
            return None
        v = self.sld_seam.value()
        return min((p[0] for p in self.curve), key=lambda q: abs(q - v))

    # --- warstwy -----------------------------------------------------------------
    def _poly_features(self, layer):
        r = self.result
        feats = []
        for k, s in enumerate(self.sheets):
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in r.footprint(k)]]))
            f.setAttributes([s.label, len(s.src), _finite(r.sheet_sigma0[k]), _finite(r.sheet_rmse[k]),
                             _finite(r.sheet_offset[k] if r.sheet_offset else float("nan"))])
            feats.append(f)
        return feats

    def _gap_features(self, layer):
        feats = []
        for g in self.result.gaps:
            (x, y), (dx, dy) = g.at, g.vec
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x - dx / 2, y - dy / 2), QgsPointXY(x + dx / 2, y + dy / 2)]))
            f.setAttributes([g.kind, f"{self.sheets[g.a].label}/{self.sheets[g.b].label}", g.name, round(g.gap * self.unit_m, 2)])
            feats.append(f)
        return feats

    def refresh_layers(self):
        """Warstwy zasięgów i szczelin już dodane do projektu – wyniki bieżącego wyrównania."""
        if self.result is None or self.map_id is None:
            return []
        out = []
        for tag, make in (("block_footprints", self._poly_features), ("block_gaps", self._gap_features)):
            lyr = tagged_layer(tag, self.map_id)
            if lyr is not None:
                out.append(replace_features(lyr, make(lyr)))
        if tagged_layer("block_regions", self.map_id) is not None:
            self.add_regions_layer()
        return out

    def add_layers(self):
        r = self.result
        if r is None:
            return []
        existing = self.refresh_layers()
        if len(existing) == 2:
            return existing
        crs = self.panel.library_crs()
        poly = QgsVectorLayer("Polygon", tr("Wyrównanie blokowe – zasięgi arkuszy"), "memory")
        lines = QgsVectorLayer("LineString", tr("Wyrównanie blokowe – szczeliny"), "memory")
        for lyr in (poly, lines):
            if crs.isValid():
                lyr.setCrs(crs)
        poly.dataProvider().addAttributes([QgsField("sheet", _STR), QgsField("points", _INT), QgsField("sigma0_m", _REAL),
                                           QgsField("rmse_m", _REAL), QgsField("offset_m", _REAL)])
        lines.dataProvider().addAttributes([QgsField("kind", _STR), QgsField("sheets", _STR), QgsField("name", _STR),
                                            QgsField("gap_m", _REAL)])
        poly.updateFields()
        lines.updateFields()
        poly.dataProvider().addFeatures(self._poly_features(poly))
        lines.dataProvider().addFeatures(self._gap_features(lines))
        for lyr in (poly, lines):
            lyr.updateExtents()
        poly.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"color": "0,140,200,25", "outline_color": "0,110,170", "outline_width": "0.5"})))
        settings = QgsPalLayerSettings()
        settings.fieldName = "sheet"
        fmt = QgsTextFormat()
        fmt.setSize(11)
        settings.setFormat(fmt)
        poly.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        poly.setLabelsEnabled(True)
        from .layers import style_arrows
        style_arrows(lines, QColor(208, 59, 59), 0.6)
        tag_layer(poly, "block_footprints", self.map_id)
        tag_layer(lines, "block_gaps", self.map_id)
        QgsProject.instance().addMapLayers([poly, lines])
        return [poly, lines]

def _finite(v):
    return round(v, 3) if v is not None and math.isfinite(v) else None
