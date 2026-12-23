"""Build passive in-game exporters from this installation's SDK. Only staged during robot runs."""
import re
from interface import GAME
from channels import Layout, WHEELS

SDK = GAME/'extension/internal/lua-sdk/ac_apps/lib.lua'
LUA_NAME='ACRobot.Lua.v2'
PY_NAME='ACRobot.Python.v1'
MANIFEST="""[ABOUT]
NAME=Handling robot data
AUTHOR=Local
VERSION=1.0
DESCRIPTION=Offline vehicle telemetry on the flat test ground
[CORE]
LAZY=NONE
FLAGS=DISABLED_ONLINE
[WINDOW_0]
ID=status
NAME=Handling robot
FUNCTION_MAIN=windowMain
SIZE=220,60
"""

def lua_exporter():
    sdk=SDK.read_text(encoding='utf8')
    names, code = [], []
    def emit(name,expr):
        code.append('  out.v[%d] = num(%s)'%(len(names),expr))
        names.append(name)
    def fields(cls,root,label):
        block=sdk.split('---@class ac.'+cls+' :')[1].split('---@class')[0]
        for key,kind in re.findall(r'^---@field (\w+) ([^@\n]+)',block,re.M):
            kind=kind.strip()
            path, expr=label+'.'+key, root+'.'+key
            if key in ('wheels','wings','weatherConditions'): continue
            if kind.startswith('vec') or kind=='rgb':
                for axis in {'vec2':'xy','vec3':'xyz','rgb':'rgb'}[kind]:
                    emit(path+'.'+axis,expr+'.'+axis)
            elif kind=='mat4x4':
                for vec in ('side','up','look','position'):
                    for axis in 'xyz':
                        emit(path+'.'+vec+'.'+axis,expr+'.'+vec+'.'+axis)
            elif kind.startswith('{[0'):
                for i in range(kind.count('|')+1):
                    emit(path+'.'+str(i),expr+'[%d]'%i)
            elif key in ('gearRatios','scriptControllerInputs'):
                cap = 256 if key=='scriptControllerInputs' else 32
                emit(path+'.count','copyArray(%s,%d,%d)'%(expr,len(names)+1,cap))
                names.extend(path+'.'+str(j) for j in range(cap))
            elif kind.startswith('{[integer]') or kind.endswith('[]'):
                count={'scriptControllerInputs':256,'gearRatios':32}.get(key,16)
                first=1 if kind.endswith('[]') else 0
                emit(path+'.count','#'+expr)
                for j in range(count):
                    emit(path+'.'+str(j+first),'get(%s,%d,%d)'%(expr,j+first,first))
            else: emit(path,expr)
    fields('StateCar','c','car')
    emit('vehicle.wheelbase_m','wheelbase')
    emit('vehicle.steering_ratio','steeringRatio')
    for i,w in enumerate(WHEELS):
        fields('StateWheel','c.wheels[%d]'%i,w)
        for what in ('Suspension','Damper'):
            emit(w+'.extended'+what+'Travel','physics.getExtended%sTravel(0,%d)'%(what,i))
    fields('StateSim','s','sim')
    def weather(cls,root):
        block=re.search(r'---@class ac\.'+cls+r'\b(.*?)\n\s*\n',sdk,re.S)[1]
        for key,kind in re.findall(r'---@field (\w+) (\S+)',block):
            path=root+'.'+key
            if kind in ('ac.TemperatureParams','ac.TrackConditions','ac.WindParams'):
                weather(kind[3:],path)
            else:
                emit('sim.'+path,'s.'+path)
    weather('ConditionsSet','weatherConditions')
    code.append('  if p ~= nil then')
    fields('StateCarPhysics','p','physics')
    for i,w in enumerate(WHEELS):
        fields('StateWheelPhysics','p.wheels[%d]'%i,'physics.'+w)
    emit('wings.count','length(p.wings)')
    for i in range(32):
        code.append('  if length(p.wings) > %d then'%i)
        fields('StateWingPhysics','p.wings[%d]'%i,'wing.'+str(i))
        code.append('  end')
    code.append('  end')
    # Use separate functions to stay below LuaJIT's bytecode and constant limits.
    body='\n'.join(code)
    lua="""local out
local nan = 0/0
local function num(x)
  if x == true then return 1 end
  if x == false then return 0 end
  return tonumber(x) or nan
end
local function get(a,i,b)
  if i-b < #a then return a[i] end
  return nan
end
function script.windowMain() ui.text('Recording vehicle data') end
local function length(a)
  local ok,n=pcall(function() return #a end)
  if ok then return tonumber(n) or 0 end
  return 0
end
local function copyArray(a,offset,cap)
  local n=length(a)
  if cap==256 then n=256 end
  for j=0,math.min(n,cap)-1 do out.v[offset+j]=num(a[j]) end
  return n
end
local warned = false
local startupFrames = 0
local wheelbase, steeringRatio
local function carParameter(filename, section, key)
  local ok, value = pcall(function()
    return ac.INIConfig.carData(0, filename):get(section, key, 0)
  end)
  ac.log('Handling Lab vehicle ' .. key .. ' = ' .. tostring(value))
  if ok and value ~= 0 then return value end
  return nan
end
local function sample(s,c,p)
%s
end
function script.update(dt)
  local s = ac.getSim()
  if s.isOnlineRace or ac.getTrackID() ~= 'flat_test_ground' then return end
  if out == nil then
    wheelbase = carParameter('suspensions.ini', 'BASIC', 'WHEELBASE')
    steeringRatio = carParameter('car.ini', 'CONTROLS', 'STEER_RATIO')
    out = ac.writeMemoryMappedFile('%s', 'int seq; float v[%d];')
    for i=0,%d do out.v[i]=nan end
  end
  startupFrames = startupFrames + 1
  if s.isInMainMenu and startupFrames > 15 then ac.tryToStart(true) end
  out.seq = out.seq + 1
  local ok,err=pcall(sample,s,ac.getCar(0),ac.getCarPhysics(0))
  if not ok and not warned then ac.warn('Robot telemetry error: '..tostring(err)) warned=true end
  out.v[%d]=ok and 1 or 0
  out.seq = out.seq + 1
end
"""%(body,LUA_NAME,len(names)+1,len(names),len(names))
    names.append('sampleComplete')
    return Layout("packet:i "+' '.join(names)),lua

def python_exporter():
    src=(GAME/'apps/python/system/acsys.py').read_text()
    keys=re.search(r'class CS:([^=]+)=',src)[1].strip().split(',')
    args=[]
    for k in map(str.strip,keys):
        extra = 4 if k in ('TyreContactPoint','TyreContactNormal','TyreHeadingVector','TyreRightVector') else 3 if k=='Aero' else 0
        for i in range(extra or 1):
            arg='(0,acsys.CS.%s%s)'%(k,','+str(i) if extra else '')
            suffix=('.'+('CD','CL_Front','CL_Rear')[i] if extra==3 else '.'+WHEELS[i] if extra else '')
            args.append((k+suffix,arg))
    # Preserve scalar or vector arity. NaNs and count=-1 flag API failures.
    fields=' '.join(k+'.count:i '+' '.join(k+'.'+str(i) for i in range(4)) for k,_ in args)
    layout=Layout("packet:i "+fields)
    return layout, """import ac, acsys, struct, mmap
page=None
seq=0
missing=float('nan')
def acMain(version):
    global page, queries
    if ac.getTrackName(0)=='flat_test_ground':
        queries=[%s]
        page=mmap.mmap(-1,%d,'%s')
    return 'HandlingRobotData'
def acUpdate(dt):
    global seq
    if page is None: return
    data=[]
    for q in queries:
        try:
            v=ac.getCarState(*q)
            vals=list(v) if isinstance(v,(tuple,list)) else [v]
            data.extend([len(vals)]+[float(x) for x in vals[:4]]+[missing]*max(0,4-len(vals)))
        except Exception:
            data.extend([-1,missing,missing,missing,missing])
    seq+=2
    page[:4]=struct.pack('<i',seq-1)
    page[4:]=struct.pack('<'+'i4f'*len(queries),*data)
    page[:4]=struct.pack('<i',seq)
def acShutdown():
    if page is not None: page.close()
"""%(','.join(arg for _,arg in args),layout.size,PY_NAME)
