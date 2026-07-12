# CRS Doctor — QGIS Plugin

Detect and fix coordinate reference system (CRS) problems across all project
layers in one click.

![CRS Doctor icon](icon.png)

## Why

Mixed-CRS projects are the most common silent failure in GIS work. QGIS
reprojects layers on the fly for *display*, so everything looks aligned —
but buffers computed in degrees, mismatched geoprocessing inputs, and
wrongly assigned CRS definitions quietly produce wrong results.

CRS Doctor makes the problem visible **before** it costs you, and fixes it
in one click.

## Features

- **Project-wide scan** — one click checks every vector, raster, and mesh
  layer in the project.
- **Severity report** — a color-coded panel groups issues:
  - 🔴 **Critical** — missing/invalid CRS, or extents that contradict the
    assigned CRS (a classic sign of a wrongly assigned CRS)
  - 🟠 **Warning** — layer CRS doesn't match the project CRS, or a
    geographic CRS where distance/area math would run in degrees
  - 🟢 **OK** — healthy layers
- **One-click fixes per layer**
  - *Assign CRS* — relabels the CRS without touching coordinates (with a
    tooltip explaining when this is the right tool)
  - *Reproject* — transforms coordinates and adds a new layer;
    the original is never modified
- **Batch harmonize** — reproject *all* layers into one target CRS:
  - built-in CRS browser, or **Auto-suggest UTM** computed from your
    layers' extents
  - vectors via `native:reprojectlayer`, rasters via `gdal:warpreproject`
  - layers with invalid CRS are skipped with a warning (reprojecting
    without a source CRS produces garbage)
  - output to memory/temp or saved as GeoPackage/GeoTIFF files
  - optional: set the project CRS to the target when done
- **Non-destructive by design** — reprojected copies go into a
  `Harmonized (EPSG:XXXX)` layer group; originals stay untouched.

## Install

From the QGIS Plugin Manager: `Plugins → Manage and Install Plugins →`
search **CRS Doctor**.

Manual install: download the release zip and use
`Plugins → Install from ZIP`.

## Usage

1. Click the CRS Doctor toolbar icon — the panel opens and scans
   automatically.
2. Review the report. Hover any issue for a plain-language explanation.
3. Fix layers individually, or pick a target CRS and press
   **Harmonize all layers**.

## Assign vs Reproject — which one?

| Situation | Use |
|---|---|
| Data is correct, CRS label is missing/wrong | **Assign CRS** |
| Data needs to move into a different CRS | **Reproject** |

Using the wrong one corrupts your data further — CRS Doctor's tooltips
guide you to the right choice.

## Requirements

- QGIS 3.16 or newer
- No external Python dependencies

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).

## Contributing

Issues and pull requests are welcome on the
[tracker](https://github.com/lokeshsahu7772/CRSDoctor/issues).
