# -*- coding: utf-8 -*-
"""
CRS Doctor - QGIS plugin entry point.

This file is loaded by QGIS when the plugin starts.
"""


def classFactory(iface):
    """Load the CrsDoctor plugin class.

    :param iface: A QGIS interface instance (QgisInterface).
    """
    from .crs_doctor import CrsDoctor
    return CrsDoctor(iface)
