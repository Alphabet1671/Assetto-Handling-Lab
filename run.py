"""Entry point for the Assetto Corsa handling robot."""
import argparse
import csv
import json
import time
import math
import sys
import ctypes as C
from ctypes import wintypes
from datetime import datetime
from dataclasses import asdict, replace
from ground import TRACK, HALF_SIZE, read_mu, set_mu


from interface import Wheel, Telemetry, check_wheel, controllers, CFG
from robot import Robot, Config, Demand, PID, clip, STRAIGHT
from session import ROOT, launch, restore, settings, BACKUP, simulator_pid


def presets():
    data = json.loads((ROOT/"presets.json").read_text())
    return {k: Config(**({"mode": k} | data["defaults"] | v)) for k,v in data["tests"].items()}


def sample_stream(ac):
    last = None
    stamp = time.monotonic()
    while True:
        now = time.monotonic()
        if now - stamp > .25:
            raise RuntimeError("Stale telemetry")
        if C.windll.user32.GetAsyncKeyState(0x78) & 0x8000:
            raise RuntimeError("F9 abort")
        packet = ac.read()
        if packet and packet[0] != last:
            delta = 1 if last is None else packet[0] - last
            if not 0 < delta <= 33:
                raise RuntimeError("Physics clock reset or gap over 100 ms")
            stamp, last = now, packet[0]
            yield (*packet, delta * .003)
        else:
            time.sleep(.001)


def drive(cfg, ac, wheel, samples, rows):
    bot = Robot(cfg)
    first = None
    last_demand = Demand()
    mismatch = 0
    neutral_time = 0
    approach = ac.track == "skidpad05"
    if approach and (abs(ac.position[0]-32.44)>3 or abs(ac.position[2]-212.43)>3):
        raise RuntimeError("Select Back to pits and Drive before starting on Skidpad 0.5")
    if ac.track == TRACK and math.hypot(ac.position[0], ac.position[2]) > 3:
        raise RuntimeError("Return to pits and select Drive to start from the test ground center")
    entry = PID(cfg.speed_pid, -.45, .42)
    for packet, s, raw, dt in samples:
        if first is None:
            first = packet
        steer, gas, brake, gear, rpm = raw
        if gear == 0:
            raise RuntimeError("Reverse selected")
        if gear == 1 and s.speed < .8 and not bot.running:
            neutral_time += dt
            if neutral_time > 2:
                raise RuntimeError("Could not engage first gear. Click Drive and check vJoy.")
            wheel.send(Demand(), .12 <= neutral_time < .25)
            continue
        error = max(abs(gas-last_demand.gas), abs(brake-last_demand.brake),
                    abs(steer+2*last_demand.steer/cfg.lock_deg))
        mismatch = mismatch+dt if error > .14 else 0
        if mismatch > .35:
            raise RuntimeError("Input readback disagrees with commands")
        if ac.track == TRACK and max(abs(ac.position[0]),abs(ac.position[2])) > HALF_SIZE - 80:
            wheel.send(Demand(brake=.7))
            for _, state, _, _ in samples:
                if state.speed < .35:
                    break
                wheel.send(Demand(brake=.7))
            raise RuntimeError("Test ground edge. Shorten the maneuver.")
        if ac.tyres_out:
            raise RuntimeError("Off track. Discard run and return to pits")
        if approach:
            x, _, z = ac.position
            if (packet-first)*.003 > 46 or (z < 175 and abs(x) > 10):
                raise RuntimeError("Skidpad approach out of bounds")
            approach = z > (110 if cfg.mode in STRAIGHT else 65)
        if approach:
            # Fixed two-segment pit exit on skidpad05. Track coordinates in metres.
            # Begin a right turn, then align with the centre of the access lane.
            angle = 0.
            if x <= 14 or z < 203:
                error = math.remainder(ac.heading - math.pi + math.atan2(x, 10), 2*math.pi)
                angle = clip(330*error - 40*s.yaw, -min(168,cfg.lock_deg/2), min(168,cfg.lock_deg/2))
            speed = min(cfg.speed_kmh/3.6, 6.0 if z > 180 else 11.0)
            pedal = entry.step(speed, s.speed, dt)
            d = Demand(angle, max(pedal,0), max(-pedal,0), speed, "approach")
        else:
            d = bot.update(s, dt)
        if bot.reason:
            break
        wheel.send(d)
        last_demand = d
        rows.append((packet, round((packet-first)*.003, 5), d.phase, round(d.t, 5),
                     None if d.target is None else d.target*3.6, s.speed*3.6, s.yaw, s.ay, s.ax,
                     d.steer, d.gas, d.brake, steer, gas, brake, gear-1, rpm, *ac.position, ac.heading, ac.tyres_out))
    if bot.reason != "complete":
        raise RuntimeError(bot.reason or "No samples")
    # Separation from measurement. Stop after the last recorded test frame.
    elapsed = 0.
    for _, s, _, dt in samples:
        elapsed += dt
        if s.speed < .35 or elapsed >= 12:
            break
        wheel.send(Demand(brake=min(.55, elapsed*2)))
    wheel.send(Demand())


def wait_start(launched):
    """Use a queued hotkey so even a short press survives a scheduler delay."""
    user = C.windll.user32
    hotkey = 100
    if not user.RegisterHotKey(None, hotkey, 0x4000, 0x2D):  # MOD_NOREPEAT, Insert
        raise RuntimeError("Insert hotkey unavailable. Close any other robot instance.")
    try:
        print("Click Drive, then press Insert to start. Hold F9 to abort.", flush=True)
        msg = wintypes.MSG()
        while True:
            if user.GetAsyncKeyState(0x78) & 0x8000 or (launched and launched.poll() is not None):
                return False
            if user.PeekMessageW(C.byref(msg), None, 0x0312, 0x0312, 1) and msg.wParam == hotkey:
                return True
            time.sleep(.01)
    finally:
        user.UnregisterHotKey(None, hotkey)


def run_live(cfg, now=False, launched=None):
    # Only the legacy vJoy path lacks the CSP car-data bridge.
    cfg=replace(cfg,wheelbase_m=cfg.wheelbase_m or 2.45,steering_ratio=cfg.steering_ratio or 15.)
    if not (BACKUP/"cm.pid").exists() or (CFG/"controls.ini").read_bytes() != (BACKUP/"controls.applied").read_bytes():
        raise RuntimeError("Start a robot practice session first")
    if launched is None and str(simulator_pid()) != (BACKUP/"cm.pid").read_text():
        raise RuntimeError("The Content Manager practice process is no longer running")
    if settings(CFG/"race.ini")["REMOTE"].getint("ACTIVE", 0) != 0:
        raise RuntimeError("Offline sessions only")
    if settings(CFG/"controls.ini")["STEER"].getfloat("LOCK") != cfg.lock_deg:
        raise RuntimeError("Restart practice after changing wheel lock")
    rows = []
    reason = "interrupted"
    label = "decel_turn" if cfg.mode == "brake_turn" and cfg.decel_mps2 else cfg.mode
    path = ROOT/"runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_"+label)
    path.parent.mkdir(exist_ok=True)
    with Wheel(cfg.lock_deg) as wheel:
        if not now and not wait_start(launched):
            return
        with Telemetry() as ac:
            print(ac.car, ac.track, cfg.mode, flush=True)
            try:
                assists = settings(CFG/"assists.ini")["ASSISTS"]
                if assists.getint("STABILITY_CONTROL",0) or assists.getint("AUTO_BRAKE",0):
                    raise RuntimeError("Disable stability control and automatic braking in Content Manager")
                expected = settings(BACKUP/"race.applied")["RACE"]
                if (ac.car, ac.track) != (expected["MODEL"], expected["TRACK"]):
                    raise RuntimeError("Unexpected vehicle or track")
                stream = sample_stream(ac)
                wheel.send(Demand())
                for _ in range(15):
                    _, state, raw, _ = next(stream)
                if state.speed > .8 or max(abs(x) for x in raw[:3]) > .05:
                    raise RuntimeError("Start stationary, neutral controls, outside the setup menu")
                kernel = C.windll.kernel32
                thread = C.c_void_p(-2)  # GetCurrentThread pseudo-handle
                previous = kernel.GetThreadPriority(thread)
                elevated = previous == 0 and kernel.SetThreadPriority(thread, 1)
                try:
                    drive(cfg, ac, wheel, stream, rows)
                finally:
                    if elevated:
                        kernel.SetThreadPriority(thread, previous)
                reason = "complete"
            except (RuntimeError, OSError, ValueError) as exc:
                reason = str(exc)
                raise
            finally:
                try:
                    wheel.send(Demand())
                finally:
                    save(path, cfg, rows, reason, ac.car, ac.track)


def save(path, cfg, rows, reason, car, track, metadata=None):
    with path.with_suffix(".csv").open("x", newline="") as out:
        wr = csv.writer(out)
        wr.writerow("packet,time_s,phase,test_s,target_kmh,speed_kmh,yaw_rad_s,ay_g,ax_g,command_deg,command_gas,command_brake,ac_steer_raw,ac_gas,ac_brake,gear,rpm,x_m,y_m,z_m,heading_rad,tyres_out".split(","))
        wr.writerows(rows)
    summary = summarize(cfg, rows, reason, car, track, metadata)
    path.with_suffix(".json").write_text(json.dumps(summary,indent=2))
    print(reason, path, flush=True)
    return summary


def summarize(cfg, rows, reason, car, track, metadata=None):
    summary = dict(car=car, track=track, outcome=reason, config=asdict(cfg), samples=len(rows))
    summary["launcher"] = "Content Manager"
    if track == TRACK and (BACKUP/"mu.txt").exists():
        summary["surface_mu"] = float((BACKUP/"mu.txt").read_text())
        summary["session_grip_percent"] = settings(BACKUP/"race.applied")["DYNAMIC_TRACK"].getfloat("SESSION_START")
    summary["assists"] = dict(settings(CFG/"assists.ini")["ASSISTS"])
    test = [r for r in rows if r[2]=="test"]
    if test:
        summary["test_packets_missed"]=test[-1][0]-test[0][0]+1-len(test)
        summary["test_samples"]=len(test)
        if cfg.mode == "skidpad":
            radii = [r[5]/3.6/abs(r[6]) for r in test if abs(r[6]) > .01]
            if radii:
                summary["mean_speed_over_yaw_radius_m"] = sum(radii)/len(radii)
        summary.update(max_tyres_out=max(r[-1] for r in test), entry_kmh=test[0][5], end_kmh=test[-1][5],
                       peak_abs_ay_g=max(abs(r[7]) for r in test),
                       peak_abs_yaw_rad_s=max(abs(r[6]) for r in test),
                       max_gap_ms=max([3*(b[0]-a[0]) for a,b in zip(test,test[1:])] or [0]))
        errors = [r[5]-r[4] for r in test if r[4] is not None]
        if errors:
            summary["speed_rmse_kmh"]=math.sqrt(sum(x*x for x in errors)/len(errors))
    if metadata: summary.update(metadata)
    return summary


def main():
    if sys.argv[1:]==['cm']:
        from session import show_mode
        return show_mode()
    if sys.argv[1:2] and sys.argv[1] in ('auto','batch','export','channels','event','events','csv'):
        from experiments import cli
        return cli(sys.argv[1:])
    configs = presets()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["check","start","run","restore","list","launch","mu"])
    p.add_argument("preset", choices=list(configs), nargs="?", default="ramp")
    p.add_argument("--car", default="lotus_elise_sc")
    p.add_argument("--track", default=TRACK)
    p.add_argument("--mu", type=float, help="Set persistent Flat Test Ground surface friction before loading AC")
    p.add_argument("--layout", default=None)
    p.add_argument("--now", action="store_true", help="Immediate start for an already prepared session")
    a = p.parse_args()
    if a.layout is None:
        a.layout = "skidpad" if a.track == "skidpad05" else ""
    if a.mu is not None and (a.action not in ("start","launch","mu") or a.track != TRACK):
        p.error("Use --mu only with start, launch or mu on Flat Test Ground, before AC loads")
    cfg = configs[a.preset]
    if a.action == "mu":
        if a.mu is not None:
            if simulator_pid() or BACKUP.exists():
                raise RuntimeError("Exit the current simulation before changing surface friction")
            set_mu(a.mu)
        print(f"Flat Test Ground 2 km | persistent surface factor {read_mu():g}")
    elif a.action == "list":
        print(f"Flat Test Ground 2 km | surface factor {read_mu():g}")
        for name, c in configs.items():
            print(f"{name:16} {c.speed_kmh:5.1f} km/h  {c.duration_s:g} s")
    elif a.action == "check":
        print(controllers())
        check_wheel()
    elif a.action == "restore":
        if simulator_pid():
            raise RuntimeError("Exit the simulator before restoring settings")
        restore()
    elif a.action in ("launch","start"):
        launch(cfg.lock_deg, a.car, a.track, a.layout,
               (lambda proc: run_live(cfg, launched=proc)) if a.action == "start" else None, mu=a.mu)
    else:
        run_live(cfg, a.now)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyboardInterrupt) as exc:
        sys.exit(f"Stopped: {exc}")
