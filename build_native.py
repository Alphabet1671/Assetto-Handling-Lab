"""Build a separate, unpacked Content Manager with a native Handling Lab page."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from locations import ROOT, GAME

REVISION = 'e5e5c94b8dee7511def0b670bfd5dbb233831c11'
UPSTREAM = 'https://github.com/gro-ove/actools.git'
TREE = ROOT/'build/cm-code'
OUTPUT = TREE/'AcManager/bin/x86/Release'
EXE = OUTPUT/'Content Manager.exe'
NATIVE = ROOT/'native'

def msbuild():
    path = shutil.which('MSBuild.exe')
    if path:
        return path
    vswhere = Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    if vswhere.exists():
        path = subprocess.check_output([vswhere,'-latest','-products','*','-requires','Microsoft.Component.MSBuild',
                                       '-find',r'MSBuild\**\Bin\MSBuild.exe'],text=True).strip()
        if path:
            return path.splitlines()[0]
    raise RuntimeError('Install Visual Studio MSBuild with .NET desktop development and .NET Framework 4.7.2 targeting pack')

def checkout():
    if not TREE.exists():
        TREE.parent.mkdir(exist_ok=True)
        TREE.mkdir()
        for args in (['init'],['fetch','--depth=1',UPSTREAM,REVISION],['checkout','--detach','FETCH_HEAD']):
            subprocess.run(['git',*args],cwd=TREE,check=True)
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=TREE,text=True).strip()!=REVISION:
        raise RuntimeError('Unexpected Content Manager checkout. Keep a separate build/cm-code for this version.')
    if not (TREE/'packages').exists():
        with zipfile.ZipFile(TREE/'packages.zip') as packages:
            packages.extractall(TREE)

def patch(rel, before, after):
    f = TREE/'AcManager'/rel
    s = f.read_text(encoding='utf-8-sig')
    if after in s:
        return
    if s.count(before)!=1:
        raise RuntimeError('Unexpected upstream source in '+rel+' for '+before)
    f.write_text(s.replace(before,after),encoding='utf-8-sig')

def integrate():
    # The stock updater would replace this source build with a different product.
    updater = TREE/'AcManager.Tools/Miscellaneous/AppUpdater.cs'
    text = updater.read_text(encoding='utf-8-sig')
    if 'IsHandlingLabBuild' not in text:
        if text.count('if (!MainExecutingFile.IsPacked)')!=2:
            raise RuntimeError('Review the upstream app updater before building.')
        text = text.replace('private AppUpdater() : base(BuildInformation.AppVersion) { }',
                            'private static bool IsHandlingLabBuild => true;\n        private AppUpdater() : base(BuildInformation.AppVersion) { }')
        text = text.replace('if (!MainExecutingFile.IsPacked)', 'if (IsHandlingLabBuild || !MainExecutingFile.IsPacked)')
        updater.write_text(text,encoding='utf-8-sig')
    # This build must never register itself as the retail instance or consume its commands.
    patch('Properties/AssemblyInfo.cs','ab00175b-c2d3-49bb-9f90-2ddb27d1bac5','7306ac6d-87e5-4be7-98ee-b7c759925dfa')
    patch('EntryPoint.AssembliesResolved.cs','__cm_cuymbo6r','__cm_handling_lab_v1')
    patch('EntryPoint.cs','"AcTools Content Manager");','"AcTools Handling Lab");')
    patch('EntryPoint.cs','"AcTools Content Manager",\n                    "Temporary"', '"AcTools Handling Lab",\n                    "Temporary"')
    patch('App.xaml.cs','FatalErrorHandler.FatalError += OnFatalError;',r'''if (!ValuesStorage.Contains("_ac_root")) {
                    var stock = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                            "AcTools Content Manager", "Values.data");
                    if (File.Exists(stock)) {
                        using (var original = new Storage(stock)) {
                            foreach (var key in new[] { "_ac_root", "_wizardVersion", "SteamId", "__QuickDrive_Main" }) {
                                if (original.Contains(key)) ValuesStorage.Set(key, original.Get<string>(key));
                            }
                        }
                    }
                }
                FatalErrorHandler.FatalError += OnFatalError;''')
    patch('Pages/Windows/MainWindow.xaml.cs','private static Uri _navigateOnOpen;',
          'private static Uri _navigateOnOpen = new Uri("/Pages/Drive/HandlingLab.xaml", UriKind.Relative);')
    quick = '<mui:Link DisplayName="{x:Static g:AppStrings.Main_QuickDrive}" Source="/Pages/Drive/QuickDrive.xaml" />'
    patch('Pages/Windows/MainWindow.xaml',quick,quick+'\n        <mui:Link DisplayName="Handling Lab" Source="/Pages/Drive/HandlingLab.xaml" />')
    patch('Pages/Drive/QuickDrive.xaml.cs','private static WeakReference<QuickDrive> _current;',
          '''private static WeakReference<QuickDrive> _current;
        internal static string LabCar {
            get {
                QuickDrive page;
                return _current != null && _current.TryGetTarget(out page) ? page.Model?.SelectedCar?.Id : null;
            }
        }''')
    patch('AcManager.csproj',r'<Page Include="Pages\Drive\QuickDrive.xaml">',r'''<Compile Include="Pages\Drive\HandlingLab.xaml.cs">
      <DependentUpon>HandlingLab.xaml</DependentUpon>
    </Compile>
    <Page Include="Pages\Drive\HandlingLab.xaml">
      <Generator>MSBuild:Compile</Generator>
      <SubType>Designer</SubType>
    </Page>
    <Page Include="Pages\Drive\QuickDrive.xaml">''')
    for filename in ('HandlingLab.xaml','HandlingLab.xaml.cs'):
        shutil.copyfile(NATIVE/filename,TREE/'AcManager/Pages/Drive'/filename)

def build():
    tool = msbuild()
    checkout()
    integrate()
    subprocess.run([tool,'AcManager/AcManager.csproj','/m:4','/nr:false','/p:Configuration=Release',
                    '/p:Platform=x86','/p:TargetFrameworkVersion=v4.7.2','/v:q','/clp:ErrorsOnly','/nologo'],
                   cwd=TREE,check=True)
    if not EXE.is_file():
        raise RuntimeError('Content Manager build missing')
    # Local paths stay in ignored build output, never the distributed source.
    (OUTPUT/'HandlingLab.paths').write_text('\n'.join([str(ROOT),sys.executable,str(GAME)]),encoding='utf-8')
    print('Native Handling Lab ready:',EXE)

if __name__=='__main__':
    if '--open' not in sys.argv or not EXE.is_file() or not (OUTPUT/'HandlingLab.paths').exists():
        build()
    if '--open' in sys.argv:
        subprocess.Popen([str(EXE)],cwd=OUTPUT)
