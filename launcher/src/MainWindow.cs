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
        private bool _officialChecked;
        private OfficialUpdateResult _latestOfficial;

        private sealed class ActionCardRefs
        {
            public Button Button;
            public TextBlock Tag;
            public TextBlock Title;
            public TextBlock Desc;
            public TextBlock Cta;
        }

        private TextBlock _lblBrandTitle;
        private TextBlock _lblBrandSub;
        private Button _btnToggleLang;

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
        private Button _btnUpdDismiss;
        private Border _officialBar;
        private TextBlock _lblOfficialText;
        private Button _btnOfficialAction;
        private Button _btnOfficialDismiss;
        private TextBlock _lblNotice;
        private Button _btnRepo;

        private ActionCardRefs _cardPrivate;
        private ActionCardRefs _cardOfficial;
        private ActionCardRefs _cardAdmin;
        private ActionCardRefs _cardModStudio;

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
        private Button _btnCheckOfficial;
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

            Title = I18n.T("棕色尘埃2 · 单机自建服启动器", "Brown Dust II · Self-Hosted Launcher");
            Width = _hasModStudio ? 1020 : 880;
            MinWidth = _hasModStudio ? 960 : 820;
            Height = 470;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.CanMinimize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Palette.BgWindow;
            FontFamily = I18n.UiFont();
            Foreground = Palette.TextMain;

            string icoPath = Path.Combine(_rootDir, "client", "assets", "private.ico");
            if (File.Exists(icoPath))
            {
                try { Icon = BitmapFrame.Create(new Uri(icoPath, UriKind.Absolute)); } catch { }
            }

            BuildUi();

            Loaded += delegate
            {
                AppendLog(I18n.F("启动器已就绪 (v{0}) · 根目录: {1} · PS: {2}", "Launcher ready (v{0}) · Root: {1} · PS: {2}", _localVersion, _rootDir, _psExe));
                RefreshStatusAsync();
                CheckUpdateAsync(false);
                CheckOfficialUpdateAsync(false);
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
            _lblBrandTitle = new TextBlock
            {
                Text = "",
                FontSize = 22,
                FontWeight = FontWeights.Bold,
                Foreground = Palette.TextMain
            };
            _lblBrandSub = new TextBlock
            {
                Text = "",
                FontSize = 12,
                Foreground = Palette.TextMuted,
                Margin = new Thickness(0, 3, 0, 0)
            };
            brand.Children.Add(_lblBrandTitle);
            brand.Children.Add(_lblBrandSub);
            Grid.SetColumn(brand, 0);
            header.Children.Add(brand);

            StackPanel pills = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _pillModeWrap   = MakePill("", Palette.BgCardInner, Palette.TextMuted, out _pillMode);
            _pillServerWrap = MakePill("", Palette.BgCardInner, Palette.TextMuted, out _pillServer);
            _pillGameWrap   = MakePill("", Palette.BgCardInner, Palette.TextMuted, out _pillGame);
            _pillModeWrap.Margin = new Thickness(0, 0, 8, 0);
            _pillServerWrap.Margin = new Thickness(0, 0, 8, 0);
            _pillGameWrap.Margin = new Thickness(0, 0, 8, 0);
            pills.Children.Add(_pillModeWrap);
            pills.Children.Add(_pillServerWrap);
            pills.Children.Add(_pillGameWrap);
            if (_hasModStudio)
            {
                _pillStudioWrap = MakePill("", Palette.BgCardInner, Palette.TextMuted, out _pillStudio);
                _pillStudioWrap.Margin = new Thickness(0, 0, 8, 0);
                pills.Children.Add(_pillStudioWrap);
            }
            _btnToggleLang = MakeToolBtn("BtnToggleLang", "EN", new Thickness(0));
            _btnToggleLang.Padding = new Thickness(9, 4, 9, 4);
            _btnToggleLang.FontSize = 11.5;
            _btnToggleLang.FontWeight = FontWeights.SemiBold;
            _btnToggleLang.BorderBrush = Palette.Sky;
            _btnToggleLang.Click += delegate
            {
                string newLang = I18n.Toggle();
                Backend.SaveLanguageConfig(_rootDir, newLang);
                ApplyLanguage();
            };
            pills.Children.Add(_btnToggleLang);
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

            _cardPrivate = MakeActionCard(
                "BtnLaunchPrivate", "", "", "", "",
                Palette.Emerald, Palette.EmeraldDark,
                new Thickness(0, 0, 7, 0));
            _btnPrivate = _cardPrivate.Button;
            _btnPrivate.Click += delegate { OnLaunchPrivate(); };

            _cardOfficial = MakeActionCard(
                "BtnLaunchOfficial", "", "", "", "",
                Palette.Sky, Palette.SkyDark,
                new Thickness(5, 0, 5, 0));
            _btnOfficial = _cardOfficial.Button;
            _btnOfficial.Click += delegate { OnLaunchOfficial(); };

            _cardAdmin = MakeActionCard(
                "BtnOpenAdmin", "", "", "", "",
                Palette.Violet, Palette.VioletDark,
                _hasModStudio ? new Thickness(5, 0, 5, 0) : new Thickness(7, 0, 0, 0));
            _btnAdmin = _cardAdmin.Button;
            _btnAdmin.Click += delegate { OnOpenAdmin(); };

            cards.Children.Add(_btnPrivate);
            cards.Children.Add(_btnOfficial);
            cards.Children.Add(_btnAdmin);
            if (_hasModStudio)
            {
                _cardModStudio = MakeActionCard(
                    "BtnOpenModStudio", "", "", "", "",
                    Palette.Amber, Palette.AmberDark,
                    new Thickness(7, 0, 0, 0));
                _btnModStudio = _cardModStudio.Button;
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

            _btnCheckOfficial = MakeToolBtn("BtnCheckOfficial", "查官服更新", new Thickness(0, 0, 8, 0));
            _btnCheckOfficial.Click += delegate { OnManualCheckOfficial(); };

            leftBtns.Children.Add(_btnSrvRestart);
            leftBtns.Children.Add(_btnSrvStop);
            if (_btnModStudioStop != null) leftBtns.Children.Add(_btnModStudioStop);
            leftBtns.Children.Add(_btnSettings);
            leftBtns.Children.Add(_btnShortcut);
            leftBtns.Children.Add(_btnCheckUpdate);
            leftBtns.Children.Add(_btnCheckOfficial);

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

            _btnUpdDismiss = MakeToolBtn("BtnDismissUpdate", "", new Thickness(0));
            _btnUpdDismiss.Padding = new Thickness(8, 3, 8, 3);
            _btnUpdDismiss.FontSize = 11.5;
            _btnUpdDismiss.Click += delegate { _updateBar.Visibility = Visibility.Collapsed; };

            Grid.SetColumn(_lblUpdateText, 0);
            Grid.SetColumn(_btnHotUpdate, 1);
            Grid.SetColumn(_btnUpdPage, 2);
            Grid.SetColumn(_btnUpdDismiss, 3);
            updGrid.Children.Add(_lblUpdateText);
            updGrid.Children.Add(_btnHotUpdate);
            updGrid.Children.Add(_btnUpdPage);
            updGrid.Children.Add(_btnUpdDismiss);
            _updateBar.Child = updGrid;
            outer.Children.Add(_updateBar);

            // 5a-2. Official Server Update Banner (hidden until official client/hotfix update is detected)
            _officialBar = new Border();
            _officialBar.Background = new SolidColorBrush(Color.FromRgb(32, 24, 14));
            _officialBar.BorderBrush = Palette.Amber;
            _officialBar.BorderThickness = new Thickness(1);
            _officialBar.CornerRadius = new CornerRadius(8);
            _officialBar.Padding = new Thickness(10, 6, 10, 6);
            _officialBar.Margin = new Thickness(0, 8, 0, 0);
            _officialBar.Visibility = Visibility.Collapsed;

            Grid offGrid = new Grid();
            offGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            offGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            offGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _lblOfficialText = new TextBlock
            {
                Text = "",
                FontSize = 12,
                FontWeight = FontWeights.SemiBold,
                Foreground = new SolidColorBrush(Color.FromRgb(253, 230, 138)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };

            _btnOfficialAction = new Button
            {
                Content = "",
                Background = Palette.AmberDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Amber,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(11, 3, 11, 3),
                FontSize = 11.5,
                FontWeight = FontWeights.SemiBold,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 6, 0)
            };
            AutomationProperties.SetAutomationId(_btnOfficialAction, "BtnOfficialAction");
            _btnOfficialAction.Click += delegate { OnOfficialBannerAction(); };

            _btnOfficialDismiss = MakeToolBtn("BtnDismissOfficial", "", new Thickness(0));
            _btnOfficialDismiss.Padding = new Thickness(8, 3, 8, 3);
            _btnOfficialDismiss.FontSize = 11.5;
            _btnOfficialDismiss.Click += delegate { _officialBar.Visibility = Visibility.Collapsed; };

            Grid.SetColumn(_lblOfficialText, 0);
            Grid.SetColumn(_btnOfficialAction, 1);
            Grid.SetColumn(_btnOfficialDismiss, 2);
            offGrid.Children.Add(_lblOfficialText);
            offGrid.Children.Add(_btnOfficialAction);
            offGrid.Children.Add(_btnOfficialDismiss);
            _officialBar.Child = offGrid;
            outer.Children.Add(_officialBar);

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

            _lblNotice = new TextBlock
            {
                Text = "",
                FontSize = 11.5,
                Foreground = new SolidColorBrush(Color.FromRgb(251, 191, 36)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };

            _btnRepo = new Button
            {
                Content = "",
                Background = Palette.AmberDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Amber,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 3, 10, 3),
                FontSize = 11,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 0, 0)
            };
            _btnRepo.Click += delegate
            {
                try { Process.Start("https://github.com/duanyunlun/bd2-selfhost/releases"); }
                catch { }
            };

            Grid.SetColumn(_lblNotice, 0);
            Grid.SetColumn(_btnRepo, 1);
            noticeGrid.Children.Add(_lblNotice);
            noticeGrid.Children.Add(_btnRepo);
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
            ApplyLanguage();
        }

        private void ApplyLanguage()
        {
            Title = I18n.T("棕色尘埃2 · 单机自建服启动器", "Brown Dust II · Self-Hosted Launcher");
            FontFamily = I18n.UiFont();

            if (_lblBrandTitle != null)
            {
                _lblBrandTitle.Text = I18n.T("棕色尘埃2 · 启动器", "Brown Dust II · Launcher");
            }
            if (_lblBrandSub != null)
            {
                _lblBrandSub.Text = I18n.T(
                    "官服 / 单机自建服一键无损切换 · 存档完全隔离 · v" + _localVersion,
                    "Lossless Official / Private Server Switch · Isolated Saves · v" + _localVersion);
            }
            if (_btnToggleLang != null)
            {
                _btnToggleLang.Content = I18n.T("EN", "中文");
                _btnToggleLang.ToolTip = I18n.T("Switch UI to English", "切换界面为简体中文");
            }

            if (_cardPrivate != null)
            {
                _cardPrivate.Tag.Text = I18n.T("自建服单机", "Private Server");
                _cardPrivate.Title.Text = I18n.T("打开自建服客户端", "Launch Private Client");
                _cardPrivate.Desc.Text = I18n.T(
                    "自动同步热更并启动本地服务端 443，全角色/全卡带/离线畅玩。",
                    "Syncs hotfixes and starts local server (:443) for offline singleplayer play.");
                _cardPrivate.Cta.Text = I18n.T("点击启动自建服", "Start Private Server");
            }
            if (_cardOfficial != null)
            {
                _cardOfficial.Tag.Text = I18n.T("官方服务器", "Official Server");
                _cardOfficial.Title.Text = I18n.T("打开官服客户端", "Launch Official Client");
                _cardOfficial.Desc.Text = I18n.T(
                    "自动还原官方原版 DLL 并切回官服存档，安全登录与更新。",
                    "Restores clean official DLL & profile for safe login and updates.");
                _cardOfficial.Cta.Text = I18n.T("点击启动官服", "Start Official Game");
            }
            if (_cardAdmin != null)
            {
                _cardAdmin.Tag.Text = I18n.T("Web 管理后台", "Web Admin");
                _cardAdmin.Title.Text = I18n.T("服务端管理后台", "Admin Console");
                _cardAdmin.Desc.Text = I18n.T(
                    "未启动服务端时自动拉起并在浏览器打开（存档 / 邮件 / 抽卡 / 活动）。",
                    "Auto-starts server and opens browser console (saves / mail / gacha / events).");
                _cardAdmin.Cta.Text = I18n.T("打开管理控制台", "Open Web Console");
            }
            if (_cardModStudio != null)
            {
                _cardModStudio.Tag.Text = I18n.T("MOD 改图", "Mod Studio");
                _cardModStudio.Title.Text = I18n.T("MOD 改图工作台", "Mod Studio Workbench");
                _cardModStudio.Desc.Text = I18n.T(
                    "按需启动本地 2D 改图台（8199）并打开浏览器，用完一键停止释放内存。",
                    "Starts local 2D workbench (:8199) on demand; stop anytime to free RAM/VRAM.");
                _cardModStudio.Cta.Text = I18n.T("启动 / 打开改图台", "Start / Open Studio");
            }

            if (_btnSrvRestart != null) _btnSrvRestart.Content = I18n.T("重启服务端", "Restart Server");
            if (_btnSrvStop != null) _btnSrvStop.Content = I18n.T("停止服务端", "Stop Server");
            if (_btnModStudioStop != null)
            {
                _btnModStudioStop.Content = I18n.T("停止改图台", "Stop Studio");
                _btnModStudioStop.ToolTip = I18n.T(
                    "停止 MOD 改图工作台 (8199) 与 ComfyUI (8188)，释放内存与显存",
                    "Stop Mod Studio (8199) and ComfyUI (8188) to free RAM and VRAM");
            }
            if (_btnSettings != null) _btnSettings.Content = I18n.T("环境设置", "Settings");
            if (_btnShortcut != null) _btnShortcut.Content = I18n.T("桌面快捷方式", "Shortcuts");
            if (_btnCheckUpdate != null) _btnCheckUpdate.Content = I18n.T("检查更新", "Updates");
            if (_btnCheckOfficial != null)
            {
                _btnCheckOfficial.Content = I18n.T("查官服更新", "Official Ver");
                _btnCheckOfficial.ToolTip = I18n.T(
                    "无需登录官服，主动查询官方客户端版本 / 热更状态并与当前自建服对比",
                    "Check official client & hotfix versions directly (no login required)");
            }
            if (_btnToggleLog != null)
            {
                _btnToggleLog.Content = _logOpen
                    ? I18n.T("运行日志 ▴", "Logs ▴")
                    : I18n.T("运行日志 ▾", "Logs ▾");
            }

            if (_btnHotUpdate != null) _btnHotUpdate.Content = I18n.T("一键热更新", "Hot Update");
            if (_btnUpdPage != null) _btnUpdPage.Content = I18n.T("发布页", "Release Page");
            if (_btnUpdDismiss != null) _btnUpdDismiss.Content = I18n.T("忽略", "Dismiss");
            if (_btnOfficialDismiss != null) _btnOfficialDismiss.Content = I18n.T("忽略", "Dismiss");
            if (_latestOfficial != null && _officialBar != null && _officialBar.Visibility == Visibility.Visible)
            {
                RenderOfficialBanner(_latestOfficial);
            }
            if (_latestUpdate != null && _latestUpdate.HasUpdate && !string.IsNullOrEmpty(_latestUpdate.LatestVersion))
            {
                string titlePart = string.IsNullOrEmpty(_latestUpdate.Title) ? "" : (" · " + _latestUpdate.Title);
                _lblUpdateText.Text = I18n.F(
                    "发现自建服新版本 v{0}（当前 v{1}）{2}",
                    "New version available: v{0} (current v{1}){2}",
                    _latestUpdate.LatestVersion,
                    _latestUpdate.CurrentVersion,
                    titlePart);
            }

            if (_lblNotice != null)
            {
                _lblNotice.Text = I18n.T(
                    "本项目完全免费开源（PolyForm Noncommercial）· 严禁倒卖 · 如付费购得请立即退款 · github.com/duanyunlun/bd2-selfhost",
                    "Free & open-source (PolyForm Noncommercial) · No resale · Request a refund if paid · github.com/duanyunlun/bd2-selfhost");
                _lblNotice.ToolTip = _lblNotice.Text;
            }
            if (_btnRepo != null) _btnRepo.Content = I18n.T("官方免费页", "Official Page");

            if (_env != null)
            {
                ApplyEnvToUi(_env);
            }
            else
            {
                if (_pillMode != null) _pillMode.Text = I18n.T("模式：检测中...", "Mode: Checking...");
                if (_pillServer != null) _pillServer.Text = I18n.T("服务端：检测中...", "Server: Checking...");
                if (_pillGame != null) _pillGame.Text = I18n.T("游戏：检测中...", "Game: Checking...");
                if (_pillStudio != null) _pillStudio.Text = I18n.T("改图台：检测中...", "Studio: Checking...");
                if (_lblSummary != null) _lblSummary.Text = I18n.T("正在读取本地环境与服务端状态...", "Reading local environment and server status...");
            }

            if (!_busy && _lblStatus != null)
            {
                _lblStatus.Text = I18n.T("就绪", "Ready");
            }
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

        private ActionCardRefs MakeActionCard(string autoId, string tag, string titleText, string descText, string ctaText, SolidColorBrush accent, SolidColorBrush btnBg, Thickness margin)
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
            return new ActionCardRefs
            {
                Button = btn,
                Tag = tagLbl,
                Title = h,
                Desc = d,
                Cta = ctaTxt
            };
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
            _btnToggleLog.Content = open ? I18n.T("运行日志 ▴", "Logs ▴") : I18n.T("运行日志 ▾", "Logs ▾");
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
                if (_btnCheckOfficial != null) _btnCheckOfficial.IsEnabled = !busy;
                if (_btnOfficialAction != null) _btnOfficialAction.IsEnabled = !busy;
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
            if (userInitiated) _lblStatus.Text = I18n.T("正在检查 GitHub 最新版本...", "Checking GitHub for latest release...");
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
                        _lblUpdateText.Text = I18n.F(
                            "发现自建服新版本 v{0}（当前 v{1}）{2}",
                            "New version available: v{0} (current v{1}){2}",
                            res.LatestVersion,
                            res.CurrentVersion,
                            titlePart);
                        _updateBar.Visibility = Visibility.Visible;
                        if (userInitiated) _lblStatus.Text = I18n.F("发现新版本 v{0}，可点击上方「一键热更新」", "Update v{0} available — click 'Hot Update' above.", res.LatestVersion);
                        AppendLog(I18n.F("[版本检测] 发现新版本 v{0} -> {1}", "[Update] New version v{0} -> {1}", res.LatestVersion, _updateDownloadUrl));
                    }
                    else if (res != null && !string.IsNullOrEmpty(res.LatestVersion))
                    {
                        _latestUpdate = res;
                        if (userInitiated)
                        {
                            _lblStatus.Text = I18n.F("当前已是最新版本 v{0}", "Already up to date (v{0})", res.CurrentVersion);
                            MessageBox.Show(
                                this,
                                I18n.F("当前已是最新版本 v{0}（远端最新：v{1}）。", "You are already on the latest version v{0} (remote: v{1}).", res.CurrentVersion, res.LatestVersion),
                                I18n.T("检查更新", "Check for Updates"),
                                MessageBoxButton.OK,
                                MessageBoxImage.Information);
                        }
                        AppendLog(I18n.F("[版本检测] 当前已是最新版本 v{0} (GitHub: v{1})", "[Update] Up to date: v{0} (GitHub: v{1})", res.CurrentVersion, res.LatestVersion));
                    }
                    else if (userInitiated)
                    {
                        _lblStatus.Text = I18n.T("未能连接到 GitHub 版本检查接口", "Failed to reach GitHub release API");
                        MessageBox.Show(
                            this,
                            I18n.T("未能连接到 GitHub 检查更新，请确认网络或代理后重试。", "Could not connect to GitHub to check for updates. Please verify your network or proxy."),
                            I18n.T("检查更新失败", "Update Check Failed"),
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

        private void OnManualCheckOfficial()
        {
            if (_busy) return;
            CheckOfficialUpdateAsync(true);
        }

        private void RenderOfficialBanner(OfficialUpdateResult res)
        {
            if (_officialBar == null || res == null) return;
            if (res.HasClientUpdate)
            {
                _officialBar.Background = new SolidColorBrush(Color.FromRgb(32, 24, 14));
                _officialBar.BorderBrush = Palette.Amber;
                _lblOfficialText.Foreground = new SolidColorBrush(Color.FromRgb(253, 230, 138));
                _lblOfficialText.Text = I18n.F(
                    "检测到官服新客户端 v{0}（自建服当前适配 v{1}）· 升级客户端前请等待自建服适配",
                    "Official client v{0} released (self-host supports v{1}) · Wait for self-host update before upgrading",
                    res.RemoteClientVersion,
                    string.IsNullOrEmpty(res.LocalClientVersion) ? "?" : res.LocalClientVersion);
                _lblOfficialText.ToolTip = _lblOfficialText.Text;
                _btnOfficialAction.Background = Palette.AmberDark;
                _btnOfficialAction.BorderBrush = Palette.Amber;
                _btnOfficialAction.Content = I18n.T("官服更新器", "Official Starter");
                _officialBar.Visibility = Visibility.Visible;
            }
            else if (res.HasHotfixUpdate)
            {
                _officialBar.Background = new SolidColorBrush(Color.FromRgb(12, 34, 52));
                _officialBar.BorderBrush = Palette.Sky;
                _lblOfficialText.Foreground = new SolidColorBrush(Color.FromRgb(186, 230, 253));
                _lblOfficialText.Text = I18n.F(
                    "检测到官服热更（资源 {0} / 配表 {1}）· 可启动一次官服拉取后切回自建服自动同步",
                    "Official hotfix available (Bundle {0} / GameData {1}) · Launch Official once to pull, then sync",
                    string.IsNullOrEmpty(res.RemoteBundleVersion) ? "-" : res.RemoteBundleVersion,
                    string.IsNullOrEmpty(res.RemoteGameDataVersion) ? "-" : res.RemoteGameDataVersion);
                _lblOfficialText.ToolTip = _lblOfficialText.Text;
                _btnOfficialAction.Background = Palette.SkyDark;
                _btnOfficialAction.BorderBrush = Palette.Sky;
                _btnOfficialAction.Content = I18n.T("启动官服拉取", "Launch Official");
                _officialBar.Visibility = Visibility.Visible;
            }
            else
            {
                _officialBar.Visibility = Visibility.Collapsed;
            }
        }

        private void OnOfficialBannerAction()
        {
            if (_busy || _latestOfficial == null) return;
            if (_latestOfficial.HasClientUpdate)
            {
                MessageBoxResult r = MessageBox.Show(
                    this,
                    I18n.F(
                        "官服已发布新客户端 v{0}（自建服当前适配 v{1}）。\n\n" +
                        "提示：如自建服尚未适配新版，升级客户端本体后暂时无法进入自建服。\n" +
                        "是否现在唤起官方更新器（browndust2:）？",
                        "Official client v{0} is out (self-host currently supports v{1}).\n\n" +
                        "Note: upgrading before self-host adds support will temporarily prevent launching Private mode.\n" +
                        "Open the official updater (browndust2:) now?",
                        _latestOfficial.RemoteClientVersion,
                        string.IsNullOrEmpty(_latestOfficial.LocalClientVersion) ? "?" : _latestOfficial.LocalClientVersion),
                    I18n.T("打开官服更新器", "Open Official Starter"),
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Warning);
                if (r != MessageBoxResult.Yes) return;
                if (!Backend.LaunchOfficialStarter())
                {
                    try { Process.Start(_latestOfficial.DownloadUrl); } catch { }
                    MessageBox.Show(
                        this,
                        I18n.T(
                            "未检测到本机注册的 browndust2: 协议，已尝试打开官方网站。",
                            "No registered browndust2: launcher protocol found. Opened official website instead."),
                        I18n.T("官服更新器", "Official Starter"),
                        MessageBoxButton.OK,
                        MessageBoxImage.Information);
                }
            }
            else if (_latestOfficial.HasHotfixUpdate)
            {
                OnLaunchOfficial();
            }
        }

        private void CheckOfficialUpdateAsync(bool userInitiated)
        {
            if (!userInitiated && _officialChecked) return;
            _officialChecked = true;
            if (userInitiated) _lblStatus.Text = I18n.T("正在主动查询官服版本与热更状态...", "Checking official server version & hotfix status...");
            string gd = (_env != null && !string.IsNullOrEmpty(_env.GameDir)) ? _env.GameDir : "";
            ThreadPool.QueueUserWorkItem(delegate
            {
                OfficialUpdateResult res = null;
                try { res = Backend.CheckOfficialUpdateInfo(_rootDir, gd); }
                catch (Exception ex)
                {
                    res = new OfficialUpdateResult { Checked = false, Error = ex.Message };
                }
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (res != null && res.Checked)
                    {
                        _latestOfficial = res;
                        RenderOfficialBanner(res);
                        string logLine = I18n.F(
                            "[官服检测] 官服={0} (Bundle={1}, GameData={2}) | 自建服={3} (Bundle={4}, GameData={5}) | 本机DLL={6}",
                            "[OfficialCheck] Remote={0} (Bundle={1}, GameData={2}) | Local={3} (Bundle={4}, GameData={5}) | DLL={6}",
                            res.RemoteClientVersion,
                            string.IsNullOrEmpty(res.RemoteBundleVersion) ? "-" : res.RemoteBundleVersion,
                            string.IsNullOrEmpty(res.RemoteGameDataVersion) ? "-" : res.RemoteGameDataVersion,
                            string.IsNullOrEmpty(res.LocalClientVersion) ? "-" : res.LocalClientVersion,
                            string.IsNullOrEmpty(res.LocalBundleVersion) ? "-" : res.LocalBundleVersion,
                            string.IsNullOrEmpty(res.LocalGameDataVersion) ? "-" : res.LocalGameDataVersion,
                            string.IsNullOrEmpty(res.LocalDllHash8) ? "-" : res.LocalDllHash8);
                        if (res.HasClientUpdate || res.HasHotfixUpdate || userInitiated) AppendLog(logLine);

                        if (userInitiated)
                        {
                            string maintLine = res.MaintenanceType != 0
                                ? I18n.F("维护中（Type={0}）", "Maintenance (Type={0})", res.MaintenanceType)
                                : I18n.T("正常运行", "Online");
                            string dllLine = string.IsNullOrEmpty(res.LocalDllHash8)
                                ? I18n.T("未检测到本机 DLL", "Local DLL not found")
                                : (res.LocalDllDiffersFromManifest
                                    ? I18n.F("{0}（与清单 {1}/{2} 不符）", "{0} (mismatch vs {1}/{2})", res.LocalDllHash8, res.ManifestOfficialHash8, res.ManifestPatchedHash8)
                                    : I18n.F("{0}（匹配清单）", "{0} (matches manifest)", res.LocalDllHash8));
                            string summary;
                            MessageBoxImage icon = MessageBoxImage.Information;
                            if (res.HasClientUpdate)
                            {
                                summary = I18n.T("结论：官服已发布新客户端版本，升级客户端前请等待自建服适配。", "Result: A newer official client version is live. Wait for self-host update before upgrading.");
                                _lblStatus.Text = I18n.F("官服已更新至 v{0}（当前适配 v{1}）", "Official client is v{0} (current support v{1})", res.RemoteClientVersion, res.LocalClientVersion);
                                icon = MessageBoxImage.Warning;
                            }
                            else if (res.HasHotfixUpdate)
                            {
                                summary = I18n.T("结论：发现官服资源/配表热更，启动一次官服拉取后切回自建服会自动同步。", "Result: Official hotfix available. Launch Official once to download, then switch back to auto-sync.");
                                _lblStatus.Text = I18n.T("检测到官服热更可用", "Official hotfix available");
                            }
                            else
                            {
                                summary = I18n.T("结论：自建服已与官服最新客户端及热更同步。", "Result: Self-host matches the latest official client and hotfixes.");
                                _lblStatus.Text = I18n.F("官服与自建服版本一致 (v{0})", "Official & self-host match (v{0})", res.RemoteClientVersion);
                            }
                            string body = I18n.F(
                                "官服客户端：{0}    |  自建服适配：{1}\n" +
                                "资源 Bundle：{2}  |  本地同步：{3}\n" +
                                "配表 GameData：{4}  |  本地同步：{5}\n" +
                                "官服状态：{6}\n" +
                                "本机 DLL：{7}\n\n{8}",
                                "Official Client:  {0}  |  Self-Host: {1}\n" +
                                "Bundle Version:   {2}  |  Local:     {3}\n" +
                                "GameData Version: {4}  |  Local:     {5}\n" +
                                "Server Status:    {6}\n" +
                                "Local DLL Hash:   {7}\n\n{8}",
                                res.RemoteClientVersion,
                                string.IsNullOrEmpty(res.LocalClientVersion) ? "-" : res.LocalClientVersion,
                                string.IsNullOrEmpty(res.RemoteBundleVersion) ? "-" : res.RemoteBundleVersion,
                                string.IsNullOrEmpty(res.LocalBundleVersion) ? "-" : res.LocalBundleVersion,
                                string.IsNullOrEmpty(res.RemoteGameDataVersion) ? "-" : res.RemoteGameDataVersion,
                                string.IsNullOrEmpty(res.LocalGameDataVersion) ? "-" : res.LocalGameDataVersion,
                                maintLine,
                                dllLine,
                                summary);
                            MessageBox.Show(this, body, I18n.T("官服更新检测", "Official Update Check"), MessageBoxButton.OK, icon);
                        }
                    }
                    else if (userInitiated)
                    {
                        string err = (res != null && !string.IsNullOrEmpty(res.Error)) ? res.Error : I18n.T("未知错误", "Unknown error");
                        _lblStatus.Text = I18n.T("未能连接官服版本接口", "Failed to reach official version endpoint");
                        AppendLog(I18n.T("[官服检测失败] ", "[OfficialCheck Failed] ") + err);
                        MessageBox.Show(
                            this,
                            I18n.T("未能连接官服版本接口（mt.bd2.pmang.cloud）：\n", "Could not reach official version server (mt.bd2.pmang.cloud):\n") + err,
                            I18n.T("官服更新检测失败", "Official Check Failed"),
                            MessageBoxButton.OK,
                            MessageBoxImage.Warning);
                    }
                }));
            });
        }

        private void OnHotUpdate()
        {
            if (_busy) return;
            Backend.UpdateCheckResult upd = _latestUpdate;
            if (upd == null || string.IsNullOrEmpty(upd.UpdateZipUrl))
            {
                MessageBox.Show(this, I18n.T("尚未获取到热更新补丁地址，请先点击「检查更新」或前往发布页下载。", "No hot-update package URL yet. Please click 'Updates' first or download from the release page."), I18n.T("无法热更新", "Hot Update Unavailable"), MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }

            try
            {
                Process[] gameProcs = Process.GetProcessesByName("BrownDust II");
                if (gameProcs != null && gameProcs.Length > 0)
                {
                    MessageBox.Show(
                        this,
                        I18n.T(
                            "检测到游戏客户端 BrownDust II.exe 正在运行，可能会占用 BepInEx 插件 DLL。\n\n请先关闭游戏客户端后再点击「一键热更新」。",
                            "BrownDust II.exe is currently running and may lock BepInEx plugin DLLs.\n\nPlease close the game before running Hot Update."),
                        I18n.T("请先关闭游戏", "Close Game First"),
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    return;
                }
            }
            catch { }

            MessageBoxResult confirm = MessageBox.Show(
                this,
                I18n.F(
                    "即将在线热更新自建服至 v{0}（增量补丁约 1~2 MB）：\n\n" +
                    "• 严格保留你的所有存档数据库、账号、配置与热更缓存\n" +
                    "• 更新前将自动停止本地服务端，完成后自动重启启动器\n\n" +
                    "是否立即开始热更新？",
                    "Hot-update BD2SelfHost to v{0} (~1–2 MB patch)?\n\n" +
                    "• All saves, accounts, settings, and hotfix caches are preserved.\n" +
                    "• The local server stops automatically before updating and the launcher restarts when finished.",
                    upd.LatestVersion),
                I18n.T("一键热更新确认", "Confirm Hot Update"),
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (confirm != MessageBoxResult.Yes) return;

            SetBusy(true, I18n.F("正在准备热更新至 v{0}...", "Preparing hot update to v{0}...", upd.LatestVersion));
            AppendLog(I18n.F("=== 开始一键热更新: v{0} -> v{1} ===", "=== Starting Hot Update: v{0} -> v{1} ===", upd.CurrentVersion, upd.LatestVersion));

            ThreadPool.QueueUserWorkItem(delegate
            {
                string tmpZip = Path.Combine(
                    Path.GetTempPath(),
                    "BD2SelfHost-v" + (upd.LatestVersion ?? "latest") + "-Update.zip");
                try
                {
                    if (Backend.IsPortOpen("127.0.0.1", 443, 200) || Backend.IsPortOpen("127.0.0.1", 8899, 200))
                    {
                        AppendLog(I18n.T("[热更新] 正在停止本地服务端...", "[HotUpdate] Stopping local server..."));
                        string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                        if (File.Exists(srvCtrl))
                        {
                            Backend.RunPsStreaming(_psExe, srvCtrl, "-Action stop", _rootDir, delegate(string l) { AppendLog(l); });
                        }
                    }

                    string expectedSha = "";
                    if (!string.IsNullOrEmpty(upd.Sha256SumsUrl))
                    {
                        AppendLog(I18n.T("[热更新] 正在获取 SHA256SUMS.txt 校验清单...", "[HotUpdate] Fetching SHA256SUMS.txt..."));
                        string sumsText = Backend.DownloadTextWithFallback(upd.Sha256SumsUrl, AppendLog);
                        string zipFileName = Path.GetFileName(new Uri(upd.UpdateZipUrl).AbsolutePath);
                        expectedSha = Backend.ParseExpectedSha256(sumsText, zipFileName);
                        if (!string.IsNullOrEmpty(expectedSha))
                        {
                            AppendLog(I18n.F("[热更新] 已匹配远端校验值 ({0}): {1}", "[HotUpdate] Matched checksum ({0}): {1}", zipFileName, expectedSha));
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
                                    _lblStatus.Text = I18n.F("正在下载热更新包 v{0}... {1}% ({2:N0} KB)", "Downloading update v{0}... {1}% ({2:N0} KB)", upd.LatestVersion, pct, got / 1024);
                                }
                                else
                                {
                                    _progBar.IsIndeterminate = true;
                                    _lblStatus.Text = I18n.F("正在下载热更新包 v{0}... ({1:N0} KB)", "Downloading update v{0}... ({1:N0} KB)", upd.LatestVersion, got / 1024);
                                }
                            }));
                        },
                        AppendLog);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _progBar.IsIndeterminate = true;
                        _lblStatus.Text = I18n.T("正在校验并应用热更新...", "Verifying and applying hot update...");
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
                    AppendLog(I18n.T("[热更新失败] ", "[HotUpdate Failed] ") + ex.Message);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        SetBusy(false, I18n.T("热更新失败", "Hot update failed"));
                        ToggleLogDrawer(true);
                        MessageBoxResult openPage = MessageBox.Show(
                            this,
                            I18n.T("在线热更新失败：\n", "Hot update failed:\n") + ex.Message + I18n.T("\n\n是否打开 GitHub Release 页面手动下载安装包（同样会保留你的存档）？", "\n\nOpen the GitHub Release page to download manually? (Your saves will be preserved.)"),
                            I18n.T("热更新失败", "Hot Update Failed"),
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
                        AppendLog(I18n.T("[状态检测异常] ", "[Status Error] ") + errMsg);
                        if (_env == null)
                        {
                            _pillMode.Text = I18n.T("模式：检测异常", "Mode: Error");
                            _pillServer.Text = I18n.T("服务端：检测异常", "Server: Error");
                            _pillGame.Text = I18n.T("游戏：检测异常", "Game: Error");
                            if (_pillStudio != null) _pillStudio.Text = I18n.T("改图台：检测异常", "Studio: Error");
                        }
                        _lblSummary.Text = I18n.T("环境检测失败：", "Environment check failed: ") + errMsg;
                        _lblSummary.Foreground = Palette.Amber;
                    }
                }));
            });
        }

        private void ApplyEnvToUi(LauncherEnv env)
        {
            if (env.Mode == "private")
            {
                _pillMode.Text = I18n.T("模式：自建服", "Mode: Private");
                _pillMode.Foreground = Palette.Emerald;
                _pillModeWrap.Background = Palette.EmeraldDark;
                _pillModeWrap.BorderBrush = Palette.Emerald;
            }
            else if (env.Mode == "official")
            {
                _pillMode.Text = I18n.T("模式：官服", "Mode: Official");
                _pillMode.Foreground = Palette.Sky;
                _pillModeWrap.Background = Palette.SkyDark;
                _pillModeWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillMode.Text = I18n.T("模式：待确认", "Mode: Unknown");
                _pillMode.Foreground = Palette.Amber;
                _pillModeWrap.Background = Palette.AmberDark;
                _pillModeWrap.BorderBrush = Palette.Amber;
            }

            if (env.ServerRunning)
            {
                _pillServer.Text = I18n.T("服务端：运行中", "Server: On");
                _pillServer.Foreground = Palette.Emerald;
                _pillServerWrap.Background = Palette.EmeraldDark;
                _pillServerWrap.BorderBrush = Palette.Emerald;
            }
            else
            {
                _pillServer.Text = I18n.T("服务端：未启动", "Server: Off");
                _pillServer.Foreground = Palette.TextMuted;
                _pillServerWrap.Background = Palette.BgCardInner;
                _pillServerWrap.BorderBrush = Palette.BorderSub;
            }

            if (env.GameRunning)
            {
                _pillGame.Text = I18n.T("游戏：运行中", "Game: On");
                _pillGame.Foreground = Palette.Sky;
                _pillGameWrap.Background = Palette.SkyDark;
                _pillGameWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillGame.Text = I18n.T("游戏：未运行", "Game: Off");
                _pillGame.Foreground = Palette.TextMuted;
                _pillGameWrap.Background = Palette.BgCardInner;
                _pillGameWrap.BorderBrush = Palette.BorderSub;
            }

            if (_pillStudio != null && _pillStudioWrap != null)
            {
                if (env.ModStudioRunning && env.ComfyUiRunning)
                {
                    _pillStudio.Text = I18n.T("改图台+AI：运行中", "Studio+AI: On");
                    _pillStudio.Foreground = Palette.Emerald;
                    _pillStudioWrap.Background = Palette.EmeraldDark;
                    _pillStudioWrap.BorderBrush = Palette.Emerald;
                }
                else if (env.ModStudioRunning)
                {
                    _pillStudio.Text = I18n.T("改图台：运行中", "Studio: On");
                    _pillStudio.Foreground = Palette.Emerald;
                    _pillStudioWrap.Background = Palette.EmeraldDark;
                    _pillStudioWrap.BorderBrush = Palette.Emerald;
                }
                else if (env.ComfyUiRunning)
                {
                    _pillStudio.Text = I18n.T("ComfyUI：运行中", "ComfyUI: On");
                    _pillStudio.Foreground = Palette.Amber;
                    _pillStudioWrap.Background = Palette.AmberDark;
                    _pillStudioWrap.BorderBrush = Palette.Amber;
                }
                else
                {
                    _pillStudio.Text = I18n.T("改图台：未启动", "Studio: Off");
                    _pillStudio.Foreground = Palette.TextMuted;
                    _pillStudioWrap.Background = Palette.BgCardInner;
                    _pillStudioWrap.BorderBrush = Palette.BorderSub;
                }
            }

            if (!env.GameDirOk)
            {
                _lblSummary.Text = I18n.T(
                    "尚未检测到游戏目录 (BrownDust II.exe)，请点击「路径与环境设置」指定路径。",
                    "Game directory not found (BrownDust II.exe). Click 'Settings' to select it.");
                _lblSummary.Foreground = Palette.Amber;
            }
            else if (env.ServerRunning && env.HasAdminSummary)
            {
                _lblSummary.Text = Backend.FormatAdminSummary(env);
                _lblSummary.Foreground = Palette.TextMain;
            }
            else if (env.ServerRunning && !string.IsNullOrEmpty(env.SummaryLine))
            {
                _lblSummary.Text = env.SummaryLine;
                _lblSummary.Foreground = Palette.TextMain;
            }
            else if (env.ServerRunning)
            {
                _lblSummary.Text = I18n.T(
                    "本地服务端正在运行（443 + 8899），点击「服务端管理后台」即可打开控制台。",
                    "Local server is running (:443 + :8899). Click 'Admin Console' to manage saves.");
                _lblSummary.Foreground = Palette.TextMain;
            }
            else
            {
                _lblSummary.Text = I18n.T(
                    "本地服务端未启动 — 点击「打开自建服客户端」或「服务端管理后台」时将自动启动。",
                    "Local server stopped — auto-starts when launching Private Client or Admin Console.");
                _lblSummary.Foreground = Palette.TextMuted;
            }

            if (env.AllReady)
            {
                _lblEnvBadge.Text = I18n.T("✓ 环境已就绪", "✓ Env Ready");
                _lblEnvBadge.Foreground = Palette.Emerald;
            }
            else
            {
                _lblEnvBadge.Text = I18n.T("! 建议先初始化环境", "! Init Recommended");
                _lblEnvBadge.Foreground = Palette.Amber;
            }
        }

        private string PromptPickGameDirOnUi()
        {
            while (true)
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = I18n.T("请选择棕色尘埃2游戏安装目录（含 BrownDust II.exe）", "Select the Brown Dust II install folder (containing BrownDust II.exe)");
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
                        Backend.SaveLocalConfig(_rootDir, picked, oldCd, oldPy, oldSkip, I18n.LangCode);
                        if (_env != null)
                        {
                            _env.GameDir = picked;
                            _env.GameDirOk = true;
                        }
                        AppendLog(I18n.T("已选择游戏目录: ", "Selected game directory: ") + picked);
                        return picked;
                    }
                    MessageBoxResult retry = MessageBox.Show(
                        this,
                        I18n.F("所选目录中未找到 BrownDust II.exe：\n{0}\n\n请重新选择包含 BrownDust II.exe 的游戏安装目录。", "BrownDust II.exe not found in:\n{0}\n\nPlease select the folder containing BrownDust II.exe.", picked),
                        I18n.T("目录无效", "Invalid Folder"),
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
                        I18n.T(
                            "未检测到可用的内置 Python 3.10+ 运行时（含 pycryptodome）。\n请使用完整打包版，或在「路径与环境设置」中指定 Python 路径。",
                            "No usable Python 3.10+ runtime (with pycryptodome) found.\nUse the full release package or specify Python in Settings."),
                        I18n.T("缺少 Python 运行时", "Python Runtime Missing"),
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    OnOpenSettings();
                    return -1;
                }
                MessageBoxResult r = MessageBox.Show(
                    this,
                    I18n.T(
                        "首次在当前电脑运行需要自动完成环境配置（安装本地证书与隔离存档，系统弹出管理员授权请点「是」），完成后将自动启动游戏。\n\n是否立即开始？",
                        "First run needs one-time environment setup (local HTTPS cert & save isolation; approve the UAC prompt if asked), then the game will launch automatically.\n\nStart setup now?"),
                    I18n.T("首次运行环境准备", "First-Time Setup"),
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
                SetBusy(false, actionName + I18n.T("失败：", " failed: ") + ex.Message);
                ToggleLogDrawer(true);
                MessageBox.Show(this, actionName + I18n.T("失败：\n\n", " failed:\n\n") + ex.Message, actionName + I18n.T("失败", " Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
            }));
        }

        private void OnLaunchPrivate()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在检测运行环境...", "Checking environment..."));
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
                        SetBusy(false, I18n.T("就绪", "Ready"));
                        return;
                    }

                    if (promptChoice == 1)
                    {
                        SetBusy(true, I18n.T("正在执行环境初始化...", "Initializing environment..."));
                        AppendLog(I18n.T("=== 首次使用：执行一键环境初始化 ===", "=== First Run: Initializing Environment ==="));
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
                                SetBusy(false, I18n.T("初始化未完全通过，请查看日志", "Initialization failed — check logs"));
                                ToggleLogDrawer(true);
                                MessageBox.Show(this, I18n.F("环境初始化返回错误（退出码 {0}），请查看下方运行日志。", "Environment setup failed (exit {0}). Check the log drawer below.", initCode), I18n.T("初始化失败", "Setup Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                            }));
                            return;
                        }
                    }

                    SetBusy(true, I18n.T("正在切换至自建服并启动客户端...", "Switching to private server & launching..."));
                    AppendLog(I18n.T("=== 开始启动自建服客户端 ===", "=== Launching Private Server Client ==="));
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
                        SetBusy(false, code == 0 ? I18n.T("自建服客户端已启动！", "Private server client launched!") : I18n.F("启动自建服失败（退出码 {0}）", "Private launch failed (exit {0})", code));
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, I18n.F("启动自建服客户端失败（退出码 {0}），请查看下方运行日志。", "Failed to launch private server client (exit {0}). Check the log drawer below.", code), I18n.T("启动失败", "Launch Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("启动自建服客户端", "Launch Private Client"), ex);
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
            SetBusy(true, I18n.T("正在还原官方原版并启动官服客户端...", "Restoring official client & launching..."));
            AppendLog(I18n.T("=== 开始启动官服客户端 ===", "=== Launching Official Client ==="));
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
                        SetBusy(false, code == 0 ? I18n.T("官服客户端已启动！", "Official client launched!") : I18n.F("启动官服失败（退出码 {0}）", "Official launch failed (exit {0})", code));
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, I18n.F("启动官服客户端失败（退出码 {0}），请查看下方运行日志。", "Failed to launch official client (exit {0}). Check the log drawer below.", code), I18n.T("启动失败", "Launch Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("启动官服客户端", "Launch Official Client"), ex);
                }
            });
        }

        private void OnOpenAdmin()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在检查本地服务端与管理后台...", "Checking local server & admin console..."));
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    int code = 0;
                    if (!Backend.IsPortOpen("127.0.0.1", 8899, 250) || !Backend.IsPortOpen("127.0.0.1", 443, 250))
                    {
                        AppendLog(I18n.T("=== 自动启动本地服务端（443 + 8899）===", "=== Auto-Starting Local Server (443 + 8899) ==="));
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
                                string adminUrl = "http://127.0.0.1:8899/admin?lang=" + I18n.LangCode;
                                Process.Start(new ProcessStartInfo(adminUrl) { UseShellExecute = true });
                                AppendLog(I18n.T("已在浏览器打开管理后台: ", "Opened Admin Console: ") + adminUrl);
                                SetBusy(false, I18n.T("已打开服务端管理后台", "Admin Console opened"));
                            }
                            catch (Exception ex)
                            {
                                AppendLog(I18n.T("打开浏览器失败: ", "Failed to open browser: ") + ex.Message);
                                SetBusy(false, I18n.T("打开浏览器失败", "Failed to open browser"));
                            }
                        }
                        else
                        {
                            SetBusy(false, I18n.T("服务端启动失败，请查看日志", "Server failed to start — check logs"));
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, I18n.T("本地服务端未能监听 8899 端口，请检查运行日志或 server\\logs\\stderr443.log。", "Local server did not listen on port 8899. Check the log drawer or server\\logs\\stderr443.log."), I18n.T("服务端启动失败", "Server Start Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("打开管理后台", "Open Admin Console"), ex);
                }
            });
        }

        private void OnRestartServer()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在启动/重启服务端...", "Starting/restarting server..."));
            AppendLog(I18n.T("=== 启动 / 重启服务端 ===", "=== Starting / Restarting Server ==="));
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
                        SetBusy(false, code == 0 ? I18n.T("服务端已就绪 (443 + 8899)", "Server ready (:443 + :8899)") : I18n.F("服务端重启失败（退出码 {0}）", "Server restart failed (exit {0})", code));
                        if (code != 0) ToggleLogDrawer(true);
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("启动/重启服务端", "Restart Server"), ex);
                }
            });
        }

        private void OnStopServer()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在停止服务端...", "Stopping server..."));
            AppendLog(I18n.T("=== 停止服务端 ===", "=== Stopping Server ==="));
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
                        SetBusy(false, code == 0 ? I18n.T("服务端已停止", "Server stopped") : I18n.T("停止服务端失败", "Failed to stop server"));
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("停止服务端", "Stop Server"), ex);
                }
            });
        }

        private void OnOpenModStudio()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在启动 MOD 改图工作台 (8199)...", "Starting Mod Studio (:8199)..."));
            AppendLog(I18n.T("=== 启动 / 打开 MOD 改图工作台 ===", "=== Starting / Opening Mod Studio ==="));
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
                            SetBusy(false, I18n.T("改图工作台启动失败", "Failed to start Mod Studio"));
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, I18n.T("启动 BD2 MOD 改图工作台失败：\n\n", "Failed to start BD2 Mod Studio:\n\n") + errDetail, I18n.T("改图工作台启动失败", "Mod Studio Start Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("启动改图工作台", "Start Mod Studio"), ex);
                }
            });
        }

        private void OnStopModStudio()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在停止 MOD 改图工作台与 ComfyUI...", "Stopping Mod Studio & ComfyUI..."));
            AppendLog(I18n.T("=== 停止 MOD 改图工作台与 ComfyUI ===", "=== Stopping Mod Studio & ComfyUI ==="));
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
                            SetBusy(false, I18n.T("停止改图工作台失败", "Failed to stop Mod Studio"));
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, I18n.T("停止 BD2 MOD 改图工作台失败：\n\n", "Failed to stop BD2 Mod Studio:\n\n") + errDetail, I18n.T("停止失败", "Stop Failed"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("停止改图工作台", "Stop Mod Studio"), ex);
                }
            });
        }

        private void OnCreateShortcut()
        {
            if (_busy) return;
            SetBusy(true, I18n.T("正在创建桌面快捷方式...", "Creating desktop shortcuts..."));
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
                            ? I18n.T("已创建 3 个桌面快捷方式（启动器 + 改图台启/停）", "Created 3 desktop shortcuts (Launcher + Studio Start/Stop)")
                            : I18n.T("已创建桌面快捷方式「棕色尘埃2 启动器」", "Created desktop shortcut 'BD2 Launcher'");
                        SetBusy(false, code == 0 ? okStatus : I18n.T("创建快捷方式失败", "Failed to create shortcuts"));
                        if (code == 0)
                        {
                            string msg = _hasModStudio
                                ? I18n.T(
                                    "已在桌面创建以下快捷方式：\n• 「棕色尘埃2 启动器」\n• 「启动 BD2 改图工作台」\n• 「停止 BD2 改图工作台」\n\n全部直接通过 BD2Launcher.exe 执行，安全无弹窗！",
                                    "Desktop shortcuts created:\n• Launcher\n• Start BD2 Mod Studio\n• Stop BD2 Mod Studio\n\nAll run directly via BD2Launcher.exe.")
                                : I18n.T(
                                    "已在桌面创建快捷方式「棕色尘埃2 启动器」。\n以后只需双击这一个图标即可切换与启动！",
                                    "Desktop shortcut created.\nDouble-click it anytime to switch modes and launch!");
                            MessageBox.Show(this, msg, I18n.T("创建成功", "Shortcuts Created"), MessageBoxButton.OK, MessageBoxImage.Information);
                        }
                        else
                        {
                            ToggleLogDrawer(true);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure(I18n.T("创建桌面快捷方式", "Create Shortcuts"), ex);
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
