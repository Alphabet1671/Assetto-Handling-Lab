"""Every sheet uses the same four panels. Only measured data from this campaign."""

import math
import os
from datetime import date
from pathlib import Path

import numpy as np
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .analysis import TRACE_TIME, F, V, summarize

for name, file in [("R", "segoeui"), ("B", "segoeuib"), ("M", "consola"), ("D", "consolab")]:
    pdfmetrics.registerFont(
        TTFont(name, str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / (file + ".ttf")))
    )
W, H = landscape(A4)
names = {}
carco = ["#BF2A4A", "#0058B6", "#00826A", "#744BA1"]
sco = ["#223778", "#1268BF", "#008F9B", "#107558", "#7E9127", "#CB8A02", "#DE5013", "#A02043"]
ink = "#142D40"
grey = "#526877"
grid = "#D9E4EA"
teal = "#00766F"
red = "#AC3D12"
blue = "#125AC0"
gold = "#C55312"


def label(x, y, s, size=9, font="R", co=ink, align=0):
    c.setFont(font, size)
    c.setFillColor(HexColor(co))
    [c.drawString, c.drawCentredString, c.drawRightString][align](x, H - y, str(s))


def line(x, y, xx, yy, co=grid, w=0.55, dashed=False):
    c.setStrokeColor(HexColor(co))
    c.setLineWidth(w)
    c.setDash([4, 2] if dashed else [])
    c.line(x, H - y, xx, H - yy)
    c.setDash([])


def dot(x, y, col, r=2.1, style=0):
    c.setStrokeColor(HexColor(col))
    c.setFillColor(HexColor("#FFFFFF"))
    c.setLineWidth(1.1)
    if style == 0:
        c.circle(x, H - y, r, stroke=1, fill=1)
    else:
        c.rect(x - r, H - y - r, 2 * r, 2 * r, stroke=1, fill=1)


def sheet(title, sub, foot, draw, legend=()):
    n = c.getPageNumber()
    c.bookmarkPage(str(n))
    c.addOutlineEntry(title, str(n))
    label(28, 23, "HANDLING LAB    /    ASSETTO CORSA", 9, "D", teal)
    label(814, 23, stamp + "    /    " + status, 9, "D", teal, 2)
    label(27, 54, title, 21, "B")
    label(28, 73, sub, 9.8, "R", grey)
    if len(legend) == 8:
        label(30, 93, "km/h", 9, "B")
        for j, (s, col) in enumerate(legend):
            x = 78 + j * 92.5
            line(x, 90, x + 18, 90, col, 1.6, j >= 4)
            dot(x + 9, 90, col, 1.75, int(j >= 4))
            label(x + 24, 93, s, 9.1, "M")
    else:
        x = 30
        for j, (s, col) in enumerate(legend):
            line(x, 90, x + 22, 90, col, 1.55, j % 2)
            dot(x + 11, 90, col, 2, j % 2)
            label(x + 28, 93, s, 9.2, "B")
            x += 55 + pdfmetrics.stringWidth(s, "B", 9.2)
    line(28, 103, 814, 103)
    line(421, 110, 421, 541)
    line(28, 326, 814, 326)
    for k, i in enumerate(names):
        x = 28 + 405 * (k % 2)
        y = 105 + 223 * (k // 2)
        line(x, y + 11, x, y + 23, carco[k], 3)
        label(
            x + 8,
            y + 21,
            names[i],
            min(12, 12 * 205 / max(1, pdfmetrics.stringWidth(names[i], "B", 12))),
            "B",
        )
        draw(i, x, y)
    line(28, 550, 814, 550)
    label(28, 566, foot, 8.7, "R", grey)
    label(28, 583, "FLAT 12 KM    /    1.00 SURFACE FACTOR    /    CONTENT MANAGER", 8, "D", grey)
    label(814, 581, f"{n:02}", 11, "D", ink, 2)
    c.showPage()


def chart(x, y, series, xt, yt, xlab, unit, log=False, gaps=False, digits=2):
    left = x + 39
    top = y + 36
    width = 332
    height = 139
    label(x + 371, y + 21, unit, 9, "D", grey, 2)
    vals = [b for _, ys, *_ in series for b in ys if np.isfinite(b)]
    if vals and (min(vals) < yt[0] - 1e-6 or max(vals) > yt[-1] + 1e-6):
        yt = scale(vals)

    def X(q):
        return left + width * (
            math.log(q / xt[0]) / math.log(xt[-1] / xt[0]) if log else (q - xt[0]) / (xt[-1] - xt[0])
        )

    def Y(q):
        return top + height * (1 - (q - yt[0]) / (yt[-1] - yt[0]))

    for a in xt:
        if log:
            main = a in (0.2, 0.5, 1, 2, 4)
            line(
                X(a), top, X(a), top + height, "#A4B9C6" if main else "#D6E1E8", 0.85 if a == 1 else 0.55
            )
            if a in (0.6, 0.7, 0.9):
                continue
        else:
            line(X(a), top, X(a), top + height)
        label(X(a), top + height + 13, f"{a:g}", 8.5, "D" if log and a == 1 else "M", grey, 1)
    for a in yt:
        line(left, Y(a), left + width, Y(a), "#91A3AD" if abs(a) < 1e-8 else grid, 0.65)
        label(left - 6, Y(a) + 3, f"{round(float(a), digits):g}", 8.3, "M", grey, 2)
    label(left + width / 2, top + height + 29, xlab, 9, "B", grey, 1)
    anypt = False
    for k, (xx, yy, color, *flags) in enumerate(series):
        last = None
        style = int(k >= 4 if len(series) == 8 else k % 2)
        for ind, (a, b) in enumerate(zip(xx, yy)):
            if not np.isfinite(a + b):
                last = None
                continue
            anypt = True
            if b < yt[0] - 1e-6 or b > yt[-1] + 1e-6:
                raise ValueError(("bounds", b, yt))
            p = (X(a), Y(b))
            if last:
                line(*last, *p, color, 1.16 if len(series) > 2 else 1.5, style)
            if len(xx) < 100:
                dot(*p, color, 1.6 if len(series) > 2 else 2.15, style)
            if flags and flags[0][ind]:
                c.setFillColor(HexColor(ink))
                c.circle(p[0], H - p[1], 1.4, stroke=0, fill=1)
            last = p
    if not anypt:
        label(left + width / 2, top + height / 2, "No accepted samples", 10, "B", grey, 1)


def scale(vals, zero=True):
    q = np.asarray(vals, dtype=float).flatten()
    q = q[np.isfinite(q)]
    if not len(q):
        return [0, 0.25, 0.5, 0.75, 1]
    a, b = min(q), max(q)
    if zero:
        a = min(0, a)
        b = max(0, b)
    step = max((b - a) / 4, 0.0001)
    unit = 10 ** math.floor(math.log10(step))
    d = next(e * unit for e in [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10] if e * unit >= step)
    return np.arange(math.floor(a / d), max(math.ceil(b / d), math.floor(a / d) + 1) + 1) * d


def report(data, file):
    """Render a 2 by 2 comparison in selection order. Larger sets continue in groups of four."""
    global c, stamp, status, names
    draft = file.with_suffix(".pdf.partial")
    c = Canvas(str(draft), pagesize=(W, H))
    c.setTitle("Objective handling | Steady turns, step steer and frequency response")
    stamp = date.today().isoformat()
    groups = data.groupby("i").label.first().to_dict()
    for n in range(0, len(groups), 4):
        names = dict(list(groups.items())[n : n + 4])
        status = f"MEASURED DATA    /    GROUP {1 + n // 4} OF {math.ceil(len(groups) / 4)}"
        pages(data[data.i.isin(names)])
    c.save()
    draft.replace(file)


def pages(data):
    steady = data[data.kind == "cal"]
    cal, step, frequency, repeat = summarize(data)
    axles = cal
    lr = [("Left turn", blue), ("Right turn", gold)]

    def minitable(x, y, rows):
        for k, (name, val) in enumerate(rows):
            yy = y + 34 + k * 24
            line(x, yy, x + 373, yy)
            label(x + 1, yy + 16, name, 9.6)
            label(
                x + 371,
                yy + 16,
                "Unavailable" if str(val).startswith(("nan", "Unavailable")) else val,
                10,
                "D",
                teal,
                2,
            )

    def summary(i, x, y):
        z = cal[cal.i == i].groupby("j").mean(numeric_only=True).reindex(range(10))
        car = step[(step.i == i) & step.valid]
        q = car[(car.level == 0.7) & (car.j == 9)]
        h = frequency[(frequency.i == i) & frequency.valid]
        high = h[(h.level == 0.5) & (h.j == 9) & (h.idx == 5)]
        minitable(
            x,
            y,
            [
                ("Road-wheel yaw gain at 200 km/h", f"{z.loc[9, 'gain_road']:.2f} (°/s)/°"),
                ("Understeer gradient at 0.3 g", f"{z.loc[9, 'K30']:.2f} °/g"),
                ("Understeer gradient at 0.7 g", f"{z.loc[9, 'K70']:.2f} °/g"),
                ("Yaw response time at 0.7 g", f"{q.yaw_tau.mean():.1f} ms"),
                ("Yaw overshoot at 0.7 g", f"{q.yaw_overshoot.mean():.1f}%"),
                ("Yaw phase at 1 Hz, 0.5 g reference", f"{high.yaw_phase.mean():.1f}°"),
                ("Sine points shown, 33.36 to 200 km/h", f"{len(h)} / 160"),
            ],
        )

    sheet(
        "Objective handling  /  200 km/h comparison",
        "Steady turns and step steer cover 20 to 200 km/h. Frequency response covers the eight speeds from 33.36 to 200 km/h.",
        "Steady and step results average available turn directions. Phase uses steering wheel angle as the input. Negative phase indicates lag.",
        summary,
    )

    def coverage(i, x, y):
        u = cal[cal.i == i]
        q = step[(step.i == i) & step.valid]
        h = frequency[(frequency.i == i) & frequency.valid]
        minitable(
            x,
            y,
            [
                ("Steady yaw gain, speeds", f"{u.dropna(subset=['gain_road']).j.nunique()} / 10"),
                ("Frequency response, speeds", f"{h.j.nunique()} / 8"),
                ("0.3 g gradient, speeds", f"{u.dropna(subset=['K30']).j.nunique()} / 10"),
                ("0.7 g gradient, speeds", f"{u.dropna(subset=['K70']).j.nunique()} / 10"),
                ("Accepted step runs, both directions", f"{len(q)} / 40"),
                ("Sine points shown at 0.2 g", f"{len(h[h.level == 0.2])} / 80"),
                ("Sine points shown at 0.5 g", f"{len(h[h.level == 0.5])} / 80"),
            ],
        )

    sheet(
        "Measurement coverage",
        "Counts show the measurements used in this report. The frequency plots include ten frequencies at each of eight speeds.",
        "Gaps indicate unavailable or rejected data. Steering lock can prevent a valid 0.7 g bracket at low speed.",
        coverage,
    )

    def overview(i, x, y):
        a = steady[steady.i == i]
        u = a[a.valid]
        label(x + 373, y + 21, f"{a.key.nunique()} calibration runs", 9, "M", grey, 2)
        for k, (name, vv) in enumerate(
            [
                ("Velocity points driven", f"{a.j.nunique()} / 10"),
                ("Accepted steady windows", f"{len(u)} / {len(a)}"),
                ("Windows with traction control", str(int(a.tc.sum()))),
                ("Worst packet gap in a run", f"{a.gap.max():.0f} ms" if len(a) else "Pending"),
                (
                    "Speed RMSE across runs",
                    f"{a.speed_rmse.min():.2f} to {a.speed_rmse.max():.2f} km/h"
                    if len(a)
                    else "Pending",
                ),
                ("Steering lock each way", f"{a.lock.iloc[0]:.1f}°" if len(a) else "Pending"),
                ("Wheelbase", f"{a.L.iloc[0]:.3f} m" if len(a) else "Pending"),
            ]
        ):
            line(x, y + 35 + k * 24, x + 374, y + 35 + k * 24)
            label(x + 2, y + 51 + k * 24, name, 9.8)
            label(x + 372, y + 51 + k * 24, vv, 10.3, "D", teal, 2)

    sheet(
        "Steady-turn calibration coverage",
        "Each calibration holds a sequence of lateral accelerations in one direction. The reported intervals cover the entire practice test phase.",
        "Windows with recorded traction control intervention are excluded. The sample interval limits apply within each analysis window.",
        overview,
    )

    def curves(i, x, y):
        ser = []
        for sign, col in [(1, blue), (-1, gold)]:
            z = (
                steady[(steady.i == i) & (steady.j == 5) & (steady.sign == sign)]
                .drop_duplicates("req", keep="last")
                .sort_values("req")
            )
            ser.append((z.ay, z.swa.where(z.valid), col))
        chart(
            x,
            y,
            ser,
            [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9],
            scale(steady[(steady.j == 5) & steady.valid].swa),
            "Measured lateral acceleration (g)",
            "Handwheel angle (°)",
        )

    sheet(
        "Steering demand at 71.88 km/h",
        "Each point averages the last 1.5 seconds of a steady turn. The axes show magnitudes for both directions.",
        "Gaps indicate rejected or unmeasured conditions. The steering wheel angle comes from measured input and the car’s steering lock.",
        curves,
        lr,
    )

    def vchart(title, sub, foot, src, keys, unit, leg):
        series = {}
        for i in names:
            series[i] = []
            for a, (key, sg) in enumerate(keys):
                z = src[(src.i == i) & (src.sign == sg)] if sg else src[src.i == i]
                val = (
                    z.groupby("j")[key].mean().reindex(range(10)).values
                    if key in z
                    else np.full(10, np.nan)
                )
                series[i].append((V, val, leg[a][1]))
        ticks = scale([s[1] for block in series.values() for s in block])

        def panel(i, x, y):
            chart(x, y, series[i], [20, 50, 80, 110, 140, 170, 200], ticks, "Velocity (km/h)", unit)

        sheet(title, sub, foot, panel, leg)

    def gains(i, x, y):
        label(x + 371, y + 21, "(°/s)/°", 9, "D", grey, 2)
        left = x + 42

        def X(v):
            return left + 326 * (v - 20) / 180

        for n, (col, ref) in enumerate(
            [("gain_road", "Front road wheels"), ("gain_swa", "Steering wheel")]
        ):
            upper = max(14 if n == 0 else 0.8, cal[col].max() * 1.01)
            upper = math.ceil(upper * 10) / 10
            ticks = [0, upper / 2, upper]
            top = y + 44 + n * 80
            label(left, top - 7, ref, 9, "B", ink)

            def Y(v):
                return top + 51 * (1 - v / ticks[-1])

            for v in [20, 50, 80, 110, 140, 170, 200]:
                line(X(v), top, X(v), top + 51)
                if n:
                    label(X(v), top + 64, str(v), 8.5, "M", grey, 1)
            for t in ticks:
                line(left, Y(t), left + 326, Y(t))
                label(left - 6, Y(t) + 3, f"{t:g}", 8.5, "M", grey, 2)
            for k, sg in enumerate([1, -1]):
                z = cal[(cal.i == i) & (cal.sign == sg)].sort_values("j")
                points = [(X(v), Y(q)) for v, q in zip(V, z.set_index("j")[col].reindex(range(10)))]
                for a, b in zip(points, points[1:]):
                    if np.isfinite(a[1] + b[1]):
                        line(*a, *b, lr[k][1], 1.65 if not k else 1.2, k)
                for p in points:
                    if np.isfinite(p[1]):
                        dot(*p, lr[k][1], 2.65 if not k else 1.35, k)
        label(left + 163, y + 204, "Velocity (km/h)", 9, "B", grey, 1)

    sheet(
        "Steady yaw rate gain by steering reference",
        "Each panel shows yaw rate per degree of front road-wheel angle above and per degree of steering wheel angle below. The vertical scales differ.",
        "The fits use the 0.05, 0.10 and 0.15 g commands and pass through the origin. Left and right curves nearly coincide.",
        gains,
        lr,
    )
    vchart(
        "Local understeer gradient",
        "Road-wheel steer in excess of geometric steer, differentiated with respect to lateral acceleration in g.",
        "Each direction needs three stable plateaus bracketing the reference level. Available direction estimates are averaged.",
        cal,
        [("K30", 0), ("K70", 0)],
        "°/g",
        [("0.3 g", blue), ("0.7 g", gold)],
    )

    def detail(i, x, y):
        block = cal[(cal.i == i) & (cal.j >= 3)].groupby("j").mean(numeric_only=True)
        series = [
            (V[3:], block[k].reindex(range(3, 10)).values, col)
            for k, col in [("K30", blue), ("K70", gold)]
        ]
        chart(
            x,
            y,
            series,
            [40, 60, 80, 100, 120, 140, 160, 180, 200],
            scale(cal[cal.j >= 3].groupby(["i", "j"])[["K30", "K70"]].mean().values),
            "Velocity (km/h)",
            "°/g",
        )

    sheet(
        "Understeer gradient  /  43 to 200 km/h",
        "A closer view of the seven higher speeds, where the steering angles are smaller. The preceding full-range plot retains every low-speed point.",
        "The steering reference is arctan(wheelbase × yaw rate / forward speed). At very tight radii, axle geometry can influence the local slope.",
        detail,
        [("0.3 g", blue), ("0.7 g", gold)],
    )

    def angles_panel(i, x, y):
        u = axles[axles.i == i].groupby("j").mean(numeric_only=True).reindex(range(10))
        series = [
            (V, u[k].values, legend[a][1])
            for a, k in enumerate(["rear30", "rear70", "beta30", "beta70"])
        ]
        chart(
            x,
            y,
            series,
            [20, 50, 80, 110, 140, 170, 200],
            [-4, -2, 0, 2, 4, 6, 8, 10, 12],
            "Velocity (km/h)",
            "Angle (°)",
        )

    legend = [
        ("Rear wheels  0.3 g", blue),
        ("Rear wheels  0.7 g", "#093970"),
        ("Body slip  0.3 g", "#DA6815"),
        ("Body slip  0.7 g", "#9C2548"),
    ]
    sheet(
        "Rear-wheel angle and body slip in steady turns",
        "Both angles use the body axis as zero. Positive values point into the turn. Body slip is the angle between the velocity vector and the body axis.",
        "Rear steer averages the two rear-wheel headings. Body slip uses the recorded lateral and forward velocities. Both curves average left and right turns.",
        angles_panel,
        legend,
    )
    if "step" in data.kind.values:
        z = step[step.valid]
        for key, unit, title in [
            ("yaw_tau", "ms", "Yaw rate response time"),
            ("yaw_overshoot", "%", "Yaw rate overshoot"),
            ("lat_tau", "ms", "Lateral acceleration response time"),
            ("lat_overshoot", "%", "Lateral acceleration overshoot"),
        ]:
            q = z[["i", "j", "level", key]].copy()
            q["low"] = q[key].where(q.level == 0.3)
            q["high"] = q[key].where(q.level == 0.7)
            vchart(
                title,
                "100 ms smooth steering step. Each point averages the accepted turn directions. Windows with traction control intervention are excluded.",
                (
                    "Elapsed time from 1% of measured handwheel travel to 63.2% of the settled response change."
                    if key.endswith("tau")
                    else "Peak excursion above the settled value, divided by the full response change. The final 1.5 seconds define the reference."
                ),
                q,
                [("low", 0), ("high", 0)],
                unit,
                [("0.3 g", blue), ("0.7 g", gold)],
            )

    def response(i, x, y):
        series = []
        for level, color in [(0.3, blue), (0.7, gold)]:
            u = step[(step.i == i) & (step.j == 5) & (step.level == level) & step.valid]
            vals = np.mean(list(u.trace), axis=0) if len(u) else np.full_like(TRACE_TIME, np.nan)
            series.append((TRACE_TIME, vals, color))
        chart(
            x,
            y,
            series,
            [-0.2, 0, 0.25, 0.5, 0.75, 1, 1.25, 1.5],
            [-10, 0, 25, 50, 75, 100, 125],
            "Time after steering onset (s)",
            "% of settled yaw change",
        )

    sheet(
        "Yaw response at 71.88 km/h",
        "Time zero is the first 1% of measured steering travel. The curves average direction-corrected left and right measurements.",
        "The steering transition lasts 100 ms. Each curve uses its own baseline and final value.",
        response,
        [("0.3 g", blue), ("0.7 g", gold)],
    )
    z = frequency[frequency.valid]
    speedkey = [(f"{v:.2f}", sco[j]) for j, v in enumerate(V[2:])]
    for level in [0.2, 0.5]:
        for col, title, unit in [
            ("yaw_amp_gain", "Yaw rate gain", "(°/s)/°"),
            ("yaw_db", "Relative yaw rate gain", "dB"),
            ("yaw_phase_plot", "Yaw rate phase", "degrees"),
            ("lat_amp_gain", "Lateral acceleration gain", "(m/s²)/°"),
            ("lat_db", "Relative lateral acceleration gain", "dB"),
            ("lat_phase_plot", "Lateral acceleration phase", "degrees"),
        ]:
            q = z[z.level == level]
            yt = scale(z[col])
            if col.endswith("phase_plot"):
                yt = (
                    [-100, -80, -60, -40, -20, 0]
                    if col.startswith("yaw")
                    else [-120, -80, -40, 0, 40, 80]
                )
            if col == "yaw_db":
                yt = [-12, -9, -6, -3, 0, 3, 6]
            if col == "lat_db":
                yt = [-30, -20, -10, 0, 10]
            if not z.empty and (z[col].min() < yt[0] or z[col].max() > yt[-1]):
                yt = scale(z[col])

            def panel(i, x, y):
                series = []
                for j in range(2, 10):
                    a = q[(q.i == i) & (q.j == j)].set_index("idx").reindex(range(10))
                    series.append(
                        (F, a[col].values, sco[j - 2], a[col[:3] + "_caution"].eq(True).values)
                    )
                chart(
                    x,
                    y,
                    series,
                    [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 2, 3, 4],
                    yt,
                    "Steering frequency (Hz, log scale)",
                    unit,
                    True,
                    digits=4,
                )

            desc = "Gain uses mean cycle amplitudes of the response and measured handwheel input. Each speed has its own steering calibration."
            if col.endswith("plot"):
                desc = "Phase uses the fundamental response relative to the steering wheel. Negative angles indicate lag. Distorted points need care."
            if col.endswith("db"):
                desc = "Magnitude is relative to the steady reference at the same speed and load. The reference uses the measured steering calibration."
            sheet(
                f"{title}  /  {level:.1f} g reference",
                desc,
                "ISO 7401 §14 adaptation with fixed throttle per sine. Markers show measured frequencies. Dark centres flag distortion or cycle variation.",
                panel,
                speedkey,
            )

    def freq_health(i, x, y):
        u = z[z.i == i]
        if u.empty:
            label(x + 2, y + 55, "No accepted sine measurements", 10, "B", grey)
            return
        minitable(
            x,
            y,
            [
                ("Largest speed deviation in accepted windows", f"{u.max_dv.max():.2f} km/h"),
                ("Worst sample interval", f"{u.win_gap.max():.0f} ms"),
                ("Median yaw amplitude variation", f"{u.yaw_gain_cv_pct.median():.2f}%"),
                ("Median yaw phase deviation", f"{u.yaw_phase_sd_deg.median():.2f}°"),
                ("Yaw points flagged for review", f"{u.yaw_caution.sum()} / {len(u)}"),
                ("Lateral points flagged for review", f"{u.lat_caution.sum()} / {len(u)}"),
                ("Frequency points shown", f"{len(u)} / 160"),
            ],
        )

    sheet(
        "Frequency response quality",
        "These checks cover 33.36 to 200 km/h. A dark marker centre identifies a response that passed recording checks but warrants closer inspection.",
        "Review flags mark harmonic distortion above 10%, cycle gain variation above 3%, or phase standard deviation above 3°. See the data tables.",
        freq_health,
    )
    if data.repeat.any():

        def repeatpanel(i, x, y):
            u = repeat[repeat.i == i]

            def delta(metric, col="difference"):
                a = u[u.metric == metric][col].abs()
                return f"{a.max():.3f}" if len(a) else "Unavailable"

            minitable(
                x,
                y,
                [
                    ("Paired sine points", str(len(u[u.metric == "yaw_phase"])) + " / 20"),
                    ("Maximum yaw gain difference", delta("yaw_amp_gain", "pct") + "%"),
                    ("Maximum yaw phase difference", delta("yaw_phase") + "°"),
                    ("Maximum lateral gain difference", delta("lat_amp_gain", "pct") + "%"),
                    ("Maximum lateral phase difference", delta("lat_phase") + "°"),
                    ("Maximum step response time difference", delta("yaw_tau") + " ms"),
                    ("Maximum overshoot difference", delta("yaw_overshoot") + " pp"),
                ],
            )

        sheet(
            "Repeatability at 71.88 km/h",
            "Step and sine measurements use fresh practices at the same speed, steering amplitude and direction or frequency.",
            "Only matched, accepted pairs contribute to these differences. Gain differences are relative to the first run. Overshoot differences use percentage points.",
            repeatpanel,
        )
