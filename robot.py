"""Deterministic maneuver controller. Angles are handwheel degrees, positive left."""
from dataclasses import dataclass, fields
from math import sin, atan, degrees, pi, isfinite

STRAIGHT = ("ramp", "step", "sine", "sweep")
TURN = ("brake_turn", "throttle_turn", "lift_off")
MODES = STRAIGHT + TURN + ("skidpad",)


def clip(x, lo, hi):
    return max(lo, min(hi, x))


class PID:
    """Derivative on measurement, filtered D and conditional integration."""
    def __init__(self, gains, lower, upper):
        self.kp, self.ki, self.kd = gains
        self.lo, self.hi = lower, upper
        self.i = self.d = 0.
        self.previous = None

    def step(self, target, actual, dt, bias=0.):
        error = target - actual
        if self.previous is not None:
            self.d += dt / (.08 + dt) * ((actual - self.previous) / dt - self.d)
        self.previous = actual
        result = bias + self.kp * error + self.i - self.kd * self.d
        if not ((result >= self.hi and error > 0) or (result <= self.lo and error < 0)):
            self.i = clip(self.i + self.ki * error * dt, self.lo - bias, self.hi - bias)
        return clip(result, self.lo, self.hi)


@dataclass(frozen=True)
class Config:
    mode: str
    speed_kmh: float = 50
    direction: int = 1
    duration_s: float = 4
    settle_s: float = .75
    timeout_s: float = 25
    speed_tol_kmh: float = 1.0
    turn_tol: float = .06
    amplitude_deg: float = 40
    rate_deg_s: float = 20
    rise_s: float = .15
    hz: float = .5
    end_hz: float = 2
    radius_m: float = 30
    wheelbase_m: float | None = None
    steering_ratio: float | None = None
    pedal: float = .25
    decel_mps2: float = 0
    decel_feedforward: float = 0
    stop_kmh: float = 9
    accel_mps2: float = .5
    max_kmh: float = 90
    lock_deg: float = 900
    max_g: float = 1.25
    speed_pid: tuple = (.18, .085, .018)
    yaw_pid: tuple = (120., 125., 4.)
    throttle_limit: float = .65
    brake_limit: float = .65

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError("Unknown maneuver")
        for field in fields(self):
            if field.name == "mode":
                continue
            value = getattr(self, field.name)
            if value is None and field.name in ('wheelbase_m','steering_ratio'):
                continue  # Resolved from the loaded vehicle by Simulation.run.
            if field.name.endswith("_pid"):
                if not isinstance(value, (tuple, list)) or len(value) != 3 or not all(
                        type(x) in (int, float) and isfinite(x) and x >= 0 for x in value):
                    raise ValueError(field.name)
            elif type(value) not in (int, float) or not isfinite(value) or (
                    value <= 0 and field.name not in ("direction", "decel_mps2", "decel_feedforward", "accel_mps2", "pedal")):
                raise ValueError(field.name)
        if self.direction not in (-1, 1) or not 0 < self.speed_kmh < self.max_kmh:
            raise ValueError("Check direction or speed range")
        if not (0 <= self.decel_feedforward <= 1 and 0 <= self.decel_mps2 and 0 <= self.accel_mps2 and 0 <= self.pedal <= 1
                and self.brake_limit <= 1 and self.throttle_limit <= 1 and self.turn_tol < 1
                and self.settle_s < self.timeout_s and self.stop_kmh < self.speed_kmh):
            raise ValueError("Check pedal limits, tolerances and test bounds")
        if self.amplitude_deg > self.lock_deg / 2 or self.lock_deg > 1440:
            raise ValueError("Requested angle exceeds steering range")
        if self.mode in TURN + ("skidpad",) and self.speed_kmh**2 / 3.6**2 / self.radius_m >= self.max_g * 9.81:
            raise ValueError("Turn entry exceeds lateral acceleration limit")
        if self.mode == "brake_turn" and self.decel_mps2 and self.pedal:
            raise ValueError("Select a brake fraction OR a deceleration with pedal=0")


@dataclass(frozen=True)
class State:
    speed: float  # m/s
    yaw: float    # rad/s, raw sign, turn control uses magnitude
    ay: float     # g
    ax: float = 0.


@dataclass(frozen=True)
class Demand:
    steer: float = 0.
    gas: float = 0.
    brake: float = 0.
    target: float | None = None  # m/s, None during direct pedal control
    phase: str = "idle"
    t: float = 0.
    controls: dict | None = None


def waveform(c, t):
    if c.mode == "ramp":
        angle = min(c.amplitude_deg, t * c.rate_deg_s)
    elif c.mode == "step":
        angle = c.amplitude_deg * min(1., t / c.rise_s)
    elif c.mode in ("sine", "sweep"):
        slope = (c.end_hz - c.hz) / c.duration_s if c.mode == "sweep" else 0.
        angle = c.amplitude_deg * sin(2 * pi * (c.hz * t + .5 * slope * t**2))
    else:
        raise ValueError("No straight-line waveform")
    return angle * c.direction


class Robot:
    def __init__(self, c):
        self.c = c
        self.speed = PID(c.speed_pid, -c.brake_limit, c.throttle_limit)
        self.turn = PID(c.yaw_pid, 0, c.lock_deg / 2)
        self.elapsed = self.stable = self.angle = self.t = self.pedal = 0.
        self.running = False
        self.reason = ""

    def stop(self, reason):
        self.reason = self.reason or reason
        return Demand(phase=self.reason, t=self.t)

    def update(self, s, dt):
        if self.reason:
            return self.stop(self.reason)
        c = self.c
        if not all(map(isfinite, (s.speed, s.yaw, s.ay, s.ax, dt))) or not 0 < dt <= .1:
            return self.stop("invalid telemetry or timestep")
        if s.speed < 0 or s.speed * 3.6 > c.max_kmh or abs(s.ay) > c.max_g or abs(s.yaw) > 2.5:
            return self.stop("vehicle limit")
        self.elapsed += dt
        target = c.speed_kmh / 3.6
        turning = c.mode not in STRAIGHT
        if self.running:
            self.t += dt
            if self.t + 1e-9 >= c.duration_s or (turning and s.speed * 3.6 <= c.stop_kmh):
                return self.stop("complete")
        if c.mode == "skidpad":
            target += c.accel_mps2 * self.t
            if target * 3.6 >= c.max_kmh:
                return self.stop("target speed limit")
        # Only control curvature during entry and the optional skidpad sweep.
        yaw_target = s.speed / c.radius_m
        if turning and (not self.running or c.mode == "skidpad"):
            if c.wheelbase_m is None or c.steering_ratio is None:
                raise ValueError('Turn control requires loaded vehicle geometry or explicit overrides')
            feed = degrees(atan(c.wheelbase_m / c.radius_m)) * c.steering_ratio
            desired = self.turn.step(yaw_target, c.direction * s.yaw, dt, feed) if s.speed > 2 else feed
            self.angle += clip(c.direction * desired - self.angle, -120 * dt, 120 * dt)
        if not self.running:
            ready = abs(s.speed - target) <= c.speed_tol_kmh / 3.6
            if turning:
                ready &= abs(c.direction * s.yaw - yaw_target) <= c.turn_tol * yaw_target
            else:
                ready &= abs(s.yaw) < .035
            self.stable = self.stable + dt if ready else 0.
            if self.stable >= c.settle_s:
                self.running = True
                self.entry_speed = s.speed
                self.entry_pedal = self.pedal
            elif self.elapsed >= c.timeout_s:
                return self.stop("entry timeout")
        direct = False
        if self.running:
            if not turning:
                self.angle = waveform(c, self.t)
            elif c.mode == "brake_turn" and c.decel_mps2:
                target = max(c.stop_kmh / 3.6, self.entry_speed - c.decel_mps2 * self.t)
            elif c.mode in TURN:
                # Steering is latched. Disable the speed controller for pedal tests.
                direct = True
                end = {"brake_turn": -c.pedal, "throttle_turn": c.pedal, "lift_off": 0.}[c.mode]
                self.pedal = self.entry_pedal + min(1., self.t / c.rise_s) * (end - self.entry_pedal)
        if not direct:
            # Feed forward the change in signed pedal per m/s^2 of requested braking.
            bias = 0.
            if self.running and c.mode == "brake_turn" and c.decel_mps2:
                bias = -c.decel_feedforward * c.decel_mps2
            effort = self.speed.step(target, s.speed, dt, bias)
            self.pedal += clip(effort - self.pedal, -3 * dt, 3 * dt)
        return Demand(self.angle, max(self.pedal, 0.), max(-self.pedal, 0.),
                      None if direct else target, "test" if self.running else "entry", self.t)
