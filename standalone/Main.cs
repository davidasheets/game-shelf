// Game-Shelf as one file with its own window. It unpacks itself beside the exe, runs the
// Python server from there and shows its page in WebView2, the browser part built into Windows.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyProduct("Game-Shelf")]
// Its version comes from app.py, through build.py.
// Windows' own files come from Windows' own folder, never from beside the exe.
[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]

static class Program
{
    public const string Name = "Game-Shelf";
    public static readonly string Home = Path.Combine(Path.GetDirectoryName(Application.ExecutablePath), "Game-Shelf-data");
    public static readonly string App = Path.Combine(Home, "program");
    public static EventWaitHandle Show;

    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int process);

    [DllImport("kernel32.dll")] static extern bool SetDefaultDllDirectories(uint where);

    static readonly string Update = Path.Combine(Home, "update");
    public static bool Replacing;  // a new version is ready, so it takes over when this one closes

    [STAThread]
    static void Main(string[] options)
    {
        if (options.Length == 2 && options[0] == "--after") WaitFor(options[1]);
        SetDefaultDllDirectories(0x800);  // the same rule for what Windows' own files load in turn: only from System32
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (Regex.IsMatch(Home, @"\.zip[^\\]*\\", RegexOptions.IgnoreCase))
        {
            Tell("Take Game-Shelf.exe out of the zip file first, then open it. Otherwise your categories and favorites would be lost.");
            return;
        }
        // One window for each place the exe is kept. Opening it again brings that window forward.
        bool first;
        string id = BitConverter.ToString(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(Home.ToLowerInvariant())), 0, 12);
        Show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\Game-Shelf-" + id, out first);
        if (!first)
        {
            AllowSetForegroundWindow(-1);
            Show.Set();
            return;
        }
        // Microsoft's two WebView2 files are unpacked with the rest, so .NET has to be told where they are.
        AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
        {
            string file = Path.Combine(App, "webview2", new AssemblyName(e.Name).Name + ".dll");
            return File.Exists(file) ? Assembly.LoadFrom(file) : null;
        };
        Application.Run(new Window());
        if (Replacing) Replace();
    }

    // Opened by the version before this one, which has to be gone first.
    static void WaitFor(string process)
    {
        try { Process.GetProcessById(int.Parse(process)).WaitForExit(20000); }
        catch (Exception e) { if (!(e is ArgumentException || e is FormatException || e is OverflowException || e is InvalidOperationException)) throw; }
    }

    // Windows lets a running program be moved, but not overwritten. The old one is kept until the new one has opened its window.
    static void Replace()
    {
        string exe = Application.ExecutablePath, fresh = Path.Combine(Update, "Game-Shelf.exe"), old = Path.Combine(Update, "previous.exe");
        bool moved = false;
        try
        {
            if (!File.Exists(fresh)) throw new IOException("The new version isn't there any more.");
            string problem = Signed.Problem(fresh, fresh + ".sig", Application.ProductVersion, Keys());
            if (problem != null) throw new IOException(problem);
            if (File.Exists(old)) File.Delete(old);
            Patiently(() => File.Move(exe, old));
            moved = true;
            Patiently(() => File.Move(fresh, exe));
            Open(exe);
        }
        catch (Exception e)
        {
            if (!Expected(e)) throw;
            try
            {
                if (moved)
                {
                    if (File.Exists(exe)) Patiently(() => File.Delete(exe));
                    Patiently(() => File.Move(old, exe));
                }
                Tell("Game-Shelf couldn't be updated, so you still have the version from before.\n\n" + e.Message);
                Open(exe);
            }
            catch (Exception worse)
            {
                if (!Expected(worse)) throw;
                Tell("Game-Shelf couldn't be updated.\n\n" + worse.Message + "\n\nIf Game-Shelf.exe is gone, the version from before is here:\n" + old);
            }
        }
    }

    // The public halves of the keys that updates are signed with, see build.py. Without any, no update is accepted.
    static string[] Keys()
    {
        using (var reader = new StreamReader(Resource("update-keys.txt"))) return reader.ReadToEnd().Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
    }

    static bool Expected(Exception e) { return e is IOException || e is UnauthorizedAccessException || e is System.ComponentModel.Win32Exception; }

    static void Open(string exe)
    {
        var info = new ProcessStartInfo(exe, "--after " + Process.GetCurrentProcess().Id);
        info.UseShellExecute = false;
        info.WorkingDirectory = Path.GetDirectoryName(exe);
        Process.Start(info);
    }

    // A virus scanner may have a new file in use for a moment.
    static void Patiently(Action act)
    {
        for (int i = 0; ; i++)
        {
            try { act(); return; }
            catch (Exception e)
            {
                if (i == 20 || !(e is IOException || e is UnauthorizedAccessException)) throw;
                Thread.Sleep(250);
            }
        }
    }

    // This version works, so what's left of an update can go.
    public static void ClearUpdate()
    {
        try { if (Directory.Exists(Update)) Directory.Delete(Update, true); }
        catch (Exception e) { if (!Expected(e)) throw; }
    }

    public static void Tell(string text) { MessageBox.Show(text, Name, MessageBoxButtons.OK, MessageBoxIcon.Warning); }

    static Stream Resource(string name) { return Assembly.GetExecutingAssembly().GetManifestResourceStream(name); }

    static string Mark { get { return Path.Combine(App, "version.txt"); } }

    static string Version() { using (var reader = new StreamReader(Resource("version.txt"))) return reader.ReadToEnd(); }

    static bool Unpacked() { return File.Exists(Mark) && File.ReadAllText(Mark) == Version(); }

    // What the window says until the page is there. The same two files tell app.py whether this is a first start.
    public static string Note()
    {
        try { if (Unpacked()) return "Opening your games..."; }
        catch (Exception e) { if (!Expected(e)) throw; }  // Unpack tries again and says what's wrong
        if (File.Exists(Path.Combine(Home, "library.json")) || File.Exists(Path.Combine(Home, "categories.json")))
            return "Updating Game-Shelf. Your games and settings stay as they are.";
        return "Setting up Game-Shelf. This takes a few seconds the first time...";
    }

    // Unpack the program the first time, and again when the exe has been replaced by another version.
    public static void Unpack()
    {
        if (Unpacked()) return;
        string fresh = App + ".new";
        Directory.CreateDirectory(Home);
        if (Directory.Exists(fresh)) Directory.Delete(fresh, true);
        using (var zip = new ZipArchive(Resource("payload.zip")))
            foreach (var entry in zip.Entries)
            {
                string file = Path.Combine(fresh, entry.FullName.Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                using (var from = entry.Open()) using (var to = File.Create(file)) from.CopyTo(to);
            }
        File.WriteAllText(Path.Combine(fresh, "version.txt"), Version());
        // Files of a copy that just closed can stay in use for a moment. The mark goes first and comes last, so a start that's cut short is done again.
        Patiently(() => { if (File.Exists(Mark)) File.Delete(Mark); });
        Patiently(() =>
        {
            if (!Directory.Exists(App)) return;
            foreach (string folder in Directory.GetDirectories(App)) Directory.Delete(folder, true);
            foreach (string file in Directory.GetFiles(App)) File.Delete(file);
        });
        // The folder itself may have to stay: up to 1.3.0, a launcher that Game-Shelf opened kept it in use for as long as it ran.
        Directory.CreateDirectory(App);
        foreach (string folder in Directory.GetDirectories(fresh)) Patiently(() => Directory.Move(folder, Path.Combine(App, Path.GetFileName(folder))));
        foreach (string file in Directory.GetFiles(fresh))
            if (Path.GetFileName(file) != "version.txt") Patiently(() => File.Move(file, Path.Combine(App, Path.GetFileName(file))));
        Patiently(() => File.Move(Path.Combine(fresh, "version.txt"), Mark));
        Patiently(() => Directory.Delete(fresh, true));
    }
}

// The Python server. It stops when our end of its input closes, which Windows does for us even if we crash.
class Server
{
    public const int FirstPort = 47823;
    const int Restart = 5;  // the code app.py ends with when a new version is ready
    public event Action Replaced;
    public string Url;
    public readonly string Key = NewKey();  // without it the server doesn't give out its page
    Process process;

    static string NewKey()
    {
        var bytes = new byte[24];
        using (var random = RandomNumberGenerator.Create()) random.GetBytes(bytes);
        return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
    }

    static int FreePort()
    {
        for (int port = FirstPort; port < FirstPort + 20; port++)
        {
            var test = new TcpListener(IPAddress.Loopback, port);
            test.ExclusiveAddressUse = true;
            try { test.Start(); test.Stop(); return port; }
            catch (SocketException) { }
        }
        throw new IOException("No free port was found on this PC.");
    }

    static bool Listening(int port)
    {
        return Array.Exists(System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners(), at => at.Port == port);
    }

    static ProcessStartInfo Command(string option, int port)
    {
        var info = new ProcessStartInfo(Path.Combine(Program.App, @"runtime\pythonw.exe"), "\"" + Path.Combine(Program.App, "app.py") + "\" " + option);
        info.UseShellExecute = false;
        // The launchers it opens get the same one and keep it in use, so it can't be a folder of ours. Windows opens links from here too.
        info.WorkingDirectory = Environment.SystemDirectory;
        info.EnvironmentVariables["GAME_SHELF_DATA"] = Program.Home;
        info.EnvironmentVariables["GAME_SHELF_PORT"] = port.ToString();
        return info;
    }

    // Without WebView2: open the page in the normal browser, and the server stops by itself later.
    public static void StartForBrowser() { Process.Start(Command("", FirstPort)); }

    public void Start()
    {
        int port = FreePort();
        Url = "http://127.0.0.1:" + port + "/";
        var info = Command("--window", port);
        info.RedirectStandardInput = true;
        info.EnvironmentVariables["GAME_SHELF_KEY"] = Key;
        process = Process.Start(info);
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < 60000 && !process.HasExited; Thread.Sleep(10))
        {
            if (!Listening(port)) continue;  // asking too early costs half a second: Windows tries a refused connection again before it says so
            try
            {
                var request = (HttpWebRequest)WebRequest.Create(Url + "api/hello");
                request.Proxy = null;
                request.Timeout = 2000;
                using (var reply = request.GetResponse())
                using (var reader = new StreamReader(reply.GetResponseStream()))
                    if (reader.ReadToEnd().Contains("game-shelf"))
                    {
                        process.Exited += (s, e) => { if (process.ExitCode == Restart && Replaced != null) Replaced(); };
                        process.EnableRaisingEvents = true;
                        return;
                    }
            }
            catch (WebException) { }
        }
        string log = Path.Combine(Program.Home, "log.txt");
        if (process.HasExited && process.ExitCode == 3) throw new IOException(File.ReadAllText(log).Trim());  // app.py wrote why, for the user
        throw new IOException("Game-Shelf didn't start. The reason may be in " + log);
    }

    public void Stop()
    {
        if (process == null) return;
        try
        {
            process.StandardInput.Close();
            if (!process.WaitForExit(4000)) process.Kill();
        }
        catch (Exception e) { if (!(e is InvalidOperationException || e is IOException || e is System.ComponentModel.Win32Exception)) throw; }
    }
}

class Window : Form
{
    static readonly string Place = Path.Combine(Program.Home, "window.txt");
    const string PlaceVersion = "version 1";
    static readonly bool Dark = Equals(Microsoft.Win32.Registry.GetValue(
        @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1), 0);
    readonly Server server = new Server();
    readonly Label note = new Label();
    Control page;
    bool closing;

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);

    public Window()
    {
        Text = Program.Name;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Dark ? Color.FromArgb(23, 27, 28) : Color.FromArgb(238, 240, 238);  // the page's own background colours
        ForeColor = Dark ? Color.Gainsboro : Color.FromArgb(40, 45, 45);
        Font = new Font("Segoe UI", 11f);
        MinimumSize = new Size(480, 360);
        note.Dock = DockStyle.Fill;
        note.TextAlign = ContentAlignment.MiddleCenter;
        note.Text = Program.Note();
        Controls.Add(note);
        RestorePlace();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        int dark = Dark ? 1 : 0;
        DwmSetWindowAttribute(Handle, 20, ref dark, 4);
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        ThreadPool.RegisterWaitForSingleObject(Program.Show, (s, timedOut) =>
        {
            try { BeginInvoke((Action)ComeForward); } catch (InvalidOperationException) { }
        }, null, -1, false);
        try
        {
            await Task.Run((Action)Program.Unpack);
            if (closing) return;
            if (!Web.Available())
            {
                Program.Tell("Windows' WebView2 part isn't on this PC, so Game-Shelf will open in your browser instead.\n\nTo give it its own window, install \"WebView2 Runtime\" from Microsoft.");
                Server.StartForBrowser();
                Close();
                return;
            }
            server.Replaced += () =>
            {
                try { BeginInvoke((Action)(() => { Program.Replacing = true; Close(); })); } catch (InvalidOperationException) { }
            };
            var starting = Task.Run((Action)server.Start);  // at the same time as the part that draws the page, since both take a moment
            var drawing = Web.Prepare(this);
            await starting;
            if (closing) { server.Stop(); return; }
            var view = await drawing;
            if (closing) return;
            page = view;
            Web.Show(view, server.Url, server.Key);
            note.Hide();
            page.Focus();
            Program.ClearUpdate();
        }
        catch (UnauthorizedAccessException)
        {
            Fail("Game-Shelf can't write to " + Path.GetDirectoryName(Program.Home) + ".\n\nMove Game-Shelf.exe to a folder of your own, such as Documents, and open it again.");
        }
        catch (Exception problem) { Fail("Game-Shelf couldn't start.\n\n" + problem.Message); }
    }

    void Fail(string text)
    {
        if (closing) return;
        Program.Tell(text);
        Close();
    }

    void ComeForward()
    {
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        SetForegroundWindow(Handle);
    }

    protected override void OnActivated(EventArgs e)
    {
        base.OnActivated(e);
        if (page != null) page.Focus();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (closing) return;
        closing = true;
        SavePlace();
        Hide();
        if (page != null) page.Dispose();
        server.Stop();
    }

    void SavePlace()
    {
        Rectangle at = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
        try
        {
            if (Directory.Exists(Program.Home))
                File.WriteAllText(Place, PlaceVersion + "\r\n" + string.Join(" ", at.X, at.Y, at.Width, at.Height, WindowState == FormWindowState.Maximized ? 1 : 0));
        }
        catch (Exception e) { if (!(e is IOException || e is UnauthorizedAccessException)) throw; }
    }

    void RestorePlace()
    {
        Rectangle screen = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(1400, screen.Width * 9 / 10), Math.Min(900, screen.Height * 9 / 10));
        StartPosition = FormStartPosition.CenterScreen;
        try
        {
            string[] lines = File.ReadAllLines(Place);
            if (lines.Length < 2 || lines[0] != PlaceVersion) return;  // another form: start in the middle of the screen
            int[] n = Array.ConvertAll(lines[1].Split(' '), int.Parse);
            var at = new Rectangle(n[0], n[1], n[2], n[3]);
            var bar = new Rectangle(at.X, at.Y, at.Width, 40);  // the title bar must be reachable on a screen that is there now
            foreach (Screen s in Screen.AllScreens)
            {
                Rectangle seen = Rectangle.Intersect(s.WorkingArea, bar);
                if (seen.Width < 120 || seen.Height < 20) continue;
                StartPosition = FormStartPosition.Manual;
                Bounds = at;
                if (n[4] == 1) WindowState = FormWindowState.Maximized;
                break;
            }
        }
        catch (Exception) { }  // no saved place, or a damaged one: the default is fine
    }
}

// Kept apart because .NET loads Microsoft's files when it first meets this class, which must be after unpacking.
static class Web
{
    const int MostCache = 300 * 1024 * 1024;  // bytes, mostly covers

    [MethodImpl(MethodImplOptions.NoInlining)]
    public static bool Available()
    {
        CoreWebView2Environment.SetLoaderDllFolderPath(Path.Combine(Program.App, "webview2"));
        try { return !string.IsNullOrEmpty(CoreWebView2Environment.GetAvailableBrowserVersionString()); }
        catch (WebView2RuntimeNotFoundException) { return false; }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    public static async Task<Control> Prepare(Form window)
    {
        var view = new WebView2();
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = window.BackColor;
        window.Controls.Add(view);
        var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Program.Home, "window"),
            new CoreWebView2EnvironmentOptions("--disk-cache-size=" + MostCache));
        await view.EnsureCoreWebView2Async(environment);
        return view;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    public static void Show(Control view, string url, string key)
    {
        var core = ((WebView2)view).CoreWebView2;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.Settings.IsPasswordAutosaveEnabled = false;
        // This window only ever shows Game-Shelf. Links to the web open in the normal browser.
        core.NavigationStarting += (s, e) => { if (!e.Uri.StartsWith(url, StringComparison.Ordinal)) { e.Cancel = true; OpenOutside(e.Uri); } };
        core.NewWindowRequested += (s, e) => { e.Handled = true; OpenOutside(e.Uri); };
        core.PermissionRequested += (s, e) => e.State = CoreWebView2PermissionState.Deny;
        core.Navigate(url + "?key=" + key);
    }

    static void OpenOutside(string address)
    {
        Uri uri;
        if (Uri.TryCreate(address, UriKind.Absolute, out uri) && uri.Scheme == Uri.UriSchemeHttps) Process.Start(uri.AbsoluteUri);
    }
}
