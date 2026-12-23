"""CSP Custom AI v0 direct control. No keyboard, joystick or wheel profile."""
import mmap,math
from channels import INPUT
from robot import Demand
PREFIX='AcTools.CSP.NewBehaviour.CustomAI.'

class Controls:
    def __init__(self,half_lock=450):
        self.half_lock=half_lock
        self.mm=None
        self.last=None

    def __enter__(self):
        self.mm=mmap.mmap(-1,INPUT.size,PREFIX+'CarControls0.v0')
        self.send(Demand(brake=1))
        return self

    def send(self,demand,shift=False,**extra):
        steer=-demand.steer/self.half_lock
        if (not all(math.isfinite(x) and 0<=x<=1 for x in (abs(steer),demand.gas,demand.brake))
                or demand.gas*demand.brake):
            raise ValueError('Unsafe demand')
        values=dict(gas=demand.gas,brake=demand.brake,clutch=1.,steer=steer,
                    gearUp=int(shift),autoclutchStart=1,autoclutchChange=1,autoblip=1,autoshift=1)
        for key,val in extra.items():
            if key not in ('clutch','handbrake','gearDown','autoshift','autoclutchStart',
                           'autoclutchChange','autoblip','drs','kers') or not 0<=val<=1:
                raise ValueError(key)
            values[key]=val
        self.last=INPUT.wire.pack(*(values.get(k,0) for k in INPUT.fields))
        self.mm[:]=self.last

    def __exit__(self,*exc):
        try: self.send(Demand(brake=1))
        finally: self.mm.close()
