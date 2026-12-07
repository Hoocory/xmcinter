"""Plot 3D cube sequences and projected 2D maps on the XMC grid."""

import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LogNorm
import numpy as np


_QUANTITIES = {
    "luminosity": ("summ_lum", "Luminosity (erg/s)"),
    "temperature": ("avg_kt", "EM-weighted kT (keV)"),
    "density": ("cube_density", "Density proxy (cm⁻³)"),
    "count": ("cube_count", "Blobs per cube"),
    "emission_measure": ("summ_em", "Emission measure (cm⁻³)"),
    "pressure": ("pressure", "Pressure proxy (keV/cm³)"),
}


def _cube_addresses(df, edges):
    """Validate addresses before indexing the grid or placing cubes."""
    columns = ["cube_x", "cube_y", "cube_z"]
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(f"Missing cube coordinates: {missing}")
    if df.duplicated(columns).any():
        raise ValueError("Prepare exactly one row per cube before plotting")

    if len(edges) != 3:
        raise ValueError("edges must contain the phi, psi, and z boundaries")
    edges = tuple(np.asarray(edge, dtype=float) for edge in edges)
    for edge in edges:
        if (edge.ndim != 1 or edge.size < 2 or not np.isfinite(edge).all()
                or not np.all(np.diff(edge) > 0)):
            raise ValueError("Each edge array must be finite and strictly increasing")
    shape = tuple(edge.size - 1 for edge in edges)

    addresses = df[columns].to_numpy(dtype=float)
    if (not np.isfinite(addresses).all()
            or not np.equal(addresses, np.floor(addresses)).all()
            or np.any(addresses < 0) or np.any(addresses >= shape)):
        raise ValueError("Cube addresses must be integer indices within edges")
    return addresses.astype(np.intp), edges, shape


def _cube_values(df, column, indices, shape, grid, cube_volume):
    if column == "cube_count" and grid is not None:
        grid = np.asarray(grid)
        if grid.shape != shape:
            raise ValueError(f"Count grid must match the edge dimensions {shape}")
        return np.asarray(grid[tuple(indices.T)], dtype=float)

    if column == "cube_density" and cube_volume is not None:
        volume = np.asarray(cube_volume, dtype=float)
        if volume.ndim != 0 or not np.isfinite(volume) or volume <= 0:
            raise ValueError("cube_volume must be a finite, positive scalar in cm³")
        if "summ_em" not in df:
            raise ValueError("Computing density from cube_volume requires summ_em")
        em = df["summ_em"].to_numpy(dtype=float)
        with np.errstate(invalid="ignore"):
            return np.sqrt(em / volume)

    if column not in df:
        if column == "cube_count":
            raise ValueError("Provide cube_count or pass the count array as grid=")
        if column == "cube_density":
            raise ValueError("Provide cube_density or pass cube_volume= with summ_em")
        raise ValueError(f"Missing per-cube column {column!r}")
    return df[column].to_numpy(dtype=float)


def deprojected_3D_sequence(
    df, edges, quantity, *, quantiles=None, thresholds=None, grid=None,
    cube_volume=None, color="viridis", colorbar_label=None, render="voxels",
    show=True,
):
    """Plot one row of 3D views with inclusive cutoffs and a shared log scale.

    df has one row per cube with cube_x, cube_y and cube_z indices into
    the matching edges from cube_3d_grid. Choose luminosity (summ_lum),
    temperature (avg_kt in keV), density (cube_density), count (cube_count),
    emission_measure (summ_em), pressure, or any numeric column name.

    For count, grid overrides cube_count. For density, cube_volume (cm³)
    overrides cube_density with sqrt(summ_em / cube_volume). Other quantities
    use the supplied values. The dataframe is never modified.

    Quantiles default to (0, 0.75, 0.95) over positive, finite cubes,
    each weighted equally. Alternatively supply thresholds in physical
    units. All ties at a cutoff are included. Panels follow the input order.

    Set render="points" to draw cube centers on fine grids without building
    a dense volume. Return (fig, axes), with axes always a 1D array.
    """
    if render not in ("voxels", "points"):
        raise ValueError("render must be 'voxels' or 'points'")
    if quantiles is not None and thresholds is not None:
        raise ValueError("Choose either quantiles or thresholds")

    indices, edges, shape = _cube_addresses(df, edges)
    column, label = _QUANTITIES.get(quantity, (quantity, quantity))
    values = _cube_values(df, column, indices, shape, grid, cube_volume)
    positive = np.isfinite(values) & (values > 0)
    if not positive.any():
        raise ValueError(f"No positive, finite {column} values to plot")
    indices, values = indices[positive], values[positive]

    if thresholds is None:
        if quantiles is None:
            quantiles = (0, 0.75, 0.95)
        quantiles = np.asarray(quantiles, dtype=float)
        if (quantiles.ndim != 1 or not quantiles.size
                or not np.all((quantiles >= 0) & (quantiles <= 1))):
            raise ValueError("quantiles must be a nonempty sequence in [0, 1]")
        thresholds = np.quantile(values, quantiles)
    else:
        thresholds = np.asarray(thresholds, dtype=float)
        if (thresholds.ndim != 1 or not thresholds.size
                or not np.isfinite(thresholds).all()):
            raise ValueError("thresholds must be a nonempty sequence of finite cutoffs")

    vmin, vmax = values.min(), values.max()
    if vmin == vmax:
        vmin /= np.sqrt(10)
        vmax *= np.sqrt(10)
    norm = LogNorm(vmin=vmin, vmax=vmax)
    cmap = plt.colormaps[color]

    if render == "voxels":
        corners = np.meshgrid(*edges, indexing="ij", sparse=True)
        facecolors = np.zeros((*shape, 4), dtype=np.float32)
        facecolors[tuple(indices.T)] = cmap(norm(values))
        visible = np.zeros(shape, dtype=bool)
    else:
        centers = [(edge[idx] + edge[idx + 1]) / 2
                   for edge, idx in zip(edges, indices.T)]

    fig, axes = plt.subplots(
        1, len(thresholds), figsize=(6 * len(thresholds) + 1, 6),
        subplot_kw={"projection": "3d"}, constrained_layout=True, squeeze=False,
    )
    axes = axes.ravel()
    for i, (ax, cutoff) in enumerate(zip(axes, thresholds)):
        selected = values >= cutoff
        if render == "voxels":
            visible[tuple(indices.T)] = selected
            ax.voxels(*corners, visible, facecolors=facecolors, shade=False,
                      edgecolor=(0, 0, 0, 0.2), linewidth=0.2)
        else:
            ax.scatter(*(coord[selected] for coord in centers), c=values[selected],
                       norm=norm, cmap=cmap, s=3, linewidths=0, depthshade=False,
                       rasterized=True)

        title = f"{quantity.replace('_', ' ').capitalize()} ≥ {cutoff:.3g}"
        if quantiles is not None:
            q = quantiles[i]
            heading = "All positive cubes" if q == 0 else f"P{100 * q:g} and above"
            title = f"{heading}\n{title}"
        ax.set_title(f"{title}  ·  {selected.sum():,} cubes")
        ax.set(xlabel="Phi", ylabel="Psi", zlabel="z",
               xlim=(edges[0][0], edges[0][-1]),
               ylim=(edges[1][0], edges[1][-1]),
               zlim=(edges[2][0], edges[2][-1]))
        ax.view_init(elev=25, azim=35, vertical_axis="y")
        ax.set_box_aspect(tuple(edge[-1] - edge[0] for edge in edges), zoom=0.82)

    fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), ax=axes,
                 label=label if colorbar_label is None else colorbar_label,
                 shrink=0.65, pad=0.03)
    if show:
        plt.show()
    return fig, axes


_MAP_QUANTITIES = {
    "luminosity": ("lum_2d", "Luminosity per pixel (erg/s)"),
    "temperature": ("temp_2d", "EM-weighted kT per pixel (keV)"),
    "emission_measure": ("em_2d", "Emission measure per pixel (cm⁻³)"),
    "density": ("density_2d", "Column density per pixel (cm⁻²)"),
    "pressure": ("pressure_2d", "Pressure per pixel (keV/cm²)"),
    "count": ("count_2d", "Blobs per pixel"),
}


def _sky_corners(phi, psi, attfile, offset):
    """Transform the original cell boundaries to a north-up display frame."""
    from astropy.wcs import WCS

    from ..astro_utilities import xmc2wcs

    if offset is None:
        # The edges are already in the observation frame.
        center = ((phi[0] + phi[-1]) / 2, (psi[0] + psi[-1]) / 2)
    else:
        # Restore the origin subtracted before gridding.
        center = np.asarray(offset, dtype=float)
        if center.shape != (2,) or not np.isfinite(center).all():
            raise ValueError("offset must be a finite (phi, psi) pair in arcsec")
        phi = phi + center[0]
        psi = psi + center[1]

    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval = xmc2wcs(*center, attfile=attfile)
    wcs.wcs.crpix = [1, 1]
    # Use a square display pixel. The actual edges determine every cell shape.
    scale = np.median(np.diff(phi)) / 3600
    wcs.wcs.cdelt = [-scale, scale]
    ra, dec = xmc2wcs(*np.meshgrid(phi, psi), attfile=attfile)
    x, y = wcs.world_to_pixel_values(ra, dec)
    return x, y, wcs


def _map_indices(dataframe, columns, sizes, bounds, coordinates):
    """Locate already-projected rows without merging or dropping any pixels."""
    indices = []
    for name, size, edge in zip(columns, sizes, bounds):
        values = dataframe[name].to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"Coordinate column {name!r} must be finite")
        if coordinates == "indices":
            if (np.any(values != np.floor(values))
                    or np.any(values < 0) or np.any(values >= size)):
                raise ValueError(f"{name!r} must contain integer indices from 0 to "
                                 f"{size - 1}. For physical positions, pass "
                                 "coordinates='positions' and edges.")
            index = values.astype(np.intp)
        else:
            if np.any(values < edge[0]) or np.any(values > edge[-1]):
                raise ValueError(f"Positions in {name!r} fall outside the grid edges")
            # Include the outermost boundary in the last cell, as cube_3d_grid does.
            index = np.minimum(np.searchsorted(edge, values, side="right") - 1, size - 1)
        indices.append(index)

    ix, iy = indices
    if np.unique(iy * sizes[0] + ix).size != len(dataframe):
        raise ValueError(f"Multiple rows map to the same pixel using {columns}. "
                         "Reduce along the line of sight before plotting.")
    return ix, iy


def reprojected_2D_maps(
    grid, dataframe, quantity="luminosity", *, x=None, y=None, plane="xy",
    coordinates="indices", edges=None, attfile=None,
    offset=None, color="plasma", log=None, title=None, colorbar_label=None,
    show=True,
):
    """Display one projected value per map pixel and return (fig, ax).

    x and y name the horizontal and vertical dataframe columns. For the
    default xy plane they default to cube_x and cube_y. Use plane="xz"
    or "yz" with a 3D grid to select other axes (and matching cube columns).
    Use reprojected_pixels with the same plane before plotting. Both short
    and suffixed column names are supported, with _2d taking priority.

    By default the columns contain zero-based pixel indices. For positions
    such as phi and psi in arcseconds, set coordinates="positions" and
    provide edges in the same frame. Each pixel may have at most one row.
    Column names never determine units or grid axis order.

    Choose luminosity, temperature, emission_measure, density, pressure,
    count, or a numeric column name. Density and pressure labels assume
    line-of-sight integrals. Temperature defaults to a linear color scale,
    other quantities to log. Set log=False to include zero or signed values.

    Without edges, display pixel indices. With edges, display coordinates
    in arcseconds. The xy plane and an XMM attitude file allow a sky plot
    (phi horizontal, psi vertical before conversion) without resampling.
    A missing file warns and falls back to grid coordinates.

    Only for sky plots of centered grids, pass offset=(x_center, y_center)
    in arcsec to undo the shift made before gridding. Omit it for original
    XMC coordinates. Missing cells stay blank. No input data are modified.
    """
    from pathlib import Path
    import warnings

    column, label = _MAP_QUANTITIES.get(quantity, (quantity, quantity))
    if quantity in _MAP_QUANTITIES and column not in dataframe:
        short = column.removesuffix("_2d")
        if short in dataframe:
            column = short
    if log is None:
        log = column not in ("temp_2d", "temp")
    shape = np.shape(grid)
    if len(shape) not in (2, 3) or min(shape) == 0:
        raise ValueError("grid must have nonempty x, y and optional z dimensions")
    if plane not in ("xy", "xz", "yz"):
        raise ValueError("plane must be 'xy', 'xz' or 'yz'")
    if plane != "xy" and (len(shape) != 3 or attfile is not None):
        raise ValueError("Side views require a 3D grid and cannot use an attitude file")
    if coordinates not in ("indices", "positions"):
        raise ValueError("coordinates must be 'indices' or 'positions'")

    axes = tuple("xyz".index(axis) for axis in plane)
    nx, ny = (shape[i] for i in axes)
    x = f"cube_{plane[0]}" if x is None else x
    y = f"cube_{plane[1]}" if y is None else y
    if x == y:
        raise ValueError("Choose two distinct coordinate columns")
    missing = [key for key in (x, y, column) if key not in dataframe]
    if missing:
        raise ValueError(f"Missing projected columns: {missing}")

    if edges is None:
        if coordinates == "positions":
            raise ValueError("Pass grid edges in the same frame as the positions")
        bounds = (np.arange(nx + 1) - 0.5, np.arange(ny + 1) - 0.5)
    else:
        if len(edges) not in (2, 3) or len(edges) <= max(axes):
            raise ValueError(f"Supply grid edges in x, y, z order for plane {plane!r}")
        bounds = tuple(np.asarray(edges[i], dtype=float) for i in axes)
        for edge, size in zip(bounds, (nx, ny)):
            if (edge.shape != (size + 1,) or not np.isfinite(edge).all()
                    or not np.all(np.diff(edge) > 0)):
                raise ValueError("Edges must match grid and be finite and increasing")

    ix, iy = _map_indices(dataframe, (x, y), (nx, ny), bounds, coordinates)

    # Array rows follow y, columns follow x, including unoccupied pixels.
    image = np.full((ny, nx), np.nan)
    image[iy, ix] = dataframe[column].to_numpy(dtype=float)
    image = np.ma.masked_invalid(image)
    if log:
        image = np.ma.masked_less_equal(image, 0)
    if not image.count():
        raise ValueError(f"No plottable {column} values for the selected color scale")
    norm = None
    if log:
        low, high = image.min(), image.max()
        if low == high:
            low, high = low / np.sqrt(10), high * np.sqrt(10)
        norm = LogNorm(low, high)

    if attfile is not None:
        attfile = Path(attfile).expanduser()
        if not attfile.is_file():
            warnings.warn(f"No attitude file at {attfile}. Using grid coordinates.",
                          stacklevel=2)
            attfile = None

    wcs = None
    horizontal, vertical = bounds
    if attfile is not None:
        if edges is None:
            raise ValueError("Pass the grid edges in arcseconds to use attfile")
        horizontal, vertical, wcs = _sky_corners(*bounds, attfile, offset)
        xlabel, ylabel = "Right ascension", "Declination"
    elif edges is None:
        xlabel, ylabel = f"{x} (index)", f"{y} (index)"
    else:
        directions = {"x": "φ", "y": "ψ", "z": "z"}
        xlabel, ylabel = (f"{directions[axis]} (arcsec)" for axis in plane)

    if title is None:
        title = f"{quantity.replace('_', ' ').capitalize()} map"
    fig, ax = plt.subplots(figsize=(7, 6), constrained_layout=True,
                           subplot_kw={"projection": wcs})
    mesh = ax.pcolormesh(horizontal, vertical, image, shading="flat", cmap=color,
                         norm=norm, rasterized=True)
    ax.set(aspect="equal", xlabel=xlabel, ylabel=ylabel, title=title)
    fig.colorbar(mesh, ax=ax, label=label if colorbar_label is None else colorbar_label)
    if show:
        plt.show()
    return fig, ax


def summarize_cubes(
    blobs, cluster_distance=None, gridsize=None, *,
    cube_cols=("cube_x", "cube_y", "cube_z"), em_col="cluster_em",
    kt_col=None, logkt_col=None, em_kt_col=None, lum_col=None, cooling_col=None,
):
    """Summarize gridded blobs, preserving the input and its individual depths.

    cube_cols names the x/y/z bin indices. em_col holds emission measure
    (cm⁻³), already weighted for iterations. Pass column names, not arrays.
    For temperature, choose linear kT (keV), log10(kT/keV), or EM × kT.
    By default, try em_kT, blob_kT, then blob_logkT. For luminosity, use
    blob_lum if present, else EM × cooling_values if available. Explicit
    column choices override these defaults. Precomputed products must use
    the same EM weighting as em_col.

    Optionally pass both cluster_distance (angular-diameter distance in cm)
    and gridsize (arcsec) to calculate the density and pressure proxies
    sqrt(EM/volume) and density × EM-weighted kT for equal-sized cubes.
    The returned table uses standard plotting columns and stores the side
    and volume in attrs["cube_side_cm"] and attrs["cube_volume_cm3"].
    """
    import pandas as pd

    if (cluster_distance is None) != (gridsize is None):
        raise ValueError("Provide both cluster_distance (cm) and gridsize (arcsec)")
    if gridsize is not None:
        from ..astro_utilities import convert_arcsec

        distance, size = float(cluster_distance), float(gridsize)
        if not (0 < distance < np.inf and 0 < size < np.inf):
            raise ValueError("cluster_distance and gridsize must be finite and positive")
        side = convert_arcsec(size, distance, "cm", "cm")
        volume = side**3
        if not 0 < volume < np.inf:
            raise ValueError("Cube volume must be finite and positive")

    if isinstance(cube_cols, str) or len(cube_cols) != 3 or len(set(cube_cols)) != 3:
        raise ValueError("cube_cols must name three distinct index columns in x, y, z order")
    if sum(c is not None for c in (kt_col, logkt_col, em_kt_col)) > 1:
        raise ValueError("Choose only one of kt_col, logkt_col or em_kt_col")
    if lum_col is not None and cooling_col is not None:
        raise ValueError("Choose either lum_col or cooling_col")

    if kt_col is None and logkt_col is None and em_kt_col is None:
        if "em_kT" in blobs:
            em_kt_col = "em_kT"
        elif "blob_kT" in blobs:
            kt_col = "blob_kT"
        elif "blob_logkT" in blobs:
            logkt_col = "blob_logkT"
        else:
            raise ValueError("Specify a temperature column using kt_col, logkt_col or em_kt_col")
    if lum_col is None and cooling_col is None:
        if "blob_lum" in blobs:
            lum_col = "blob_lum"
        elif "cooling_values" in blobs:
            cooling_col = "cooling_values"

    def values(name):
        data = blobs[name].to_numpy(dtype=float)
        if not np.isfinite(data).all():
            raise ValueError(f"{name!r} contains missing or nonfinite values")
        return data

    keys = ["cube_x", "cube_y", "cube_z"]
    data = {}
    for key, name in zip(keys, cube_cols):
        index = values(name)
        if np.any(index < 0) or np.any(index != np.floor(index)):
            raise ValueError(f"{name!r} must contain nonnegative integer cube indices")
        data[key] = index.astype(np.intp)

    em = values(em_col)
    if np.any(em < 0):
        raise ValueError("Emission measure must be nonnegative")
    data["summ_em"] = em
    if em_kt_col is not None:
        data["summ_kt"] = values(em_kt_col)
    else:
        kt = values(kt_col) if kt_col is not None else 10.0 ** values(logkt_col)
        if not np.all(np.isfinite(kt) & (kt > 0)):
            raise ValueError("Temperatures must be finite and positive in keV")
        data["summ_kt"] = em * kt

    if lum_col is not None:
        data["summ_lum"] = values(lum_col)
    elif cooling_col is not None:
        data["summ_lum"] = em * values(cooling_col)

    # Work with only the columns being summed, leaving the original rows untouched.
    sums = {name: (name, "sum") for name in data if name not in keys}
    cubes = pd.DataFrame(data, copy=False).groupby(keys, as_index=False).agg(
        cube_count=("cube_z", "size"), **sums
    )
    positive_em = cubes["summ_em"].where(cubes["summ_em"] > 0)
    cubes["avg_kt"] = cubes["summ_kt"] / positive_em
    if gridsize is not None:
        cubes["cube_density"] = np.sqrt(cubes["summ_em"] / volume)
        cubes["pressure"] = cubes["cube_density"] * cubes["avg_kt"]
        cubes.attrs.update(cube_side_cm=side, cube_volume_cm3=volume)
    return cubes


def reprojected_pixels(cubes, *, plane="xy", suffix="_2d", cube_side_cm=None):
    """Project summarize_cubes output to one row per occupied pixel.

    Sum along the axis omitted from plane (xy, xz, or yz). Temperature
    is total EM × kT divided by total EM. Density and pressure, if present,
    are line integrals using the cube side in cm from the summary metadata
    or an explicit cube_side_cm. Luminosity and blob counts are optional.
    Set suffix="" for short column names. The input is unchanged.
    """
    if plane not in ("xy", "xz", "yz"):
        raise ValueError("plane must be 'xy', 'xz' or 'yz'")
    if suffix not in ("", "_2d"):
        raise ValueError("suffix must be '' or '_2d'")
    keys = [f"cube_{axis}" for axis in plane]
    if cubes.duplicated(["cube_x", "cube_y", "cube_z"]).any():
        raise ValueError("Use summarize_cubes to prepare one row per cube")

    sources = {"em": "summ_em", "em_kt": "summ_kt"}
    for name, column in (("lum", "summ_lum"), ("count", "cube_count"),
                         ("density", "cube_density"), ("pressure", "pressure")):
        if column in cubes:
            sources[name] = column

    integrals = [name for name in ("density", "pressure") if name in sources]
    if integrals:
        if cube_side_cm is None:
            cube_side_cm = cubes.attrs.get("cube_side_cm")
        side = np.asarray(cube_side_cm, dtype=float)
        if side.ndim != 0 or not np.isfinite(side) or side <= 0:
            raise ValueError("Density and pressure require a finite, positive cube_side_cm")

    sums = {name: (column, "sum") for name, column in sources.items()}
    pixels = cubes.groupby(keys, as_index=False, observed=True).agg(**sums)
    pixels["temp"] = pixels["em_kt"] / pixels["em"].where(pixels["em"] > 0)
    for name in integrals:
        pixels[name] *= float(side)
    return pixels.rename(columns={name: name + suffix for name in (*sources, "temp")})

