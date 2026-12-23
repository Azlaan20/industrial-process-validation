# Reproducibility

| What | How it is fixed |
|---|---|
| Packages | `uv.lock` with hashes |
| Python | 3.11 to 3.14, tested with 3.11, 3.12 and 3.13 |
| Random numbers | NumPy `SeedSequence`, one independent generator each for faults, sensors and link |
| Time | counted in scans of 0.1 s, never read from the clock |
| Code and limits of the scored run | SHA-256 in `evaluation/freeze.json` |
| Container | base image by digest |
| CI | actions by commit |

## Commands

```
uv sync
uv run procval scenarios                     # development and tuning scenarios
uv run procval evaluate reproduce            # the third held-out evaluation again
uv run procval evaluate reproduce --protocol 2   # the second one
uv run procval evaluate reproduce --protocol 1   # the first one
uv run procval report --check                # tables equal the stored results
uv run procval performance                   # timing on your computer
uv run python scripts/figures.py             # all figures
```

`reproduce` runs all simulations of a protocol (1,630 in the first, 1,928 in the second, 2,672 in the third) and compares every stored value: counts, flags and texts must be equal, numbers within 0.1 %. CI does this on Linux in four parts on every change. The stored result comes from Windows.

`reproduce` takes several minutes. `--part 0 --parts 20` checks every twentieth run.

## Time settings

| | |
|---|---|
| Integration step | 0.1 s, fourth-order Runge-Kutta |
| Scan of the controller | 0.1 s |
| Sampling by the field device | 0.1 s, studied up to 0.5 s |
| Stored samples | every 1 s |
| Refresh of the HMI | 0.5 s |

## Measured data

The SKAB recordings [1] are not in this repository, because they have their own licence (GPL-3.0). To repeat the test, download the archive of commit `b2c0d46c2971dcbfe71e26087b6d231998bb91c2` from <https://github.com/waico/SKAB> as `tar.gz` and run

```
uv run python -I scripts/skab_benchmark.py skab.tar.gz develop
uv run python -I scripts/skab_operating_point.py skab.tar.gz
```

The script checks the SHA-256 of the archive and reads it without unpacking. GitHub creates such archives on demand, so their hash can change one day although the content is the same.

1. I. D. Katser, V. O. Kozitsin, "Skoltech Anomaly Benchmark (SKAB)", 2020, <https://www.kaggle.com/dsv/1693952>.
