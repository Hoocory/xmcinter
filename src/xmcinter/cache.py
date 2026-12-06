from pathlib import Path


def setup_cache(runpath=None):
    """Create and return the cluster's cache directory."""
    if runpath is not None:
        # The XMC run folder sits directly inside the cluster folder.
        run = Path(runpath).expanduser().resolve()
        if not run.is_dir():
            raise NotADirectoryError(run)
        project = run.parent
    else:
        # Search the working directory, then its parents.
        cwd = Path.cwd()
        for project in (cwd, *cwd.parents):
            if (
                (project / "xmc_data").is_dir()
                or (project / f"{project.name}_xmc_run").is_dir()
            ):
                break
        else:
            raise ValueError("Cannot identify the cluster folder. Pass the XMC runpath.")

    cache = project / "cache"
    for kind in ("cooling", "deprojection"):
        (cache / kind).mkdir(parents=True, exist_ok=True)

    return cache