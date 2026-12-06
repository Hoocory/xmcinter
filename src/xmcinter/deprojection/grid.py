import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.cm import ScalarMappable

def cube_3d_grid(df_3d, grid_size=10):
    """
    This function takes the a dataframe with x,y,z coordinates and grids it out into equal cube-sized sections
    Returns 3 variables
    Grid: the number of points in every cube
    grid_edge: The dimensions of the cubes it made
    result: the new dataframe with the cube indices added
    """
    if grid_size <= 0:
        raise ValueError("grid_size must be greater than zero")

    required = ["blob_phi", "blob_psi", "blob_z"]

    missing = [
        column for column in required
        if column not in df_3d.columns
    ]

    if missing:
        raise ValueError(f"Missing columns: {missing}")

    result = df_3d.copy()

    points = result[required].to_numpy(dtype=float)

    if len(points) == 0:
        raise ValueError("No points were provided")

    if not np.isfinite(points).all():
        raise ValueError(
            "Dataframe still contains nonfinite coordinates"
        )

    # Find separate coordinate limits for x, y, and z
    minimum = (np.floor(points.min(axis=0) / grid_size) * grid_size)
    maximum = (np.ceil(points.max(axis=0) / grid_size) * grid_size)

    # Number of cubes along x, y, and z
    number_of_cubes = np.maximum(1, np.ceil((maximum - minimum) / grid_size).astype(int),)

    # Cube boundaries for each coordinate axis
    grid_edges = tuple(minimum[axis] + np.arange(number_of_cubes[axis] + 1) * grid_size 
                       for axis in range(3))

    # Determine which cube contains each DataFrame row
    cube_indices = np.floor( (points - minimum) / grid_size).astype(int)

    # Handle points exactly on the maximum boundary
    cube_indices = np.clip(cube_indices, 0, number_of_cubes - 1)

    #typically the phi -> x-axis, psi -> y-axis, and z -> z axis
    result[["cube_x", "cube_y", "cube_z"]] = cube_indices

    # Count the points in each cube
    grid = np.zeros(tuple(number_of_cubes),dtype=int)

    np.add.at(grid, tuple(cube_indices.T), 1)

    return grid, grid_edges, result

def plot_3d(
    df,
    edges,
    thresholds,
    plot_type="count",
    color="viridis",
    show=True,
    colorbar_label=None,
):
    """Plot prepared per-cube values, with one panel per numeric threshold.

    df must contain one row per cube, with integer cube_x/cube_y/cube_z
    addresses and the selected value column:
        count -> cube_count
        luminosity -> summ_lum
        density -> cube_density

    edges is the (phi, psi, z) boundary tuple returned by cube_3d_grid.
    thresholds are inclusive cutoffs in the selected column's units.
    Only finite, positive values can appear on the logarithmic color scale.
    This function does not aggregate blobs, weight iterations, convert units,
    calculate density/luminosity, or calculate percentile cutoffs.
    """
    value_columns = {
        "count": "cube_count",
        "luminosity": "summ_lum",
        "density": "cube_density",
    }
    if plot_type not in value_columns:
        raise ValueError("plot_type must be 'count', 'luminosity', or 'density'")

    quantity = value_columns[plot_type]
    address_columns = ["cube_x", "cube_y", "cube_z"]
    required = address_columns + [quantity]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError(f"Missing prepared columns: {missing}")
    if df.duplicated(address_columns).any():
        raise ValueError("Prepare exactly one row per cube before plotting")

    if len(edges) != 3:
        raise ValueError("edges must contain the phi, psi, and z boundaries")
    edges = tuple(np.asarray(edge, dtype=float) for edge in edges)
    for edge in edges:
        if (
            edge.ndim != 1
            or len(edge) < 2
            or not np.isfinite(edge).all()
            or not np.all(np.diff(edge) > 0)
        ):
            raise ValueError("Each edge array must be finite and strictly increasing")
    shape = tuple(len(edge) - 1 for edge in edges)

    addresses = df[address_columns].to_numpy(dtype=float)
    if (
        not np.isfinite(addresses).all()
        or not np.equal(addresses, np.floor(addresses)).all()
        or np.any(addresses < 0)
        or np.any(addresses >= np.asarray(shape))
    ):
        raise ValueError("Cube addresses must be integer indices within edges")
    indices = addresses.astype(int)

    thresholds = np.asarray(thresholds, dtype=float)
    if thresholds.ndim != 1 or thresholds.size == 0 or not np.isfinite(thresholds).all():
        raise ValueError("thresholds must be a nonempty sequence of finite cutoffs")

    values = df[quantity].to_numpy(dtype=float)
    positive = np.isfinite(values) & (values > 0)
    if not positive.any():
        raise ValueError(f"No positive, finite {quantity} values to plot")

    # Arrange prepared values at their existing cube addresses.
    voxel_values = np.full(shape, np.nan)
    voxel_values[tuple(indices[positive].T)] = values[positive]
    occupied = np.isfinite(voxel_values)
    X, Y, Z = np.meshgrid(*edges, indexing="ij")

    # Color scaling only; the supplied physical values are unchanged.
    vmin = values[positive].min()
    vmax = values[positive].max()
    if vmin == vmax:
        vmin /= np.sqrt(10)
        vmax *= np.sqrt(10)
    norm = LogNorm(vmin=vmin, vmax=vmax)
    cmap = plt.colormaps[color]
    safe_values = np.where(occupied, voxel_values, vmin)
    normalized = norm(safe_values.ravel()).reshape(shape)
    facecolors = cmap(normalized)

    fig, axes = plt.subplots(
        1,
        len(thresholds),
        figsize=(6 * len(thresholds) + 1, 6),
        subplot_kw={"projection": "3d"},
        constrained_layout=True,
        squeeze=False,
    )
    axes = axes.ravel()

    for ax, threshold in zip(axes, thresholds):
        visible = occupied & (voxel_values >= threshold)
        ax.voxels(
            X, Y, Z, visible,
            facecolors=facecolors,
            edgecolor=(0, 0, 0, 0.2),
            linewidth=0.2,
            shade=False,
        )
        ax.set_title(
            f"{quantity} >= {threshold:.3g}\n"
            f"{visible.sum():,} selected voxels"
        )
        ax.set(
            xlabel="Phi", ylabel="Psi", zlabel="z",
            xlim=(edges[0][0], edges[0][-1]),
            ylim=(edges[1][0], edges[1][-1]),
            zlim=(edges[2][0], edges[2][-1]),
        )
        # Set the orientation before the proportions to preserve equal scaling.
        ax.view_init(elev=25, azim=35, vertical_axis="y")
        ax.set_box_aspect(tuple(edge[-1] - edge[0] for edge in edges))

    fig.colorbar(
        ScalarMappable(norm=norm, cmap=cmap),
        ax=axes,
        label=quantity if colorbar_label is None else colorbar_label,
        shrink=0.65,
        pad=0.03,
    )
    if show:
        plt.show()
    return fig, axes