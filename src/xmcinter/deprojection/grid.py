import numpy as np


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

    from .blob_plots import deprojected_3D_sequence

    if thresholds is None:
        raise ValueError("Pass numeric thresholds or use deprojected_3D_sequence for quantiles")
    return deprojected_3D_sequence(
        df, edges, value_columns[plot_type], thresholds=thresholds, color=color,
        show=show, colorbar_label=colorbar_label,
    )
