using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace BD2Launcher
{
    internal sealed class SettingsWindow : Window
    {
        private readonly string _rootDir;
        private readonly string _psExe;
        private readonly Action<string> _appendLog;
        private readonly Action _onRefreshParent;

        private TextBox _txtGameDir;
        private TextBox _txtCacheDir;
        private TextBox _txtPython;
        private CheckBox _chkSync;
        private StackPanel _checksPanel;
        private Button _btnInit;
        private Button _btnSave;
        private TextBlock _lblStatus;

        public SettingsWindow(Window owner, string rootDir, string psExe, LauncherEnv curEnv, Action<string> appendLog, Action onRefreshParent)
        {
            _rootDir = rootDir;
            _psExe = psExe;
            _appendLog = appendLog;
            _onRefreshParent = onRefreshParent;

            Title = "路径设置与环境自检";
            Owner = owner;
            Width = 670;
            Height = 640;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            Background = Palette.BgWindow;
            FontFamily = new FontFamily("Microsoft YaHei UI");
            Foreground = Palette.TextMain;

            BuildUi(curEnv);
            RenderChecks(curEnv);
        }

        private void BuildUi(LauncherEnv env)
        {
            Grid root = new Grid();
            root.Margin = new Thickness(20);
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Header
            StackPanel head = new StackPanel();
            head.Margin = new Thickness(0, 0, 0, 12);
            TextBlock h1 = new TextBlock { Text = "BD2 路径配置与环境自检", FontSize = 18, FontWeight = FontWeights.Bold, Foreground = Palette.TextMain };
            TextBlock h2 = new TextBlock { Text = "安装路径与缓存路径默认支持全盘自动检索（留空即自动识别）；如目录特殊也可在此手动指定。", FontSize = 12, Foreground = Palette.TextMuted, Margin = new Thickness(0, 4, 0, 0) };
            head.Children.Add(h1);
            head.Children.Add(h2);
            Grid.SetRow(head, 0);
            root.Children.Add(head);

            // Paths Card
            Border pathCard = new Border();
            pathCard.Background = Palette.BgCard;
            pathCard.BorderBrush = Palette.BorderSub;
            pathCard.BorderThickness = new Thickness(1);
            pathCard.CornerRadius = new CornerRadius(10);
            pathCard.Padding = new Thickness(14);
            pathCard.Margin = new Thickness(0, 0, 0, 12);

            StackPanel pathStack = new StackPanel();
            pathStack.Children.Add(MakeFieldLabel("BD2 游戏安装路径（含 BrownDust II.exe，留空自动全盘检索）"));
            Grid gRow = new Grid();
            gRow.Margin = new Thickness(0, 4, 0, 10);
            gRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            gRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtGameDir = MakeTextBox(env != null ? env.GameDir : "");
            AutomationProperties.SetAutomationId(_txtGameDir, "TxtGameDir");
            Button btnBrowseGame = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowseGame.Margin = new Thickness(8, 0, 0, 0);
            btnBrowseGame.Click += delegate
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "选择包含 BrownDust II.exe 的游戏安装目录";
                    if (Directory.Exists(_txtGameDir.Text)) dlg.SelectedPath = _txtGameDir.Text;
                    if (dlg.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                    {
                        _txtGameDir.Text = dlg.SelectedPath;
                    }
                }
            };
            Grid.SetColumn(_txtGameDir, 0);
            Grid.SetColumn(btnBrowseGame, 1);
            gRow.Children.Add(_txtGameDir);
            gRow.Children.Add(btnBrowseGame);
            pathStack.Children.Add(gRow);

            pathStack.Children.Add(MakeFieldLabel("BD2 官服缓存路径（如 D:\\Gamfs_BrownDust II，留空自动全盘检索）"));
            Grid cRow = new Grid();
            cRow.Margin = new Thickness(0, 4, 0, 10);
            cRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            cRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtCacheDir = MakeTextBox(env != null ? env.CacheDir : "");
            AutomationProperties.SetAutomationId(_txtCacheDir, "TxtCacheDir");
            Button btnBrowseCache = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowseCache.Margin = new Thickness(8, 0, 0, 0);
            btnBrowseCache.Click += delegate
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "选择 BD2 官服资源缓存目录（通常名为 Gamfs_BrownDust II）";
                    if (Directory.Exists(_txtCacheDir.Text)) dlg.SelectedPath = _txtCacheDir.Text;
                    if (dlg.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                    {
                        _txtCacheDir.Text = dlg.SelectedPath;
                    }
                }
            };
            Grid.SetColumn(_txtCacheDir, 0);
            Grid.SetColumn(btnBrowseCache, 1);
            cRow.Children.Add(_txtCacheDir);
            cRow.Children.Add(btnBrowseCache);
            pathStack.Children.Add(cRow);

            pathStack.Children.Add(MakeFieldLabel("Python 3.10+ 运行时（内置便携环境已自动识别，留空即可）"));
            Grid pRow = new Grid();
            pRow.Margin = new Thickness(0, 4, 0, 10);
            pRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtPython = MakeTextBox(env != null ? env.PythonExe : "");
            Button btnBrowsePy = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowsePy.Margin = new Thickness(8, 0, 0, 0);
            btnBrowsePy.Click += delegate
            {
                Microsoft.Win32.OpenFileDialog dlg = new Microsoft.Win32.OpenFileDialog();
                dlg.Filter = "python.exe|python.exe|所有文件|*.*";
                if (dlg.ShowDialog(this) == true)
                {
                    _txtPython.Text = dlg.FileName;
                }
            };
            Grid.SetColumn(_txtPython, 0);
            Grid.SetColumn(btnBrowsePy, 1);
            pRow.Children.Add(_txtPython);
            pRow.Children.Add(btnBrowsePy);
            pathStack.Children.Add(pRow);

            _chkSync = new CheckBox();
            _chkSync.Content = "启动自建服前自动同步官服热更内容（推荐开启）";
            _chkSync.IsChecked = env == null || !env.SkipHotfixSync;
            _chkSync.Foreground = Palette.TextMain;
            _chkSync.FontSize = 12;
            pathStack.Children.Add(_chkSync);

            pathCard.Child = pathStack;
            Grid.SetRow(pathCard, 1);
            root.Children.Add(pathCard);

            // Checklist Card
            Border chkCard = new Border();
            chkCard.Background = Palette.BgCard;
            chkCard.BorderBrush = Palette.BorderSub;
            chkCard.BorderThickness = new Thickness(1);
            chkCard.CornerRadius = new CornerRadius(10);
            chkCard.Padding = new Thickness(14);
            chkCard.Margin = new Thickness(0, 0, 0, 14);
            ScrollViewer sv = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            _checksPanel = new StackPanel();
            sv.Content = _checksPanel;
            chkCard.Child = sv;
            Grid.SetRow(chkCard, 2);
            root.Children.Add(chkCard);

            // Bottom Actions
            Grid foot = new Grid();
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _lblStatus = new TextBlock { Text = "", Foreground = Palette.TextMuted, VerticalAlignment = VerticalAlignment.Center, FontSize = 12, TextWrapping = TextWrapping.Wrap };
            StackPanel btns = new StackPanel { Orientation = Orientation.Horizontal };

            Button btnAutoDetect = MakeSmallBtn("自动检索路径", Palette.SlateBtn);
            btnAutoDetect.Margin = new Thickness(0, 0, 8, 0);
            btnAutoDetect.Click += delegate { AutoDetectPathsAsync(); };

            Button btnRecheck = MakeSmallBtn("重新检测", Palette.SlateBtn);
            btnRecheck.Margin = new Thickness(0, 0, 8, 0);
            btnRecheck.Click += delegate { SaveAndRecheck(); };

            _btnInit = MakeSmallBtn("一键初始化 / 修复环境", Palette.EmeraldDark);
            _btnInit.BorderBrush = Palette.Emerald;
            _btnInit.Margin = new Thickness(0, 0, 8, 0);
            _btnInit.Click += delegate { RunInitAsync(); };

            _btnSave = MakeSmallBtn("保存并关闭", Palette.SkyDark);
            _btnSave.BorderBrush = Palette.Sky;
            _btnSave.Click += delegate
            {
                SaveConfigOnly();
                Close();
            };

            btns.Children.Add(btnAutoDetect);
            btns.Children.Add(btnRecheck);
            btns.Children.Add(_btnInit);
            btns.Children.Add(_btnSave);
            Grid.SetColumn(_lblStatus, 0);
            Grid.SetColumn(btns, 1);
            foot.Children.Add(_lblStatus);
            foot.Children.Add(btns);
            Grid.SetRow(foot, 3);
            root.Children.Add(foot);

            Content = root;
        }

        private void SaveConfigOnly()
        {
            bool skipSync = _chkSync.IsChecked != true;
            Backend.SaveLocalConfig(_rootDir, _txtGameDir.Text.Trim(), _txtCacheDir.Text.Trim(), _txtPython.Text.Trim(), skipSync);
            if (_onRefreshParent != null) _onRefreshParent();
        }

        private void ReportSettingsFailure(string prefix, Exception ex)
        {
            if (_appendLog != null) _appendLog("[ERR] " + prefix + ": " + ex);
            Dispatcher.BeginInvoke(new Action(delegate
            {
                _btnInit.IsEnabled = true;
                _btnSave.IsEnabled = true;
                _lblStatus.Text = prefix + "：" + ex.Message;
                MessageBox.Show(this, prefix + "失败：\n\n" + ex.Message, "错误", MessageBoxButton.OK, MessageBoxImage.Error);
            }));
        }

        private void AutoDetectPathsAsync()
        {
            _txtGameDir.Text = "";
            _txtCacheDir.Text = "";
            bool skipSync = _chkSync.IsChecked != true;
            Backend.SaveLocalConfig(_rootDir, "", "", _txtPython.Text.Trim(), skipSync);
            _lblStatus.Text = "正在全盘检索游戏与缓存目录...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        if (!string.IsNullOrEmpty(fresh.GameDir)) _txtGameDir.Text = fresh.GameDir;
                        if (!string.IsNullOrEmpty(fresh.CacheDir)) _txtCacheDir.Text = fresh.CacheDir;
                        RenderChecks(fresh);
                        _lblStatus.Text = (fresh.GameDirOk && fresh.CacheDirOk)
                            ? "已自动检索到游戏与缓存路径。"
                            : (fresh.GameDirOk ? "已检索到游戏路径，缓存目录尚未生成（启动官服更新后生成）。" : "未自动检索到目录，请手动点击「浏览...」指定。");
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("自动检索路径", ex);
                }
            });
        }

        private void SaveAndRecheck()
        {
            SaveConfigOnly();
            _lblStatus.Text = "正在检测环境...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        RenderChecks(fresh);
                        _lblStatus.Text = fresh.AllReady ? "所有检查项已就绪。" : "存在待修复项，可点击「一键初始化 / 修复环境」。";
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("环境检测", ex);
                }
            });
        }

        private void RunInitAsync()
        {
            SaveConfigOnly();
            _btnInit.IsEnabled = false;
            _btnSave.IsEnabled = false;
            _lblStatus.Text = "正在初始化环境（如弹出 UAC 提示请点允许）...";

            string gd = _txtGameDir.Text.Trim();
            string cd = _txtCacheDir.Text.Trim();
            string py = _txtPython.Text.Trim();
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string setupScript = Path.Combine(_rootDir, "launcher", "setup_env.ps1");
                    string args = string.Format("-Action init -GameDir \"{0}\"", gd);
                    if (!string.IsNullOrEmpty(cd)) args += string.Format(" -CacheDir \"{0}\"", cd);
                    if (!string.IsNullOrEmpty(py)) args += string.Format(" -PythonExe \"{0}\"", py);

                    int code = Backend.RunPsStreaming(_psExe, setupScript, args, _rootDir, delegate(string line)
                    {
                        if (_appendLog != null) _appendLog(line);
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _btnInit.IsEnabled = true;
                        _btnSave.IsEnabled = true;
                        if (!string.IsNullOrEmpty(fresh.GameDir)) _txtGameDir.Text = fresh.GameDir;
                        if (!string.IsNullOrEmpty(fresh.CacheDir)) _txtCacheDir.Text = fresh.CacheDir;
                        RenderChecks(fresh);
                        if (code == 0 && fresh.AllReady)
                        {
                            _lblStatus.Text = "环境初始化完成，全部检查通过！";
                        }
                        else if (code == 0)
                        {
                            _lblStatus.Text = "初始化已执行，请确认游戏目录与 Python 项状态。";
                        }
                        else
                        {
                            _lblStatus.Text = "初始化失败（退出码 " + code + "），请查看主窗口运行日志。";
                        }
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("环境初始化", ex);
                }
            });
        }

        private void RenderChecks(LauncherEnv env)
        {
            _checksPanel.Children.Clear();
            if (env == null) return;
            AddCheckRow("1. 游戏客户端目录", env.GameDirOk, env.GameDirOk ? env.GameDir : "未找到 BrownDust II.exe");
            AddCheckRow("2. 官服资源缓存目录", env.CacheDirOk, env.CacheDirOk ? env.CacheDir : ("尚未检测到（" + (string.IsNullOrEmpty(env.CacheDir) ? "自动识别失败时可手动浏览指定" : env.CacheDir) + "）"));
            AddCheckRow("3. Python 运行时", env.PythonOk, env.PythonOk ? ("Python " + env.PythonVersion + " (" + Path.GetFileName(env.PythonExe) + ")") : "未找到 Python 3.10+");
            AddCheckRow("4. 本地 HTTPS 证书", env.CertOk, env.CertOk ? "已加入受信任的根证书" : "尚未导入（点击一键初始化自动安装）");
            AddCheckRow("5. 双模式存档隔离", env.StateJunctionOk, env.StateJunctionOk ? ("已映射 -> " + env.StateTarget) : "尚未隔离 LocalLow 数据目录");
            AddCheckRow("6. 游戏目录完整性权限", env.IntegrityOk, "当前级别：" + (string.IsNullOrEmpty(env.IntegrityLevel) ? "未知" : env.IntegrityLevel) + (env.IntegrityOk ? "（正常）" : "（需设为 Medium）"));
            AddCheckRow("7. hosts 文件纯净度", env.HostsOk, env.HostsOk ? "干净（不劫持官服域名）" : "检测到 bd2.pmang.cloud 本地重定向残留");
        }

        private void AddCheckRow(string label, bool ok, string detail)
        {
            Border row = new Border();
            row.Background = Palette.BgCardInner;
            row.CornerRadius = new CornerRadius(6);
            row.Padding = new Thickness(10, 7, 10, 7);
            row.Margin = new Thickness(0, 0, 0, 6);

            Grid g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(28) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(165) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            TextBlock icon = new TextBlock
            {
                Text = ok ? "✓" : "!",
                Foreground = ok ? Palette.Emerald : Palette.Amber,
                FontWeight = FontWeights.Bold,
                FontSize = 14,
                VerticalAlignment = VerticalAlignment.Center
            };
            TextBlock lbl = new TextBlock { Text = label, FontWeight = FontWeights.SemiBold, FontSize = 12, Foreground = Palette.TextMain, VerticalAlignment = VerticalAlignment.Center };
            TextBlock det = new TextBlock { Text = detail, FontSize = 11.5, Foreground = ok ? Palette.TextMuted : Palette.Amber, VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
            det.ToolTip = detail;

            Grid.SetColumn(icon, 0);
            Grid.SetColumn(lbl, 1);
            Grid.SetColumn(det, 2);
            g.Children.Add(icon);
            g.Children.Add(lbl);
            g.Children.Add(det);
            row.Child = g;
            _checksPanel.Children.Add(row);
        }

        private static TextBlock MakeFieldLabel(string text)
        {
            return new TextBlock { Text = text, FontSize = 12, Foreground = Palette.TextMuted };
        }

        private static TextBox MakeTextBox(string val)
        {
            TextBox tb = new TextBox();
            tb.Text = val ?? "";
            tb.Background = Palette.BgLog;
            tb.Foreground = Palette.TextMain;
            tb.BorderBrush = Palette.BorderSub;
            tb.BorderThickness = new Thickness(1);
            tb.Padding = new Thickness(8, 6, 8, 6);
            tb.FontSize = 12;
            return tb;
        }

        private static Button MakeSmallBtn(string text, SolidColorBrush bg)
        {
            Button b = new Button();
            b.Content = text;
            b.Background = bg;
            b.Foreground = Palette.TextMain;
            b.BorderBrush = Palette.BorderSub;
            b.BorderThickness = new Thickness(1);
            b.Padding = new Thickness(12, 6, 12, 6);
            b.FontSize = 12;
            b.Cursor = Cursors.Hand;
            return b;
        }
    }
}
