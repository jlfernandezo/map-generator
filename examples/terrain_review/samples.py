"""Export the procedural high profile albedos as a contact sheet."""
from io import BytesIO
import sys

from PIL import Image

from mapgen import ground_finish, street_finish

slots = ("asphalt", "concrete", "sidewalk", "setts", "grass", "rock", "gravel", "dirt")
sheet = Image.new("RGB", (4 * 384, 2 * 384))
for i, name in enumerate(slots):
    spec = street_finish.paving(True) if name == "setts" else ground_finish.fallback(name, 512)
    with Image.open(BytesIO(spec["image"])) as image:
        sheet.paste(image.resize((384, 384), Image.Resampling.LANCZOS), ((i % 4)*384, (i // 4)*384))
sheet.save(sys.argv[1], quality=94)
