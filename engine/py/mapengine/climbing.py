"""OSM climbing elements (crags, routes) for a bbox, for the engine's "Climbing routes" overlay.

The server sends the OSM elements as they are, like Overpass. The page turns them into GeoJSON
(engine/js/climbing.js toGeojson), with the same code that reads Overpass when there is no server.
"""
from . import osm

KEYS = frozenset({"climbing"})


def routes(south, west, north, east):
    return {"elements": osm.fetch_bbox(south, west, north, east, KEYS)["elements"]}
