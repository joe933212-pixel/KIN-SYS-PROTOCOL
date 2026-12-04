using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Diagnostics;
using System.Net.Http;
using System.Net.Sockets;
using System.Text;

namespace KinSysDesktop;

internal sealed class KinSysWindow : Form
{
    private readonly WebView2 _view = new() { Dock = DockStyle.Fill };
    private readonly Label _status = new()
    {
        Dock = DockStyle.Fill,
        TextAlign = ContentAlignment.MiddleLeft,
        Padding = new Padding(12, 0, 0, 0),
        Text = "Starting KIN-SYS…",
        BackColor = Color.FromArgb(16, 43, 59),
        ForeColor = Color.White
    };
    private Process? _server;
    private string? _logPath;
    private int _port;
    private bool _closing;

    public KinSysWindow()
    {
        Text = "KIN-SYS Protocol";
        MinimumSize = new Size(900, 620);
        StartPosition = FormStartPosition.CenterScreen;
        Icon = SystemIcons.Application;
        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 2,
            Margin = Padding.Empty
        };
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 34));
        layout.Controls.Add(_view, 0, 0);
        layout.Controls.Add(_status, 0, 1);
        Controls.Add(layout);
        Shown += async (_, _) => await StartAndShowAsync();
        FormClosing += (_, _) => StopServer();
    }

    private async Task StartAndShowAsync()
    {
        try
        {
            var installRoot = AppContext.BaseDirectory;
            var portableRoot = Path.Combine(installRoot, "portable");
            var python = Path.Combine(portableRoot, "runtime", "python.exe");
            var serverScript = Path.Combine(portableRoot, "sandbox", "portable_server.py");
            if (!File.Exists(python) || !File.Exists(serverScript))
                throw new FileNotFoundException("The KIN-SYS local runtime is incomplete. Repair or reinstall the application.");

            var dataRoot = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "KIN-SYS", "data");
            var logRoot = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "KIN-SYS", "logs");
            Directory.CreateDirectory(dataRoot);
            Directory.CreateDirectory(logRoot);
            _logPath = Path.Combine(logRoot, "desktop-runtime.log");
            _port = GetAvailableLoopbackPort();

            var start = new ProcessStartInfo
            {
                FileName = python,
                WorkingDirectory = portableRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            start.ArgumentList.Add("-I");
            start.ArgumentList.Add(serverScript);
            start.Environment["KIN_SYS_SANDBOX_DATA_DIR"] = dataRoot;
            start.Environment["KIN_SYS_SANDBOX_PORT"] = _port.ToString();
            start.Environment["PYTHONNOUSERSITE"] = "1";
            _server = new Process { StartInfo = start, EnableRaisingEvents = true };
            _server.OutputDataReceived += (_, e) => AppendLog(e.Data);
            _server.ErrorDataReceived += (_, e) => AppendLog(e.Data);
            _server.Exited += (_, _) => OnServerExited();
            if (!_server.Start()) throw new InvalidOperationException("Could not start the local KIN-SYS runtime.");
            _server.BeginOutputReadLine();
            _server.BeginErrorReadLine();

            using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(1) };
            var healthUrl = $"http://127.0.0.1:{_port}/system/health";
            var ready = false;
            for (var attempt = 0; attempt < 50; attempt++)
            {
                if (_server.HasExited)
                    throw new InvalidOperationException("The local KIN-SYS runtime stopped during startup. See the local runtime log.");
                try
                {
                    using var response = await client.GetAsync(healthUrl);
                    if (response.IsSuccessStatusCode) { ready = true; break; }
                }
                catch (HttpRequestException) { }
                catch (TaskCanceledException) { }
                await Task.Delay(250);
            }
            if (!ready) throw new TimeoutException("KIN-SYS did not become ready. See the local runtime log.");
            await _view.EnsureCoreWebView2Async();
            _view.CoreWebView2.Settings.AreDevToolsEnabled = false;
            _view.CoreWebView2.Settings.AreDefaultContextMenusEnabled = false;
            _view.CoreWebView2.Settings.IsStatusBarEnabled = false;
            _view.CoreWebView2.NavigationStarting += (_, e) =>
            {
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) ||
                    uri.Host != "127.0.0.1" || uri.Port != _port)
                {
                    e.Cancel = true;
                    if (Uri.TryCreate(e.Uri, UriKind.Absolute, out var external) &&
                        (external.Scheme == Uri.UriSchemeHttps || external.Scheme == Uri.UriSchemeHttp))
                        Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true });
                }
            };
            _view.CoreWebView2.Navigate($"http://127.0.0.1:{_port}/");
            _status.Text = $"Local KIN-SYS runtime · data stored on this computer · synthetic demonstration";
        }
        catch (Exception ex)
        {
            _status.Text = "KIN-SYS could not start.";
            MessageBox.Show(this,
                ex.Message + (string.IsNullOrWhiteSpace(_logPath) ? "" : $"\n\nLog: {_logPath}"),
                "KIN-SYS startup", MessageBoxButtons.OK, MessageBoxIcon.Error);
            StopServer();
        }
    }

    private static int GetAvailableLoopbackPort()
    {
        using var listener = new TcpListener(System.Net.IPAddress.Loopback, 0);
        listener.Start();
        return ((System.Net.IPEndPoint)listener.LocalEndpoint).Port;
    }

    private void AppendLog(string? line)
    {
        if (string.IsNullOrEmpty(line) || string.IsNullOrEmpty(_logPath)) return;
        try
        {
            lock (this) File.AppendAllText(_logPath,
                $"[{DateTime.UtcNow:O}] {line}{Environment.NewLine}", Encoding.UTF8);
        }
        catch { /* Logging must never crash the local runtime. */ }
    }

    private void OnServerExited()
    {
        if (_closing || IsDisposed) return;
        try
        {
            BeginInvoke(() =>
            {
                if (_closing || IsDisposed) return;
                _status.Text = "The local KIN-SYS runtime stopped. Close and reopen the application.";
                MessageBox.Show(this, "The local protocol runtime stopped. Please close and restart KIN-SYS.",
                    "KIN-SYS runtime", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            });
        }
        catch { }
    }

    private void StopServer()
    {
        _closing = true;
        try
        {
            if (_server is { HasExited: false })
            {
                _server.Kill(entireProcessTree: true);
                _server.WaitForExit(3000);
            }
        }
        catch { }
        _server?.Dispose();
        _server = null;
    }
}
