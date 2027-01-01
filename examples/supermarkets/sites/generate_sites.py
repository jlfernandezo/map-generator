"""Populate a dedicated test cache and invoke python -m mapgen generate."""
import gzip,json,os,sys,subprocess
from pathlib import Path
from mapgen import osm,terrain
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

root=Path(__file__).parent
out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
cache=out/"cache"
for city,latitude,longitude in [("kreuz",52.4898153,13.3748695),("nunoa",-33.45372515,-70.574873),("clapham",51.46207115,-.1359266)]:
 if len(sys.argv)>2 and city not in sys.argv[2:]: continue
 proj=Projection(latitude,longitude)
 data=gzip.decompress((root/(city+".json.gz")).read_bytes())
 class Fixture(Fetcher):
  def post_form(self,urls,form,*,cache_key,**kw):
   self._write_cache(cache_key,data)
   return data
 osm.fetch_osm(Fixture(cache),*proj.to_geo(-140,-140),*proj.to_geo(140,140))
 hf=terrain.fetch_heightfield(Fetcher(cache),proj,-140,-140,71,71,4,4)
 if hf.missing_tiles:raise RuntimeError("DEM missing")
 subprocess.run([sys.executable,"-m","mapgen","generate",str(latitude),str(longitude),"-r","140","--cache-dir",str(cache),"--rules",str(root/"observations.json"),"--offline","--no-photos","--no-ml-buildings","--no-download-textures","--parked-cars","--pedestrians","--traffic","--quiet","-o",str(out/(city+".glb"))],check=True)
