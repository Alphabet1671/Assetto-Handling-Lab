"""Lossless observed source frames. No serialization or filesystem IO on the control path."""
import csv,json,struct,time,zipfile
from pathlib import Path

class Recorder:
    def __init__(self,telemetry):
        self.layouts=telemetry.layouts
        self.start=time.perf_counter_ns()
        self.frames={k:bytearray() for k in self.layouts}
        self.latest={}
        self.skips={k:0 for k in self.layouts}

    def append(self,key,stamp,data):
        buf=self.frames[key]
        if key not in ('input','static'):
            packet=struct.unpack_from('<I',data)[0]
            # CSP 0.3.1 increments graphics twice for each public/Lua frame.
            step=2 if key in ('lua','python','graphics') else 1
            if key in self.latest:
                if packet==self.latest[key]: return
                self.skips[key]+=max(0,(packet-self.latest[key])//step-1)
            self.latest[key]=packet
        elif key=='static' and buf: return
        buf.extend(struct.pack('<q',stamp-self.start))
        buf.extend(data)

    def save(self,path):
        stats={}
        with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
            for key,layout in self.layouts.items():
                buf=self.frames[key]
                assert len(buf)%(8+layout.size)==0
                stats[key]=dict(frames=len(buf)//(8+layout.size),missed=self.skips[key],
                                fields=layout.fields,format=layout.wire.format,storage='byte_planes')
                # Put like bytes together for compression. Preserve padding, NaNs and exact clocks.
                stride=8+layout.size
                z.writestr(key+'.bin',b''.join(buf[j::stride] for j in range(stride)))
            z.writestr('schema.json',json.dumps(dict(version=2,clock='perf_counter_ns relative to capture start',
                        records='int64 little-endian timestamp then struct format, transposed by byte offset across frames',streams=stats),indent=1))
        return {k:dict(frames=v['frames'],missed=v['missed'],columns=len(v['fields'])) for k,v in stats.items()}

def raw_frames(z,source,spec):
    data=z.read(source+'.bin')
    n=spec['frames']
    width=8+struct.calcsize(spec['format'])
    if len(data)!=width*n: raise ValueError('Invalid stream size: '+source)
    if spec.get('storage','rows')=='rows': return data
    if spec['storage']!='byte_planes': raise ValueError('Unknown recording layout')
    rows=bytearray(len(data))
    if n:
        for j in range(width): rows[j::width]=data[j*n:(j+1)*n]
    return rows

def read_frames(path,source):
    with zipfile.ZipFile(path) as z:
        spec=json.loads(z.read('schema.json'))['streams'][source]
        wire=struct.Struct('<q'+spec['format'][1:])
        for row in wire.iter_unpack(raw_frames(z,source,spec)):
            yield row[0],dict(zip(spec['fields'],(x.decode('utf-16-le',errors='replace').partition('\0')[0]
                if isinstance(x,bytes) else x for x in row[1:])))

def export_csv(path,source):
    dest=Path(path).with_suffix('.'+source+'.csv')
    with dest.open('x',newline='',encoding='utf-8') as fp:
        writer=csv.writer(fp)
        for i,(stamp,values) in enumerate(read_frames(path,source)):
            if not i: writer.writerow(['elapsed_ns',*values])
            writer.writerow([stamp,*values.values()])
    return dest
