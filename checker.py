# -*- coding: utf-8 -*-
"""
CRS Doctor - layer checking logic.

Pure analysis functions: given a layer and the project CRS, return a list
of findings with severity levels. No UI code here so it stays testable.
"""
import math

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsMapLayer,
    QgsProject,
)

# Severity levels
OK = "ok"
WARNING = "warning"
CRITICAL = "critical"

SEVERITY_ORDER = {CRITICAL: 0, WARNING: 1, OK: 2}


class Finding:
    """One check result for one layer."""

    def __init__(self, layer, severity, issue, hint="", fix=None):
        self.layer = layer
        self.severity = severity
        self.issue = issue
        self.hint = hint
        # fix: machine readable suggested action:
        # None | "assign" | "reproject"
        self.fix = fix


def _extent_looks_geographic(extent):
    """True if an extent fits inside valid lon/lat bounds."""
    return (
        -180.5 <= extent.xMinimum() <= 180.5
        and -180.5 <= extent.xMaximum() <= 180.5
        and -90.5 <= extent.yMinimum() <= 90.5
        and -90.5 <= extent.yMaximum() <= 90.5
    )


def check_layer(layer, project_crs):
    """Run all checks on a single layer. Returns a list of Finding."""
    findings = []
    crs = layer.crs()

    # --- Check 1: CRS valid / present ------------------------------------
    if not crs.isValid():
        findings.append(
            Finding(
                layer,
                CRITICAL,
                "CRS missing or invalid",
                "Assign the correct CRS first. Reprojecting without a source "
                "CRS produces garbage output.",
                fix="assign",
            )
        )
        # No point running further checks without a valid CRS.
        return findings

    extent = layer.extent()
    extent_valid = extent is not None and not extent.isNull() and not extent.isEmpty()

    # --- Check 2: suspicious extent (wrong CRS assigned) ------------------
    if extent_valid:
        if crs.isGeographic() and not _extent_looks_geographic(extent):
            findings.append(
                Finding(
                    layer,
                    CRITICAL,
                    "Extent outside valid lat/long range",
                    "Coordinates look projected (large numbers) but the layer "
                    "claims a geographic CRS. The CRS is probably wrongly "
                    "assigned - use 'Assign CRS' with the true source CRS.",
                    fix="assign",
                )
            )
        elif (not crs.isGeographic()) and _extent_looks_geographic(extent):
            findings.append(
                Finding(
                    layer,
                    WARNING,
                    "Extent looks like degrees but CRS is projected",
                    "Coordinates fit inside +/-180/+/-90. The data may actually "
                    "be lat/long with a projected CRS wrongly assigned.",
                    fix="assign",
                )
            )

    # --- Check 3: geographic CRS measurement risk --------------------------
    if crs.isGeographic():
        findings.append(
            Finding(
                layer,
                WARNING,
                "Geographic CRS (units = degrees)",
                "Buffers, distances and $area on this layer will be computed "
                "in degrees. Reproject to a projected CRS (e.g. UTM) before "
                "measuring.",
                fix="reproject",
            )
        )

    # --- Check 4: mismatch with project CRS --------------------------------
    if project_crs.isValid() and crs.authid() != project_crs.authid():
        findings.append(
            Finding(
                layer,
                WARNING,
                "Does not match project CRS ({})".format(project_crs.authid()),
                "On-the-fly reprojection hides this visually, but mixed-CRS "
                "geoprocessing is error prone. Consider harmonizing.",
                fix="reproject",
            )
        )

    if not findings:
        findings.append(Finding(layer, OK, "No CRS issues detected"))

    return findings


class LayerReport:
    """All findings for one layer, aggregated into a single row."""

    def __init__(self, layer, findings):
        self.layer = layer
        self.findings = findings
        self.severity = min(
            (f.severity for f in findings),
            key=lambda s: SEVERITY_ORDER.get(s, 9),
        )
        real = [f for f in findings if f.severity != OK]
        self.issues = "; ".join(f.issue for f in real) if real else "No issues"
        self.hints = "\n\n".join(
            "\u2022 {}: {}".format(f.issue, f.hint) for f in real if f.hint
        )
        # Primary fix = fix of the worst finding that has one
        self.fix = None
        for f in sorted(findings, key=lambda f: SEVERITY_ORDER.get(f.severity, 9)):
            if f.fix:
                self.fix = f.fix
                break


def aggregate_by_layer(findings):
    """Group a flat findings list into one LayerReport per layer."""
    by_layer = {}
    order = []
    for f in findings:
        key = f.layer.id()
        if key not in by_layer:
            by_layer[key] = []
            order.append(key)
        by_layer[key].append(f)
    reports = [LayerReport(by_layer[k][0].layer, by_layer[k]) for k in order]
    reports.sort(key=lambda r: SEVERITY_ORDER.get(r.severity, 9))
    return reports


def scan_project():
    """Scan all layers in the current project.

    Returns (findings, layer_count).
    """
    project = QgsProject.instance()
    project_crs = project.crs()
    all_findings = []
    layers = list(project.mapLayers().values())

    for layer in layers:
        # Skip layer types with no meaningful CRS (e.g. annotation containers
        # behave fine; plugin layers may not expose one).
        if layer.type() not in (
            QgsMapLayer.VectorLayer,
            QgsMapLayer.RasterLayer,
            QgsMapLayer.MeshLayer,
        ):
            continue
        all_findings.extend(check_layer(layer, project_crs))

    all_findings.sort(key=lambda f: SEVERITY_ORDER.get(f.severity, 9))
    return all_findings, len(layers)


def layer_centroid_wgs84(layer):
    """Return (lon, lat) of the layer extent centroid in WGS84, or None."""
    crs = layer.crs()
    extent = layer.extent()
    if not crs.isValid() or extent is None or extent.isEmpty():
        return None
    center = extent.center()
    if crs.authid() == "EPSG:4326":
        return center.x(), center.y()
    try:
        transform = QgsCoordinateTransform(
            crs,
            QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance(),
        )
        pt = transform.transform(center)
        return pt.x(), pt.y()
    except Exception:
        return None


def _utm_zone_epsg(lon, lat):
    """EPSG code of the UTM zone containing (lon, lat)."""
    zone = int((lon + 180.0) / 6.0) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0 else 32700) + zone


def suggest_utm_crs(layers):
    """Suggest a UTM CRS by majority vote of per-layer zones.

    Each layer with a valid CRS and extent votes for the UTM zone its
    centroid falls in. The most common zone wins. This is robust against
    a single layer with a wrongly assigned CRS, which would badly skew a
    centroid *average*. Layers whose extents contradict their CRS
    (suspicious) are excluded from voting.

    Returns a QgsCoordinateReferenceSystem or None.
    """
    votes = {}
    for layer in layers:
        crs = layer.crs()
        extent = layer.extent()
        if not crs.isValid() or extent is None or extent.isEmpty():
            continue
        # Exclude layers whose extent contradicts the claimed CRS - their
        # transformed centroid would land in the wrong place.
        if crs.isGeographic() and not _extent_looks_geographic(extent):
            continue
        pt = layer_centroid_wgs84(layer)
        if pt is None:
            continue
        lon, lat = pt
        if not (math.isfinite(lon) and math.isfinite(lat)):
            continue
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            continue
        epsg = _utm_zone_epsg(lon, lat)
        votes[epsg] = votes.get(epsg, 0) + 1

    if not votes:
        return None

    best_epsg = max(votes.items(), key=lambda kv: kv[1])[0]
    crs = QgsCoordinateReferenceSystem("EPSG:{}".format(best_epsg))
    return crs if crs.isValid() else None
