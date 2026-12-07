"""Common XMC analysis functions for use with `import xmcinter as xi`."""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING as _TYPE_CHECKING

# Preserve the aliases available in earlier versions of xmcinter.
import os
import numpy as np
import pandas as pd

from .astro_utilities import (
    convert_arcsec,
    convert_distance,
    em_to_density,
    norm_to_em,
    wcs2xmc,
    xmc2wcs,
)
from .cache import setup_cache
from .xmcfiles import merge_output

# Load cooling and plotting modules only when a function is requested.
_LAZY_FUNCTIONS = {
    "prepare_cooling": ".cooling",
    "assign_z_coord": ".deprojection.abel_transform",
    "find_z": ".deprojection.abel_transform",
    "inverse_at": ".deprojection.abel_transform",
    "radial_2d": ".deprojection.abel_transform",
    "cube_3d_grid": ".deprojection.grid",
    "summarize_cubes": ".deprojection.blob_plots",
    "reprojected_pixels": ".deprojection.blob_plots",
    "deprojected_3D_sequence": ".deprojection.blob_plots",
    "reprojected_2D_maps": ".deprojection.blob_plots",
    "plot_3d": ".deprojection.grid",
}

if _TYPE_CHECKING:
    from .cooling import prepare_cooling
    from .deprojection.abel_transform import assign_z_coord, find_z, inverse_at, radial_2d
    from .deprojection.blob_plots import (
        deprojected_3D_sequence,
        reprojected_2D_maps,
        reprojected_pixels,
        summarize_cubes,
    )
    from .deprojection.grid import cube_3d_grid, plot_3d

__all__ = [
    "merge_output", "setup_cache", "norm_to_em", "em_to_density",
    "convert_arcsec", "convert_distance", "xmc2wcs", "wcs2xmc",
    *_LAZY_FUNCTIONS, "os", "np", "pd",
]


def __getattr__(name):
    if name not in _LAZY_FUNCTIONS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = _import_module(_LAZY_FUNCTIONS[name], __name__)
    function = getattr(module, name)
    globals()[name] = function
    return function


def __dir__():
    return sorted(set(globals()).union(__all__))
