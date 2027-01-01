"""Check the CC0 catalogue on the network and/or against a local cache."""
import argparse
import io

from PIL import Image

from mapgen.catalog import Catalog, SOURCES
from mapgen.fetch import Fetcher

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cache")
parser.add_argument("--download", action="store_true", help="Allow fetching missing CC0 assets")
args = parser.parse_args()
slots = ("asphalt", "concrete", "sidewalk", "paved", "grass", "rock", "gravel", "dirt")
for offline in ([False, True] if args.download else [True]):
    library = Catalog(Fetcher(args.cache, offline=offline), size=1024)
    for slot in slots:
        tex = library.get(slot)
        if tex is None:
            raise ValueError(f"No CC0 texture for {slot}")
        sizes = [Image.open(io.BytesIO(blob)).size for blob in (tex.color, tex.normal, tex.orm)]
        print("offline" if offline else "online", slot, tex.source, SOURCES[slot][0], sizes)
        assert sizes == [(1024, 1024)] * 3
