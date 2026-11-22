"""One cache root shared by every app: DEM source files, Geofabrik extracts, Overpass tiles."""
import os
from pathlib import Path

CACHE_ROOT = Path(os.environ.get("MAPENGINE_CACHE_DIR") or Path.home() / ".cache" / "mapengine")
