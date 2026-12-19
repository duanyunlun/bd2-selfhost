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
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string hotZip = null;
            string expectedSha = "";
            string targetDir = null;
            bool noRelaunch = false;
            bool modStudioStart = false;
            bool modStudioStop = false;
            bool noBrowser = false;
            bool quiet = false;
            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    string a = args[i];
                    if (a == "--hot-update-zip" && i + 1 < args.Length) hotZip = args[++i];
                    else if (a == "--sha256" && i + 1 < args.Length) expectedSha = args[++i];
                    else if (a == "--target-dir" && i + 1 < args.Length) targetDir = args[++i];
                    else if (a == "--no-relaunch") noRelaunch = true;
                    else if (a == "--mod-studio-start") modStudioStart = true;
                    else if (a == "--mod-studio-stop") modStudioStop = true;
                    else if (a == "--no-browser") noBrowser = true;
                    else if (a == "--quiet") quiet = true;
                }
            }
            string initRoot = string.IsNullOrEmpty(targetDir) ? Backend.ResolveRootDir() : Path.GetFullPath(targetDir);
            I18n.Init(initRoot);
            if (!string.IsNullOrEmpty(hotZip))
            {
                try
                {
                    string root = string.IsNullOrEmpty(targetDir) ? Backend.ResolveRootDir() : Path.GetFullPath(targetDir);
                    string psExe = Backend.ResolvePsExe();
                    Process p = Backend.PrepareAndLaunchHotUpdate(root, psExe, hotZip, expectedSha, noRelaunch, delegate(string m) { Console.WriteLine(m); });
                    if (p != null) Console.WriteLine("HOT_UPDATE_PID=" + p.Id);
                    return 0;
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine("HOT_UPDATE_ERROR: " + ex.Message);
                    return 2;
                }
            }
            if (modStudioStart || modStudioStop)
            {
                string root = string.IsNullOrEmpty(targetDir) ? Backend.ResolveRootDir() : Path.GetFullPath(targetDir);
                string psExe = Backend.ResolvePsExe();
                string summary;
                string errDetail;
                if (modStudioStart)
                {
                    int code = Backend.StartModStudio(root, psExe, !noBrowser, null, out summary, out errDetail);
                    if (code != 0)
                    {
                        Console.Error.WriteLine("MOD_STUDIO_START_ERROR: " + errDetail);
                        if (!quiet)
                        {
                            MessageBox.Show(errDetail, I18n.T("启动 BD2 改图工作台失败", "Failed to Start BD2 Mod Studio"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                        return code;
                    }
                    Console.WriteLine(summary);
                    return 0;
                }
                else
                {
                    int code = Backend.StopModStudio(root, psExe, null, out summary, out errDetail);
                    if (code != 0)
                    {
                        Console.Error.WriteLine("MOD_STUDIO_STOP_ERROR: " + errDetail);
                        if (!quiet)
                        {
                            MessageBox.Show(errDetail, I18n.T("停止 BD2 改图工作台失败", "Failed to Stop BD2 Mod Studio"), MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                        return code;
                    }
                    Console.WriteLine(summary);
                    if (!quiet)
                    {
                        ShowBriefToast(I18n.T("BD2 改图工作台", "BD2 Mod Studio"), summary, 2400);
                    }
                    return 0;
                }
            }

            AppDomain.CurrentDomain.UnhandledException += delegate(object s, UnhandledExceptionEventArgs e)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), Convert.ToString(e.ExceptionObject), Encoding.UTF8);
                }
                catch { }
            };
            Application app = new Application();
            app.DispatcherUnhandledException += delegate(object s, System.Windows.Threading.DispatcherUnhandledExceptionEventArgs e)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), e.Exception.ToString(), Encoding.UTF8);
                }
                catch { }
                MessageBox.Show(I18n.T("启动器遇到异常：\n", "Launcher encountered an error:\n") + e.Exception.Message + I18n.T("\n\n详情已写入 launcher\\crash.log", "\n\nDetails written to launcher\\crash.log"), I18n.T("BD2Launcher 错误", "BD2Launcher Error"), MessageBoxButton.OK, MessageBoxImage.Error);
                e.Handled = true;
                app.Shutdown(1);
            };
            try
            {
                app.ShutdownMode = ShutdownMode.OnMainWindowClose;
                MainWindow win = new MainWindow();
                app.Run(win);
                return 0;
            }
            catch (Exception ex)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), ex.ToString(), Encoding.UTF8);
                }
                catch { }
                MessageBox.Show(I18n.T("启动器初始化失败：\n", "Launcher initialization failed:\n") + ex.ToString(), I18n.T("BD2Launcher 错误", "BD2Launcher Error"), MessageBoxButton.OK, MessageBoxImage.Error);
                return 1;
            }
        }

        private static void ShowBriefToast(string title, string message, int durationMs)
        {
            try
            {
                Application app = new Application();
                app.ShutdownMode = ShutdownMode.OnMainWindowClose;

                Window win = new Window();
                win.WindowStyle = WindowStyle.None;
                win.ResizeMode = ResizeMode.NoResize;
                win.ShowInTaskbar = false;
                win.Topmost = true;
                win.ShowActivated = false;
                win.AllowsTransparency = true;
                win.Background = Brushes.Transparent;
                win.SizeToContent = SizeToContent.WidthAndHeight;
                win.WindowStartupLocation = WindowStartupLocation.Manual;
                win.FontFamily = I18n.UiFont();
                win.Cursor = Cursors.Hand;

                Border card = new Border();
                card.Background = Palette.BgHeader;
                card.BorderBrush = Palette.Emerald;
                card.BorderThickness = new Thickness(1);
                card.CornerRadius = new CornerRadius(10);
                card.Padding = new Thickness(16, 12, 16, 12);
                card.MaxWidth = 420;

                StackPanel sp = new StackPanel();
                TextBlock lblTitle = new TextBlock
                {
                    Text = title ?? I18n.T("BD2 改图工作台", "BD2 Mod Studio"),
                    FontSize = 13,
                    FontWeight = FontWeights.Bold,
                    Foreground = Palette.Emerald,
                    Margin = new Thickness(0, 0, 0, 4)
                };
                TextBlock lblMsg = new TextBlock
                {
                    Text = message ?? "",
                    FontSize = 12.5,
                    Foreground = Palette.TextMain,
                    TextWrapping = TextWrapping.Wrap
                };
                sp.Children.Add(lblTitle);
                sp.Children.Add(lblMsg);
                card.Child = sp;
                win.Content = card;

                DispatcherTimer timer = new DispatcherTimer();
                timer.Interval = TimeSpan.FromMilliseconds(Math.Max(800, durationMs));
                timer.Tick += delegate
                {
                    timer.Stop();
                    try { win.Close(); } catch { }
                };

                win.MouseLeftButtonUp += delegate
                {
                    timer.Stop();
                    try { win.Close(); } catch { }
                };

                win.Loaded += delegate
                {
                    Rect wa = SystemParameters.WorkArea;
                    win.Left = Math.Max(wa.Left + 12, wa.Right - win.ActualWidth - 18);
                    win.Top = Math.Max(wa.Top + 12, wa.Bottom - win.ActualHeight - 18);
                    timer.Start();
                };

                app.Run(win);
            }
            catch { }
        }
    }
}
