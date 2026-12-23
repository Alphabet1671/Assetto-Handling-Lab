"""MDF 4.10 export with one acquisition group per source."""
from logtools import export, streams, unit

def export_mf4(path):
    return export(path,'mf4')

def convert(path):
    import numpy as np
    from asammdf import MDF,Signal
    with MDF(version='4.10') as mdf:
        for key,clock,fields in streams(path):
            if not len(clock): continue
            t=clock.astype(np.float64)*1e-9
            signals=[]
            for field,values in fields.items():
                opts={}
                if values.dtype.kind=='U':
                    values=np.array([x.encode() for x in values],dtype='S')
                    opts['encoding']='utf-8'
                name=key+'.'+field
                signals.append(Signal(samples=values.copy(),timestamps=t,name=name,unit=unit(name),**opts))
            mdf.append(signals,common_timebase=True,acq_name=key)
        target=path.with_suffix('.mf4')
        if target.exists(): raise FileExistsError(target)
        mdf.save(target,overwrite=False,compression=2)
