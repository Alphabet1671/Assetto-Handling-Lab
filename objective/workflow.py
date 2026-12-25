"""Plan, resume and replay a complete study without per-maneuver operator input."""

import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd
from asammdf import MDF

from .analysis import calibrations, reduce_record, summarize
from .archive import VERSION, bundle, metadata, recordings
from .plan import FREQUENCIES, SPEEDS, calibration_plan, dynamics
from .report import report

ROOT = Path(__file__).resolve().parents[1]


def select_cars(ids, folder):
    if not ids or len(set(s.lower() for s in ids)) != len(ids):
        raise ValueError("Select distinct installed car folder IDs")
    result = []
    for name in ids:
        if not re.fullmatch("[a-zA-Z0-9_-]+", name) or not (folder / name).is_dir():
            raise ValueError("Unknown or unsupported car folder ID: " + name)
        label = name
        try:
            ui = json.loads((folder / name / "ui/ui_car.json").read_text(encoding="utf-8-sig"))
            label = " ".join(str(ui.get("name") or name).split())[:60]
        except (ValueError, OSError):
            pass
        result.append((name, label))
    return result


def plan(cars):
    steady = calibration_plan(cars)
    template = list(dynamics(cars))
    counts = Counter((p.case["kind"], p.case["repeat"]) for p in steady + template)
    print("OFFLINE validation. Dynamic templates use placeholder amplitudes until calibrated.")
    print("Cars in panel order:", ", ".join(s[0] for s in cars))
    print("Speeds (km/h):", ", ".join(f"{v:.2f}" for v in SPEEDS))
    print("Sines at speeds 3-10 (Hz):", ", ".join(f"{v:.3g}" for v in FREQUENCIES))
    print("Nominal practice count:", len(steady) + len(template), dict(counts))
    return steady


def summary(data):
    cal, step, freq, pairs = summarize(data)
    runs = data.drop_duplicates("key")
    print(
        f"{len(runs)} practices reached duration. Worst test interval {runs.gap.max():.0f} ms. "
        f"Missed test packets {runs.missed.sum()}. Missed source updates {runs.stream_missed.sum()}."
    )
    for i, car in runs.groupby("i").car.first().items():
        c = cal[cal.i == i]
        f = freq[(freq.i == i) & freq.valid]
        a = step[(step.i == i) & step.valid]
        print(
            f"{car}: yaw {c.dropna(subset=['gain_road']).j.nunique()}/10, "
            f"UG {c.dropna(subset=['K30']).j.nunique() + c.dropna(subset=['K70']).j.nunique()}/20, "
            f"steps {len(a)}/40, sines {len(f)}/160, "
            f"review flags yaw {f.yaw_caution.sum()}, lateral {f.lat_caution.sum()}."
        )
    print(
        "Matched repeat points:",
        len(pairs[pairs.metric == "yaw_phase"]),
        "sine,",
        len(pairs[pairs.metric == "yaw_tau"]),
        "step.",
    )


def replot(archive, pdf):
    if pdf.suffix.lower() != ".pdf" or pdf.resolve() == archive.resolve():
        raise ValueError("Choose a separate .pdf output")
    rows = []
    for n, m in enumerate(recordings(archive), 1):
        rows.extend(reduce_record(m))
        if n % 50 == 0:
            print("Read", n, "practices", flush=True)
    data = pd.DataFrame(rows)
    summary(data)
    pdf.parent.mkdir(parents=True, exist_ok=True)
    report(data, pdf)
    print("Offline report:", pdf.resolve())


def preflight():
    from .pad import ensure_ground

    # Doctor checks CM, installation, write access and both SDK channel layouts.
    subprocess.run([sys.executable, "-B", "setup_harness.py", "doctor"], cwd=ROOT, check=True)
    ensure_ground()


def acquire(practice, dest):
    """Retry one transient failure only after CM restoration. Never retry an abort."""
    from session import StartupCrash
    from setup_harness import ensure_closed

    from .live import drive

    for attempt in range(2):
        try:
            drive(practice, dest)
            return
        except RuntimeError as error:
            transient = isinstance(error, StartupCrash) or str(error) in {
                "CSP packet reset or gap over 100 ms",
                "CSP stalled or exceeded timeout",
                "Stale telemetry source",
                "sine entry unstable",
            }
            if attempt or not transient:
                raise
            ensure_closed()
            print("Fresh practice after", error, flush=True)
            time.sleep(25 if isinstance(error, StartupCrash) else 5)


def collect(stage, work, files, rows):
    for n, p in enumerate(stage, 1):
        key = p.case["key"]
        target = work / (key + ".mf4")
        if (work.parent / "PAUSE").exists():
            raise RuntimeError("Paused at a practice boundary")
        print(n, "/", len(stage), p.car, key, flush=True)
        if not target.exists():
            if shutil.disk_usage(work).free < 3_000_000_000:
                raise RuntimeError("Less than 3 GB free. Free space before resuming.")
            acquire(p, target)
        with MDF(target) as saved:
            meta = metadata(saved)
            case = meta["case"]
            if (
                meta["run"]["car"] != p.car
                or case["key"] != key
                or any(case.get(k) != v for k, v in p.case.items() if k != "windows")
                or (case["kind"] == "cal" and case["windows"] != p.case["windows"])
            ):
                raise ValueError("Checkpoint does not match current plan: " + key)
            result = list(reduce_record(saved))
        if not result:
            raise ValueError("No measurements in " + key)
        print(
            f"duration, entry {result[0]['entry']:.2f} km/h, gap {result[0]['gap']} ms, "
            f"accepted {sum(x['valid'] for x in result)}/{len(result)}",
            flush=True,
        )
        files.append(target)
        rows.extend(result)


def run(cars, output):
    steady = plan(cars)
    output = output.resolve()
    work = output / ".objective"
    archive = output / "Raw_MDF4.zip"
    pdf = output / "Objective_Handling.pdf"
    if archive.exists() or pdf.exists():
        raise FileExistsError("Completed output exists. Use report or a new study folder.")
    work.mkdir(parents=True, exist_ok=True)
    identity = work / "study.json"
    spec = json.dumps(dict(version=VERSION, cars=cars), sort_keys=True)
    if identity.exists():
        if identity.read_text() != spec:
            raise ValueError("Resume needs the original car order and version")
    else:
        if any(work.iterdir()):
            raise FileExistsError("Unrecognized checkpoint folder")
        with identity.open("x") as f:
            f.write(spec)
    preflight()
    print("LIVE study. Fresh serial practices through Content Manager. Hold F9 to abort.", flush=True)
    files, rows = [], []
    collect(steady, work, files, rows)
    held = pd.DataFrame(rows)
    table = calibrations(held)
    dynamic = list(dynamics(cars, table, held))
    if not dynamic:
        raise RuntimeError("No calibrated steering inputs. Inspect the steady checkpoints.")
    collect(dynamic, work, files, rows)
    data = pd.DataFrame(rows)
    summary(data)
    if shutil.disk_usage(output).free < sum(p.stat().st_size for p in files) + 100_000_000:
        raise RuntimeError("Insufficient space to verify the ZIP. Free space and resume.")
    bundle(files, archive)
    for path in files:
        path.unlink()
    identity.unlink()
    if not any(work.iterdir()):
        work.rmdir()
    print("Verified raw archive:", archive, flush=True)
    report(data, pdf)
    print("Report:", pdf)
