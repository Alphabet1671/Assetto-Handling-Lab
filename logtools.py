"""Offline exports and Python reader. The live controller has no scientific dependencies."""
from pathlib import Path
import json, re, struct, subprocess, sys, zipfile
from datetime import datetime
from recorder import raw_frames

FORMATS=('mf4','mat','ld')

def ld_writer():
    from importlib.util import module_from_spec, spec_from_file_location
    from setup_harness import check_ld_writer, LD_WRITER
    check_ld_writer()
    spec=spec_from_file_location('ldparser',LD_WRITER)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def export(path, fmt, hz=100):
    if fmt not in FORMATS: raise ValueError(fmt)
    path=Path(path).resolve()
    dest=path.with_suffix('.'+fmt)
    if dest.exists(): raise FileExistsError(dest)
    interpreter=Path(__file__).parent/'.mdf-env/Scripts/python.exe'
    if not interpreter.is_file(): raise RuntimeError('Run setup.cmd analysis first')
    subprocess.run([str(interpreter),str(Path(__file__).resolve()),str(path),fmt,str(hz)],check=True)
    return dest

def streams(path):
    """Yield (source, int64 acquisition ns, ordered name -> NumPy vector)."""
    import numpy as np
    if Path(path).suffix.lower()=='.mf4':
        from asammdf import MDF
        with MDF(path) as mdf:
            seen=set()
            for i,group in enumerate(mdf.groups):
                source=group.channel_group.acq_name
                if not source or source in seen or not source.isidentifier():
                    raise ValueError('Expected Handling Lab MDF acquisition groups')
                seen.add(source)
                fields={}
                signals=mdf.select([(None,i,j) for j in range(1,len(group.channels))],raw=True)
                if not signals: raise ValueError('Empty MDF acquisition group')
                for channel in signals:
                    prefix,_,name=channel.name.partition('.')
                    if prefix!=source or not name or name in fields:
                        raise ValueError('Expected unique Handling Lab MDF channels')
                    v=channel.samples
                    if v.dtype.kind=='S': v=np.char.decode(v,channel.encoding or 'utf-8')
                    fields[name]=v
                yield source,np.rint(signals[0].timestamps*1e9).astype('i8'),fields
        return
    with zipfile.ZipFile(path) as z:
        for source,spec in json.loads(z.read('schema.json'))['streams'].items():
            types=[('clock','<i8')]
            names=iter(spec['fields'])
            for count,code in re.findall(r'(\d*)([ifIBsx])',spec['format']):
                count=int(count or 1)
                if code=='x': types.append(('pad'+str(len(types)),'V'+str(count)))
                elif code=='s': types.append((next(names),'V'+str(count)))
                else:
                    dtype={'i':'<i4','I':'<u4','f':'<f4','B':'u1'}[code]
                    types.extend((next(names),dtype) for _ in range(count))
            a=np.frombuffer(raw_frames(z,source,spec),dtype=np.dtype(types))
            if len(a)!=spec['frames'] or next(names,None) is not None: raise ValueError(source)
            fields={}
            for name in spec['fields']:
                v=a[name]
                if v.dtype.kind=='V':
                    v=np.array([bytes(x).decode('utf-16-le',errors='replace').partition('\0')[0]
                                for x in v],dtype='U')
                fields[name]=v
            yield source,a['clock'],fields

def unit(name):
    token=name.split('.')[-1]
    if re.fullmatch(r'(lua|car)\.(FL|FR|RL|RR)\.(fx|fy|load)',name): return 'N'
    if token in ('mz','brakeTorque','driveTorque','drivetrainTorque','steerTorque'): return 'Nm'
    if token=='slipAngle' and name.startswith('lua.'): return 'deg'
    if '.accG.' in name or name.startswith('lua.car.acceleration.'): return 'g'
    if '.localAngularVelocity.' in name: return 'rad/s'
    if '.position.' in name or '.contactPoint.' in name: return 'm'
    return {'speedKmh':'km/h','speedMs':'m/s','rpm':'rpm','slipAngleDeg':'deg',
            'suspensionTravel':'m','steerLock':'deg','mass':'kg','cgHeight':'m','wheelbase_m':'m',
            'tyreRadius':'m','tyreLoadedRadius':'m','camberRad':'rad','airDensity':'kg/m3'}.get(token,'')

def mat(path):
    import numpy as np
    from scipy.io import savemat
    groups={}
    for src,t,fields in streams(path):
        names=[n for n,v in fields.items() if v.dtype.kind!='U']
        txt=[n for n in fields if n not in names]
        groups[src]=dict(elapsed_ns=t,names=np.array(names,object),
                         units=np.array([unit(src+'.'+n) for n in names],object),
                         data=np.column_stack([fields[n].astype('f8') for n in names]),
                         text_names=np.array(txt,object),
                         text=np.column_stack([fields[n] for n in txt]).astype(object) if txt else np.empty((len(t),0)))
    with path.with_suffix('.mat').open('xb') as out:
        savemat(out,groups,do_compression=True,oned_as='column')

def ld(path,hz):
    """Write float32 data on a uniform timebase with the external LD serializer."""
    import numpy as np
    from setup_harness import LD_REVISION
    if not 1<=hz<=1000: raise ValueError('Choose an integer frequency from 1 to 1000 Hz')
    dest=path.with_suffix('.ld')
    side=path.with_suffix('.ld.json')
    if dest.exists() or side.exists(): raise FileExistsError('LD or its channel map already exists')
    writer=ld_writer()
    data=list(streams(path))
    active=[t for src,t,_ in data if src!='static' and len(t)]
    if not active: raise ValueError('No dynamic samples')
    start=max(t[0] for t in active)
    end=min(t[-1] for t in active)
    if end<=start: raise ValueError('No common time window')
    grid=start+np.arange(int(end-start)*hz//10**9+1,dtype=np.int64)*10**9//hz
    mapping=dict(writer='gotzl/ldparser',revision=LD_REVISION,
                 start_ns=int(start),last_ns=int(grid[-1]),hz=hz,samples=len(grid),
                 method='previous observation, common time range, float32',channels={},omitted={})
    used=set()
    channels=[]
    for src,t,fields in data:
        if np.any(np.diff(t)<0): raise ValueError('Unordered clock in '+src)
        indices=np.searchsorted(t,grid,side='right')-1
        for field,v in fields.items():
            full=src+'.'+field
            if not len(v) or v.dtype.kind=='U' or not np.isfinite(v).any():
                mapping['omitted'][full]='text' if v.dtype.kind=='U' else 'no finite samples'
                continue
            name=full.encode('ascii','replace').decode()
            if len(name)>31 or name.lower() in used:
                name=name[:25]+'_%05d'%len(channels)
            if name.lower() in used: raise ValueError('LD name collision: '+full)
            used.add(name.lower())
            mapping['channels'][name]=full
            channels.append((name,unit(full),v,indices))
    # Let the writer own the file format. Stream the original float32 arrays
    # directly so that a large batch never needs a second full data matrix.
    header_size=struct.calcsize(writer.ldHead.fmt)
    record_size=struct.calcsize(writer.ldChan.fmt)
    count=len(channels)
    first=header_size+struct.calcsize(writer.ldEvent.fmt)
    offset=first+record_size*count
    if not count or count>53000 or offset+count*len(grid)*4>=2**32:
        raise ValueError('LD file exceeds format limits. Reduce --hz or shorten the run.')
    try: date=datetime.strptime(path.name[:15],'%Y%m%d_%H%M%S')
    except ValueError: date=datetime.fromtimestamp(path.stat().st_mtime)
    static=next((v for s,t,v in data if s=='static' and len(t)),{})
    vehicle=str(static.get('carModel',['Assetto Corsa'])[0]).encode('ascii','replace').decode()
    label=path.stem.encode('ascii','replace').decode()
    event=writer.ldEvent('Handling Lab','Offline practice',label,0,None)
    header=writer.ldHead(first,offset,header_size,event,'Robot',vehicle,'Flat Test Ground',
                         date,'Handling Lab - '+re.sub(r'^\d{8}_\d{6}_(?:\d+_)?','',label))
    with dest.open('xb') as out:
        header.write(out,count)
        for i,(name,u,_,_) in enumerate(channels):
            pos=out.tell()
            channel=writer.ldChan(None,pos,pos-record_size if i else 0,
                           pos+record_size if i+1<count else 0,offset+i*4*len(grid),
                           len(grid),np.float32,hz,0,1,1,0,name,'C%05d'%i,u)
            channel.write(out,i)
        if out.tell()!=offset: raise ValueError('Unexpected LD channel layout')
        for _,_,v,indices in channels:
            out.write(v[indices].astype('<f4').tobytes())
    with side.open('x',encoding='utf-8') as out: json.dump(mapping,out,indent=2)

if __name__=='__main__':
    path,fmt,hz=Path(sys.argv[1]),sys.argv[2],int(sys.argv[3])
    if fmt=='mat': mat(path)
    elif fmt=='ld': ld(path,hz)
    elif fmt=='mf4':
        from mdf_export import convert
        convert(path)
    else: raise ValueError(fmt)
