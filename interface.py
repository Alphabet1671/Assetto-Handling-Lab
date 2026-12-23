"""Assetto Corsa 1.16 Windows interfaces. AC shared memory is read only."""
import ctypes as C
import struct
import uuid
import time
from pathlib import Path
from math import isfinite
from robot import Demand, State
from locations import CFG, GAME

DLL = Path(r"C:\Program Files\vJoy\x64\vJoyInterface.dll")


def controllers():
    # Enumerate attached game controllers in DirectInput8 order.
    ptr = C.c_void_p
    obj = ptr()
    iid = uuid.UUID("bf798031-483a-4da2-aa99-5d64ed369700").bytes_le
    module = C.windll.kernel32.GetModuleHandleW
    module.restype = ptr
    if C.windll.dinput8.DirectInput8Create(ptr(module(None)), 0x800, iid, C.byref(obj), None):
        raise OSError("DirectInput8Create failed")
    vtable = C.cast(obj, C.POINTER(C.POINTER(ptr))).contents
    devices = []
    callback = C.WINFUNCTYPE(C.c_int, ptr, ptr)

    @callback
    def add(addr, _):
        guid = str(uuid.UUID(bytes_le=C.string_at(addr + 20, 16)))
        name = C.wstring_at(addr + 40, 260).split("\0")[0]
        devices.append((name, guid))
        return 1

    try:
        enum = C.WINFUNCTYPE(C.c_long, ptr, C.c_uint, callback, ptr, C.c_uint)(vtable[4])
        if enum(obj, 4, add, None, 1):
            raise OSError("DirectInput enumeration failed")
    finally:
        C.WINFUNCTYPE(C.c_ulong, ptr)(vtable[2])(obj)
    return devices


class Report(C.Structure):
    _fields_ = [("device", C.c_ubyte), ("aux", C.c_int32 * 3), ("axis", C.c_int32 * 15),
                ("buttons", C.c_uint32), ("hats", C.c_uint32 * 4), ("extra", C.c_uint32 * 3)]


class Wheel:
    """vJoy 2.2.2.0, device 1. One atomic report per frame."""
    def __init__(self, lock):
        self.lock = lock
        self.dll = j = C.CDLL(str(DLL))
        self.report = Report()
        self.report.device = 1
        self.report.hats[:] = [0xffffffff] * 4
        self.limits = []
        if not j.vJoyEnabled() or j.GetVJDButtonNumber(1) < 1:
            raise OSError("vJoy device 1 and button 1 are required")
        for axis in (0x30, 0x31, 0x32):
            low, high = C.c_int32(), C.c_int32()
            if not (j.GetVJDAxisExist(1, axis) and j.GetVJDAxisMin(1, axis, C.byref(low))
                    and j.GetVJDAxisMax(1, axis, C.byref(high)) and high.value > low.value):
                raise OSError("Enable vJoy X, Y and Z")
            self.limits.append((low.value, high.value))

    def __enter__(self):
        if not self.dll.AcquireVJD(1):
            raise OSError("Cannot claim vJoy 1. Close any other feeder.")
        try:
            self.send(Demand())
        except BaseException:
            self.dll.RelinquishVJD(1)
            raise
        return self

    def send(self, demand, shift=False):
        # X increases right. Y and Z increase with pedal travel.
        values = (.5 - demand.steer / self.lock, demand.gas, demand.brake)
        if not all(isfinite(q) and 0 <= q <= 1 for q in values) or demand.gas * demand.brake:
            raise ValueError("Invalid wheel command")
        for i, (value, (low, high)) in enumerate(zip(values, self.limits)):
            self.report.axis[i] = round(low + (high - low) * value)
        self.report.buttons = int(shift)
        if not self.dll.UpdateVJD(1, C.byref(self.report)):
            raise OSError("vJoy write failed")

    def __exit__(self, *exc):
        try:
            self.send(Demand())
        finally:
            self.dll.RelinquishVJD(1)


def check_wheel():
    """Read the three HID axes back via WinMM, independently of the driver API."""
    mm = C.windll.winmm
    def read():
        axes = {}
        for i in range(mm.joyGetNumDevs()):
            pos = (C.c_uint32 * 13)(52, 255)
            if mm.joyGetPosEx(i, C.byref(pos)) == 0:
                axes[i] = tuple(round(x / 65535, 3) for x in pos[2:5])
        return axes
    with Wheel(900) as wheel:
        ids = set(read())  # Prime HID handles before the first report.
        for command, expected in [(Demand(90, .25), (.4, .25, 0)), (Demand(-90, 0, .4), (.6, 0, .4)),
                                  (Demand(), (.5, 0, 0))]:
            wheel.send(command)
            time.sleep(.10)
            axes = read()
            ids &= {i for i, xyz in axes.items() if max(abs(a-b) for a,b in zip(xyz,expected)) < .01}
            print("Expected", expected, "read", {i: axes[i] for i in ids})
        if len(ids) != 1:
            raise OSError("WinMM could not verify vJoy axes")


class Page:
    def __init__(self, name, size, prefix="acpmf_"):
        k = C.WinDLL("kernel32", use_last_error=True)
        k.OpenFileMappingW.restype = k.MapViewOfFile.restype = C.c_void_p
        self.k, self.size = k, size
        h = k.OpenFileMappingW(4, False, "Local\\" + prefix + name)
        if not h:
            raise OSError("AC " + name + " page unavailable. Start a practice session.")
        try:
            self.ptr = k.MapViewOfFile(C.c_void_p(h), 4, 0, 0, size)
            if not self.ptr:
                raise C.WinError(C.get_last_error())
        finally:
            k.CloseHandle(C.c_void_p(h))

    def read(self):
        return C.string_at(self.ptr, self.size)

    def close(self):
        if self.ptr:
            self.k.UnmapViewOfFile(C.c_void_p(self.ptr))
            self.ptr = None


def decode(data):
    packet, gas, brake, _, gear, rpm, steer, kmh = struct.unpack_from("<ifffiiff", data)
    ay, _, ax = struct.unpack_from("<3f", data, 44)
    yaw = struct.unpack_from("<f", data, 300)[0]
    if not all(map(isfinite, (gas, brake, steer, kmh, ay, ax, yaw))) or not 0 <= gear <= 12:
        raise ValueError("Invalid AC physics packet")
    return packet, State(kmh / 3.6, yaw, ay, ax), (steer, gas, brake, gear, rpm)


class Telemetry:
    def __enter__(self):
        self.pages = []
        try:
            for name, size in (("physics", 308), ("graphics", 264), ("static", 200)):
                self.pages.append(Page(name, size))
            self.physics, self.graphics, self.static = self.pages
            data = self.static.read()
            self.car, self.track = [data[i:i+66].decode("utf-16-le").split("\0")[0] for i in (68,134)]
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        for page in self.pages:
            page.close()

    def read(self):
        graphics = self.graphics.read()
        _, status, session = struct.unpack_from("<iii", graphics)
        self.position = struct.unpack_from("<3f", graphics, 252)
        if status != 2 or session != 0:
            raise RuntimeError("AC must be in live, unpaused practice")
        data = self.physics.read()
        if data[:4] != self.physics.read()[:4]:
            return None
        self.heading = struct.unpack_from("<f", data, 208)[0]
        self.tyres_out = struct.unpack_from("<i", data, 244)[0]
        return decode(data)
