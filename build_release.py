"""Create deterministic release ZIPs from explicit public files, never the working tree."""
from pathlib import Path
import hashlib, json, tempfile, zipfile
from setup_harness import ROOT,VERSION,TRACK,TRACK_FILES,MODE_FILES,SUBDIRS,ASSETS

PUBLIC="""
AGENTS.md README.md INSTALL.md RELEASING.md NOTICE.md LICENSE .gitignore
OBJECTIVE.md .agents/skills/objective-handling/SKILL.md test_objective.py
objective/__init__.py objective/__main__.py objective/plan.py objective/archive.py
objective/live.py objective/pad.py objective/analysis.py objective/report.py objective/workflow.py
setup.cmd robot.cmd find-python.cmd setup_harness.py locations.py build_release.py
cm_config.py cm_maneuvers.py cm_worker.py cm_hook.py cm_start.cmd CM_MODE.md test_cm_mode.py
bridges.py build_ground.py channels.py controls.py experiments.py ground.py interface.py
mdf_export.py recorder.py robot.py run.py session.py simulation.py staging.py telemetry.py
presets.json handling_matrix.json test_csp.py test_ground.py test_robot.py test_distribution.py
programs.py logtools.py plot_run.py plot_run.m PROGRAMS.md event_parameters.json
API_REFERENCE.md api_examples.json example_path.txt test_api_docs.py
example_inputs.csv example_sine.json example_braking.json example_release.json example_split.json
test_programs.py test_exports.py studio.py studio_model.py test_studio.py STUDIO.md
build_native.py native/HandlingLab.xaml native/HandlingLab.xaml.cs
""".split()
PUBLIC.append('Handling Lab.cmd')
PREFIX='Handling-Lab-'+VERSION

def assets(base):
    return {file:(base/file).read_bytes() for file in TRACK_FILES}

def source_files():
    return {name:(ROOT/name).read_bytes() for name in PUBLIC + ['cm-mode/Handling Lab.cmpreset']}

def contents(track):
    mode={n:(ROOT/'cm-mode'/n).read_bytes() for n in MODE_FILES}
    win=source_files()
    win.update({'cm-mode/'+n:v for n,v in mode.items()})
    win.update({'assets/'+TRACK+'/'+n:v for n,v in track.items()})
    notices={n:win[n] for n in ('LICENSE','NOTICE.md')}
    def addon(kind,files):
        return {(SUBDIRS[kind]/n).as_posix():v for n,v in (files|notices).items()}
    return {'windows':{PREFIX+'/'+n:v for n,v in win.items()},
            'track':addon('track',track),'mode':addon('mode',mode)}

def write_zip(path, files):
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.external_attr=0o100644<<16
            if name.endswith('.cmd'): data=data.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None or sorted(z.namelist())!=sorted(files):
            raise ValueError('Archive verification failed: '+str(path))
        for item in z.namelist():
            if item.endswith(('.py','.cmd','.md','.ini','.json','.txt','.lua','.cmpreset','.m','.csv','.xaml','.cs')):
                text=z.read(item).decode('utf-8-sig').lower()
                if any(marker in text for marker in (str(Path.home()).lower(), 'c:'+chr(92)+'users'+chr(92))):
                    raise ValueError('Machine-local path in '+item)

def build(rebuild=False):
    out=ROOT/'dist'
    out.mkdir(exist_ok=True)
    if rebuild:
        from build_ground import build as generate
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/TRACK
            generate(base,1.)
            track=assets(base)
    else:
        track=assets(ASSETS)
    if b'FRICTION=1.000000' not in track['data/surfaces.ini'] or b'extended-' in track['data/surfaces.ini']:
        raise ValueError('Use --rebuild-track to refresh the stock 1.0 track payload')
    hashes=[]
    for label,files in contents(track).items():
        path=out/(PREFIX+'-'+label+'.zip')
        write_zip(path,files)
        hashes.append(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name)
        print(path,len(files),'files',path.stat().st_size,'bytes')
    (out/'SHA256SUMS.txt').write_bytes(('\n'.join(hashes)+'\n').encode())

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rebuild-track',action='store_true',help='Use Pillow to regenerate the ground in a clean temporary directory')
    build(parser.parse_args().rebuild_track)
