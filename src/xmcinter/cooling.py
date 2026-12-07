"""Rest-frame APEC cooling coefficients with an optional on-disk lookup."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import numpy as np

APEC_VERSION = "3.1.3"
ABUNDANCE_TABLE = "angr"
ENERGY_BINS = 2000


def cooling_function_model(Z, *, E_min=0.001, E_max=100.0):
    """Build an APEC model and return a rest-frame cooling function."""

    from xspec import AllData, AllModels, Model, Xset

    Z = float(Z)
    if not 0 <= Z <= 5:
        raise ValueError("This APEC setup accepts Z from 0 to 5 solar.")
    if not 0 < E_min < E_max < np.inf:
        raise ValueError("Require 0 < E_min < E_max, in keV.")

    if AllData.nSpectra or AllModels.sources:
        raise RuntimeError("Start with an empty XSPEC session.")

    Xset.abund = ABUNDANCE_TABLE
    Xset.addModelString("APECROOT", APEC_VERSION)

    band = f"{E_min} {E_max}"
    AllModels.setEnergies(f"{band} {ENERGY_BINS} log")
    plasma = Model("apec", setPars=(5.0, Z, 0.0, 1.0))

    for index in (2, 3, 4):
        if not plasma(index).frozen:
            plasma(index).frozen = True

    kT_min, kT_max = plasma(1).values[2], plasma(1).values[5]

    def cooling_function(kT_keV):
        """Return the cooling coefficient in erg cm³/s at one kT in keV."""
        kT = float(kT_keV)
        if not kT_min <= kT <= kT_max:
            raise ValueError(f"APEC requires {kT_min} <= kT <= {kT_max} keV.")

        plasma(1).values = kT
        AllModels.calcFlux(band)
        return 1e-14 * plasma.flux[0] / plasma(4).values[0]

    return cooling_function


def cooling_values(kT_keV, evaluate, *, progress=True):
    """Evaluate each distinct kT once and return erg cm³/s in input row order."""

    temps = np.asarray(kT_keV, dtype=float)
    if temps.ndim != 1 or not np.all(np.isfinite(temps) & (temps > 0)):
        raise ValueError("Pass a 1D array of finite, positive kT values in keV.")

    unique_kT, row_indices = np.unique(temps, return_inverse=True)
    total = unique_kT.size
    values = np.empty(total)
    if not total:
        return values

    from xspec import Xset

    started = last_update = time.monotonic()

    def show_progress(completed):
        nonlocal last_update
        if not progress:
            return
        now = time.monotonic()
        # Long notebook runs need only one update per second, plus start/end.
        if completed not in (0, total) and now - last_update < 1.0:
            return
        last_update = now
        fraction = completed / total
        filled = int(24 * fraction)
        bar = "#" * filled + "-" * (24 - filled)
        print(f"\rCalculating cooling: [{bar}] {fraction:6.1%} "
              f"({completed}/{total} temperatures) {now - started:.1f}s",
              end="", file=sys.stderr, flush=True)

    old_chatter = Xset.chatter
    try:
        Xset.chatter = 0
        show_progress(0)
        for i, kT in enumerate(unique_kT, start=1):
            values[i - 1] = evaluate(float(kT))
            show_progress(i)
    finally:
        Xset.chatter = old_chatter
        if progress:
            print(file=sys.stderr, flush=True)

    return values[row_indices]


def cached_cooling_values(kT_keV, Z, *, cache_dir, E_min=0.001, E_max=100.0,
                          xspec_version="13.0.1", progress=True):
    """Return one cooling coefficient (erg cm³/s) per input kT (keV).

    Pass the root returned by setup_cache(). Values are keyed by exact
    float64 temperatures and the model settings below. The requested XSPEC
    version is checked when computing new values. A full hit needs no XSPEC.
    Use one writer at a time for each cluster and set of model settings.
    """
    temps = np.asarray(kT_keV, dtype=float)
    if temps.ndim != 1 or not np.all(np.isfinite(temps) & (temps > 0)):
        raise ValueError("Pass a 1D array of finite, positive kT values in keV.")
    Z, E_min, E_max = float(Z), float(E_min), float(E_max)
    if not 0 <= Z <= 5 or not 0 < E_min < E_max < np.inf:
        raise ValueError("Check the abundance and energy limits.")
    if temps.size == 0:
        return np.empty(0)

    # Separate files for different abundances, bands and model versions.
    settings = json.dumps(dict(
        revision=1, model="apec", Z=Z, redshift=0.0, norm=1.0,
        E_min=E_min, E_max=E_max, bins=ENERGY_BINS, spacing="log",
        abundance_table=ABUNDANCE_TABLE, apec=APEC_VERSION, xspec=xspec_version,
    ), sort_keys=True)
    folder = Path(cache_dir).expanduser().resolve() / "cooling"
    folder.mkdir(parents=True, exist_ok=True)
    key = sha256(settings.encode()).hexdigest()[:24]
    path = folder / f"apec-{key}.npz"

    saved_kT, saved_values = np.empty(0), np.empty(0)
    if path.exists():
        with np.load(path, allow_pickle=False) as saved:
            if saved["settings"].item() != settings:
                raise ValueError(f"Unexpected model settings in {path}")
            saved_kT, saved_values = saved["kT"], saved["cooling"]
        if (saved_kT.ndim != 1 or saved_values.shape != saved_kT.shape
                or not np.all(np.isfinite(saved_kT) & (saved_kT > 0))
                or not np.all(np.diff(saved_kT) > 0)
                or not np.all(np.isfinite(saved_values) & (saved_values >= 0))):
            raise ValueError(f"Invalid cooling lookup in {path}")

    unique_kT, row_indices = np.unique(temps, return_inverse=True)
    missing = np.setdiff1d(unique_kT, saved_kT, assume_unique=True)
    if progress:
        print(f"{unique_kT.size - missing.size} distinct temperatures cached, "
              f"{missing.size} to calculate.", flush=True)

    if missing.size:
        # A fresh Python process leaves the notebook's XSPEC session untouched.
        with TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp)
            np.save(work / "missing.npy", missing)
            command = [sys.executable, "-u", str(Path(__file__).resolve()),
                       str(work), settings]
            if not progress:
                command.append("--no-progress")
            subprocess.run(command, check=True)
            new_values = np.load(work / "values.npy", allow_pickle=False)
            if (new_values.shape != missing.shape
                    or not np.all(np.isfinite(new_values) & (new_values >= 0))):
                raise ValueError("Invalid XSPEC output. Cache left unchanged.")

            all_kT = np.concatenate((saved_kT, missing))
            order = np.argsort(all_kT)
            saved_kT = all_kT[order]
            saved_values = np.concatenate((saved_values, new_values))[order]

            # Replace the old file only after the entire new table is saved.
            updated = work / "updated.npz"
            np.savez(updated, kT=saved_kT, cooling=saved_values, settings=settings)
            updated.replace(path)

    values = saved_values[np.searchsorted(saved_kT, unique_kT)]
    return values[row_indices]


def prepare_cooling(Z, *, runpath=None, E_min=0.001, E_max=100.0,
                    xspec_version="13.0.1", progress=True):
    """Return a cached cooling function accepting a 1D array of kT in keV.

    Z is relative to the adopted solar abundance table. Pass the XMC runpath
    when working outside the cluster directory. Only a cache miss needs
    PyXSPEC. Set xspec_version to the release used to generate the lookup.
    The progress bar counts distinct temperatures missing from the cache.
    Set progress=False to hide the cache summary and bar.
    """
    from .cache import setup_cache

    cache_dir = setup_cache(runpath)
    Z = float(Z)

    def evaluate(temperatures):
        return cached_cooling_values(
            temperatures, Z, cache_dir=cache_dir, E_min=E_min, E_max=E_max,
            xspec_version=xspec_version, progress=progress,
        )

    return evaluate


if __name__ == "__main__":
    # Invoked by the wrapper only for a batch of new temperatures.
    from xspec import Xset

    work = Path(sys.argv[1])
    model = json.loads(sys.argv[2])
    if Xset.version[1] != model["xspec"]:
        raise RuntimeError(f"Installed XSPEC is {Xset.version[1]}. "
                           "Pass that version as xspec_version.")
    evaluate = cooling_function_model(
        model["Z"], E_min=model["E_min"], E_max=model["E_max"]
    )
    missing = np.load(work / "missing.npy", allow_pickle=False)
    # Validate both endpoints before starting a potentially long batch.
    from xspec import AllModels
    limits = AllModels(1)(1).values
    if missing.min() < limits[2] or missing.max() > limits[5]:
        raise ValueError(f"APEC requires {limits[2]} <= kT <= {limits[5]} keV.")
    values = cooling_values(missing, evaluate, progress="--no-progress" not in sys.argv[3:])
    np.save(work / "values.npy", values)
