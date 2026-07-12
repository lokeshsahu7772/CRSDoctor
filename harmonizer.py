# -*- coding: utf-8 -*-
"""
CRS Doctor - batch harmonization (reproject all layers to one target CRS).

Non-destructive: original layers are kept; reprojected copies are added
to a new layer group. Vector layers use the native reproject algorithm,
raster layers use GDAL warp.
"""
import os
import re

import processing
from qgis.core import (
    QgsMapLayer,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)


def _safe_name(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "layer"


class HarmonizeResult:
    def __init__(self):
        self.reprojected = []
        self.skipped_ok = []
        self.skipped_invalid = []
        self.failed = []

    def summary(self):
        parts = []
        if self.reprojected:
            parts.append("{} reprojected".format(len(self.reprojected)))
        if self.skipped_ok:
            parts.append("{} already in target CRS".format(len(self.skipped_ok)))
        if self.skipped_invalid:
            parts.append(
                "{} skipped (invalid CRS - assign first)".format(
                    len(self.skipped_invalid)
                )
            )
        if self.failed:
            parts.append("{} failed".format(len(self.failed)))
        return ", ".join(parts) if parts else "Nothing to do"


def reproject_vector(layer, target_crs, output_path=None):
    """Reproject one vector layer. Returns the new QgsVectorLayer or None."""
    output = output_path if output_path else "memory:"
    result = processing.run(
        "native:reprojectlayer",
        {
            "INPUT": layer,
            "TARGET_CRS": target_crs,
            "OUTPUT": output,
        },
    )
    out = result.get("OUTPUT")
    if isinstance(out, QgsVectorLayer):
        new_layer = out
    else:
        new_layer = QgsVectorLayer(str(out), "", "ogr")
    if new_layer and new_layer.isValid():
        new_layer.setName("{} ({})".format(layer.name(), target_crs.authid()))
        return new_layer
    return None


def reproject_raster(layer, target_crs, output_path):
    """Reproject one raster layer with GDAL warp. Needs a file path output."""
    result = processing.run(
        "gdal:warpreproject",
        {
            "INPUT": layer,
            "SOURCE_CRS": layer.crs(),
            "TARGET_CRS": target_crs,
            "RESAMPLING": 0,  # nearest neighbour - safe default
            "NODATA": None,
            "TARGET_RESOLUTION": None,
            "OPTIONS": "",
            "DATA_TYPE": 0,
            "MULTITHREADING": True,
            "OUTPUT": output_path,
        },
    )
    out = result.get("OUTPUT")
    new_layer = QgsRasterLayer(str(out), "{} ({})".format(layer.name(), target_crs.authid()))
    return new_layer if new_layer.isValid() else None


def harmonize(
    layers,
    target_crs,
    output_dir=None,
    to_geopackage=False,
    skip_matching=True,
    progress_callback=None,
):
    """Reproject a list of layers into target_crs.

    :param layers: iterable of map layers
    :param target_crs: QgsCoordinateReferenceSystem
    :param output_dir: directory for file outputs (required for rasters and
        for geopackage output). If None, vectors go to memory and rasters
        are written next to the QGIS temp folder via processing TEMP output.
    :param to_geopackage: write vectors as .gpkg files in output_dir
    :param skip_matching: skip layers already in target CRS
    :param progress_callback: callable(done, total, layer_name) or None
    :returns: HarmonizeResult
    """
    project = QgsProject.instance()
    result = HarmonizeResult()

    todo = [
        lyr
        for lyr in layers
        if lyr.type() in (QgsMapLayer.VectorLayer, QgsMapLayer.RasterLayer)
    ]
    total = len(todo)

    group_name = "Harmonized ({})".format(target_crs.authid())
    root = project.layerTreeRoot()
    group = root.findGroup(group_name)
    if group is None:
        group = root.insertGroup(0, group_name)

    for i, layer in enumerate(todo):
        if progress_callback:
            progress_callback(i, total, layer.name())

        crs = layer.crs()
        if not crs.isValid():
            result.skipped_invalid.append(layer.name())
            continue
        if skip_matching and crs.authid() == target_crs.authid():
            result.skipped_ok.append(layer.name())
            continue

        try:
            new_layer = None
            if layer.type() == QgsMapLayer.VectorLayer:
                out_path = None
                if to_geopackage and output_dir:
                    out_path = os.path.join(
                        output_dir, "{}_reprojected.gpkg".format(_safe_name(layer.name()))
                    )
                new_layer = reproject_vector(layer, target_crs, out_path)
            else:  # raster
                if output_dir:
                    out_path = os.path.join(
                        output_dir, "{}_reprojected.tif".format(_safe_name(layer.name()))
                    )
                else:
                    out_path = "TEMPORARY_OUTPUT"
                new_layer = reproject_raster(layer, target_crs, out_path)

            if new_layer is not None:
                project.addMapLayer(new_layer, False)
                group.addLayer(new_layer)
                result.reprojected.append(layer.name())
            else:
                result.failed.append(layer.name())
        except Exception:
            result.failed.append(layer.name())

    if progress_callback:
        progress_callback(total, total, "")

    return result
