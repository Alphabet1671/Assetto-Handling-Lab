"""Isolated, centre-start extended flat ground for this study only."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ground import OBJECTIVE_FOLDER, read_mu
from ground import OBJECTIVE_HALF_SIZE as HALF
from ground import OBJECTIVE_TRACK as KEY


def ensure_ground():
    """Install the project's optional standalone pad atomically, never replace existing content."""
    if not OBJECTIVE_FOLDER.exists():
        with TemporaryDirectory(dir=OBJECTIVE_FOLDER.parent) as tmp:
            folder = Path(tmp) / KEY
            build(folder)
            folder.rename(OBJECTIVE_FOLDER)
    ui = json.loads((OBJECTIVE_FOLDER / "ui/ui_track.json").read_text(encoding="utf-8"))
    if (
        not (OBJECTIVE_FOLDER / "flat_ground.version").is_file()
        or not (OBJECTIVE_FOLDER / (KEY + ".kn5")).is_file()
        or read_mu(OBJECTIVE_FOLDER / "data/surfaces.ini") != 1
        or ui.get("length") != "12000 m"
    ):
        raise ValueError("Check the objective pad and surface. Existing content was left intact.")


def build(folder):
    import build_ground as b

    if folder.exists():
        raise FileExistsError(folder)

    def tiles():
        for x in range(-HALF, HALF, 400):
            for z in range(-HALF, HALF, 400):
                vs = [
                    (x + i, 0, z + j, i / 8, j / 8) for j in range(0, 401, 20) for i in range(0, 401, 20)
                ]
                ids = []
                for j in range(20):
                    for i in range(20):
                        a = j * 21 + i
                        ids.extend((a, a + 21, a + 1, a + 1, a + 21, a + 22))
                yield b.mesh(f"1ROAD_{x + HALF:05}_{z + HALF:05}", 0, vs, ids)

    def markings():
        border = b.Paint("perimeter_paint", 2)
        for s in (-5900, 5900):
            border.stripe(s, -5900, s, 5900, 1)
            border.stripe(-5900, s, 5900, s, 1)
        return [b.markings()[0], border.draw(), b.markings()[2]]

    b.build(folder, 1, track=KEY, geometry=(tiles, markings))
    p = folder / "ui/ui_track.json"
    d = json.loads(p.read_text())
    d.update(
        name="Handling Lab | Flat 12 km",
        description="Level 12 km square with centre start for objective testing.",
        length="12000 m",
        width="12000 m",
    )
    p.write_text(json.dumps(d, indent=2))
    p = folder / "data/map.ini"
    p.write_text(
        p.read_text().replace("OFFSET=1000", "OFFSET=6000").replace("SCALE_FACTOR=2", "SCALE_FACTOR=12")
    )
    from PIL import Image, ImageDraw, ImageFont

    p = folder / "ui/preview.png"
    im = Image.open(p).convert("RGB")
    draw = ImageDraw.Draw(im)
    draw.rectangle((30, 385, 462, 474), fill="#132631")
    draw.text(
        (46, 392),
        "12 km × 12 km",
        font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 40),
        fill="#d5e3eb",
    )
    im.save(p)
    print(folder)
