"""The colour map of every prior: Paul Tol's "sunset" (blue, pale yellow, red)."""
from matplotlib.colors import LinearSegmentedColormap

SUNSET = LinearSegmentedColormap.from_list("sunset", [
    "#364B9A", "#4A7BB7", "#6EA6CD", "#98CAE1", "#C2E4EF", "#EAECCC", "#FEDA8B", "#FDB366", "#F67E4B", "#DD3D2D", "#A50026"])
