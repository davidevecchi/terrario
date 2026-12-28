"""A SAREnv dataset around a point: python scripts/make_dataset.py povo 11.150 46.065 [--flat]
Writes ../SAREnv/sarenv_dataset/<name>. It must be a file, not stdin: the generator starts worker processes
that import __main__ (Python 3.14 uses forkserver)."""
import sys
from pathlib import Path

from sarenv import (
    CLIMATE_TEMPERATE,
    ENVIRONMENT_TYPE_FLAT,
    ENVIRONMENT_TYPE_MOUNTAINOUS,
    DataGenerator,
)

if __name__ == "__main__":
    name, lon, lat = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    DataGenerator().export_dataset(
        center_point=(lon, lat),
        output_directory=str(Path(__file__).resolve().parents[2] / "SAREnv" / "sarenv_dataset" / name),
        environment_type=ENVIRONMENT_TYPE_FLAT if "--flat" in sys.argv else ENVIRONMENT_TYPE_MOUNTAINOUS,
        environment_climate=CLIMATE_TEMPERATE,
        meter_per_bin=30,
    )
