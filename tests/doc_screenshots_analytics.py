"""
Zrzuty do dokumentacji analityki (odwzorowanie serii, kształt siatki, hipotezy środka, kompilacja, wariogram,
mapa niepewności). Uruchomienie bez offscreen (potrzebne czcionki), na KOPIACH bibliotek:
    python-qgis.bat tests/doc_screenshots_analytics.py pl|en <kielce.gpkg> <brodowski.gpkg> [sigma.tif]

* kielce.gpkg – z niego arkusz G. A. Rizzi Zannoniego, Carte de la Pologne, ark. 14 (1772),
* brodowski.gpkg – Mapa Prus i Nowego Śląska (Brodowski, 1796–1802), 32 arkusze,
* sigma.tif – mapa niepewności σ tej mozaiki (z rektyfikacji wydawnictwa, ze stylem .qml obok).

Linie siatki „obrysowane” na skanie Zannoniego są wyznaczone z dopasowanego odwzorowania (z szumem ok. 2 px) –
ilustrują interfejs; plik linii obok skanu nie jest zapisywany.
"""
import faulthandler; faulthandler.enable()  # noqa: E702
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.dirname(HERE)
OUT_DIR = os.path.join(PLUGIN_DIR, "docs")
PKG = os.path.basename(PLUGIN_DIR)
LANG = sys.argv[1] if len(sys.argv) > 1 else "pl"
KIELCE, BRODOWSKI = sys.argv[2], sys.argv[3]
SIGMA = sys.argv[4] if len(sys.argv) > 4 else None
SUFFIX = "" if LANG == "pl" else "_en"
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
os.environ.pop("QT_QPA_PLATFORM", None)

import numpy as np  # noqa: E402
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsProject, QgsRasterLayer,  # noqa: E402
                       QgsRectangle, QgsSettings)

qgs = QgsApplication([], True)
qgs.initQgis()
from qgis.PyQt.QtCore import QCoreApplication, QTranslator  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow, QMessageBox, QSplitter  # noqa: E402
from qgis.gui import QgsCollapsibleGroupBox, QgsLayerTreeMapCanvasBridge, QgsMapCanvas, QgsMapCanvasItem  # noqa: E402

lang_mod = __import__(f"{PKG}.lang", fromlist=["*"])
lang_mod.set_language(LANG)
translator = QTranslator()
translator.load(os.path.join(PLUGIN_DIR, "i18n", f"QMapAnalyst_{LANG}.qm"))
QgsApplication.installTranslator(translator)
dock_mod = __import__(f"{PKG}.dockwidget", fromlist=["*"])
lp = __import__(f"{PKG}.library_panel", fromlist=["*"])
pd = __import__(f"{PKG}.publication_dialog", fromlist=["*"])
prd = __import__(f"{PKG}.publication_rectify_dialog", fromlist=["*"])
pj = __import__(f"{PKG}.projections", fromlist=["*"])
lb = __import__(f"{PKG}.library", fromlist=["*"])
bk = __import__(f"{PKG}.block", fromlist=["*"])

QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
SETTINGS = {k: QgsSettings().value(k) for k in (lp.SETTINGS_PATH, lp.SETTINGS_SET_ONLY, dock_mod.SETTINGS_NAMES)}
VARIOGRAM_TITLE = "Wariogram reszt"
COMPILATION_TITLE = "Rekonstrukcja kompilacji – obszary o jednolitej geometrii"


class Iface:
    def __init__(self):
        self.win = QMainWindow()
        self.canvas = QgsMapCanvas(self.win)
        self.win.setCentralWidget(self.canvas)

    def mapCanvas(self):
        return self.canvas

    def mainWindow(self):
        return self.win


def settle(canvas=None, n=40):
    for _ in range(n):
        qgs.processEvents()
    if canvas is not None:
        canvas.refresh()
        canvas.waitWhileRendering()
        for _ in range(n):
            qgs.processEvents()


def save(widget, name):
    path = os.path.join(OUT_DIR, f"{name}{SUFFIX}.png")
    widget.grab().save(path)
    print("saved", path)


def rtr(text):
    return QCoreApplication.translate("QMapAnalystReport", text)


def tab_index(title):
    tw = dock.tab_widget
    return next(i for i in range(tw.count()) if tw.tabText(i) == dock.tr(title))


def group_box(title):
    return next(b for b in dock.findChildren(QgsCollapsibleGroupBox) if b.title() == dock.tr(title))


def scroll_to(browser, text):
    browser.moveCursor(browser.textCursor().MoveOperation.End)
    browser.find(text, browser.document().FindFlag.FindBackward)
    browser.ensureCursorVisible()
    bar = browser.verticalScrollBar()                       # nagłówek u góry widoku
    bar.setValue(bar.value() + browser.cursorRect().top() - 8)
    cur = browser.textCursor()
    cur.clearSelection()
    browser.setTextCursor(cur)


def zoom_main(extent, pad=0.08):
    w, h = extent.width(), extent.height()
    iface.canvas.setExtent(QgsRectangle(extent.xMinimum() - pad * w, extent.yMinimum() - pad * h,
                                        extent.xMaximum() + pad * w, extent.yMaximum() + pad * h))


crs = QgsCoordinateReferenceSystem("EPSG:2180")
project = QgsProject.instance()
project.setCrs(crs)
iface = Iface()
iface.canvas.setDestinationCrs(crs)
iface.win.resize(1100, 820)
bridge = QgsLayerTreeMapCanvasBridge(project.layerTreeRoot(), iface.canvas)   # jak w QGIS: drzewo warstw → mapa
osm = QgsRasterLayer("type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&zmax=19&zmin=0", "OpenStreetMap", "wms")
if osm.isValid():
    project.addMapLayer(osm)


def only_layers(*keep):
    for item in iface.canvas.scene().items():               # znaczniki punktów i ramki arkusza z doku
        if isinstance(item, QgsMapCanvasItem):
            item.hide()
    for lyr in list(project.mapLayers().values()):
        if lyr not in keep and lyr is not osm:
            project.removeMapLayer(lyr.id())


def osm_to_bottom():
    if osm.isValid():
        root = project.layerTreeRoot()
        node = root.findLayer(osm.id())
        root.insertChildNode(-1, node.clone())
        root.removeChildNode(node)


dock = dock_mod.QMapAnalystDockWidget(iface)
dock._save_graticule = lambda: None                        # bez pliku linii obok skanu
dock.chk_names.setChecked(True)
dock.resize(1180, 980)
dock.show()
panel = dock.library_panel
panel.chk_set_only.setChecked(False)
splitter = dock.findChild(QSplitter)

# =====================================================================================
# 1. Zannoni (arkusz z siatką): raport analizy, ranking z bootstrapem, hipotezy środka, kształt siatki
# =====================================================================================
assert panel.use_library(KIELCE)
with lb.Library.open(KIELCE) as lib:
    zan = next(m for m in lib.maps() if m.title.startswith("Zan"))
    aid = lib.analyses(zan.map_id)[0].analysis_id
assert dock.open_library_analysis(aid)
dock.cmb_transform_type.setCurrentIndex(dock.cmb_transform_type.findData("affine"))
dock._recalc_timer.stop()
dock.run_analysis()
dock._recalc_timer.stop()
dock.zoom_full_old()
print("analysis:", dock.lbl_status.text())

# raport analizy: wariogram i rekonstrukcja kompilacji, obszary na skanie
dock.generate_compilation_regions()
splitter.setSizes([430, 540])
dock.tab_widget.setCurrentIndex(tab_index("Analiza"))
settle()
scroll_to(dock.txt_report, rtr(COMPILATION_TITLE))
settle(dock.old_canvas)
save(dock, "analysis_compilation")
scroll_to(dock.txt_report, rtr(VARIOGRAM_TITLE))
settle(dock.old_canvas)
save(dock, "analysis_variogram")

# odwzorowanie: ranking (kolumna bootstrap, przedziały) i hipotezy środka
dock.estimate_projection()
dock.clear_old_overlays()
best = dock.projection.best
print("projection:", best.key, {k: round(v, 2) for k, v in best.params_deg.items()})
dock.run_centre_hypotheses()
print("centres:", dock.lbl_status.text())
group_box("Test hipotezy – znane parametry odwzorowania").setCollapsed(False)
splitter.setSizes([300, 680])
dock.tab_widget.setCurrentIndex(tab_index("Odwzorowanie"))
settle(dock.old_canvas)
save(dock, "projection_centres")
group_box("Test hipotezy – znane parametry odwzorowania").setCollapsed(True)

# kształt siatki: 3 południki i 3 równoleżniki z dopasowanego odwzorowania (z szumem), analiza
rng = np.random.default_rng(3)
lon_r, lat_r = dock._graticule_range(dock.projection)
lines = pj.graticule_lines(best, lon_r, lat_r, 1.0, samples=60)
ext = dock.old_raster_layer.extent()


def inside(xy):
    return ((xy[:, 0] > ext.xMinimum()) & (xy[:, 0] < ext.xMaximum()) &
            (xy[:, 1] > ext.yMinimum()) & (xy[:, 1] < ext.yMaximum()))


traced = []
for kind in ("meridian", "parallel"):
    cand = [(v, xy[inside(xy)]) for k, v, xy in lines if k == kind]
    cand = [(v, xy) for v, xy in cand if len(xy) >= 12]
    for v, xy in cand[::max(1, len(cand) // 3)][:3]:
        pts = xy[np.linspace(0, len(xy) - 1, 8).astype(int)] + rng.normal(0, 2.0, (8, 2))
        traced.append({"kind": kind, "value": v, "pts": [tuple(map(float, p)) for p in pts]})
dock.grat_lines = traced
dock._update_graticule_label()
dock._draw_graticule_bands()
dock.analyze_graticule()
print("graticule:", dock.lbl_status.text())
group_box("Analiza kształtu siatki narysowanej na mapie").setCollapsed(False)
dock.zoom_full_old()
splitter.setSizes([440, 540])
dock.tab_widget.setCurrentIndex(tab_index("Odwzorowanie"))
settle(dock.old_canvas)
save(dock, "graticule_shape")
group_box("Analiza kształtu siatki narysowanej na mapie").setCollapsed(True)
dock.clear_graticule_lines()

# =====================================================================================
# 2. Brodowski: wyrównanie blokowe (Bez zszycia, wariogram, kompilacja), odwzorowanie serii, rektyfikacja
# =====================================================================================
dock.clear_old_overlays()
assert panel.use_library(BRODOWSKI)
with lb.Library.open(BRODOWSKI) as lib:
    brod = max(lib.maps(), key=lambda m: len(lib.analyses(m.map_id)))
pub = pd.PublicationDialog(panel, brod.map_id, dock, None)
pub.resize(1250, 860)
pub.show()
pub.tabs.setCurrentWidget(pub.block)
pub.block.ensure()
settle()
pub.block.tbl.resizeColumnsToContents()                     # widoczna także kolumna „Bez zszycia”
bsplit = pub.block.findChild(QSplitter)
if bsplit is not None:
    bsplit.setSizes([820, 400])
settle()
save(pub, "block_compilation")
print("block:", pub.block.lbl_info.text()[:200])

# obszary kompilacji serii na mapie głównej
regions = pub.block.add_regions_layer()
only_layers(regions)
osm_to_bottom()
if regions is not None:
    regions.updateExtents()
    zoom_main(regions.extent())
iface.win.show()
settle(iface.canvas, 120)
save(iface.canvas, "regions_main")
iface.win.hide()

# odwzorowanie serii: ranking z bootstrapem, hipotezy środka
pdlg = pub.block.open_projection()
pdlg.resize(1150, 820)
pdlg.run()
settle()
save(pdlg, "series_projection")
pdlg.run_centres()
settle()
save(pdlg, "series_centres")
pdlg.close()

# rektyfikacja wydawnictwa – opcja mapy niepewności
blk = pub.block
rdlg = prd.PublicationRectifyDialog(panel, blk.sheets, pub.pub.map, blk.unit_m,
                                    bk.slider_to_weight(blk.sld_seam.value()), blk.model(), pub)
rdlg.chk_uncert.setChecked(True)
rdlg.resize(900, 760)
rdlg.show()
settle()
save(rdlg, "pubrect_uncertainty")
rdlg.close()
pub.close()

# mapa niepewności σ na mapie głównej
if SIGMA and os.path.exists(SIGMA):
    only_layers()
    sig = QgsRasterLayer(SIGMA, dock.tr("niepewność położenia σ [m]"))
    qml = os.path.splitext(SIGMA)[0] + ".qml"
    if os.path.exists(qml):
        sig.loadNamedStyle(qml)
    sig.renderer().setOpacity(0.75)
    project.addMapLayer(sig)
    osm_to_bottom()
    zoom_main(sig.extent(), 0.03)
    iface.win.show()
    settle(iface.canvas, 160)
    save(iface.canvas, "uncertainty_main")

dock.cleanup()
for k, v in SETTINGS.items():
    if v is None:
        QgsSettings().remove(k)
    else:
        QgsSettings().setValue(k, v)
print("DONE")
