"""Command line and batch front end. No desktop or keyboard input needed."""
import argparse,json
from dataclasses import replace
from pathlib import Path
from datetime import datetime
from session import ROOT
from run import presets
from recorder import export_csv
from simulation import Simulation
from channels import LAYOUTS
from bridges import lua_exporter,python_exporter
from ground import validate_mu
from logtools import export, FORMATS

def plan(entries,car='lotus_elise_sc',mu=None,minimal=True):
    if not isinstance(entries,list) or not entries: raise ValueError('Provide a nonempty JSON array of test objects')
    tests=presets()
    jobs=[]
    for job in entries:
        if not isinstance(job,dict) or job.get('preset') not in tests:
            raise ValueError('Missing or unknown test preset')
        opts=dict(job)
        name=opts.pop('preset')
        factor=opts.pop('mu',mu)
        if factor is not None: factor=validate_mu(factor)
        sim=Simulation(opts.pop('car',car),factor,minimal)
        if 'mode' in opts or 'lock_deg' in opts: raise ValueError('Select a preset and use measured steering lock')
        try: cfg=replace(tests[name],**opts)
        except TypeError as exc: raise ValueError(str(exc)) from exc
        jobs.append((sim,cfg))
    return jobs

def cli(argv):
    parser=argparse.ArgumentParser()
    actions=parser.add_subparsers(dest='cmd',required=True)
    auto=actions.add_parser('auto')
    auto.add_argument('preset',choices=list(presets()))
    for option,key in [('speed','speed_kmh'),('amplitude','amplitude_deg'),('frequency','hz'),('radius','radius_m'),
                       ('rate','rate_deg_s'),('duration','duration_s'),('pedal','pedal'),('decel','decel_mps2'),
                       ('direction','direction')]:
        auto.add_argument('--'+option,dest=key,type=float,default=argparse.SUPPRESS)
    batch=actions.add_parser('batch')
    batch.add_argument('matrix',type=Path)
    actions.add_parser('events')
    event=actions.add_parser('event')
    event.add_argument('name')
    event.add_argument('parameters',type=Path,nargs='?')
    csv=actions.add_parser('csv')
    csv.add_argument('file',type=Path)
    csv.add_argument('--initial-speed',type=float,default=0.,help='Entry speed in m/s')
    csv.add_argument('--interpolation',choices=['linear','hold'],default='linear')
    for p in (csv,event):
        p.add_argument('--check',action='store_true',help='Validate without launching')
        p.add_argument('--export',action='append',choices=FORMATS,default=[])
        p.add_argument('--hz',type=int,default=100,help='LD sample frequency only')
    for p in (auto,batch,event,csv):
        p.add_argument('--mu',type=float)
        p.add_argument('--car',default='lotus_elise_sc')
        p.add_argument('--visual',action='store_true',help='Keep textures, audio and UI')
        p.add_argument('--dashboard',action='store_true',help='Display the optional Handling Lab custom mode')
    data=actions.add_parser('export')
    data.add_argument('archive',type=Path)
    data.add_argument('source',choices=[*LAYOUTS,'lua','python',*FORMATS])
    data.add_argument('--hz',type=int,default=100,help='LD sample frequency only')
    actions.add_parser('channels')
    args=vars(parser.parse_args(argv))
    cmd=args.pop('cmd')
    if cmd=='events':
        from programs import PARAMETERS,UNAVAILABLE
        for name,keys in PARAMETERS.items():
            print(name,UNAVAILABLE.get(name,' '.join(keys)))
        return
    if cmd=='channels':
        for name,layout in {**LAYOUTS,'lua':lua_exporter()[0],'python':python_exporter()[0]}.items():
            print(name,len(layout.fields),'columns',layout.size,'bytes')
        return
    if cmd=='export':
        if args['source'] in FORMATS:
            print(export(args['archive'],args['source'],args['hz']))
        elif args['archive'].suffix.lower()=='.mf4':
            parser.error('For source CSV, use the original .acbin archive')
        else: print(export_csv(args['archive'],args['source']))
        return
    car,mu,visual=args.pop('car'),args.pop('mu'),args.pop('visual')
    dashboard=args.pop('dashboard')
    if cmd in ('event','csv'):
        from programs import event as plan_event,csv_program
        if cmd=='event':
            file=args['parameters']
            opts=json.loads(file.read_text(encoding='utf-8-sig')) if file else {}
            program=plan_event(args['name'],**opts)
        else:
            program=csv_program(args['file'],initial_speed=args['initial_speed'],interpolation=args['interpolation'])
        if args['check']:
            print(program.mode,program.duration_s,'s',program.params)
            return
        if program.split_mu and mu is not None: parser.error('Use split_mu alone for split braking')
        path,result=program.run(Simulation(car,mu,not visual,dashboard),exports=args['export'],hz=args['hz'])
        print(path,result['outcome'])
        return
    if cmd=='auto' and args.get('decel_mps2',0)>0: args.setdefault('pedal',0)
    entries=json.loads(args['matrix'].read_text(encoding='utf-8-sig')) if cmd=='batch' else [args]
    jobs=plan(entries,car,mu,not visual)
    index=ROOT/'runs'/('matrix_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
    results=[]
    for job,(sim,cfg) in zip(entries,jobs):
        sim.dashboard=dashboard
        retries=0
        try:
            path,result=sim.run(cfg)
        except RuntimeError as exc:
            if cmd!='batch' or str(exc) not in ('CSP packet reset or gap over 100 ms','Stale telemetry source'):
                raise
            print('Timing failure recorded. Retrying once in a new practice.',flush=True)
            retries=1
            path,result=sim.run(cfg)
        if cmd=='batch':
            results.append(dict(preset=job['preset'],summary=path.name,retries=retries,
                                car=sim.car,**{k:result[k] for k in ('outcome','surface_mu','entry_kmh',
                                'peak_abs_ay_g','max_gap_ms','wheel_surface_factors','test_packets_missed')}))
            index.write_text(json.dumps(dict(planned=len(jobs),completed=len(results),results=results),indent=2))
        print(path,'Peak |ay|',round(result['peak_abs_ay_g'],4),'g',flush=True)
    if cmd=='batch': print('Matrix results',index,flush=True)
