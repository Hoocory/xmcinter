from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scipy.interpolate import interp1d
from scipy.interpolate import PchipInterpolator
from scipy.integrate import trapezoid
import numpy as np
import matplotlib.pyplot as plt

# Bind cached draws to the version of the sampler loaded by this kernel.
_Z_SOURCE = sha256(Path(__file__).read_bytes()).digest()


def axis_lengths(x,y):
    """
    Get the semi major and semi minor axis lengths
    """

    R = np.sqrt(x**2 + y**2)

    R_data = R.max()

    return R_data

def radial_2d(x, y, rbins = 1000, avg_bins = 50, plot = False):
    """
    Get the 2D radial distribution from x, y coordinates
    """

    r_2d = np.sqrt(x**2 + y**2)
    R_data = axis_lengths(x,y)

    counts, rbin_edge = np.histogram(r_2d, bins=rbins,range=(0.0, R_data))
    rbin_center = (rbin_edge[:-1] + rbin_edge[1:]) / 2
    rbin_area = np.pi * (rbin_edge[1:]**2 - rbin_edge[:-1]**2)

    r_density = counts/rbin_area

    window = int(avg_bins)
    if window % 2 ==0:
        window += 1

    half_window = window // 2
    kernel = np.ones(window) / window

    #Padding to reduce the amount of rejected points
    padded_density = np.pad(r_density, (half_window, 0), mode="symmetric")
    padded_density = np.pad(padded_density, (0, half_window), mode="edge")

    rolling_avg = np.convolve(padded_density, kernel, mode="valid")

    rbin_center_trimmed = rbin_center

    r_interp = np.r_[0.0, rbin_center, R_data]
    density_interp = np.r_[rolling_avg[0], rolling_avg, rolling_avg[-1]]

    surface_density_func = PchipInterpolator(r_interp, density_interp, extrapolate=False)

    if plot:
        fig, ax = plt.subplots(figsize=(8, 5))

        interp_r = np.linspace(rbin_center_trimmed.min(), rbin_center_trimmed.max(), 2000)
        interp_density = surface_density_func(interp_r)

        ax.scatter(rbin_center, r_density, s=1, label='Raw Density')
        ax.scatter(rbin_center_trimmed, rolling_avg, s=1, label='Rolling Average')
        ax.plot(interp_r, interp_density, linewidth=1, color='red', linestyle = "dashed",label='Interpolated Function')

        ax.set_xlabel('Radial Distance (r)')
        ax.set_ylabel('Density')
        ax.set_title('2D - Radial Distribution')
        ax.legend()

        return surface_density_func, fig, ax

    return surface_density_func

def inverse_at(x, y, plot = False):
    """
    Performing the inverse Abel Transform 2D -> 3D using numerical techniques. 
    """
    a = axis_lengths(x,y)
    R_max = a 

    density_2d_function = radial_2d(x, y)
    derivative = density_2d_function.derivative()


    r_range = np.linspace(0.0, R_max, 1000)
    f_3d = np.empty_like(r_range)
    N = 10000

    second_derivative = density_2d_function.derivative(2)

    for i, r in enumerate(r_range):
        if r >= R_max:
            f_3d[i] = 0.0
            continue

        #using a change of variables to make the derivative easier
        u_max = np.sqrt((R_max - r) * (R_max + r))
        u = np.linspace(0.0, u_max, N)

        y = np.minimum(np.hypot(r,u), R_max)     
        
        integrand_vals = np.empty_like(y)
        nonzero = y > 0.0

        integrand_vals[nonzero] = (derivative(y[nonzero]) / y[nonzero])
        integrand_vals[~nonzero] = second_derivative(0.0)

        #final density is calculated using the trapezoid method from scipy
        f_3d[i] = -trapezoid(integrand_vals, x=u) / np.pi

    if not np.all(np.isfinite(f_3d)):
        raise ValueError("The inverse Abel transform produced a Nan or infinity")

    negative = f_3d < 0.0
    print(f"Negative density samples: {negative.sum()} / {f_3d.size}")
    print(f"Density range: {f_3d.min():.6g} to {f_3d.max():.6g}")

    #Interpolating to find the 3D - Density function
    density_function_3d = interp1d(r_range, f_3d, bounds_error=False, fill_value=0.0)

    if plot:
        fig, ax = plt.subplots(figsize=(8, 5))

        interp_r = np.linspace(r_range.min(), r_range.max(), 2000)
        interp_density = density_function_3d(interp_r)

        ax.scatter(r_range, f_3d, s=1, label='Recovered 3D Density')
        ax.plot(interp_r, interp_density, linewidth=1, color = 'red',linestyle ='dashed', label='Interpolated Function')

        ax.set_xlabel('Radial Distance (r)')
        ax.set_ylabel('3D Density')
        ax.set_title('Recovered 3D Radial Distribution')
        ax.legend()

        return density_function_3d, fig, ax

    return density_function_3d


def _sample_z(x, y, n_z, plot, plot_index, *, seed, plot_only=False):
    """Draw signed LOS depths, or plot one LOS distribution without a draw."""
    rng = np.random.default_rng(seed)
    R_max = axis_lengths(x, y)
    density_func_3d = inverse_at(x, y)

    def draw_one(single_x, single_y, make_plot=False):
        R_2D = np.sqrt(single_x**2 + single_y**2)

        if R_2D >= R_max:
            return np.nan

        z_max = np.sqrt(R_max**2 - R_2D**2)

        if z_max <= 0:
            return np.nan

        z_grid = np.linspace(0.0, z_max, n_z)
        r_3d_grid = np.sqrt(R_2D**2 + z_grid**2)

        rho_z = np.asarray(density_func_3d(r_3d_grid), dtype=float)
        rho_z[~np.isfinite(rho_z)] = 0.0
        rho_z = np.clip(rho_z, 0.0, None)
        # Same trapezoids as the scalar loop, accumulated in NumPy.
        areas = 0.5 * (rho_z[:-1] + rho_z[1:]) * np.diff(z_grid)
        cdf_z = np.empty_like(z_grid)
        cdf_z[0] = 0.0
        np.cumsum(areas, out=cdf_z[1:])

        total_probability = cdf_z[-1]

        if total_probability <= 0 or not np.isfinite(total_probability):
            return np.nan

        cdf_z = cdf_z / total_probability

        if make_plot:
            fig, ax = plt.subplots(1, 2, figsize=(12, 4))

            ax[0].plot(z_grid, rho_z, color="black")
            ax[0].set_xlabel("z")
            ax[0].set_ylabel("LOS Density")
            ax[0].set_title(f"LOS Density ρ(z | R₂D), R_2D={R_2D:.3f}")

            ax[1].plot(z_grid, cdf_z, color="black")
            ax[1].set_xlabel("z")
            ax[1].set_ylabel("CDF")
            ax[1].set_title(f"LOS CDF ρ(z | R₂D), R_2D={R_2D:.3f}")
            ax[1].set_ylim(0.0, 1.05)

            plt.tight_layout()
            plt.show()

        if plot_only:
            return

        random_probability = rng.uniform(0.0, 1.0)
        z_magnitude = np.interp(random_probability, cdf_z, z_grid)

        return z_magnitude * rng.choice([-1.0, 1.0])

    if plot_only:
        draw_one(x[plot_index], y[plot_index], make_plot=True)
        return

    z_array = np.empty(x.size, dtype=float)

    for i, (single_x, single_y) in enumerate(zip(x, y)):
        make_plot = plot and (i == plot_index)
        z_array[i] = draw_one(single_x, single_y, make_plot=make_plot)

    failed = np.sum(~np.isfinite(z_array))
    print("Finished calculating all Z coordinates!")
    print(f"Failed z assignments: {failed} / {len(z_array)}")

    return z_array


def find_z(x, y, n_z=1000, plot=False, plot_index=0, *,
           resample=False, runpath=None, row_ids=None):
    """Load signed depths in input order, or draw and save them if missing.

    Pass resample=True to replace this draw. runpath is the XMC run folder
    when the working directory is outside the cluster project. row_ids
    optionally supplies one uint64 identity per blob to distinguish rows
    even at identical coordinates. Failed assignments remain NaN.
    """
    from xmcinter.cache import setup_cache

    x, y = (np.asarray(a, dtype=np.float64, order="C") for a in (x, y))
    if x.ndim != 1 or x.size == 0 or x.shape != y.shape:
        raise ValueError("Supply matching, nonempty 1D coordinate arrays.")
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Coordinates must be finite.")
    if not isinstance(n_z, (int, np.integer)) or n_z < 2:
        raise ValueError("n_z must be an integer of at least 2.")
    if not isinstance(resample, (bool, np.bool_)):
        raise TypeError("resample must be True or False.")
    if plot and not 0 <= plot_index < x.size:
        raise IndexError("plot_index is outside the coordinate arrays.")

    # A change to the sampler, ordered coordinates or grid needs a new file.
    digest = sha256(_Z_SOURCE)
    digest.update(repr((x.size, int(n_z))).encode())
    for a in (x, y):
        digest.update(memoryview(a).cast("B"))
    if row_ids is not None:
        ids = np.asarray(row_ids, dtype=np.uint64, order="C")
        if ids.shape != x.shape:
            raise ValueError("Supply one row ID per position.")
        digest.update(memoryview(ids).cast("B"))

    folder = setup_cache(runpath) / "deprojection"
    path = folder / f"xyz-{digest.hexdigest()}.npz"

    if not resample and path.exists():
        with np.load(path, allow_pickle=False) as saved:
            z = saved["z"]
            if (z.shape != x.shape or not np.array_equal(x, saved["x"])
                    or not np.array_equal(y, saved["y"])):
                raise ValueError(f"Unexpected coordinates in {path}")
            seed = int(saved["seed"].item())
        print(f"Loaded cached depths (seed {seed}).")
        if plot:
            # Reconstruct only the requested diagnostic. Keep the cached draw.
            _sample_z(x, y, n_z, plot, plot_index, seed=seed, plot_only=True)
        return z

    seed = int(np.random.SeedSequence().entropy)
    print(f"Sampling depths (seed {seed}).")
    z = _sample_z(x, y, n_z, plot, plot_index, seed=seed)
    # Keep NaNs in place. Publish only a complete file, even when resampling.
    with TemporaryDirectory(dir=folder) as tmp:
        updated = Path(tmp) / "xyz.npz"
        np.savez(updated, x=x, y=y, z=z, n_z=n_z, seed=str(seed))
        updated.replace(path)
    return z


def assign_z_coord(df, phi, psi, *, resample=False, runpath=None, n_z=1000):
    """Attach cached depths and exclude failed assignments.

    Pass centered phi and psi in df order. Original columns and row labels
    are preserved. Set resample=True to replace the cached draw for this
    table. Outside a cluster project, pass the XMC run folder as runpath.
    """
    import pandas as pd

    for coord in (phi, psi):
        if isinstance(coord, pd.Series) and not coord.index.equals(df.index):
            raise ValueError("Coordinate Series must match df's index and order.")
    # Include row identities because different blobs can share a position.
    row_ids = pd.util.hash_pandas_object(df, index=True).to_numpy()
    z = find_z(phi, psi, n_z=n_z, resample=resample, runpath=runpath, row_ids=row_ids)
    valid = np.isfinite(z)
    updated_df = df.loc[valid].copy()
    updated_df["blob_z"] = z[valid]

    print("Original rows:", len(df))
    print("Failed z assignments:", (~valid).sum())
    print("Usable 3D rows:", len(updated_df))
    return updated_df


