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
            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    string a = args[i];
                    if (a == "--hot-update-zip" && i + 1 < args.Length) hotZip = args[++i];
                    else if (a == "--sha256" && i + 1 < args.Length) expectedSha = args[++i];
                    else if (a == "--target-dir" && i + 1 < args.Length) targetDir = args[++i];
                    else if (a == "--no-relaunch") noRelaunch = true;
                }
            }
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
                MessageBox.Show("启动器遇到异常：\n" + e.Exception.Message + "\n\n详情已写入 launcher\\crash.log", "BD2Launcher 错误", MessageBoxButton.OK, MessageBoxImage.Error);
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
                MessageBox.Show("启动器初始化失败：\n" + ex.ToString(), "BD2Launcher 错误", MessageBoxButton.OK, MessageBoxImage.Error);
                return 1;
            }
        }
    }
}
