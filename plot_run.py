"""Example: plot native wheel values without resampling the Lua stream."""
from pathlib import Path
import argparse,csv
from logtools import streams

def plot(path):
    import matplotlib.pyplot as plt
    window=None
    trace=path.with_suffix('.csv')
    for source,t,d in streams(path):
        if source=='input' and trace.is_file():
            with trace.open(newline='') as fp:
                phases=[row.get('phase') for row in csv.DictReader(fp)]
            test=[i for i,phase in enumerate(phases) if phase=='test']
            if test and len(phases)==len(t):
                window=t[test[0]]*1e-9,t[test[-1]]*1e-9
        if source=='lua': break
    else: raise ValueError('No Lua wheel data')
    axes_info=[('fx','Fx (N)'),('fy','Fy (N)'),('load','Load (N)'),('mz','Mz (Nm)'),
               ('slipAngle','Slip angle (deg)'),('suspensionTravel','Suspension travel (m)')]
    fig,axes=plt.subplots(3,2,figsize=(12,8),sharex=True,layout='constrained')
    label=path.stem.split('_',3)[-1].replace('_',' ').capitalize()
    fig.suptitle('Handling Lab  /  '+label+('    ·    Shading marks the test interval' if window else ''),
                 fontsize=15,ha='left',x=.06)
    for ax,(key,label) in zip(axes.flat,axes_info):
        if window: ax.axvspan(*window,color='#e2eef2',zorder=-1)
        for wheel,color in zip(('FL','FR','RL','RR'),('#0069a3','#cd5410','#009578','#80348b')):
            ax.plot(t*1e-9,d[wheel+'.'+key],lw=1.15,label=wheel,color=color)
        ax.set_ylabel(label)
        ax.grid(alpha=.2)
        ax.spines[['top','right']].set_visible(False)
    axes[0,0].legend(ncols=4,frameon=False,fontsize=9)
    for ax in axes[-1]: ax.set_xlabel('Acquisition time (s)')
    return fig

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('file',type=Path)
    args.add_argument('--save',type=Path)
    a=args.parse_args()
    if a.save:
        import matplotlib
        matplotlib.use('Agg')
    fig=plot(a.file)
    if a.save:
        with a.save.open('xb') as out: fig.savefig(out,format='png',dpi=150)
    else:
        import matplotlib.pyplot as plt
        plt.show()
