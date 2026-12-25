"""One compressed MDF 4.10 per practice, with timing and recipe embedded."""

import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from asammdf import MDF, Signal

from logtools import streams, unit

VERSION = 1


def write_mdf(source, target, case, summary, packets, times):
    """Keep every source and its clock. The two index channels locate the test."""
    if (summary.get("outcome"), summary.get("event_end")) != ("complete", "duration"):
        raise ValueError("Only completed duration events can enter the archive")
    if not len(times) or len(times) != len(packets) or len(times) != summary["test_samples"]:
        raise ValueError("Bad test window")
    if np.any(np.diff(packets) <= 0) or np.any(np.diff(times) <= 0):
        raise ValueError("Nonmonotonic test clock")
    info = {
        k: summary[k]
        for k in (
            "car",
            "track",
            "outcome",
            "event_end",
            "entry_kmh",
            "end_kmh",
            "speed_rmse_kmh",
            "test_packets_missed",
            "test_samples",
            "max_gap_ms",
            "assists",
            "streams",
            "wheel_surface_factors",
            "csp_version",
            "csp_build",
            "measured_grip",
            "config",
        )
        if k in summary
    }
    meta = dict(version=VERSION, case=case, run=info)
    encoded = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    if target.exists():
        raise FileExistsError(target)
    with MDF(version="4.10") as mdf:
        mdf.attach(encoded, file_name="objective.json", mime="application/json")
        test_clock = None
        for key, clock, fields in streams(source):
            if not len(clock):
                continue
            t = clock.astype(np.float64) * 1e-9
            if key == "car":
                idx = fields["packet"].searchsorted(packets)
                if not np.array_equal(fields["packet"][idx], packets):
                    raise ValueError("Missing car packets")
                test_clock = t[idx]
            signals = []
            for field, values in fields.items():
                opts = {}
                if values.dtype.kind == "U":
                    values = np.array([x.encode() for x in values], dtype="S")
                    opts["encoding"] = "utf-8"
                name = key + "." + field
                signals.append(
                    Signal(samples=values.copy(), timestamps=t, name=name, unit=unit(name), **opts)
                )
            mdf.append(signals, common_timebase=True, acq_name=key)
        if test_clock is None:
            raise ValueError("Missing car source")
        mdf.append(
            [
                Signal(np.asarray(packets, dtype="<i4"), test_clock, name="objective.packet"),
                Signal(np.asarray(times, dtype="<f8"), test_clock, name="objective.test_s", unit="s"),
            ],
            common_timebase=True,
            acq_name="objective",
        )
        mdf.save(target, overwrite=False, compression=2)
    with MDF(target) as saved:
        if saved.version != "4.10" or metadata(saved) != json.loads(encoded):
            raise ValueError("MDF metadata mismatch")
        if not np.array_equal(saved.get("objective.packet").samples, packets) or not np.array_equal(
            saved.get("objective.test_s").samples, times
        ):
            raise ValueError("MDF sample mismatch")
        for group in saved.groups:
            key = group.channel_group.acq_name
            if key != "objective" and group.channel_group.cycles_nr != info["streams"][key]["frames"]:
                raise ValueError("MDF length mismatch for " + key)


def metadata(mdf):
    data, _, _ = mdf.extract_attachment(index=0)
    meta = json.loads(data)
    if meta["version"] != VERSION:
        raise ValueError("Unsupported objective recording version")
    return meta


def bundle(paths, destination):
    """MDF blocks are already compressed. Verify ZIP64 before releasing checkpoints."""
    if destination.exists():
        raise FileExistsError(destination)
    if not paths or len({p.name for p in paths}) != len(paths) or any(p.suffix != ".mf4" for p in paths):
        raise ValueError("Expected unique MDF files")
    tmp = destination.with_suffix(".zip.partial")
    with zipfile.ZipFile(tmp, "w", allowZip64=True) as z:
        for p in paths:
            z.write(p, p.name)
    with zipfile.ZipFile(tmp) as z:
        if not paths or z.namelist() != [p.name for p in paths] or z.testzip() is not None:
            raise ValueError("Archive verification failed")
    tmp.replace(destination)


def recordings(path):
    """Read each member in bounded space, ignoring member paths on disk."""
    with zipfile.ZipFile(path) as z, TemporaryDirectory() as scratch:
        tmp = Path(scratch) / "sample.mf4"
        for member in z.infolist():
            if not member.filename.endswith(".mf4"):
                raise ValueError("Expected an MDF-only ZIP")
            tmp.write_bytes(z.read(member))
            with MDF(tmp) as mdf:
                yield mdf
