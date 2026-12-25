"""Reduce native acquisition groups. Rebuild all report series with no sidecars."""

import numpy as np
import pandas as pd

from .archive import metadata
from .plan import FREQUENCIES, SPEEDS

V = np.array(SPEEDS)
F = np.array(FREQUENCIES)
TRACE_TIME = np.arange(-0.2, 1.51, 0.01)


def reduce_record(mdf):
    """Match each test row by packet. Keep traction-control events on the acquisition clock."""
    meta = metadata(mdf)
    m, r = meta["case"], meta["run"]
    if r["outcome"] != "complete" or r["event_end"] != "duration":
        raise ValueError("Invalid event end")
    c = r["config"]
    u = V[m["j"]]
    packet = mdf.get("objective.packet").samples
    tim = mdf.get("objective.test_s").samples
    cols = {
        "speed_kmh": "speedKmh",
        "yaw_rad_s": "localAngularVelocity.y",
        "ay_g": "accG.x",
        "steer": "steer",
        "ac_gas": "gas",
        "gear": "gear",
        "vx": "localVelocity.x",
        "ux": "localVelocity.z",
    }
    keys = ["packet", *cols.values()]
    if m["kind"] == "cal":
        keys.extend(w + "look." + axis for w in ("", "FL.", "FR.", "RL.", "RR.") for axis in "xz")
    signals = mdf.select(["car." + k for k in keys], raw=True)
    idx = signals[0].samples.searchsorted(packet)
    if len(packet) != r["test_samples"] or not np.array_equal(signals[0].samples[idx], packet):
        raise ValueError("Incomplete test index")
    car = {key: sig.samples[idx].astype(float) for key, sig in zip(keys, signals)}
    d = pd.DataFrame({col: car[key] for col, key in cols.items()})
    d["packet"] = packet
    d["test_s"] = tim
    d["swa"] = -d.steer * c["lock_deg"] / 2
    d["gear"] -= 1
    tc = mdf.get("lua.car.tractionControlInAction")
    stamps = signals[0].timestamps[idx]
    action = tc.timestamps[tc.samples > 0.5]
    tct = np.interp(action[(action >= stamps[0]) & (action <= stamps[-1])], stamps, tim)
    if m["kind"] == "cal":

        def heading(w):
            return np.arctan2(car[w + "look.x"], car[w + "look.z"])

        for col, wheels in [("road", ("FL.", "FR.")), ("rear", ("RL.", "RR."))]:
            ang = np.mean(
                [np.rad2deg(np.angle(np.exp(1j * (heading(w) - heading(""))))) for w in wheels], axis=0
            )
            d[col] = ang - np.median(ang[tim < 0.45])
        d["beta"] = np.rad2deg(np.arctan2(d.vx, d.ux))
    base = dict(
        i=m["i"],
        j=m["j"],
        key=m["key"],
        kind=m["kind"],
        repeat=m["repeat"],
        label=m["label"],
        car=r["car"],
        nominal=u,
        gap=r["max_gap_ms"],
        speed_rmse=r.get("speed_rmse_kmh", np.nan),
        lock=c["lock_deg"] / 2,
        L=c["wheelbase_m"],
        ratio=c["steering_ratio"],
        missed=r["test_packets_missed"],
        entry=r["entry_kmh"],
        end_speed=r["end_kmh"],
        stream_missed=sum(v["missed"] for v in r["streams"].values()),
        tc_setting=r["assists"]["TRACTION_CONTROL"],
    )

    def stats(l, h):
        w = d[(d.test_s >= l) & (d.test_s < h)]
        if len(w) < 2:
            raise ValueError("empty window")
        gap = int(w.packet.diff().max() * 3)
        miss = int(w.packet.iloc[-1] - w.packet.iloc[0] + 1 - len(w))
        return w, dict(
            base,
            v=w.speed_kmh.mean(),
            max_dv=max(abs(w.speed_kmh - u)),
            win_gap=gap,
            win_miss=miss,
            tc=bool(np.any((tct >= l) & (tct < h))),
            shift=w.gear.nunique() > 1,
        )

    if m["kind"] == "cal":
        for a, l, h in m["windows"]:
            if d.test_s.iloc[-1] < h - 0.02:
                continue
            w, b = stats(l, h)
            s = m["sign"]
            yaw = s * w.yaw_rad_s.mean()
            v = b["v"]
            ay = s * w.ay_g.mean()
            angle = s * w.swa.mean()
            road = s * w.road.mean()
            cv = w.yaw_rad_s.std() / max(0.001, abs(yaw))
            geo = np.rad2deg(np.arctan2(b["L"] * yaw, w.ux.mean()))
            qual = (
                abs(v - u) < 1
                and cv < 0.025
                and w.ay_g.std() < 0.013
                and b["win_gap"] <= 33
                and not b["shift"]
                and not b["tc"]
                and abs(angle) < 0.995 * b["lock"]
                and ay > 0
            )
            yield dict(
                b,
                sign=s,
                req=a,
                ay=ay,
                yaw=yaw,
                swa=angle,
                road=road,
                rear=s * w.rear.mean(),
                beta=s * w.beta.mean(),
                gas=w.ac_gas.mean(),
                gear=w.gear.iloc[0],
                sd_ay=w.ay_g.std(),
                cv=cv,
                sd_swa=w.swa.std(),
                geom=geo,
                extra=road - geo,
                valid=qual,
            )
    elif m["kind"] == "sine":
        for row, metrics in zip(dynamic(m, d, stats), cycles(m, d), strict=True):
            yield {**row, **metrics}
    elif m["kind"] == "step":
        yield from dynamic(m, d, stats)
    else:
        raise ValueError("Unexpected maneuver")


def harmonic(t, x, freqs):
    w = np.outer(t, 2 * np.pi * np.array(freqs))
    n = len(freqs)
    q = np.linalg.lstsq(np.column_stack((np.ones(len(t)), np.cos(w), np.sin(w))), x, rcond=None)[0]
    return q[1 : n + 1] - 1j * q[n + 1 :]


def dynamic(m, d, stats):
    u = V[m["j"]]
    if m["kind"] == "step":
        end = d.test_s.iloc[-1]
        w, b = stats(0.6, end)
        s = m["sign"]
        target = m["level"]
        base = w[w.test_s < 0.98]
        last = w[w.test_s > end - 1.5]
        angle = s * w.swa
        onset = w.test_s[angle > 0.01 * m["amp"]].iloc[0]
        valid = (
            abs(s * last.ay_g.mean() - target) <= 0.03
            and last.ay_g.std() < 0.02
            and b["win_gap"] <= 12
            and b["max_dv"] < 3
            and not b["tc"]
            and not b["shift"]
        )
        b.update(level=target, sign=s, amp=m["amp"], ay=s * last.ay_g.mean(), valid=valid)
        for key, col in [("yaw", "yaw_rad_s"), ("lat", "ay_g")]:
            q = (w[col] - base[col].mean()) / (last[col].mean() - base[col].mean())
            keep = w.test_s >= onset
            q = q[keep]
            time = (w.test_s[keep] - onset) * 1000

            def cross(level):
                idx = np.where(q.values >= level)[0]
                if not len(idx):
                    return np.nan
                n = idx[0]
                return np.interp(level, q.iloc[max(0, n - 1) : n + 1], time.iloc[max(0, n - 1) : n + 1])

            b.update(
                {
                    key + "_tau": cross(0.632),
                    key + "_overshoot": 100 * (q.max() - 1),
                    key + "_rise": cross(0.9) - cross(0.1),
                    key + "_peak_ms": time.loc[q.idxmax()],
                    key + "_ss": s * last[col].mean(),
                }
            )
        if m["j"] == 5:
            y0 = d.yaw_rad_s[d.test_s < 0.98].mean()
            b["trace"] = np.interp(
                TRACE_TIME, d.test_s - onset, 100 * (d.yaw_rad_s - y0) / (last.yaw_rad_s.mean() - y0)
            )
        yield b
    if m["kind"] == "sine":
        for win in m["windows"]:
            f = win["freq"]
            w, b = stats(win["start"] + win["skip"] / f, win["end"])
            x = w.swa.values
            t = w.test_s.values
            z = harmonic(t, x, [f])[0]
            b.update(
                level=m["level"],
                amp=m["amp"],
                freq=f,
                idx=win["idx"],
                v0=win["kmh"],
                yaw0=win["yaw"],
                meas_amp=abs(z),
                gas_range=w.ac_gas.max() - w.ac_gas.min(),
            )
            for key, signal in [("yaw", np.rad2deg(w.yaw_rad_s)), ("lat", w.ay_g * 9.80665)]:
                a = harmonic(t, signal, [f, 2 * f, 3 * f])
                response = a[0] / z
                phase = np.angle(response, deg=True)
                if phase > 90:
                    phase -= 360
                b.update(
                    {
                        key + "_gain": abs(response),
                        key + "_phase": phase,
                        key + "_thd": np.linalg.norm(a[1:]) / abs(a[0]),
                    }
                )
            b["valid"] = (
                b["gas_range"] < 1e-5
                and not b["tc"]
                and not b["shift"]
                and b["win_gap"] <= 12
                and abs(abs(z) / m["amp"] - 1) < 0.025
                and b["max_dv"] < max(3.0, 0.05 * u)
                and abs(b["yaw0"]) <= np.deg2rad(0.5)
            )
            yield b


def cycles(m, d):
    rows = []
    for w in m["windows"]:
        begin = w["start"]
        freq = w["freq"]
        vals = []
        for n in range(w["skip"], w["cycles"]):
            u = d[d.test_s.between(begin + n / freq, begin + (n + 1) / freq, inclusive="left")]
            t = u.test_s.values
            signals = [u.swa.values, np.rad2deg(u.yaw_rad_s.values), u.ay_g.values * 9.80665]
            z = [harmonic(t, x, [freq])[0] for x in signals]
            h = np.asarray(z[1:]) / z[0]
            pp = np.asarray([np.ptp(x) * 0.5 for x in signals])
            vals.append((h, pp))
        h = np.stack([a[0] for a in vals])
        pp = np.stack([a[1] for a in vals])
        q = dict(idx=w["idx"], freq_hz=freq, cycles=len(vals), fixed_pedal=w["gas"])
        for i, tag in enumerate(["yaw", "lat"]):
            angles = np.rad2deg(np.unwrap(np.angle(h[:, i])))
            q[tag + "_amp_gain"] = pp[:, i + 1].mean() / pp[:, 0].mean()
            q[tag + "_gain_cv_pct"] = 100 * abs(h[:, i]).std(ddof=1) / abs(h[:, i]).mean()
            q[tag + "_phase_sd_deg"] = angles.std(ddof=1)
        rows.append(q)
    return rows


def calibrations(a):
    res = []
    for (i, j, s), b in a[a.kind == "cal"].groupby(["i", "j", "sign"]):
        b = b.sort_values(["valid", "req"], kind="stable").drop_duplicates("req", keep="last")
        z = b[b.valid].sort_values("ay")
        row = dict(
            i=int(i),
            j=int(j),
            sign=int(s),
            kmh=V[j],
            lock=b.lock.iloc[0],
            ratio=b.ratio.iloc[0],
            car=b.car.iloc[0],
            L=b.L.iloc[0],
        )
        for g in [0.1, 0.15, 0.2, 0.3, 0.5, 0.7]:
            k = str(round(100 * g))
            if len(z):
                low = z[z.ay <= g].tail(1)
                high = z[z.ay >= g].head(1)
                near = z.loc[(z.ay - g).abs().idxmin()]
                if (
                    len(low)
                    and len(high)
                    and high.ay.iloc[0] - low.ay.iloc[0] < 0.11
                    and abs(near.ay - g) < 0.032
                ):
                    row["swa" + k] = np.interp(g, z.ay, z.swa)
                elif abs(near.ay - g) < 0.01:
                    row["swa" + k] = near.swa
            if g in (0.3, 0.7):
                near = z.loc[(z.ay - g).abs().nsmallest(3).index].sort_values("ay")
                if (
                    len(near) == 3
                    and near.ay.min() < g < near.ay.max()
                    and max(abs(near.ay - g)) < 0.085
                    and min(np.diff(near.ay)) > 0.005
                ):
                    row["K" + k] = np.polyfit(near.ay - g, near.extra, 2)[1]
        lo = z[z.req <= 0.15]
        if len(lo) >= 2:
            for angle in ["road", "swa"]:
                row["gain_" + angle] = np.rad2deg(lo.yaw @ lo[angle] / (lo[angle] @ lo[angle]))
        for g in (0.3, 0.7):
            for key in ("rear", "beta"):
                if len(z) and z.ay.min() <= g <= z.ay.max():
                    row[key + str(round(g * 100))] = np.interp(g, z.ay, z[key])
        res.append(row)
    return pd.DataFrame(res)


def summarize(data):
    cal = calibrations(data)
    primary = data[~data.repeat]
    freq = primary[primary.kind == "sine"].copy().sort_values(["i", "j", "level", "idx"])
    step = primary[primary.kind == "step"].copy()
    for col in (
        "K30",
        "K70",
        "swa20",
        "swa50",
        "gain_road",
        "gain_swa",
        "rear30",
        "rear70",
        "beta30",
        "beta70",
    ):
        if col not in cal:
            cal[col] = np.nan
    if freq.empty or step.empty:
        raise ValueError("Missing dynamic data. Resume the campaign before generating a report.")
    for tag in ("yaw", "lat"):
        ref = freq.level * 9.80665
        if tag == "yaw":
            ref = np.rad2deg(ref / (freq.nominal / 3.6))
        freq[tag + "_db"] = 20 * np.log10(freq[tag + "_amp_gain"] * freq.amp / ref)
        freq[tag + "_caution"] = (
            (freq[tag + "_thd"] > 0.10)
            | (freq[tag + "_gain_cv_pct"] > 3)
            | (freq[tag + "_phase_sd_deg"] > 3)
        )
        freq[tag + "_phase_plot"] = np.nan
        for _, g in freq[freq.valid].groupby(["i", "j", "level"]):
            freq.loc[g.index, tag + "_phase_plot"] = np.rad2deg(np.unwrap(np.deg2rad(g[tag + "_phase"])))
    pairs = []
    for base, kind, keys, metrics in [
        (step, "step", ["i", "level", "sign"], ["yaw_tau", "yaw_overshoot", "lat_tau", "lat_overshoot"]),
        (
            freq,
            "sine",
            ["i", "level", "idx"],
            ["yaw_amp_gain", "yaw_phase", "lat_amp_gain", "lat_phase"],
        ),
    ]:
        first = base[base.valid & (base.j == 5)]
        second = data[data.valid & data.repeat & (data.kind == kind) & (data.j == 5)]
        for _, row in first.merge(
            second, on=keys, suffixes=("_a", "_b"), validate="one_to_one"
        ).iterrows():
            for metric in metrics:
                a, b = row[metric + "_a"], row[metric + "_b"]
                diff = b - a
                if metric.endswith("phase"):
                    diff = (diff + 180) % 360 - 180
                pairs.append(
                    dict(
                        i=row.i,
                        kind=kind,
                        metric=metric,
                        difference=diff,
                        pct=100 * diff / a if abs(a) > 1e-6 else np.nan,
                    )
                )
    return cal, step, freq, pd.DataFrame(pairs, columns=["i", "kind", "metric", "difference", "pct"])
