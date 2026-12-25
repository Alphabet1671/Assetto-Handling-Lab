"""Settings for the standalone Flat Test Ground. Values are AC surface factors."""
from configparser import ConfigParser
from math import isfinite
from interface import GAME

TRACK = "flat_test_ground"
TITLE = "Flat Test Ground 2 km"
HALF_SIZE = 1000
FOLDER = GAME / "content" / "tracks" / TRACK
SURFACE = FOLDER / "data" / "surfaces.ini"
OBJECTIVE_TRACK = "hl_four_flat_12km"
OBJECTIVE_FOLDER = FOLDER.parent / OBJECTIVE_TRACK
OBJECTIVE_SURFACE = OBJECTIVE_FOLDER / "data" / "surfaces.ini"
OBJECTIVE_HALF_SIZE = 6000


def validate_mu(value):
    value = float(value)
    if not isfinite(value) or not .001 <= value <= 5:
        raise ValueError("Use a finite surface factor from 0.001 to 5")
    return round(value, 6)


def surface_text(mu):
    return f"""[SURFACE_0]
KEY=ROAD
FRICTION={validate_mu(mu):.6f}
DAMPING=0
WAV=
WAV_PITCH=0
FF_EFFECT=NULL
DIRT_ADDITIVE=0
IS_VALID_TRACK=1
BLACK_FLAG_TIME=0
SIN_HEIGHT=0
SIN_LENGTH=0
IS_PITLANE=0
VIBRATION_GAIN=0
VIBRATION_LENGTH=0
"""


def read_mu(path=SURFACE):
    data = ConfigParser()
    data.read_string(path.read_text(encoding="ascii"))
    if [s for s in data.sections() if s.startswith('SURFACE_')] != ["SURFACE_0"] or data["SURFACE_0"]["KEY"] != "ROAD":
        raise ValueError("Test ground must have a single ROAD surface")
    return validate_mu(data["SURFACE_0"]["FRICTION"])


def set_mu(value, path=SURFACE):
    """Change just the ROAD friction term. The caller checks that AC is closed."""
    from session import replace
    intended = validate_mu(value)
    read_mu(path)
    lines = path.read_bytes().splitlines(keepends=True)
    matching = [i for i, line in enumerate(lines) if line.partition(b"=")[0].strip().upper() == b"FRICTION"]
    if len(matching) != 1:
        raise ValueError("Expected exactly one FRICTION entry")
    i = matching[0]
    lines[i] = f"FRICTION={intended:.6f}".encode() + (b"\r\n" if lines[i].endswith(b"\r\n") else b"\n")
    replace(path, b"".join(lines))
    if read_mu(path) != intended:
        raise OSError("Surface setting could not be verified")
    return intended
