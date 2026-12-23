// Handling Lab native CM page. All communication with the robot uses redirected process pipes.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using AcManager.Tools.SemiGui;
using AcManager.Tools.Managers;
using AcManager.Pages.Dialogs;
using AcTools.DataFile;
using AcTools.Processes;
using FirstFloor.ModernUI.Helpers;

namespace AcManager.Pages.Drive {
    internal sealed class LabBridge {
        internal static readonly LabBridge Instance = new LabBridge();
        private readonly Dictionary<int, TaskCompletionSource<JToken>> pending = new Dictionary<int, TaskCompletionSource<JToken>>();
        private Process worker;
        private int serial;
        private bool launching;
        internal string Root, GameRoot;
        private readonly Dispatcher dispatcher = Application.Current.Dispatcher;
        private void Start() {
            var paths = File.ReadAllLines(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "HandlingLab.paths"));
            Root = paths[0];
            GameRoot = paths[2];
            if (!String.Equals(Path.GetFullPath(GameRoot).TrimEnd('\\'), Path.GetFullPath(AcRootDirectory.Instance.Value).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
                throw new Exception("The robot and Content Manager must use the same Assetto Corsa directory.");
            var p = new Process { StartInfo = new ProcessStartInfo(paths[1], "-S -B -X utf8 studio.py --pipe") {
                WorkingDirectory = Root, CreateNoWindow = true, UseShellExecute = false,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            }};
            p.StartInfo.EnvironmentVariables["AC_CONTENT_MANAGER"] = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Content Manager.exe");
            p.OutputDataReceived += (sender,e) => dispatcher.BeginInvoke(new Action(() => {
                if (p != worker) return;
                if (e.Data == null) {
                    worker = null;
                    foreach (var task in pending.Values.ToArray()) task.TrySetException(new Exception("Driving robot exited. Reopen Handling Lab."));
                    pending.Clear();
                    return;
                }
                try {
                    var msg = JObject.Parse(e.Data);
                    if ((bool?)msg["practice"] == true) { StartPractice(); return; }
                    var key = (int)msg["seq"];
                    TaskCompletionSource<JToken> waiting;
                    if (!pending.TryGetValue(key,out waiting)) return;
                    pending.Remove(key);
                    if (msg["error"] != null) waiting.TrySetException(new Exception((string)msg["error"]));
                    else waiting.TrySetResult(msg["value"]);
                } catch(Exception ex) { Logging.Warning(ex); }
            }));
            p.ErrorDataReceived += (sender,e) => { if (!String.IsNullOrEmpty(e.Data)) Logging.Write("Handling Lab | " + e.Data); };
            p.Start();
            worker = p;
            p.BeginErrorReadLine();
            p.BeginOutputReadLine();
            Application.Current.Exit += (sender,e) => { try { p.StandardInput.Close(); } catch { } };
        }
        private async void StartPractice() {
            var previous = GameDialog.OptionSkipAllResults;
            if (launching || GameWrapper.IsInGame) { Fail("Another CM session is running."); return; }
            launching = true;
            try {
                var ini = IniFile.Parse(File.ReadAllText(Path.Combine(Root,"session-backup","race.applied")));
                if (ini["RACE"].GetNonEmpty("TRACK")!="flat_test_ground" || ini["REMOTE"].GetBool("ACTIVE",true)
                        || ini["RACE"].GetInt("CARS",0)!=1 || ini["SESSION_0"].GetInt("TYPE",0)!=1)
                    throw new Exception("Expected single-car offline practice on Flat Test Ground.");
                GameDialog.OptionSkipAllResults = true;
                await GameWrapper.StartAsync(new Game.StartProperties { PreparedConfig = ini });
                // Early return covers a cancelled launch before acs.exe exists.
                Fail("Content Manager returned before the simulator was detected.");
            } catch(Exception ex) { Fail(ex.Message); }
            finally { GameDialog.OptionSkipAllResults = previous; launching = false; }
        }
        private void Fail(string message) {
            if (worker!=null && !worker.HasExited) Write(0,"launch_failed",new { message });
        }
        private void Write(int seq,string op,object body) {
            var line = JsonConvert.SerializeObject(new { seq, op, body },new JsonSerializerSettings { StringEscapeHandling=StringEscapeHandling.EscapeNonAscii });
            worker.StandardInput.WriteLine(line);
            worker.StandardInput.Flush();
        }
        internal Task<JToken> Call(string op,object body=null) {
            if (worker==null) Start();
            var key = ++serial;
            var task = new TaskCompletionSource<JToken>();
            pending.Add(key,task);
            try { Write(key,op,body??new {}); }
            catch { pending.Remove(key); throw; }
            return task.Task;
        }
    }

    public partial class HandlingLab : UserControl {
        private readonly LabBridge bridge = LabBridge.Instance;
        private readonly DispatcherTimer poll = new DispatcherTimer { Interval=TimeSpan.FromMilliseconds(500) };
        private readonly List<Action> readFields = new List<Action>();
        private readonly List<KeyValuePair<string,string>> choices = new List<KeyValuePair<string,string>>();
        private readonly Dictionary<string,string> units = new Dictionary<string,string>();
        private readonly Dictionary<string,string> carNames = new Dictionary<string,string>();
        private readonly Dictionary<string,CheckBox> auto = new Dictionary<string,CheckBox>(), manual = new Dictionary<string,CheckBox>();
        private readonly TextBox autoHz = new TextBox { Width=62, Text="100" }, manualHz = new TextBox { Width=62, Text="100" };
        private JObject data, draft;
        private JArray queue = new JArray(), runs = new JArray();
        private bool syncing, busy, polling, initialized;
        private int editing = -1;
        private string SavedQueue => Path.Combine(bridge.Root,"queue.local.json");
        private static string Label(string name) {
            if (name=="csv") return "CSV input replay";
            if (name=="3d_road") return "3D road · flat XY";
            if (name=="vtd_adams") return "VTD input tables";
            if (name=="braking_split_mue") return "Split-μ braking";
            string s=name.Replace("preset.","Preset · ").Replace("crc_","Constant radius ").Replace("_dyn"," · dynamic")
                .Replace("_clu"," with clutch").Replace("_eng"," engine braking").Replace("iso_","ISO ")
                .Replace("_pid"," PID").Replace("lat_accel","lateral acceleration").Replace("lat_acc","lateral acceleration")
                .Replace("_"," ");
            return Char.ToUpperInvariant(s[0])+s.Substring(1);
        }
        private static string Num(JToken v) => v==null||v.Type==JTokenType.Null?"":v.ToString(Formatting.None);
        private static double Number(string text,string name) {
            double n;
            if (!Double.TryParse(text.Trim().Replace(',','.'),NumberStyles.Float,CultureInfo.InvariantCulture,out n) || Double.IsNaN(n) || Double.IsInfinity(n))
                throw new Exception("Enter a number for "+name);
            return n;
        }
        private static void Safe(Action action) {
            try { action(); } catch(Exception ex) { MessageBox.Show(ex.Message,"Handling Lab"); }
        }
        private async Task Try(Func<Task> action) {
            try { await action(); } catch(Exception ex) { Info(ex.Message); }
        }
        private void Info(string text) { Status.Text=text; Status.ToolTip=text; }
        private void Unit(string label,string keys) { foreach(var k in keys.Split(' ')) units[k]=label; }
        public HandlingLab() {
            InitializeComponent();
            Unit("m/s","initial_speed final_speed minimum_speed allowed_error1");
            Unit("m/s²","lat_acc lat_accel lat_acc_end lat_accel_end acceleration acceleration_target brake_decel deceleration accel_rate allow_error allowed_error2 accel_mps2 decel_mps2");
            Unit("rad","initial_steer final_steer steer_value maximum_steer amplitude rollangle");
            Unit("rad/s","ramp"); Unit("Hz","hz end_hz initial_frequency maximum_frequency"); Unit("Hz/s","frequency_rate");
            Unit("m","turn_radius entry_distance distance distance_error lateral_path_offset radius_m wheelbase_m");
            Unit("km/h","speed_kmh speed_tol_kmh max_kmh stop_kmh"); Unit("°","amplitude_deg"); Unit("°/s","rate_deg_s");
            Unit("s","start_time end_time abort_time step_size duration cycle_length transition_time1 transition_time2 transition_time3 settle_time brake_start step_duration throttle_delay throttle_duration throttle_start_time brake_duration clutch_duration clutch_delay filter_time duration_s rise_s settle_s timeout_s");
            Unit("g","max_g"); Unit("kg·m²","column_inertia"); Unit("N·m·s/rad","column_damping"); Unit("1/s","throttle_ramp");
            SetupTab.IsChecked=true;
            poll.Tick+=Tick;
        }
        private async void PageLoaded(object sender,RoutedEventArgs e) {
            await Try(async()=>{
                if(!initialized) {
                    data=(JObject)await bridge.Call("bootstrap");
                    foreach(var p in ((JObject)data["cars"]).Properties()) carNames.Add(p.Name,(string)p.Value);
                    Cars.ItemsSource=carNames;
                    Cars.SelectedValue=carNames.ContainsKey("lotus_elise_sc")?"lotus_elise_sc":carNames.Keys.First();
                    Grip.Text=Num(data["mu"]);
                    Dashboard.IsEnabled=(bool)data["mode"];
                    MakeFormats(AutoFormats,auto,autoHz);
                    MakeFormats(ManualFormats,manual,manualHz);
                    manual["ld"].IsChecked=true;
                    foreach(var p in ((JObject)data["catalog"]).Properties()) choices.Add(new KeyValuePair<string,string>(p.Name,Label(p.Name)));
                    Events.ItemsSource=choices.OrderBy(x=>x.Value).ToArray();
                    Events.SelectedValue="sine_steer";
                    initialized=true;
                    Pages.IsEnabled=true;
                    Info("Ready  ·  "+choices.Count+" maneuvers and presets  ·  "+carNames.Count+" cars  ·  F9 aborts practice");
                    if(File.Exists(SavedQueue)) await LoadQueue(SavedQueue);
                }
            });
            if(initialized && IsLoaded) poll.Start();
        }
        private void PageUnloaded(object sender,RoutedEventArgs e) { poll.Stop(); }
        private async void SwitchTab(object sender,RoutedEventArgs e) {
            var page=(string)((RadioButton)sender).Tag;
            Setup.Visibility=page=="0"?Visibility.Visible:Visibility.Collapsed;
            Batch.Visibility=page=="1"?Visibility.Visible:Visibility.Collapsed;
            History.Visibility=page=="2"?Visibility.Visible:Visibility.Collapsed;
            if(page=="2" && initialized) await Try(Refresh);
        }
        private void FilterNames(object sender,TextChangedEventArgs e) {
            if(Events==null)return;
            var old=Events.SelectedValue;
            syncing=true;
            Events.ItemsSource=choices.Where(x=>(x.Key+" "+x.Value).IndexOf(Filter.Text,StringComparison.OrdinalIgnoreCase)>=0).OrderBy(x=>x.Value).ToArray();
            Events.SelectedValue=old;
            if(Events.SelectedIndex<0 && Events.Items.Count>0)Events.SelectedIndex=0;
            syncing=false;
            if(Events.SelectedValue!=null && draft!=null && (string)Events.SelectedValue!=(string)draft["id"])SetDraft((string)Events.SelectedValue);
        }
        private void VehicleChanged(object sender,SelectionChangedEventArgs e) {
            Preview.Source=null;
            if(Cars.SelectedValue==null)return;
            try {
                var dir=Path.Combine(bridge.GameRoot,"content","cars",(string)Cars.SelectedValue,"skins");
                var pic=Directory.EnumerateDirectories(dir).Select(x=>Path.Combine(x,"preview.jpg")).FirstOrDefault(File.Exists);
                if(pic!=null) {
                    var image=new BitmapImage();
                    image.BeginInit(); image.DecodePixelWidth=440; image.CacheOption=BitmapCacheOption.OnLoad;
                    image.UriSource=new Uri(pic); image.EndInit(); Preview.Source=image;
                }
            } catch(Exception ex) { Logging.Warning(ex); }
        }
        private void UseCar(object sender,RoutedEventArgs e) {
            Safe(()=>{
                var car=QuickDrive.LabCar??(string)JObject.Parse(ValuesStorage.Get("__QuickDrive_Main","{}"))["CarId"];
                if(car!=null && carNames.ContainsKey(car)) Cars.SelectedValue=car;
                else Info("Choose a car on Quick Drive first.");
            });
        }
        private void MakeFormats(StackPanel holder,Dictionary<string,CheckBox> map,TextBox hz) {
            var boxes=new WrapPanel();
            holder.Children.Add(boxes);
            Action<string,string> add=(k,title)=>{
                var b=new CheckBox { Content=title, Margin=new Thickness(0,4,14,4) };
                map.Add(k,b); boxes.Children.Add(b);
            };
            add("ld","MoTeC LD"); add("mat","MATLAB MAT"); add("mf4","ASAM MDF4");
            boxes.Children.Add(new TextBlock {Text="LD Hz  ",VerticalAlignment=VerticalAlignment.Center}); boxes.Children.Add(hz);
            boxes=new WrapPanel();
            holder.Children.Add(new Expander { Header="CSV by stream", Foreground=Foreground,Content=boxes,Margin=new Thickness(0,5,0,6) });
            foreach(var k in data["streams"].Values<string>()) add("csv."+k,Label(k));
            if(!(bool)data["analysis"]) holder.Children.Add(new TextBlock {Text="Run setup.cmd analysis for MAT, LD and MDF4."});
        }
        private static JArray Formats(Dictionary<string,CheckBox> map) => new JArray(map.Where(x=>x.Value.IsChecked==true).Select(x=>x.Key));
        private static int Rate(TextBox box) {
            int hz;
            if(!Int32.TryParse(box.Text,out hz)||hz<1||hz>1000)throw new Exception("LD rate must be 1–1000 Hz.");
            return hz;
        }
        private void EventChanged(object sender,SelectionChangedEventArgs e) {
            if(syncing||Events.SelectedValue==null)return;
            SetDraft((string)Events.SelectedValue);
        }
        private void SetDraft(string id) {
            draft=(JObject)data["catalog"][id].DeepClone();
            draft["id"]=id;
            Render();
        }
        private void ResetClick(object sender,RoutedEventArgs e) { editing=-1; SetDraft((string)draft["id"]); }
        private void Render() {
            var id=(string)draft["id"];
            Title.Text=Label(id);
            Hint.Text=id.StartsWith("cornering_steer_release")?"Virtual steering column approximation. Calibrate damping and inertia.":
                id=="3d_road"?"XY path in metres. FILE requires a second table of time and speed in m/s.":
                id=="csv"?"Start at time_s=0. Edit the sample or load a CSV. Input data is embedded in the batch.":
                id=="iso_lane_change"?"Optional XY table. Leave blank for the nominal double lane change.":
                id=="embankment"?"Flat-ground steering replay with roll cutoff.":
                id=="braking_split_mue"?"Temporary left and right grip. Check the wheel surface channels after the test.":
                id.StartsWith("preset.")?"Handling Lab preset  ·  "+id.Substring(7):"Robot event  ·  "+id;
            Add.Content=editing<0?"Add to batch":"Update test "+(editing+1);
            GripBox.Visibility=id=="braking_split_mue"?Visibility.Collapsed:Visibility.Visible;
            readFields.Clear(); Fields.Children.Clear(); Robot.Children.Clear(); PlotBox.Visibility=Visibility.Collapsed; PlotLabel.Text="";
            var groups=new[]{"Entry and timing","Maneuver inputs","Control methods"};
            var panels=groups.Select(x=>new WrapPanel()).ToArray();
            var common=" initial_speed gear start_time end_time abort_time step_size speed_kmh direction duration_s turn_radius turn_direction ";
            foreach(var p in ((JObject)draft["params"]).Properties()) {
                if(id.StartsWith("preset.")&&!PresetField(id,p.Name))continue;
                var index=common.Contains(" "+p.Name+" ")?0:data["options"][p.Name]!=null?2:1;
                Field(panels[index],p);
            }
            for(int i=0;i<groups.Length;i++) if(panels[i].Children.Count>0) {
                Fields.Children.Add(new TextBlock {Text=groups[i],Style=(Style)Resources["Section"]}); Fields.Children.Add(panels[i]);
            }
            foreach(var p in ((JObject)draft["robot"]).Properties())Field(Robot,p);
            EditorScroll.ScrollToTop();
        }
        private static bool PresetField(string id,string field) {
            string extra;
            switch(id.Substring(7)){
                case "ramp":extra="amplitude_deg rate_deg_s";break;
                case "step":extra="amplitude_deg rise_s";break;
                case "sine":extra="amplitude_deg hz";break;
                case "sweep":extra="amplitude_deg hz end_hz";break;
                case "skidpad":extra="radius_m accel_mps2 stop_kmh";break;
                case "lift_off":extra="radius_m rise_s stop_kmh";break;
                case "throttle_turn":extra="radius_m rise_s stop_kmh pedal";break;
                default:extra="radius_m rise_s stop_kmh pedal decel_mps2 decel_feedforward";break;
            }
            return (" speed_kmh direction duration_s "+extra+" ").Contains(" "+field+" ");
        }
        private void Field(Panel panel,JProperty p) {
            var key=p.Name;
            var table=key.EndsWith("_function")||new[]{"csv","3d_road_file","dcd_file","path_file"}.Contains(key);
            var box=new StackPanel {Width=table?365:158,Margin=new Thickness(0,0,10,4),ToolTip=key};
            panel.Children.Add(box);
            var caption=Label(key)+(units.ContainsKey(key)?"  ("+units[key]+")":"");
            box.Children.Add(new TextBlock {Text=caption,TextWrapping=TextWrapping.Wrap,Style=(Style)Resources["LabelText"]});
            var opts=data["options"][key] as JArray;
            if(opts!=null) {
                var combo=new ComboBox();
                foreach(var opt in opts)combo.Items.Add(key=="direction"?((int)opt==1?"Left":"Right"):opt.ToString());
                combo.SelectedIndex=opts.ToList().FindIndex(x=>JToken.DeepEquals(x,p.Value));
                box.Children.Add(combo);
                readFields.Add(()=>p.Value=opts[combo.SelectedIndex].DeepClone());
            } else if(table) {
                var text=new TextBox {AcceptsReturn=true,Height=92,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,
                    HorizontalScrollBarVisibility=ScrollBarVisibility.Auto,Text=key.EndsWith("_function")?Num(p.Value):(string)p.Value};
                box.Children.Add(text);
                if(key.EndsWith("_function")) {
                    box.Children.Add(new TextBlock {Text="JSON pairs [time, value] · steering in radians",Opacity=.7});
                    readFields.Add(()=>p.Value=JArray.Parse(text.Text));
                } else {
                    var open=new Button {Content="Load table…",HorizontalAlignment=HorizontalAlignment.Left};
                    box.Children.Add(open);
                    open.Click+=(s,e)=>Safe(()=>{
                        var dialog=new OpenFileDialog {Filter="Input tables|*.csv;*.txt;*.dcd;*.dat|All files|*.*"};
                        if(dialog.ShowDialog()==true)text.Text=File.ReadAllText(dialog.FileName);
                    });
                    readFields.Add(()=>p.Value=text.Text);
                }
            } else if(p.Value is JArray) {
                var values=(JArray)p.Value;
                var labels=key=="split_mu"?new[]{"Left μ","Right μ"}:new[]{"Kp","Ki","Kd"};
                for(int i=0;i<values.Count;i++){
                    int j=i;
                    var row=new DockPanel {Margin=new Thickness(0,2,0,0)};
                    row.Children.Add(new TextBlock {Text=labels[i],Width=50});
                    var input=new TextBox {Text=Num(values[i])}; row.Children.Add(input);box.Children.Add(row);
                    readFields.Add(()=>values[j]=Number(input.Text,key));
                }
            } else {
                var input=new TextBox {Text=Num(p.Value)};
                box.Children.Add(input);
                if(key.StartsWith("lat_acc"))box.Children.Add(new TextBlock {Text="Blank = automatic",Opacity=.6});
                readFields.Add(()=>p.Value=key.StartsWith("lat_acc")&&String.IsNullOrWhiteSpace(input.Text)?JValue.CreateNull():new JValue(Number(input.Text,key)));
            }
        }
        private JObject Read() {
            foreach(var read in readFields) read();
            draft["car"]=(string)Cars.SelectedValue;
            draft["mu"]=(string)draft["id"]=="braking_split_mue"?JValue.CreateNull():new JValue(Number(Grip.Text,"surface factor"));
            draft["minimal"]=Compact.IsChecked==true; draft["dashboard"]=Dashboard.IsChecked==true;
            draft["exports"]=Formats(auto); draft["hz"]=Rate(autoHz);
            return (JObject)draft.DeepClone();
        }
        private async void ValidateClick(object s,RoutedEventArgs e) {
            await Try(async()=>{
                var result=await bridge.Call("check",new {jobs=new[]{Read()}});
                var angles=result["preview"].Values<double>().ToArray();
                PlotBox.Visibility=angles.Length==0?Visibility.Collapsed:Visibility.Visible;
                PlotLabel.Text="";
                if(angles.Length>0) {
                    var peak=angles.Max(x=>Math.Abs(x));
                    Wave.Points.Clear();
                    for(int i=0;i<angles.Length;i++)Wave.Points.Add(new Point(500d*i/(angles.Length-1),45-43*angles[i]/Math.Max(.0001,peak)));
                    PlotLabel.Text=String.Format("Steering command   ±{0:0.##}°   ·   {1} s",peak,result["duration"]);
                }
                EditorScroll.ScrollToEnd();
                Info("Valid setup  ·  "+result["duration"]+" s  ·  physical limits checked during practice");
            });
        }
        private void DrawQueue(int selected=-1) {
            Queue.Items.Clear();
            for(int i=0;i<queue.Count;i++){
                var item=queue[i];
                var text=String.Format("{0:00}     {1}    /    {2}   ·   μ {3}   ·   {4}",i+1,Label((string)item["id"]),
                    carNames[(string)item["car"]],item["params"]["split_mu"]!=null?Num(item["params"]["split_mu"]):Num(item["mu"]),
                    String.Join(", ",new[]{"ACbin"}.Concat(item["exports"].Values<string>())));
                Queue.Items.Add(new ListBoxItem { Content=new TextBlock {Text=text,TextWrapping=TextWrapping.Wrap,Margin=new Thickness(4,7,0,7)} });
            }
            Queue.SelectedIndex=selected;
            BatchTab.Content="Batch ("+queue.Count+")";
            RunBatch.IsEnabled=!busy && queue.Count>0;
        }
        private void SaveQueue(int selected) {
            DrawQueue(selected);
            var tmp=SavedQueue+".tmp";
            File.WriteAllText(tmp,queue.ToString(Formatting.None));
            if(File.Exists(SavedQueue)) File.Replace(tmp,SavedQueue,null); else File.Move(tmp,SavedQueue);
        }
        private async Task LoadQueue(string path) {
            var q=JArray.Parse(File.ReadAllText(path));
            if(q.Count>0)q=(JArray)(await bridge.Call("check",new {jobs=q}))["jobs"];
            queue=q; editing=-1; Add.Content="Add to batch";
            if(path!=SavedQueue)SaveQueue(-1);else DrawQueue();
        }
        private async void AddClick(object sender,RoutedEventArgs e) {
            await Try(async()=>{
                var item=(await bridge.Call("check",new {jobs=new[]{Read()}}))["jobs"][0];
                if(editing<0 && queue.Count>=200)throw new Exception("Maximum batch size is 200.");
                if(editing<0)queue.Add(item);else queue[editing]=item;
                SaveQueue(editing<0?queue.Count-1:editing);
                editing=-1; Add.Content="Add to batch"; BatchTab.IsChecked=true;
            });
        }
        private void NewClick(object sender,RoutedEventArgs e) { editing=-1;Add.Content="Add to batch";SetupTab.IsChecked=true; }
        private void EditClick(object sender,RoutedEventArgs e) {
            if(busy||Queue.SelectedIndex<0)return;
            editing=Queue.SelectedIndex;
            Filter.Text="";
            draft=(JObject)queue[editing].DeepClone();
            syncing=true;Events.SelectedValue=(string)draft["id"];syncing=false;
            Cars.SelectedValue=(string)draft["car"];
            Grip.Text=draft["mu"].Type==JTokenType.Null?"1":Num(draft["mu"]);
            Compact.IsChecked=(bool)draft["minimal"]; Dashboard.IsChecked=(bool)draft["dashboard"];
            foreach(var p in auto)p.Value.IsChecked=draft["exports"].Values<string>().Contains(p.Key);
            autoHz.Text=Num(draft["hz"]); Render();SetupTab.IsChecked=true;
        }
        private void Change(int action) {
            if(busy||Queue.SelectedIndex<0)return;
            Safe(()=>{
                var i=Queue.SelectedIndex;
                var j=i+action;
                if(action==2) {
                    if(queue.Count>=200)throw new Exception("Maximum batch size is 200.");
                    j=i+1; queue.Insert(j,queue[i].DeepClone());
                } else if(action==0) { queue.RemoveAt(i);j=Math.Min(i,queue.Count-1); }
                else if(j>=0&&j<queue.Count){var v=queue[i];queue.RemoveAt(i);queue.Insert(j,v);}
                else return;
                editing=-1;Add.Content="Add to batch";SaveQueue(j);
            });
        }
        private void UpClick(object s,RoutedEventArgs e) {Change(-1);}
        private void DownClick(object s,RoutedEventArgs e) {Change(1);}
        private void RemoveClick(object s,RoutedEventArgs e) {Change(0);}
        private void DuplicateClick(object s,RoutedEventArgs e) {Change(2);}
        private async void ImportClick(object s,RoutedEventArgs e) {
            if(busy)return;
            var d=new OpenFileDialog {Filter="Handling Lab batch|*.json",InitialDirectory=bridge.Root};
            if(d.ShowDialog()==true && (queue.Count==0||MessageBox.Show("Replace the current queue?","Handling Lab",MessageBoxButton.YesNo)==MessageBoxResult.Yes))
                await Try(()=>LoadQueue(d.FileName));
        }
        private void SaveClick(object s,RoutedEventArgs e) {
            Safe(()=>{
                var d=new SaveFileDialog {FileName="handling-batch.json",Filter="Handling Lab batch|*.json"};
                if(d.ShowDialog()==true)File.WriteAllText(d.FileName,queue.ToString(Formatting.Indented));
            });
        }
        private async void RunClick(object s,RoutedEventArgs e) { await Try(async()=>State(await bridge.Call("run",new {jobs=new[]{Read()}}))); }
        private async void RunBatchClick(object s,RoutedEventArgs e) { await Try(async()=>State(await bridge.Call("run",new {jobs=queue}))); }
        private async void StopClick(object s,RoutedEventArgs e) { await Try(async()=>State(await bridge.Call("stop"))); }
        private async void Tick(object sender,EventArgs e) {
            if(polling)return;
            polling=true;
            try {
                var next=await bridge.Call("state");
                if(busy||(bool)next["active"])State(next);
            } catch(Exception ex) { poll.Stop();Info(ex.Message); }
            finally {polling=false;}
        }
        private async void State(JToken state) {
            bool previous=busy;
            busy=(bool)state["active"];
            Run.IsEnabled=Export.IsEnabled=Add.IsEnabled=!busy;
            RunBatch.IsEnabled=!busy && queue.Count>0;
            Stop.IsEnabled=busy;
            var total=(int)state["total"];
            Progress.Maximum=Math.Max(1,total);
            Progress.Value=(int)state["completed"];
            Progress.Visibility=busy?Visibility.Visible:Visibility.Collapsed;
            var msg=(bool?)state["stopping"]==true&&busy?"Stop requested":(string)state["phase"];
            var speed=(double?)state["speed"];
            Info(String.Format("{0}   ·   {1}/{2} complete   {3}   {4}   {5}",msg,state["completed"],total,state["title"],
                speed.HasValue?String.Format("{0:0.0} km/h    {1:0.0} s",speed,(double)state["elapsed"]):"",state["error"]));
            if(previous&&!busy && History.IsVisible)await Try(Refresh);
        }
        private async Task Refresh() {
            runs=(JArray)await bridge.Call("history");
            FillRuns();
        }
        private void HistoryFilter(object s,TextChangedEventArgs e) { if(Runs!=null)FillRuns(); }
        private void FillRuns() {
            var selected=Runs.SelectedItems.Cast<ListBoxItem>().Select(x=>(string)((JToken)x.Tag)["key"]).ToArray();
            Runs.Items.Clear();
            foreach(var r in runs) {
                var key=(string)r["key"];
                var line=Label((string)r["mode"])+"   ·   "+(string)r["car"];
                var date=DateTime.ParseExact(key.Substring(0,15),"yyyyMMdd_HHmmss",CultureInfo.InvariantCulture).ToString("yyyy-MM-dd   HH:mm:ss");
                if((line+" "+date+" "+key).IndexOf(Search.Text,StringComparison.OrdinalIgnoreCase)<0)continue;
                Runs.Items.Add(new ListBoxItem {Tag=r,IsSelected=selected.Contains(key),Content=new TextBlock {
                    Text=line+"\n"+date+"   ·   "+r["outcome"],TextWrapping=TextWrapping.Wrap,Margin=new Thickness(3,4,0,4)}});
            }
            if(Runs.SelectedIndex<0 && Runs.Items.Count>0)Runs.SelectedIndex=0;
            if(Runs.Items.Count==0)RunTitle.Text="No matching recordings";
        }
        private JArray trace;
        private void TraceChanged(object sender,SelectionChangedEventArgs e) {
            if(Trace==null)return;
            Trace.Points.Clear();
            TraceScale.Text="";
            if(trace==null||trace.Count<2||TraceChannel.SelectedIndex<0)return;
            int column=TraceChannel.SelectedIndex+1;
            double end=(double)trace.Last[0],min=trace.Min(row=>(double)row[column]),max=trace.Max(row=>(double)row[column]);
            if(end<=0)return;
            foreach(var row in trace)Trace.Points.Add(new Point(480*(double)row[0]/end,68-66*((double)row[column]-min)/Math.Max(.000001,max-min)));
            TraceScale.Text=String.Format("0 – {0:0.00} s     ·     min {1:0.###}      max {2:0.###}",end,min,max);
        }
        private async void ShowRun(object sender,SelectionChangedEventArgs e) {
            trace=null; TraceChanged(null,null);
            Files.Children.Clear(); Streams.Text=RunInfo.Text=RunTitle.Text="";
            Export.Content="Export selected ("+Runs.SelectedItems.Count+")";
            var row=Runs.SelectedItem as ListBoxItem;
            if(row==null)return;
            var r=(JToken)row.Tag;
            RunTitle.Text=Label((string)r["mode"]);
            RunInfo.Text=String.Format("{0}    ·    {1:0.0} MiB\n{2} test samples    ·    {3} missed    ·    {4} ms maximum gap",
                r["car"],(long)r["size"]/1048576d,r["test_samples"],r["test_packets_missed"],r["max_gap_ms"]);
            var stats=r["streams"] as JObject;
            if(stats!=null) {
                var lines=new StringBuilder("Source      Fields   Frames   Missed\n");
                foreach(var p in stats.Properties()) lines.AppendFormat("{0,-10}{1,8}{2,9}{3,9}\n",p.Name,p.Value["columns"],p.Value["frames"],p.Value["missed"]);
                Streams.Text=lines.ToString();
            }
            foreach(var name in r["files"].Values<string>()) {
                var file=Path.Combine(bridge.Root,"runs",Path.GetFileName(name));
                var button=new Button { Content=name.Substring(((string)r["key"]).Length+1).ToUpperInvariant(),ToolTip="Show in Explorer" };
                button.Click+=(s,a)=>Safe(()=>Process.Start("explorer.exe","/select,\""+file+"\""));
                Files.Children.Add(button);
            }
            await Try(async()=>{
                var points=(JArray)await bridge.Call("trace",new {key=(string)r["key"]});
                if(Runs.SelectedItem==row){trace=points;TraceChanged(null,null);}
            });
        }
        private async void RefreshClick(object s,RoutedEventArgs e) {await Try(Refresh);}
        private async void FolderClick(object s,RoutedEventArgs e) {await Try(()=>bridge.Call("folder"));}
        private void SelectAllClick(object s,RoutedEventArgs e) {Runs.SelectAll();}
        private async void ExportClick(object s,RoutedEventArgs e) {
            await Try(async()=>{
                var keys=Runs.SelectedItems.Cast<ListBoxItem>().Select(x=>(string)((JToken)x.Tag)["key"]).ToArray();
                State(await bridge.Call("export",new {keys,formats=Formats(manual),hz=Rate(manualHz)}));
            });
        }
    }
}
