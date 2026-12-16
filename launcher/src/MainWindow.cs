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
    internal sealed class MainWindow : Window
    {
        private readonly string _rootDir;
        private readonly string _psExe;
        private readonly string _localVersion;
        private readonly bool _hasModStudio;
        private LauncherEnv _env;
        private bool _busy;
        private bool _logOpen;
        private int _refreshInFlight;
        private bool _updateChecked;
        private Backend.UpdateCheckResult _latestUpdate;
        private string _updateDownloadUrl = "https://github.com/duanyunlun/bd2-selfhost/releases";

        private TextBlock _pillMode;
        private Border _pillModeWrap;
        private TextBlock _pillServer;
        private Border _pillServerWrap;
        private TextBlock _pillGame;
        private Border _pillGameWrap;
        private TextBlock _pillStudio;
        private Border _pillStudioWrap;
        private TextBlock _lblSummary;
        private Border _summaryWrap;
        private Border _updateBar;
        private TextBlock _lblUpdateText;
        private Button _btnHotUpdate;
        private Button _btnUpdPage;

        private Button _btnPrivate;
        private Button _btnOfficial;
        private Button _btnAdmin;
        private Button _btnModStudio;
        private Button _btnSrvRestart;
        private Button _btnSrvStop;
        private Button _btnModStudioStop;
        private Button _btnSettings;
        private Button _btnShortcut;
        private Button _btnCheckUpdate;
        private Button _btnToggleLog;

        private TextBlock _lblEnvBadge;
        private ProgressBar _progBar;
        private TextBlock _lblStatus;
        private Border _logDrawer;
        private TextBox _txtLog;
        private DispatcherTimer _pollTimer;

        public MainWindow()
        {
            _rootDir = Backend.ResolveRootDir();
            _psExe = Backend.ResolvePsExe();
            _localVersion = Backend.ReadLocalVersion(_rootDir);
            _hasModStudio = File.Exists(Path.Combine(_rootDir, "tools", "mod_studio.py"))
                && File.Exists(Path.Combine(_rootDir, "tools", "mod_studio_ctrl.ps1"));

            Title = "棕色尘埃2 · 单机自建服启动器";
            Width = _hasModStudio ? 980 : 860;
            MinWidth = _hasModStudio ? 920 : 800;
            Height = 470;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.CanMinimize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Palette.BgWindow;
            FontFamily = new FontFamily("Microsoft YaHei UI");
            Foreground = Palette.TextMain;

            string icoPath = Path.Combine(_rootDir, "client", "assets", "private.ico");
            if (File.Exists(icoPath))
            {
                try { Icon = BitmapFrame.Create(new Uri(icoPath, UriKind.Absolute)); } catch { }
            }

            BuildUi();

            Loaded += delegate
            {
                AppendLog("启动器已就绪 (v" + _localVersion + ") · 根目录: " + _rootDir + " · PS: " + _psExe);
                RefreshStatusAsync();
                CheckUpdateAsync(false);
                _pollTimer = new DispatcherTimer();
                _pollTimer.Interval = TimeSpan.FromSeconds(5.0);
                _pollTimer.Tick += delegate
                {
                    if (!_busy) RefreshStatusAsync();
                };
                _pollTimer.Start();
            };
            Closed += delegate
            {
                if (_pollTimer != null) _pollTimer.Stop();
            };
        }

        private void BuildUi()
        {
            StackPanel outer = new StackPanel();
            outer.Margin = new Thickness(24, 20, 24, 18);

            // 1. Header Bar
            Grid header = new Grid();
            header.Margin = new Thickness(0, 0, 0, 14);
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel brand = new StackPanel();
            TextBlock title = new TextBlock
            {
                Text = "棕色尘埃2 · 启动器",
                FontSize = 22,
                FontWeight = FontWeights.Bold,
                Foreground = Palette.TextMain
            };
            TextBlock sub = new TextBlock
            {
                Text = "官服 / 单机自建服一键无损切换 · 存档完全隔离 · v" + _localVersion,
                FontSize = 12,
                Foreground = Palette.TextMuted,
                Margin = new Thickness(0, 3, 0, 0)
            };
            brand.Children.Add(title);
            brand.Children.Add(sub);
            Grid.SetColumn(brand, 0);
            header.Children.Add(brand);

            StackPanel pills = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _pillModeWrap   = MakePill("模式：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillMode);
            _pillServerWrap = MakePill("服务端：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillServer);
            _pillGameWrap   = MakePill("游戏：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillGame);
            _pillModeWrap.Margin = new Thickness(0, 0, 8, 0);
            _pillServerWrap.Margin = new Thickness(0, 0, 8, 0);
            pills.Children.Add(_pillModeWrap);
            pills.Children.Add(_pillServerWrap);
            pills.Children.Add(_pillGameWrap);
            if (_hasModStudio)
            {
                _pillGameWrap.Margin = new Thickness(0, 0, 8, 0);
                _pillStudioWrap = MakePill("改图台：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillStudio);
                pills.Children.Add(_pillStudioWrap);
            }
            Grid.SetColumn(pills, 1);
            header.Children.Add(pills);
            outer.Children.Add(header);

            // 2. Active Save Banner
            _summaryWrap = new Border();
            _summaryWrap.Background = Palette.BgCard;
            _summaryWrap.BorderBrush = Palette.BorderSub;
            _summaryWrap.BorderThickness = new Thickness(1);
            _summaryWrap.CornerRadius = new CornerRadius(10);
            _summaryWrap.Padding = new Thickness(14, 10, 14, 10);
            _summaryWrap.Margin = new Thickness(0, 0, 0, 16);
            _lblSummary = new TextBlock
            {
                Text = "正在读取本地环境与服务端状态...",
                FontSize = 12.5,
                Foreground = Palette.TextMuted,
                TextWrapping = TextWrapping.Wrap
            };
            _summaryWrap.Child = _lblSummary;
            outer.Children.Add(_summaryWrap);

            // 3. Primary Feature Cards
            UniformGrid cards = new UniformGrid();
            cards.Columns = _hasModStudio ? 4 : 3;
            cards.Margin = new Thickness(0, 0, 0, 16);

            _btnPrivate = MakeActionCard(
                "BtnLaunchPrivate",
                "自建服单机",
                "打开自建服客户端",
                "自动同步热更并启动本地服务端 443，全角色/全卡带/离线畅玩。",
                "点击启动自建服",
                Palette.Emerald,
                Palette.EmeraldDark,
                new Thickness(0, 0, 7, 0));
            _btnPrivate.Click += delegate { OnLaunchPrivate(); };

            _btnOfficial = MakeActionCard(
                "BtnLaunchOfficial",
                "官方服务器",
                "打开官服客户端",
                "自动还原官方原版 DLL 并切回官服存档，安全登录与更新。",
                "点击启动官服",
                Palette.Sky,
                Palette.SkyDark,
                new Thickness(5, 0, 5, 0));
            _btnOfficial.Click += delegate { OnLaunchOfficial(); };

            _btnAdmin = MakeActionCard(
                "BtnOpenAdmin",
                "Web 管理后台",
                "服务端管理后台",
                "未启动服务端时自动拉起并在浏览器打开（存档 / 邮件 / 抽卡 / 活动）。",
                "打开管理控制台",
                Palette.Violet,
                Palette.VioletDark,
                _hasModStudio ? new Thickness(5, 0, 5, 0) : new Thickness(7, 0, 0, 0));
            _btnAdmin.Click += delegate { OnOpenAdmin(); };

            cards.Children.Add(_btnPrivate);
            cards.Children.Add(_btnOfficial);
            cards.Children.Add(_btnAdmin);
            if (_hasModStudio)
            {
                _btnModStudio = MakeActionCard(
                    "BtnOpenModStudio",
                    "MOD 改图",
                    "MOD 改图工作台",
                    "按需启动本地 2D 改图台（8199）并打开浏览器，用完一键停止释放内存。",
                    "启动 / 打开改图台",
                    Palette.Amber,
                    Palette.AmberDark,
                    new Thickness(7, 0, 0, 0));
                _btnModStudio.Click += delegate { OnOpenModStudio(); };
                cards.Children.Add(_btnModStudio);
            }
            outer.Children.Add(cards);

            // 4. Secondary Utility Bar
            Border utilBar = new Border();
            utilBar.Background = Palette.BgCard;
            utilBar.BorderBrush = Palette.BorderSub;
            utilBar.BorderThickness = new Thickness(1);
            utilBar.CornerRadius = new CornerRadius(10);
            utilBar.Padding = new Thickness(10, 8, 10, 8);
            utilBar.Margin = new Thickness(0, 0, 0, 12);

            Grid utilGrid = new Grid();
            utilGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            utilGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel leftBtns = new StackPanel { Orientation = Orientation.Horizontal };
            _btnSrvRestart = MakeToolBtn("BtnRestartServer", "启动 / 重启服务端", new Thickness(0, 0, 8, 0));
            _btnSrvRestart.Click += delegate { OnRestartServer(); };

            _btnSrvStop = MakeToolBtn("BtnStopServer", "停止服务端", new Thickness(0, 0, 8, 0));
            _btnSrvStop.Click += delegate { OnStopServer(); };

            if (_hasModStudio)
            {
                _btnModStudioStop = MakeToolBtn("BtnStopModStudio", "停止改图台", new Thickness(0, 0, 8, 0));
                _btnModStudioStop.ToolTip = "停止 MOD 改图工作台 (8199) 与 ComfyUI (8188)，释放内存与显存";
                _btnModStudioStop.Click += delegate { OnStopModStudio(); };
            }

            _btnSettings = MakeToolBtn("BtnSettings", "路径与环境设置", new Thickness(0, 0, 8, 0));
            _btnSettings.Click += delegate { OnOpenSettings(); };

            _btnShortcut = MakeToolBtn("BtnShortcut", "创建桌面快捷方式", new Thickness(0, 0, 8, 0));
            _btnShortcut.Click += delegate { OnCreateShortcut(); };

            _btnCheckUpdate = MakeToolBtn("BtnCheckUpdate", "检查更新", new Thickness(0, 0, 8, 0));
            _btnCheckUpdate.Click += delegate { OnManualCheckUpdate(); };

            leftBtns.Children.Add(_btnSrvRestart);
            leftBtns.Children.Add(_btnSrvStop);
            if (_btnModStudioStop != null) leftBtns.Children.Add(_btnModStudioStop);
            leftBtns.Children.Add(_btnSettings);
            leftBtns.Children.Add(_btnShortcut);
            leftBtns.Children.Add(_btnCheckUpdate);

            StackPanel rightSide = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _lblEnvBadge = new TextBlock { Text = "", FontSize = 11.5, Foreground = Palette.Emerald, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            _btnToggleLog = MakeToolBtn("BtnToggleLog", "运行日志 ▾", new Thickness(0));
            _btnToggleLog.Click += delegate { ToggleLogDrawer(!_logOpen); };
            rightSide.Children.Add(_lblEnvBadge);
            rightSide.Children.Add(_btnToggleLog);

            Grid.SetColumn(leftBtns, 0);
            Grid.SetColumn(rightSide, 1);
            utilGrid.Children.Add(leftBtns);
            utilGrid.Children.Add(rightSide);
            utilBar.Child = utilGrid;
            outer.Children.Add(utilBar);

            // 5. Status & Progress Footer
            Grid statusRow = new Grid();
            statusRow.Margin = new Thickness(2, 0, 2, 4);
            statusRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            statusRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(150) });

            _lblStatus = new TextBlock { Text = "就绪", FontSize = 12, Foreground = Palette.TextMuted, VerticalAlignment = VerticalAlignment.Center };
            _progBar = new ProgressBar { Height = 6, Minimum = 0, Maximum = 100, Value = 0, Background = Palette.BgCardInner, Foreground = Palette.Emerald, Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Center };
            Grid.SetColumn(_lblStatus, 0);
            Grid.SetColumn(_progBar, 1);
            statusRow.Children.Add(_lblStatus);
            statusRow.Children.Add(_progBar);
            outer.Children.Add(statusRow);

            // 5a. Update Notification Banner (hidden until a newer GitHub Release is detected)
            _updateBar = new Border();
            _updateBar.Background = new SolidColorBrush(Color.FromRgb(14, 38, 36));
            _updateBar.BorderBrush = Palette.Emerald;
            _updateBar.BorderThickness = new Thickness(1);
            _updateBar.CornerRadius = new CornerRadius(8);
            _updateBar.Padding = new Thickness(10, 6, 10, 6);
            _updateBar.Margin = new Thickness(0, 8, 0, 0);
            _updateBar.Visibility = Visibility.Collapsed;

            Grid updGrid = new Grid();
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _lblUpdateText = new TextBlock
            {
                Text = "",
                FontSize = 12,
                FontWeight = FontWeights.SemiBold,
                Foreground = new SolidColorBrush(Color.FromRgb(167, 243, 208)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };

            _btnHotUpdate = new Button
            {
                Content = "一键热更新",
                Background = Palette.EmeraldDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Emerald,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(11, 3, 11, 3),
                FontSize = 11.5,
                FontWeight = FontWeights.SemiBold,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 6, 0)
            };
            _btnHotUpdate.Click += delegate { OnHotUpdate(); };

            _btnUpdPage = MakeToolBtn("BtnOpenReleasePage", "发布页", new Thickness(0, 0, 6, 0));
            _btnUpdPage.Padding = new Thickness(9, 3, 9, 3);
            _btnUpdPage.FontSize = 11.5;
            _btnUpdPage.Click += delegate
            {
                try { Process.Start(_updateDownloadUrl); }
                catch { }
            };

            Button btnUpdDismiss = MakeToolBtn("BtnDismissUpdate", "忽略", new Thickness(0));
            btnUpdDismiss.Padding = new Thickness(8, 3, 8, 3);
            btnUpdDismiss.FontSize = 11.5;
            btnUpdDismiss.Click += delegate { _updateBar.Visibility = Visibility.Collapsed; };

            Grid.SetColumn(_lblUpdateText, 0);
            Grid.SetColumn(_btnHotUpdate, 1);
            Grid.SetColumn(_btnUpdPage, 2);
            Grid.SetColumn(btnUpdDismiss, 3);
            updGrid.Children.Add(_lblUpdateText);
            updGrid.Children.Add(_btnHotUpdate);
            updGrid.Children.Add(_btnUpdPage);
            updGrid.Children.Add(btnUpdDismiss);
            _updateBar.Child = updGrid;
            outer.Children.Add(_updateBar);

            // 5b. Non-commercial Anti-Resale Notice Bar
            Border noticeBar = new Border();
            noticeBar.Background = new SolidColorBrush(Color.FromRgb(23, 21, 16));
            noticeBar.BorderBrush = new SolidColorBrush(Color.FromRgb(120, 83, 24));
            noticeBar.BorderThickness = new Thickness(1);
            noticeBar.CornerRadius = new CornerRadius(8);
            noticeBar.Padding = new Thickness(10, 6, 10, 6);
            noticeBar.Margin = new Thickness(0, 8, 0, 0);

            Grid noticeGrid = new Grid();
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            TextBlock lblNotice = new TextBlock
            {
                Text = "本项目完全免费开源（PolyForm Noncommercial）· 严禁倒卖 · 如付费购得请立即退款 · github.com/duanyunlun/bd2-selfhost",
                FontSize = 11.5,
                Foreground = new SolidColorBrush(Color.FromRgb(251, 191, 36)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };
            lblNotice.ToolTip = lblNotice.Text;

            Button btnRepo = new Button
            {
                Content = "官方免费页",
                Background = Palette.AmberDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Amber,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 3, 10, 3),
                FontSize = 11,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 0, 0)
            };
            btnRepo.Click += delegate
            {
                try { Process.Start("https://github.com/duanyunlun/bd2-selfhost/releases"); }
                catch { }
            };

            Grid.SetColumn(lblNotice, 0);
            Grid.SetColumn(btnRepo, 1);
            noticeGrid.Children.Add(lblNotice);
            noticeGrid.Children.Add(btnRepo);
            noticeBar.Child = noticeGrid;
            outer.Children.Add(noticeBar);

            // 6. Collapsible Log Drawer
            _logDrawer = new Border();
            _logDrawer.Background = Palette.BgLog;
            _logDrawer.BorderBrush = Palette.BorderSub;
            _logDrawer.BorderThickness = new Thickness(1);
            _logDrawer.CornerRadius = new CornerRadius(8);
            _logDrawer.Padding = new Thickness(8);
            _logDrawer.Margin = new Thickness(0, 8, 0, 0);
            _logDrawer.Visibility = Visibility.Collapsed;

            _txtLog = new TextBox
            {
                Height = 165,
                IsReadOnly = true,
                AcceptsReturn = true,
                TextWrapping = TextWrapping.Wrap,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                Background = Brushes.Transparent,
                Foreground = Palette.TextMuted,
                BorderThickness = new Thickness(0),
                FontFamily = new FontFamily("Consolas, Microsoft YaHei UI"),
                FontSize = 11.5
            };
            _logDrawer.Child = _txtLog;
            outer.Children.Add(_logDrawer);

            Content = outer;
        }

        private Border MakePill(string initText, SolidColorBrush bg, SolidColorBrush fg, out TextBlock lbl)
        {
            Border b = new Border();
            b.Background = bg;
            b.BorderBrush = Palette.BorderSub;
            b.BorderThickness = new Thickness(1);
            b.CornerRadius = new CornerRadius(12);
            b.Padding = new Thickness(10, 4, 10, 4);
            lbl = new TextBlock { Text = initText, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = fg };
            b.Child = lbl;
            return b;
        }

        private Button MakeActionCard(string autoId, string tag, string titleText, string descText, string ctaText, SolidColorBrush accent, SolidColorBrush btnBg, Thickness margin)
        {
            Button btn = new Button();
            AutomationProperties.SetAutomationId(btn, autoId);
            btn.Margin = margin;
            btn.Padding = new Thickness(0);
            btn.Background = Palette.BgCard;
            btn.BorderBrush = Palette.BorderSub;
            btn.BorderThickness = new Thickness(1);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            btn.VerticalContentAlignment = VerticalAlignment.Stretch;
            btn.Cursor = Cursors.Hand;

            // Flat clean template preserving rounded corners & hover glow
            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory border = new FrameworkElementFactory(typeof(Border), "CardBorder");
            border.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            border.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            border.SetValue(Border.BorderThicknessProperty, new Thickness(1));
            border.SetValue(Border.CornerRadiusProperty, new CornerRadius(12));
            border.SetValue(Border.SnapsToDevicePixelsProperty, true);

            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Stretch);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Stretch);
            border.AppendChild(cp);
            tpl.VisualTree = border;

            Trigger hover = new Trigger { Property = Button.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BorderBrushProperty, accent, "CardBorder"));
            hover.Setters.Add(new Setter(Border.BackgroundProperty, Palette.BgCardInner, "CardBorder"));
            tpl.Triggers.Add(hover);

            Trigger disabled = new Trigger { Property = Button.IsEnabledProperty, Value = false };
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.55));
            tpl.Triggers.Add(disabled);

            btn.Template = tpl;

            Grid inner = new Grid();
            inner.Margin = new Thickness(16, 14, 16, 14);
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            inner.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Top pill + accent stripe
            StackPanel topRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
            Border stripe = new Border { Width = 4, Height = 16, CornerRadius = new CornerRadius(2), Background = accent, Margin = new Thickness(0, 0, 8, 0) };
            TextBlock tagLbl = new TextBlock { Text = tag, FontSize = 11.5, FontWeight = FontWeights.Bold, Foreground = accent, VerticalAlignment = VerticalAlignment.Center };
            topRow.Children.Add(stripe);
            topRow.Children.Add(tagLbl);
            Grid.SetRow(topRow, 0);
            inner.Children.Add(topRow);

            TextBlock h = new TextBlock
            {
                Text = titleText,
                FontSize = 16.5,
                FontWeight = FontWeights.Bold,
                Foreground = Palette.TextMain,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 8)
            };
            Grid.SetRow(h, 1);
            inner.Children.Add(h);

            TextBlock d = new TextBlock
            {
                Text = descText,
                FontSize = 12,
                Foreground = Palette.TextMuted,
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 18,
                Margin = new Thickness(0, 0, 0, 14)
            };
            Grid.SetRow(d, 2);
            inner.Children.Add(d);

            Border ctaPill = new Border();
            ctaPill.Background = btnBg;
            ctaPill.BorderBrush = accent;
            ctaPill.BorderThickness = new Thickness(1);
            ctaPill.CornerRadius = new CornerRadius(7);
            ctaPill.Padding = new Thickness(10, 7, 10, 7);
            TextBlock ctaTxt = new TextBlock
            {
                Text = ctaText,
                FontSize = 12.5,
                FontWeight = FontWeights.SemiBold,
                Foreground = Palette.TextMain,
                HorizontalAlignment = HorizontalAlignment.Center
            };
            ctaPill.Child = ctaTxt;
            Grid.SetRow(ctaPill, 3);
            inner.Children.Add(ctaPill);

            btn.Content = inner;
            return btn;
        }

        private Button MakeToolBtn(string autoId, string text, Thickness margin)
        {
            Button btn = new Button();
            AutomationProperties.SetAutomationId(btn, autoId);
            btn.Content = text;
            btn.Margin = margin;
            btn.Background = Palette.SlateBtn;
            btn.Foreground = Palette.TextMain;
            btn.BorderBrush = Palette.BorderSub;
            btn.BorderThickness = new Thickness(1);
            btn.Padding = new Thickness(11, 6, 11, 6);
            btn.FontSize = 12;
            btn.Cursor = Cursors.Hand;

            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory border = new FrameworkElementFactory(typeof(Border), "ToolBorder");
            border.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            border.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            border.SetValue(Border.BorderThicknessProperty, new Thickness(1));
            border.SetValue(Border.CornerRadiusProperty, new CornerRadius(6));
            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.MarginProperty, new TemplateBindingExtension(Button.PaddingProperty));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            border.AppendChild(cp);
            tpl.VisualTree = border;

            Trigger hover = new Trigger { Property = Button.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BorderBrushProperty, Palette.Sky, "ToolBorder"));
            tpl.Triggers.Add(hover);

            Trigger disabled = new Trigger { Property = Button.IsEnabledProperty, Value = false };
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.5));
            tpl.Triggers.Add(disabled);

            btn.Template = tpl;
            return btn;
        }

        private void ToggleLogDrawer(bool open)
        {
            _logOpen = open;
            _logDrawer.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
            _btnToggleLog.Content = open ? "运行日志 ▴" : "运行日志 ▾";
        }

        private void AppendLog(string line)
        {
            if (string.IsNullOrEmpty(line)) return;
            Dispatcher.BeginInvoke(new Action(delegate
            {
                string stamp = DateTime.Now.ToString("HH:mm:ss");
                _txtLog.AppendText(string.Format("[{0}] {1}\r\n", stamp, line));
                _txtLog.ScrollToEnd();
            }));
        }

        private void SetBusy(bool busy, string statusText)
        {
            Dispatcher.BeginInvoke(new Action(delegate
            {
                _busy = busy;
                _btnPrivate.IsEnabled = !busy;
                _btnOfficial.IsEnabled = !busy;
                _btnAdmin.IsEnabled = !busy;
                if (_btnModStudio != null) _btnModStudio.IsEnabled = !busy;
                _btnSrvRestart.IsEnabled = !busy;
                _btnSrvStop.IsEnabled = !busy;
                if (_btnModStudioStop != null) _btnModStudioStop.IsEnabled = !busy;
                _btnSettings.IsEnabled = !busy;
                _btnShortcut.IsEnabled = !busy;
                if (_btnCheckUpdate != null) _btnCheckUpdate.IsEnabled = !busy;
                if (_btnHotUpdate != null) _btnHotUpdate.IsEnabled = !busy;
                if (statusText != null) _lblStatus.Text = statusText;
                _progBar.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
                _progBar.IsIndeterminate = busy;
            }));
        }

        private void CheckUpdateAsync(bool userInitiated)
        {
            if (!userInitiated && _updateChecked) return;
            _updateChecked = true;
            if (userInitiated) _lblStatus.Text = "正在检查 GitHub 最新版本...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                Backend.UpdateCheckResult res = null;
                try { res = Backend.CheckUpdateInfo(_rootDir); }
                catch { }
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (res != null && res.HasUpdate && !string.IsNullOrEmpty(res.LatestVersion))
                    {
                        _latestUpdate = res;
                        _updateDownloadUrl = string.IsNullOrEmpty(res.Url)
                            ? "https://github.com/duanyunlun/bd2-selfhost/releases"
                            : res.Url;
                        string titlePart = string.IsNullOrEmpty(res.Title) ? "" : (" · " + res.Title);
                        _lblUpdateText.Text = string.Format(
                            "发现自建服新版本 v{0}（当前 v{1}）{2}",
                            res.LatestVersion,
                            res.CurrentVersion,
                            titlePart);
                        _updateBar.Visibility = Visibility.Visible;
                        if (userInitiated) _lblStatus.Text = "发现新版本 v" + res.LatestVersion + "，可点击上方「一键热更新」";
                        AppendLog("[版本检测] 发现新版本 v" + res.LatestVersion + " -> " + _updateDownloadUrl);
                    }
                    else if (res != null && !string.IsNullOrEmpty(res.LatestVersion))
                    {
                        _latestUpdate = res;
                        if (userInitiated)
                        {
                            _lblStatus.Text = "当前已是最新版本 v" + res.CurrentVersion;
                            MessageBox.Show(
                                this,
                                "当前已是最新版本 v" + res.CurrentVersion + "（远端最新：v" + res.LatestVersion + "）。",
                                "检查更新",
                                MessageBoxButton.OK,
                                MessageBoxImage.Information);
                        }
                        AppendLog("[版本检测] 当前已是最新版本 v" + res.CurrentVersion + " (GitHub: v" + res.LatestVersion + ")");
                    }
                    else if (userInitiated)
                    {
                        _lblStatus.Text = "未能连接到 GitHub 版本检查接口";
                        MessageBox.Show(
                            this,
                            "未能连接到 GitHub 检查更新，请确认网络或代理后重试。",
                            "检查更新失败",
                            MessageBoxButton.OK,
                            MessageBoxImage.Warning);
                    }
                }));
            });
        }

        private void OnManualCheckUpdate()
        {
            if (_busy) return;
            CheckUpdateAsync(true);
        }

        private void OnHotUpdate()
        {
            if (_busy) return;
            Backend.UpdateCheckResult upd = _latestUpdate;
            if (upd == null || string.IsNullOrEmpty(upd.UpdateZipUrl))
            {
                MessageBox.Show(this, "尚未获取到热更新补丁地址，请先点击「检查更新」或前往发布页下载。", "无法热更新", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }

            try
            {
                Process[] gameProcs = Process.GetProcessesByName("BrownDust II");
                if (gameProcs != null && gameProcs.Length > 0)
                {
                    MessageBox.Show(
                        this,
                        "检测到游戏客户端 BrownDust II.exe 正在运行，可能会占用 BepInEx 插件 DLL。\n\n请先关闭游戏客户端后再点击「一键热更新」。",
                        "请先关闭游戏",
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    return;
                }
            }
            catch { }

            MessageBoxResult confirm = MessageBox.Show(
                this,
                string.Format(
                    "即将在线热更新自建服至 v{0}（增量补丁约 1~2 MB）：\n\n" +
                    "• 严格保留你的所有存档数据库、账号、配置与热更缓存\n" +
                    "• 更新前将自动停止本地服务端，完成后自动重启启动器\n\n" +
                    "是否立即开始热更新？",
                    upd.LatestVersion),
                "一键热更新确认",
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (confirm != MessageBoxResult.Yes) return;

            SetBusy(true, "正在准备热更新至 v" + upd.LatestVersion + "...");
            AppendLog("=== 开始一键热更新: v" + upd.CurrentVersion + " -> v" + upd.LatestVersion + " ===");

            ThreadPool.QueueUserWorkItem(delegate
            {
                string tmpZip = Path.Combine(
                    Path.GetTempPath(),
                    "BD2SelfHost-v" + (upd.LatestVersion ?? "latest") + "-Update.zip");
                try
                {
                    if (Backend.IsPortOpen("127.0.0.1", 443, 200) || Backend.IsPortOpen("127.0.0.1", 8899, 200))
                    {
                        AppendLog("[热更新] 正在停止本地服务端...");
                        string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                        if (File.Exists(srvCtrl))
                        {
                            Backend.RunPsStreaming(_psExe, srvCtrl, "-Action stop", _rootDir, delegate(string l) { AppendLog(l); });
                        }
                    }

                    string expectedSha = "";
                    if (!string.IsNullOrEmpty(upd.Sha256SumsUrl))
                    {
                        AppendLog("[热更新] 正在获取 SHA256SUMS.txt 校验清单...");
                        string sumsText = Backend.DownloadTextWithFallback(upd.Sha256SumsUrl, AppendLog);
                        string zipFileName = Path.GetFileName(new Uri(upd.UpdateZipUrl).AbsolutePath);
                        expectedSha = Backend.ParseExpectedSha256(sumsText, zipFileName);
                        if (!string.IsNullOrEmpty(expectedSha))
                        {
                            AppendLog("[热更新] 已匹配远端校验值 (" + zipFileName + "): " + expectedSha);
                        }
                    }

                    Backend.DownloadFileWithFallback(
                        upd.UpdateZipUrl,
                        tmpZip,
                        delegate(int pct, long got, long total)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate
                            {
                                _progBar.Visibility = Visibility.Visible;
                                if (pct >= 0)
                                {
                                    _progBar.IsIndeterminate = false;
                                    _progBar.Value = pct;
                                    _lblStatus.Text = string.Format("正在下载热更新包 v{0}... {1}% ({2:N0} KB)", upd.LatestVersion, pct, got / 1024);
                                }
                                else
                                {
                                    _progBar.IsIndeterminate = true;
                                    _lblStatus.Text = string.Format("正在下载热更新包 v{0}... ({1:N0} KB)", upd.LatestVersion, got / 1024);
                                }
                            }));
                        },
                        AppendLog);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _progBar.IsIndeterminate = true;
                        _lblStatus.Text = "正在校验并应用热更新...";
                    }));

                    Backend.PrepareAndLaunchHotUpdate(_rootDir, _psExe, tmpZip, expectedSha, false, AppendLog, true);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        if (_pollTimer != null) _pollTimer.Stop();
                        Application.Current.Shutdown(0);
                    }));
                }
                catch (Exception ex)
                {
                    try { if (File.Exists(tmpZip)) File.Delete(tmpZip); } catch { }
                    AppendLog("[热更新失败] " + ex.Message);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        SetBusy(false, "热更新失败");
                        ToggleLogDrawer(true);
                        MessageBoxResult openPage = MessageBox.Show(
                            this,
                            "在线热更新失败：\n" + ex.Message + "\n\n是否打开 GitHub Release 页面手动下载安装包（同样会保留你的存档）？",
                            "热更新失败",
                            MessageBoxButton.YesNo,
                            MessageBoxImage.Error);
                        if (openPage == MessageBoxResult.Yes)
                        {
                            try { Process.Start(_updateDownloadUrl); }
                            catch { }
                        }
                    }));
                }
            });
        }

        private void RefreshStatusAsync()
        {
            if (System.Threading.Interlocked.CompareExchange(ref _refreshInFlight, 1, 0) != 0) return;
            ThreadPool.QueueUserWorkItem(delegate
            {
                LauncherEnv env = null;
                string errMsg = null;
                try { env = Backend.QueryEnv(_rootDir, _psExe); }
                catch (Exception ex) { errMsg = ex.Message; }
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    System.Threading.Interlocked.Exchange(ref _refreshInFlight, 0);
                    if (env != null)
                    {
                        _env = env;
                        ApplyEnvToUi(env);
                    }
                    else if (!string.IsNullOrEmpty(errMsg))
                    {
                        AppendLog("[状态检测异常] " + errMsg);
                        if (_env == null)
                        {
                            _pillMode.Text = "模式：检测异常";
                            _pillServer.Text = "服务端：检测异常";
                            _pillGame.Text = "游戏：检测异常";
                            if (_pillStudio != null) _pillStudio.Text = "改图台：检测异常";
                        }
                        _lblSummary.Text = "环境检测失败：" + errMsg;
                        _lblSummary.Foreground = Palette.Amber;
                    }
                }));
            });
        }

        private void ApplyEnvToUi(LauncherEnv env)
        {
            if (env.Mode == "private")
            {
                _pillMode.Text = "模式：自建服";
                _pillMode.Foreground = Palette.Emerald;
                _pillModeWrap.Background = Palette.EmeraldDark;
                _pillModeWrap.BorderBrush = Palette.Emerald;
            }
            else if (env.Mode == "official")
            {
                _pillMode.Text = "模式：官服";
                _pillMode.Foreground = Palette.Sky;
                _pillModeWrap.Background = Palette.SkyDark;
                _pillModeWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillMode.Text = "模式：待确认";
                _pillMode.Foreground = Palette.Amber;
                _pillModeWrap.Background = Palette.AmberDark;
                _pillModeWrap.BorderBrush = Palette.Amber;
            }

            if (env.ServerRunning)
            {
                _pillServer.Text = "服务端：运行中";
                _pillServer.Foreground = Palette.Emerald;
                _pillServerWrap.Background = Palette.EmeraldDark;
                _pillServerWrap.BorderBrush = Palette.Emerald;
            }
            else
            {
                _pillServer.Text = "服务端：未启动";
                _pillServer.Foreground = Palette.TextMuted;
                _pillServerWrap.Background = Palette.BgCardInner;
                _pillServerWrap.BorderBrush = Palette.BorderSub;
            }

            if (env.GameRunning)
            {
                _pillGame.Text = "游戏：运行中";
                _pillGame.Foreground = Palette.Sky;
                _pillGameWrap.Background = Palette.SkyDark;
                _pillGameWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillGame.Text = "游戏：未运行";
                _pillGame.Foreground = Palette.TextMuted;
                _pillGameWrap.Background = Palette.BgCardInner;
                _pillGameWrap.BorderBrush = Palette.BorderSub;
            }

            if (_pillStudio != null && _pillStudioWrap != null)
            {
                if (env.ModStudioRunning && env.ComfyUiRunning)
                {
                    _pillStudio.Text = "改图台+AI：运行中";
                    _pillStudio.Foreground = Palette.Emerald;
                    _pillStudioWrap.Background = Palette.EmeraldDark;
                    _pillStudioWrap.BorderBrush = Palette.Emerald;
                }
                else if (env.ModStudioRunning)
                {
                    _pillStudio.Text = "改图台：运行中";
                    _pillStudio.Foreground = Palette.Emerald;
                    _pillStudioWrap.Background = Palette.EmeraldDark;
                    _pillStudioWrap.BorderBrush = Palette.Emerald;
                }
                else if (env.ComfyUiRunning)
                {
                    _pillStudio.Text = "ComfyUI：运行中";
                    _pillStudio.Foreground = Palette.Amber;
                    _pillStudioWrap.Background = Palette.AmberDark;
                    _pillStudioWrap.BorderBrush = Palette.Amber;
                }
                else
                {
                    _pillStudio.Text = "改图台：未启动";
                    _pillStudio.Foreground = Palette.TextMuted;
                    _pillStudioWrap.Background = Palette.BgCardInner;
                    _pillStudioWrap.BorderBrush = Palette.BorderSub;
                }
            }

            if (!env.GameDirOk)
            {
                _lblSummary.Text = "尚未检测到游戏目录 (BrownDust II.exe)，请点击「环境自检与设置」指定路径。";
                _lblSummary.Foreground = Palette.Amber;
            }
            else if (env.ServerRunning && !string.IsNullOrEmpty(env.SummaryLine))
            {
                _lblSummary.Text = env.SummaryLine;
                _lblSummary.Foreground = Palette.TextMain;
            }
            else if (env.ServerRunning)
            {
                _lblSummary.Text = "本地服务端正在运行（443 + 8899），点击「服务端管理后台」即可打开控制台。";
                _lblSummary.Foreground = Palette.TextMain;
            }
            else
            {
                _lblSummary.Text = "本地服务端未启动 — 点击「打开自建服客户端」或「服务端管理后台」时将自动启动。";
                _lblSummary.Foreground = Palette.TextMuted;
            }

            if (env.AllReady)
            {
                _lblEnvBadge.Text = "✓ 环境已就绪";
                _lblEnvBadge.Foreground = Palette.Emerald;
            }
            else
            {
                _lblEnvBadge.Text = "! 建议先初始化环境";
                _lblEnvBadge.Foreground = Palette.Amber;
            }
        }

        private string PromptPickGameDirOnUi()
        {
            while (true)
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "请选择棕色尘埃2游戏安装目录（含 BrownDust II.exe）";
                    if (_env != null && !string.IsNullOrEmpty(_env.GameDir) && Directory.Exists(_env.GameDir))
                    {
                        dlg.SelectedPath = _env.GameDir;
                    }
                    if (dlg.ShowDialog() != System.Windows.Forms.DialogResult.OK)
                    {
                        return null;
                    }
                    string picked = (dlg.SelectedPath ?? "").Trim();
                    if (!string.IsNullOrEmpty(picked) && File.Exists(Path.Combine(picked, "BrownDust II.exe")))
                    {
                        string oldGd, oldCd, oldPy;
                        bool oldSkip;
                        Backend.LoadLocalConfig(_rootDir, out oldGd, out oldCd, out oldPy, out oldSkip);
                        Backend.SaveLocalConfig(_rootDir, picked, oldCd, oldPy, oldSkip);
                        if (_env != null)
                        {
                            _env.GameDir = picked;
                            _env.GameDirOk = true;
                        }
                        AppendLog("已选择游戏目录: " + picked);
                        return picked;
                    }
                    MessageBoxResult retry = MessageBox.Show(
                        this,
                        "所选目录中未找到 BrownDust II.exe：\n" + picked + "\n\n请重新选择包含 BrownDust II.exe 的游戏安装目录。",
                        "目录无效",
                        MessageBoxButton.OKCancel,
                        MessageBoxImage.Warning);
                    if (retry != MessageBoxResult.OK) return null;
                }
            }
        }

        // Returns: 0 = proceed directly, 1 = user wants auto-init, 2 = game dir changed (re-query env), -1 = cancel
        private int PromptEnvironmentBeforePrivateLaunch()
        {
            bool pickedDir = false;
            if (!_env.GameDirOk)
            {
                string picked = PromptPickGameDirOnUi();
                if (string.IsNullOrEmpty(picked)) return -1;
                pickedDir = true;
            }
            if (pickedDir) return 2;
            if (!_env.AllReady)
            {
                if (!_env.PythonOk)
                {
                    MessageBox.Show(
                        this,
                        "未检测到可用的内置 Python 3.10+ 运行时（含 pycryptodome）。\n请使用完整打包版，或在「环境自检与设置」中指定 Python 路径。",
                        "缺少 Python 运行时",
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    OnOpenSettings();
                    return -1;
                }
                MessageBoxResult r = MessageBox.Show(
                    this,
                    "首次在当前电脑运行需要自动完成环境配置（安装本地证书与隔离存档，系统弹出管理员授权请点「是」），完成后将自动启动游戏。\n\n是否立即开始？",
                    "首次运行环境准备",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Question);
                if (r == MessageBoxResult.Yes) return 1;
                return -1;
            }
            return 0;
        }

        private void ReportBgFailure(string actionName, Exception ex)
        {
            AppendLog("[ERR] " + actionName + ": " + ex);
            Dispatcher.BeginInvoke(new Action(delegate
            {
                SetBusy(false, actionName + "失败：" + ex.Message);
                ToggleLogDrawer(true);
                MessageBox.Show(this, actionName + "失败：\n\n" + ex.Message, actionName + "失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }));
        }

        private void OnLaunchPrivate()
        {
            if (_busy) return;
            SetBusy(true, "正在检测运行环境...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    if (_env == null)
                    {
                        LauncherEnv pre = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate { _env = pre; ApplyEnvToUi(pre); }));
                    }

                    int promptChoice = 0;
                    Dispatcher.Invoke(new Action(delegate { promptChoice = PromptEnvironmentBeforePrivateLaunch(); }));
                    if (promptChoice == 2)
                    {
                        LauncherEnv afterPick = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate
                        {
                            _env = afterPick;
                            ApplyEnvToUi(afterPick);
                            promptChoice = PromptEnvironmentBeforePrivateLaunch();
                        }));
                    }
                    if (promptChoice < 0)
                    {
                        SetBusy(false, "就绪");
                        return;
                    }

                    if (promptChoice == 1)
                    {
                        SetBusy(true, "正在执行环境初始化...");
                        AppendLog("=== 首次使用：执行一键环境初始化 ===");
                        string setupScript = Path.Combine(_rootDir, "launcher", "setup_env.ps1");
                        string initArgs = string.Format("-Action init -GameDir \"{0}\"", _env.GameDir);
                        if (!string.IsNullOrEmpty(_env.CacheDir)) initArgs += string.Format(" -CacheDir \"{0}\"", _env.CacheDir);
                        if (!string.IsNullOrEmpty(_env.PythonExe)) initArgs += string.Format(" -PythonExe \"{0}\"", _env.PythonExe);
                        int initCode = Backend.RunPsStreaming(_psExe, setupScript, initArgs, _rootDir, delegate(string l) { AppendLog(l); });
                        LauncherEnv postInit = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate { _env = postInit; ApplyEnvToUi(postInit); }));
                        if (initCode != 0)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate
                            {
                                SetBusy(false, "初始化未完全通过，请查看日志");
                                ToggleLogDrawer(true);
                                MessageBox.Show(this, "环境初始化返回错误（退出码 " + initCode + "），请查看下方运行日志。", "初始化失败", MessageBoxButton.OK, MessageBoxImage.Error);
                            }));
                            return;
                        }
                    }

                    SetBusy(true, "正在切换至自建服并启动客户端...");
                    AppendLog("=== 开始启动自建服客户端 ===");
                    string script = Path.Combine(_rootDir, "client", "launch.ps1");
                    string gd = (_env != null && !string.IsNullOrEmpty(_env.GameDir)) ? _env.GameDir : "";
                    string args = string.IsNullOrEmpty(gd) ? "-Mode private -NoPause" : string.Format("-Mode private -NoPause -GameDir \"{0}\"", gd);
                    int code = Backend.RunPsStreaming(_psExe, script, args, _rootDir, delegate(string l)
                    {
                        AppendLog(l);
                        string trimmed = l.Trim();
                        if (trimmed.Length > 0 && trimmed.Length < 80)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate { _lblStatus.Text = trimmed; }));
                        }
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "自建服客户端已启动！" : "启动自建服失败（退出码 " + code + "）");
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "启动自建服客户端失败（退出码 " + code + "），请查看下方运行日志。", "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动自建服客户端", ex);
                }
            });
        }

        private void OnLaunchOfficial()
        {
            if (_busy) return;
            if (_env != null && !_env.GameDirOk)
            {
                string picked = PromptPickGameDirOnUi();
                if (string.IsNullOrEmpty(picked)) return;
            }
            SetBusy(true, "正在还原官方原版并启动官服客户端...");
            AppendLog("=== 开始启动官服客户端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string script = Path.Combine(_rootDir, "client", "launch.ps1");
                    string gd = (_env != null && !string.IsNullOrEmpty(_env.GameDir)) ? _env.GameDir : "";
                    string args = string.IsNullOrEmpty(gd) ? "-Mode official -NoPause" : string.Format("-Mode official -NoPause -GameDir \"{0}\"", gd);
                    int code = Backend.RunPsStreaming(_psExe, script, args, _rootDir, delegate(string l)
                    {
                        AppendLog(l);
                        string trimmed = l.Trim();
                        if (trimmed.Length > 0 && trimmed.Length < 80)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate { _lblStatus.Text = trimmed; }));
                        }
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "官服客户端已启动！" : "启动官服失败（退出码 " + code + "）");
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "启动官服客户端失败（退出码 " + code + "），请查看下方运行日志。", "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动官服客户端", ex);
                }
            });
        }

        private void OnOpenAdmin()
        {
            if (_busy) return;
            SetBusy(true, "正在检查本地服务端与管理后台...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    int code = 0;
                    if (!Backend.IsPortOpen("127.0.0.1", 8899, 250) || !Backend.IsPortOpen("127.0.0.1", 443, 250))
                    {
                        AppendLog("=== 自动启动本地服务端（443 + 8899）===");
                        string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                        code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action start", _rootDir, delegate(string l) { AppendLog(l); });
                    }

                    bool up = false;
                    if (code == 0)
                    {
                        for (int i = 0; i < 20; i++)
                        {
                            if (Backend.IsPortOpen("127.0.0.1", 8899, 300)) { up = true; break; }
                            Thread.Sleep(250);
                        }
                    }
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        if (up)
                        {
                            try
                            {
                                Process.Start(new ProcessStartInfo("http://127.0.0.1:8899/admin") { UseShellExecute = true });
                                AppendLog("已在浏览器打开管理后台: http://127.0.0.1:8899/admin");
                                SetBusy(false, "已打开服务端管理后台");
                            }
                            catch (Exception ex)
                            {
                                AppendLog("打开浏览器失败: " + ex.Message);
                                SetBusy(false, "打开浏览器失败");
                            }
                        }
                        else
                        {
                            SetBusy(false, "服务端启动失败，请查看日志");
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "本地服务端未能监听 8899 端口，请检查运行日志或 server\\logs\\stderr443.log。", "服务端启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("打开管理后台", ex);
                }
            });
        }

        private void OnRestartServer()
        {
            if (_busy) return;
            SetBusy(true, "正在启动/重启服务端...");
            AppendLog("=== 启动 / 重启服务端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                    int code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action restart", _rootDir, delegate(string l) { AppendLog(l); });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "服务端已就绪 (443 + 8899)" : "服务端重启失败（退出码 " + code + "）");
                        if (code != 0) ToggleLogDrawer(true);
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动/重启服务端", ex);
                }
            });
        }

        private void OnStopServer()
        {
            if (_busy) return;
            SetBusy(true, "正在停止服务端...");
            AppendLog("=== 停止服务端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                    int code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action stop", _rootDir, delegate(string l) { AppendLog(l); });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "服务端已停止" : "停止服务端失败");
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("停止服务端", ex);
                }
            });
        }

        private void OnOpenModStudio()
        {
            if (_busy) return;
            SetBusy(true, "正在启动 MOD 改图工作台 (8199)...");
            AppendLog("=== 启动 / 打开 MOD 改图工作台 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string summary;
                    string errDetail;
                    int code = Backend.StartModStudio(_rootDir, _psExe, true, delegate(string l) { AppendLog(l); }, out summary, out errDetail);
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        if (code == 0)
                        {
                            SetBusy(false, summary);
                        }
                        else
                        {
                            SetBusy(false, "改图工作台启动失败");
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "启动 BD2 MOD 改图工作台失败：\n\n" + errDetail, "改图工作台启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动改图工作台", ex);
                }
            });
        }

        private void OnStopModStudio()
        {
            if (_busy) return;
            SetBusy(true, "正在停止 MOD 改图工作台与 ComfyUI...");
            AppendLog("=== 停止 MOD 改图工作台与 ComfyUI ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string summary;
                    string errDetail;
                    int code = Backend.StopModStudio(_rootDir, _psExe, delegate(string l) { AppendLog(l); }, out summary, out errDetail);
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        if (code == 0)
                        {
                            SetBusy(false, summary);
                        }
                        else
                        {
                            SetBusy(false, "停止改图工作台失败");
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "停止 BD2 MOD 改图工作台失败：\n\n" + errDetail, "停止失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("停止改图工作台", ex);
                }
            });
        }

        private void OnCreateShortcut()
        {
            if (_busy) return;
            SetBusy(true, "正在创建桌面快捷方式...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string scScript = Path.Combine(_rootDir, "launcher", "create_launcher_shortcut.ps1");
                    string stdout, stderr;
                    int code = Backend.RunPsCapture(_psExe, scScript, "", out stdout, out stderr);
                    AppendLog(stdout);
                    if (!string.IsNullOrEmpty(stderr)) AppendLog("[ERR] " + stderr);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        string okStatus = _hasModStudio
                            ? "已创建 3 个桌面快捷方式（启动器 + 改图台启/停）"
                            : "已创建桌面快捷方式「棕色尘埃2 启动器」";
                        SetBusy(false, code == 0 ? okStatus : "创建快捷方式失败");
                        if (code == 0)
                        {
                            string msg = _hasModStudio
                                ? "已在桌面创建以下快捷方式：\n• 「棕色尘埃2 启动器」\n• 「启动 BD2 改图工作台」\n• 「停止 BD2 改图工作台」\n\n全部直接通过 BD2Launcher.exe 执行，安全无弹窗！"
                                : "已在桌面创建快捷方式「棕色尘埃2 启动器」。\n以后只需双击这一个图标即可切换与启动！";
                            MessageBox.Show(this, msg, "创建成功", MessageBoxButton.OK, MessageBoxImage.Information);
                        }
                        else
                        {
                            ToggleLogDrawer(true);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("创建桌面快捷方式", ex);
                }
            });
        }

        private void OnOpenSettings()
        {
            SettingsWindow dlg = new SettingsWindow(this, _rootDir, _psExe, _env, AppendLog, delegate { RefreshStatusAsync(); });
            dlg.ShowDialog();
        }
    }
}
