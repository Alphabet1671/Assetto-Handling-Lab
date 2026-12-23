"""Read-only native, CSP and in-sim app data with independent source clocks."""
from contextlib import ExitStack
import time, struct
from channels import LAYOUTS
from controls import PREFIX
from bridges import LUA_NAME,PY_NAME
from interface import Page

class Telemetry:
    def __init__(self,extra):
        self.layouts={**LAYOUTS,**extra}
        self.sources={'static':'acpmf_static','physics':'acpmf_physics','graphics':'acpmf_graphics',
                      'car':PREFIX+'Car0.v0','public':PREFIX+'CarPublic0.v0','lua':LUA_NAME,'python':PY_NAME}
        self.pages={}
        self.data={}
        self.times={}
        self.stack=ExitStack()
        self.recorder=None

    def __enter__(self): return self

    def __exit__(self,*exc): self.stack.close()

    def attach(self):
        for name,tag in self.sources.items():
            if name in self.pages: continue
            try: page=Page(tag,self.layouts[name].size,'')
            except OSError: continue
            self.pages[name]=page
            self.stack.callback(page.close)
        self.sample()

    def sample(self):
        for k,page in self.pages.items():
            if k=='static' and k in self.data: continue
            raw=page.read()
            if k!='static':
                if k in self.data and self.data[k][:4]==raw[:4]: continue
                if k in ('lua','python') and (raw[0]&1 or raw[:4]==bytes(4)): continue
                if raw[:4]!=page.read()[:4]: continue
            self.data[k]=raw
            self.times[k]=time.perf_counter_ns()
            if self.recorder:
                self.recorder.append(k,self.times[k],raw)

    def __getitem__(self,key):
        return self.layouts[key].decode(self.data[key])

    def check(self,process):
        if process.poll()!=None: raise RuntimeError('AC exited during practice')

    def wait(self,process,timeout=90):
        deadline=time.monotonic()+timeout
        first_frame=None
        while time.monotonic()<deadline:
            if process is not None: process.check_startup()
            self.check(process)
            self.attach()
            if 'graphics' in self.data and 'static' in self.data and self['graphics']['status']==2:
                # The static map can be created before its first write.
                self.data['static']=self.pages['static'].read()
                # AC can publish LIVE while CSP is still building its controller
                # and rendering state. Wait for advancing in-game frames before
                # creating the Custom AI input mapping.
                if self['static']['track'] and 'lua' in self.data and 'python' in self.data:
                    lua=self['lua']
                    if lua['sampleComplete'] and not lua['sim.isInMainMenu'] and not lua['sim.isPaused']:
                        if first_frame is None:
                            first_frame=(time.monotonic(),lua['packet'])
                        elif time.monotonic()-first_frame[0]>=.5 and lua['packet']>first_frame[1]:
                            return
                    else: first_frame=None
            else: first_frame=None
            time.sleep(.05)
        raise RuntimeError('No live AC practice session')
