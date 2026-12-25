"""Generate an original, single-layout AC practice track in KN5 v6 format."""
from pathlib import Path
from math import pi, sin, cos, hypot, sqrt
import argparse
import io
import json
import os
import random
import struct
import sys
from ground import FOLDER, TRACK, TITLE, HALF_SIZE, surface_text, read_mu

# Rebuild with Python and Pillow with FreeType support. No Pillow is needed at run time.
prefix = Path(sys.base_prefix)
sys.path.append(str(prefix / "Lib/site-packages"))
dlls = [os.add_dll_directory(str(prefix / part)) for part in ("Library/bin","DLLs","ExtraDLLs")
        if sys.platform == "win32" and (prefix / part).is_dir()]
from PIL import Image, ImageDraw, ImageFont


def pack(fmt, *args):
    return struct.pack("<" + fmt, *args)


def string(text):
    data = text.encode("ascii")
    return pack("I", len(data)) + data


def dds(im):
    """Opaque BGRA DDS with a full mip chain to keep distant asphalt stable."""
    size = im.width
    levels = size.bit_length()
    data = bytearray(b"DDS " + pack("7I",124,0x2100f,size,size,size*4,0,levels) + bytes(44))
    data += pack("8I",32,0x41,0,32,0xff0000,0xff00,0xff,0xff000000)
    data += pack("5I",0x401008,0,0,0,0)
    for i in range(levels):
        data += im.convert("RGBA").tobytes("raw","BGRA")
        if im.width > 1:
            im = im.resize((im.width//2,im.height//2),Image.Resampling.BOX)
    return bytes(data)


def texture():
    rng = random.Random(7321)
    # A repeatable 8 m patch with aggregate and small tonal variations.
    pixels = bytearray()
    for z in range(512):
        for x in range(512):
            k = round(94 + rng.gauss(0,12) + 2*sin(2*pi*(3*x+z)/512) + 1.6*cos(2*pi*(x-5*z)/512))
            pixels.extend((k-2,k,k+1))
    return Image.frombytes("RGB",(512,512),bytes(pixels))


def material(name, filename):
    props = {"ksAmbient":.46, "ksDiffuse":.43, "ksSpecular":.016, "ksSpecularEXP":15.,
             "ksEmissive":0., "ksAlphaRef":0.}
    data = string(name)+string("ksPerPixel")+pack("BBiI",0,0,0,len(props))
    for key, value in props.items():
        data += string(key)+pack("10f",value,*([0.]*9))
    return data + pack("I",1)+string("txDiffuse")+pack("I",0)+string(filename)


def transform(name, x=0, y=0, z=0, children=0, reverse=False):
    h = -1 if reverse else 1
    return pack("I",1)+string(name)+pack("IB16f",children,1,h,0,0,0,0,1,0,0,0,0,h,0,x,y,z,1)


def mesh(name, mat, vertices, indices):
    if len(vertices)>65535 or max(indices)>=len(vertices) or len(indices)%3:
        raise ValueError(name)
    axes = list(zip(*vertices))[:3]
    mid = [(min(axis)+max(axis))/2 for axis in axes]
    radius = sqrt(sum((max(axis)-min(axis))**2 for axis in axes))/2
    data = bytearray(pack("I",2)+string(name)+pack("I4BI",0,1,0,1,0,len(vertices)))
    for x,y,z,u,v in vertices:
        data += pack("11f", x,y,z, 0,1,0, u,v, 1,0,0)
    data += pack("I",len(indices)) + pack(f"{len(indices)}H", *indices)
    data += pack("IIff4fB",mat,0,0,0,*mid,radius+1,1)
    return bytes(data)


def road():
    # Exact integer tile boundaries, identical edges, upward winding, no height offsets.
    for x in range(-HALF_SIZE, HALF_SIZE, 200):
        for z in range(-HALF_SIZE, HALF_SIZE, 200):
            vs = [(x+i,0,z+j,i/8,j/8) for j in range(0,201,10) for i in range(0,201,10)]
            ids = []
            for j in range(20):
                for i in range(20):
                    a = j*21+i
                    ids.extend((a,a+21,a+1, a+1,a+21,a+22))
            yield mesh(f"1ROAD_{x+1000:04}_{z+1000:04}",0,vs,ids)


class Paint:
    """Visual detail only. No digit prefix means no AC collision triangles."""
    def __init__(self, name, material_id):
        self.vs, self.ids, self.name, self.mat = [], [], name, material_id

    def stripe(self, x,z,xx,zz,width):
        dx,dz = xx-x,zz-z
        scale = width*.5/hypot(dx,dz)
        a,b = -dz*scale,dx*scale
        n = len(self.vs)
        self.vs.extend([(x-a,.008,z-b,0,0),(x+a,.008,z+b,1,0),
                        (xx+a,.008,zz+b,1,1),(xx-a,.008,zz-b,0,1)])
        self.ids.extend([n,n+1,n+2,n,n+2,n+3])

    def number(self, n, x, z):
        pts = [(0,0),(1,0),(1,1),(1,2),(0,2),(0,1)]
        segments = [(0,1),(1,2),(2,3),(3,4),(4,5),(5,0),(5,2)]
        font = ("abcdef","bc","abdeg","abcdg","bcfg","acdfg","acdefg","abc","abcdefg","abcdfg")
        for digit in str(n):
            for letter in font[int(digit)]:
                i,j = segments[ord(letter)-97]
                self.stripe(x+pts[i][0],z+pts[i][1]*1.6,x+pts[j][0],z+pts[j][1]*1.6,.14)
            x += 1.4

    def draw(self):
        return mesh(self.name,self.mat,self.vs,self.ids)


def markings():
    white = Paint("distance_paint",1)
    amber = Paint("perimeter_paint",2)
    blue = Paint("radius_paint",3)
    for side in (-1,1):
        for pos in range(-990,990,10):
            white.stripe(3*side,pos,3*side,pos+3,.12)
        for pos in range(-990,990,20):
            amber.stripe(side*994,pos,side*994,pos+15,.55)
            amber.stripe(pos,side*994,pos+15,side*994,.55)
        for z in range(-950,951,50):
            white.stripe(3.5*side,z,(7 if z%100==0 else 5)*side,z,.18)
        # 30 m turn guides tangent at the center launch point.
        for k in range(240):
            if k%6<2:
                continue
            a,b = 2*pi*k/240,2*pi*(k+1)/240
            blue.stripe(side*30*(1-cos(a)),30*sin(a),side*30*(1-cos(b)),30*sin(b),.16)
    for z in range(-900,901,100):
        white.number(abs(z),7.6,z-1.6)
        for x in range(-900,901,100):
            if not x:
                continue
            white.stripe(x-1.4,z,x+1.4,z,.13)
            white.stripe(x,z-1.4,x,z+1.4,.13)
    amber.stripe(-2.7,0,2.7,0,.2)
    for z in (-15,-40):
        white.stripe(-.95,z+2,0,z,.18)
        white.stripe(.95,z+2,0,z,.18)
    return [white.draw(), amber.draw(), blue.draw()]


def skyline():
    # Distant low ridges outside the square. Double-sided, entirely visual.
    for band, radius in enumerate((1830,1550)):
        vs, ids = [], []
        for n in range(361):
            a = n*pi/180
            h = (73 if not band else 37) + 21*sin(5*a+band)+11*cos(14*a)+6*sin(38*a+band)
            for y in (-60,max(4,h)):
                vs.append((radius*cos(a),y,radius*sin(a),0,0))
            if n:
                i = n*2
                ids.extend((i-2,i-1,i, i-1,i+1,i, i,i-1,i-2, i,i+1,i-1))
        yield mesh(f"ridge_{band}",4+band,vs,ids)


def build_kn5(geometry=None):
    textures = {"bitumen":texture()}
    for name,rgb in (("chalk",(214,220,214)),("amber",(244,164,46)),("blue",(77,176,197)),
                     ("haze",(132,154,170)),("foothills",(88,112,122))):
        textures[name] = Image.new("RGB",(4,4),rgb)
    buf = io.BytesIO()
    buf.write(b"sc6969"+pack("III",6,0,len(textures)))
    for name, im in textures.items():
        data = dds(im)
        buf.write(pack("I",1)+string(name+".dds")+pack("I",len(data))+data)
    buf.write(pack("I",len(textures)))
    for name in textures:
        buf.write(material(name,name+".dds"))
    parts = [transform(name,0,.85,0,reverse=True) for name in
             ("AC_PIT_0","AC_START_0","AC_HOTLAP_START_0")]
    parts.extend([transform("AC_TIME_0_L",-12,0,-60),transform("AC_TIME_0_R",12,0,-60)])
    for generate in geometry or (road, markings, skyline):
        parts.extend(generate())
    buf.write(transform("Flat Test Ground", children=len(parts)))
    for node in parts:
        buf.write(node)
    return buf.getvalue()


def artwork(folder):
    ui = folder/"ui"
    # Native AC map and CM outline, 2 m per pixel plus a 12 px margin.
    outline = Image.new("RGBA",(1024,1024),(0,0,0,0))
    draw = ImageDraw.Draw(outline)
    draw.rectangle((12,12,1012,1012),outline="white",width=16)
    draw.line((512,212,512,812),fill="white",width=10)
    for x in (437,587):
        draw.ellipse((x-75,437,x+75,587),outline="white",width=10)
    outline.resize((512,512),Image.Resampling.LANCZOS).save(ui/"outline.png")
    plan = Image.new("RGBA",(1024,1024),(0,0,0,0))
    draw = ImageDraw.Draw(plan)
    draw.rectangle((12,12,1012,1012),outline="white",width=4)
    draw.line((512,15,512,1009),fill="white",width=2)
    for x in (497,527):
        draw.ellipse((x-15,497,x+15,527),outline="white",width=2)
    plan.save(folder/"map.png")

    # A diagram of the test area for the Content Manager card.
    scale = 2
    im = Image.new("RGB",(960*scale,540*scale),"#132631")
    draw = ImageDraw.Draw(im)
    def font(size,bold=False):
        path = Path(os.environ["WINDIR"])/"Fonts"/("arialbd.ttf" if bold else "arial.ttf")
        return ImageFont.truetype(str(path), size*scale)
    def label(x,y,text,size,color,bold=False):
        draw.text((x*scale,y*scale),text,fill=color,font=font(size,bold))
    def line(coords,color,width=1):
        draw.line([int(v*scale) for v in coords],fill=color,width=width*scale)
    for i in range(22):
        line([494+i*20,60,494+i*20,480],"#26404d")
        line([494,60+i*20,914,60+i*20],"#26404d")
    line([494,60,914,60,914,480,494,480,494,60],"#f6b048",4)
    for x in (644,764):
        draw.ellipse(tuple(v*scale for v in (x-60,210,x+60,330)),outline="#62c6d5",width=4*scale)
    for y in range(82,460,18):
        line([704,y,704,y+9],"#d6e4eb",3)
    line([693,105,704,88,715,105],"white",4)
    line([685,270,723,270],"#f6b048",5)
    label(48,70,"VEHICLE DYNAMICS",21,"#72c6d7",True)
    label(43,148,"Flat Test",78,"white",True)
    label(43,230,"Ground",78,"white",True)
    line([49,360,145,360],"#f6b048",6)
    label(46,392,"2 km × 2 km",40,"#d5e3eb",True)
    im.resize((960,540),Image.Resampling.LANCZOS).save(ui/"preview.png")


def build(folder, mu, *, track=TRACK, geometry=None):
    if folder.exists() and any(folder.iterdir()) and not (folder/"flat_ground.version").exists():
        raise FileExistsError(f"Refusing to overwrite an unrelated track in {folder}")
    for sub in ("ui","data"):
        (folder/sub).mkdir(exist_ok=True, parents=True)
    (folder/"flat_ground.version").write_text("1\n")
    (folder/(track+".kn5")).write_bytes(build_kn5(geometry))
    (folder/"models.ini").write_text(f"[MODEL_0]\nFILE={track}.kn5\nPOSITION=0,0,0\nROTATION=0,0,0\n")
    data = folder/"data"
    (data/"surfaces.ini").write_text(surface_text(mu))
    (data/"lighting.ini").write_text("[LIGHTING]\nSUN_PITCH_ANGLE=45\nSUN_HEADING_ANGLE=45\n")
    (data/"crew.ini").write_text("[HEADER]\nSIDE=-1\n")
    (data/"map.ini").write_text("""[PARAMETERS]
WIDTH=1024
HEIGHT=1024
MARGIN=12
SCALE_FACTOR=2
MAX_SIZE=1024
X_OFFSET=1000
Z_OFFSET=1000
DRAWING_SIZE=4
""")
    (data/"cameras.ini").write_text("""[HEADER]
VERSION=3
CAMERA_COUNT=1
SET_NAME=Overview

[CAMERA_0]
NAME=Center
POSITION=16,18,16
FORWARD=-0.55,-0.63,-0.55
UP=0,1,0
MIN_FOV=30
MAX_FOV=3
IN_POINT=-1
OUT_POINT=-1
SHADOW_SPLIT0=120
SHADOW_SPLIT1=250
SHADOW_SPLIT2=600
NEAR_PLANE=0.5
FAR_PLANE=5000
MIN_EXPOSURE=0.35
MAX_EXPOSURE=0.55
DOF_FACTOR=0
DOF_RANGE=10000
DOF_FOCUS=0
DOF_MANUAL=0
SPLINE=
SPLINE_ROTATION=0
FOV_GAMMA=1
SPLINE_ANIMATION_LENGTH=15
IS_FIXED=0
""")
    meta = dict(name=TITLE, description="A level 2,000 m square for single-car handling tests. "
                "Start in the center. White crosses mark 100 m intervals. Blue circles have a 30 m radius. "
                "Use Practice with Optimal grip. The amber perimeter marks the edge of the test area.",
                tags=["testing","handling","skidpad","practice"], country="Fictional",city="",
                length="2000 m",width="2000 m",pitboxes="1",run="point-to-point",version="1.0")
    (folder/"ui/ui_track.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    artwork(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true",help="Build directly into AC's content/tracks directory")
    args = parser.parse_args()
    target = FOLDER if args.install else Path(__file__).parent/"build"/TRACK
    if args.install:
        from session import simulator_pid
        if simulator_pid():
            parser.error("Close AC before rebuilding the track")
    source = target/"data/surfaces.ini"
    build(target,read_mu(source) if source.exists() else 1.)
    print("Generated",target)
