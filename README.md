# QMapAnalyst

**QMapAnalyst** is a QGIS plugin for the cartometric analysis of historical maps. Inspired by the classic MapAnalyst software, it lets researchers, cartographers and historians measure the accuracy and local distortions of a historical map, estimate its paper scale and **the map projection it was most likely drawn in**, all inside QGIS.

![QMapAnalyst panel: reference grid, scale isolines and displacement vectors on an Austrian cadastral sheet (1:2880)](docs/results_en.png)

## 🆕 In development: projection and compilation analytics

New ways to find out **how a map was made**: its projection, its sources, the structure of its errors.

* **Projection of a whole series** (*Block adjustment* tab → *Series projection…*) – one graticule for all sheets of a publication. Every sheet keeps its own transformation (scan, paper shrinkage), and neighbouring sheets are tied by shared frame corners and tie points. The extent of the whole series decides the shape of the graticule, so the result is far more reliable than for a single sheet. Ranking with a bootstrap over sheets, hypothesis test, CSV export.
* **Uncertainty of projection parameters** – a **bootstrap** column (share of resamples won), 95 % **profile-likelihood** and bootstrap confidence intervals (\* – the interval reaches the parameter's bound), **multistart** fitting with alternative near-optimal solutions reported.
* **Historical centre hypotheses** – *Test historical centres (observatories)* tests projections centred on 17 observatories and initial points (Paris, Greenwich, Ferro, Vienna – St. Stephen's, Pulkovo, Warsaw, Krakow, Königsberg, Vilnius, Lviv, Budapest – Gellért Hill, Rauenberg, Sucha Góra…), one row per centre.
* **Graticule shape analysis** – trace a few meridians and parallels drawn on the map. A χ² test of straight lines versus circular arcs, a common vertex and common arc centres gives the projection class (cylindrical, trapezoidal, pseudocylindrical, conic, Bonne, polyconic) and the standard parallels. This evidence is independent of the GCPs. *Use as hypothesis* passes the result to the hypothesis test.
* **Compilation reconstruction** – points are split into neighbouring regions of uniform scale and rotation (BIC). The verdict separates paper deformation from a map compiled from different sources. Works on a single map (*Analysis* report, *Regions* layer on the scan) and on a whole publication (sheets fitted into their grid cells first; *Compilation regions* layer on the main map).
* **Residual variogram** – nugget, sill, range: whether the error is random or spatially systematic, for a map and for a block adjustment.
* **Positional uncertainty raster** (*Rectify the publication…* → *Save positional uncertainty map (σ, GeoTIFF)*) – `<name>_sigma.tif` with the mean position error of every place of the mosaic. It combines the sheet transformation from the block adjustment, the random drawing error and the kriging uncertainty of the correction field. A research tool, e.g. for weighting conclusions drawn from cadastral sheets.
* Per-sheet **“No stitching”** flag for sheets outside the sheet cut, sheets with folded or stretched frames computed affinely, *Reset* in the GCP panel, an instant publication window and a ~50× faster block adjustment.

| Series projection | Graticule shape | Compilation regions of a publication |
|---|---|---|
| ![Series projection window: ranking with bootstrap](docs/series_projection_en.png) | ![Graticule traced on a Zannoni sheet, cylindrical class](docs/graticule_shape_en.png) | ![Compilation regions of the Brodowski map on the modern map](docs/regions_main_en.png) |

**What the numbers mean** – every parameter of the reports and windows, with typical values and thresholds: [How to read the results](docs/interpretacja_wynikow.md) (in Polish).

## 🆕 What's new in 0.3.2 „Karolina”

Rectification – rasters that match the modern map, with methods the QGIS Georeferencer does not offer:

* **Rectification of a map** (*Analysis* tab → *Rectification…*) – the global model of the analysis plus a **local correction field**: a smoothed thin plate spline whose smoothing is chosen by cross-validation (or set with a slider), an interpolating TPS, triangles or MLS. Fold check, clipping to the map frame, Cloud Optimized GeoTIFF with alpha, a layer of correction vectors and a settings file next to the result. *Analysis ≠ rectification*: the accuracy of the map is still reported by the analysis.
* **Block adjustment of multi-sheet publications** – all sheets at once (Helmert, affine or bilinear in the frame), tie points and shared frame corners weighted with an **“independent ↔ stitched” slider**; σ₀ per sheet, Baarda test, seam gaps, outlier sheet and the RMSE ↔ gap curve. The sheet grid is detected after fitting and saved in the library.
* **Rectification of a publication** – one seamless mosaic: shared grid nodes, a correction field computed in ground coordinates (shared edges move identically in both sheets), sheet priority and a **clip ↔ blend slider** for overlapping sheets, VRT mosaic and an optional blended COG.
* **Time series** – comparison of **correction fields** of two maps (vector correlation with a field-rotation test, Mantel statistic, dilation and rotation), **suspect library points** (a large error on every map in the same direction) and **rectification of the whole series**.

![Stitching the nine sheets of the Schmettau map (Upper Silesia, 1:50 000): bilinear sheet model, RMSE versus mean seam gap for the slider positions](docs/chart_zszycie_en.png)

*Schmettau, Kartenwerk für Schlesien (1767–1787), 9 sheets, 93 library points: sheets fitted separately leave seam gaps of up to 4.9 km; stitched – no gaps, RMSE 761 m; with the smoothed TPS correction field – 192 m (cross-validation 645 m).*

## 🆕 What's new in 0.3.0 „Falkenberg”

Version 0.3 turns QMapAnalyst from a single-map tool into a workbench for **series of maps**:

* **Reference point library** – one GeoPackage file with your control points (towns, churches, confluences…), historical names and coordinate uncertainty, grouped into **regional point sets**. Import from any vector layer (PRNG, OSM, BDOT10k) or CSV with duplicate detection; snapping, name search (also historical names, no diacritics needed) and **“Next from set”** with the predicted position on the scan.
* **Point quality per map** – status *sure / uncertain / illegible / not on map* with comments, optional **a priori weights** (status × coordinate uncertainty), links to the library kept in GCP files.
* **Maps and sheets** – map descriptions shared by all sheets, a **map frame** on the scan shown as the map extent on the modern map, and a **coverage matrix** point × map (present, uncertain, outlier, not on map, outside the sheet).
* **Time series** – maps from different years compared with one model: accuracy over time, point position errors, **residual similarity** (vector correlation with a permutation test – a trace of copying), error vectors and point trajectories on the map.
* **Multi-sheet publications** – sheet consistency (scale, rotation, RMSE), overlaps (points identified on two sheets) and a sheet index on the modern map.
* **Reports and charts** – PDF and HTML reports with charts, and every chart as SVG and PNG for slides.

| Library point on the GCP tab | Coverage matrix |
|---|---|
| ![GCP tab with library points: link icons, point set, map frame](docs/gcp_library_en.png) | ![Coverage matrix point × map](docs/coverage_en.png) |

| Map accuracy over time | Error similarity between maps |
|---|---|
| ![Map accuracy over time](docs/chart_dokladnosc_en.png) | ![Error similarity matrix](docs/chart_podobienstwo_en.png) |

![Position error vectors of four maps of the Kielce region (1585–1843)](docs/chart_wektory_en.png)

| Map extent on the modern map | Error vectors on the modern map |
|---|---|
| ![Map frame of a TKKP sheet transformed to the modern map](docs/frame_main.jpg) | ![Position error vectors of four maps (×3)](docs/series_vectors_main.jpg) |

*Screenshots 0.3: point set „TKKP” (Kielce region) – Polonia et Silesia (1585), Rizzi Zannoni, Carte de la Pologne (1772), Karte von West-Galizien (1801–1808) and the Topographic Map of the Kingdom of Poland 1:126 000 (1822–1843); background © OpenStreetMap contributors.*

## 🌟 Key features

* **Transformations:** Helmert (4 parameters), affine (6) and 2nd-order polynomial (12), all fitted by least squares.
* **Statistics:**
  * σ₀, mean position error, RMSE (total / X / Y), CE90/CE95 and error on paper (mm)
  * standard errors of scale, rotation and shear
  * **leave-one-out cross-validation** and the **Baarda outlier test**
  * comparison of transformation models with **AICc**
  * **Moran's I** spatial autocorrelation of residuals
  * **Tissot-based local distortion** (scale variation, rotation, angular distortion 2ω)
* **Map projection estimation:** fits 15 projections that matter for 15th–20th-century cartography to the control points and ranks them by AICc with Akaike weights. The projections are Plate carrée, equirectangular, Mercator, Cassini–Soldner, Gauss–Krüger, Sanson–Flamsteed, Bonne, trapezoidal, De l'Isle equidistant conic, Lambert conformal conic, Albers, Lambert azimuthal, stereographic, Postel and Hassler polyconic. Projection parameters (λ₀, φ₀, φ₁, φ₂) come with standard errors, and λ₀ is also given relative to the Ferro, Paris, Pulkovo and Warsaw meridians. The plugin can draw the estimated **graticule on the scan** for visual comparison.
* **Visualisation:** displacement vectors (arrows) and error circles on both maps, a TPS distortion grid with reliable and extrapolated zones, a warped reference grid on the scan, isolines of scale, rotation and angular distortion with labels, and a GCP layer that carries all statistics as attributes.
* **Export:**
  * full analysis report as a paginated PDF (header, page numbers), aligned plain text (TXT) or HTML, covering input data, all statistics, the residual table of every point, the projection ranking and hypotheses
  * a PDF with one map page per overlay
  * a georeferenced TIFF view
  * CSV tables of points and of the projection ranking
* **Library, series and publications (0.3):** reference point library with regional sets, point status per map, maps and sheets, map frames, coverage matrix, time series of maps and multi-sheet publications with reports and charts – see above.
* **Workflow:**
  * continuous GCP capture and in-table coordinate editing
  * zoom to a point and synchronised views
  * the reference CRS is stored with the GCPs (`.points` / CSV)
  * automatic recomputation that refreshes existing result layers
* Works with QGIS 3.34+ (Qt5) and QGIS 4 (Qt6).
* **Bilingual:** the interface, the analysis report (panel and PDF), status and error messages, layer names and legends are available in Polish and English. The language follows the QGIS interface; any locale other than Polish uses English. Numbers in the Polish report use a decimal comma.

## 🚀 Installation

**Requirements:** NumPy and SciPy. Both are bundled with the official QGIS installers (Windows standalone/OSGeo4W, macOS), so usually nothing has to be installed. If a package is missing, the plugin says so and shows the install command for your platform; without SciPy it still works, but projection estimation, TPS local distortion and isolines are unavailable.

| Platform | Command |
|---|---|
| Windows – OSGeo4W | OSGeo4W Setup → *Advanced Install* → *Libs* → `python3-scipy` |
| Debian / Ubuntu | `sudo apt install python3-scipy` |
| Fedora | `sudo dnf install python3-scipy` |
| Arch Linux | `sudo pacman -S python-scipy` |
| Flatpak | `flatpak run --command=pip3 org.qgis.qgis install --user scipy` |
| conda | `conda install -c conda-forge scipy` |


**From the QGIS Plugin Repository:** *Plugins → Manage and Install Plugins…*, search for `QMapAnalyst`.

**From ZIP:**
1. Run `python build.py` or download a release.
2. Open *Plugins → Manage and Install Plugins… → Install from ZIP* in QGIS.

## 📖 Workflow

1. **Historical map:** load an ungeoreferenced scan into the plugin's own map view.
2. **GCP tab:** capture point pairs by clicking on the scan and then on the QGIS main map, or load them from `.points` or CSV. The table shows the error, LOO error and standardized residual of each point.
3. **Analysis tab:** pick a transformation and the scan DPI, then read the report: accuracy, parameters with errors, map scale, outliers, model comparison, local distortion and autocorrelation.
4. **Projection tab:** estimate the map projection, inspect the ranking, bootstrap and confidence intervals, test a hypothesis or historical centres, analyse the shape of a graticule traced on the map, and draw the graticule on the scan.
5. **Layers tab:** generate result layers on the main map and on the scan.
6. **Export tab:** save a PDF report, TIFF and CSV files.
7. **Library tab (0.3):** open or create a point library, choose a point set, save the analysis as a sheet of a map, then open the **coverage matrix**, the **time series** or – from *Maps and sheets* – a **multi-sheet publication**.

| GCP table | Analysis report | Projection estimation |
|---|---|---|
| ![GCP tab](docs/gcp_table_en.png) | ![Analysis tab](docs/analysis_en.png) | ![Projection tab](docs/projection_en.png) |

*Screenshots: sheet VI of the Austrian cadastral indication sketch of Milówka (1:2880, National Archives in Kraków); the GCPs are for demonstration only.*

Documentation (in Polish):

* [Tutorial 1: a single sheet](docs/tutorial_arkusz.md) – control points, analysis, projection, analytical layers;
* [Tutorial 2: working with a series](docs/tutorial_seria.md) – point library, multi-sheet publications, series projection, time series;
* [Manual](docs/manual_qmapanalyst.md) – every tab and button;
* [How to read the results](docs/interpretacja_wynikow.md) – every parameter, typical values and thresholds.

### Notes on projection estimation

* Projections differ measurably only over larger areas. With points spanning less than about 2°, or with σ₀ differences under 10 %, the plugin warns that the result is only indicative.
* Gross errors in GCPs bias the projection parameters. The plugin flags suspect points; disable them and run the estimation again.
* Parameters at the bound of their domain (e.g. φ₂ = 85°) or with an open confidence interval mean a degenerate solution, not a real projection. For a multi-sheet publication use *Series projection…* – the extent of the whole series resolves what a single sheet cannot.
* The computations use a sphere. Geographic coordinates are derived from the project's reference CRS.
* The method follows the approach of T. Bayer, *Estimation of an unknown cartographic projection and its parameters from the map* (GeoInformatica, 2014), and B. Jenny's MapAnalyst.

## 🧪 Development

```bash
# engine tests (no GUI) – OSGeo4W shell
python-qgis.bat tests/test_engine.py
# library, coverage, series, publications, charts (no GUI)
python-qgis.bat tests/test_library.py
python-qgis.bat tests/test_series.py
python-qgis.bat tests/test_charts.py
# full offscreen smoke test of the panel (and tests/library_*_qgis.py)
set QT_QPA_PLATFORM=offscreen && python-qgis.bat tests/smoke_qgis.py
# regenerate translations (.ts/.qm)
python-qgis.bat i18n/build_translations.py
```

Module layout: `math_engine.py` (transformations and statistics), `projections.py` (projection estimation), `report.py` (HTML reports), `layers.py` (result layer registry and styles), `export.py` (PDF/CSV), `dockwidget.py` (UI). Version 0.3: `library.py` (point library, GeoPackage), `coverage.py`, `series.py`, `publication.py` and `charts.py` (computations and SVG charts without QGIS), `library_panel.py`, `maps_dialog.py`, `coverage_dialog.py`, `series_dialog.py`, `publication_dialog.py`, `series_report.py` (UI and reports).

## 📄 License

GNU General Public License v3.0 – see [LICENSE](LICENSE).

## 👤 Author

**Tomasz Nycz** – [GitHub](https://github.com/merkato)
*If you use this plugin in academic research, please consider citing it.*
