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

[assembly: AssemblyTitle("棕色尘埃2 启动器")]
[assembly: AssemblyDescription("棕色尘埃2 官服 / 单机自建服 一键切换与管理启动器")]
[assembly: AssemblyVersion("1.0.0.0")]


namespace BD2Launcher
{
    internal static class Palette
    {
        public static readonly SolidColorBrush BgWindow    = Freeze(Color.FromRgb(11, 17, 32));
        public static readonly SolidColorBrush BgHeader    = Freeze(Color.FromRgb(15, 23, 42));
        public static readonly SolidColorBrush BgCard      = Freeze(Color.FromRgb(22, 32, 51));
        public static readonly SolidColorBrush BgCardInner = Freeze(Color.FromRgb(30, 41, 59));
        public static readonly SolidColorBrush BgLog       = Freeze(Color.FromRgb(9, 13, 24));
        public static readonly SolidColorBrush BorderSub   = Freeze(Color.FromRgb(51, 65, 85));
        public static readonly SolidColorBrush TextMain    = Freeze(Color.FromRgb(241, 245, 249));
        public static readonly SolidColorBrush TextMuted   = Freeze(Color.FromRgb(148, 163, 184));
        public static readonly SolidColorBrush TextDim     = Freeze(Color.FromRgb(100, 116, 139));

        public static readonly SolidColorBrush Emerald     = Freeze(Color.FromRgb(16, 185, 129));
        public static readonly SolidColorBrush EmeraldDark = Freeze(Color.FromRgb(6, 78, 59));
        public static readonly SolidColorBrush Sky         = Freeze(Color.FromRgb(56, 189, 248));
        public static readonly SolidColorBrush SkyDark     = Freeze(Color.FromRgb(12, 74, 110));
        public static readonly SolidColorBrush Violet      = Freeze(Color.FromRgb(167, 139, 250));
        public static readonly SolidColorBrush VioletDark  = Freeze(Color.FromRgb(76, 29, 149));
        public static readonly SolidColorBrush Amber       = Freeze(Color.FromRgb(245, 158, 11));
        public static readonly SolidColorBrush AmberDark   = Freeze(Color.FromRgb(120, 53, 15));
        public static readonly SolidColorBrush Rose        = Freeze(Color.FromRgb(244, 63, 94));
        public static readonly SolidColorBrush RoseDark    = Freeze(Color.FromRgb(136, 19, 55));
        public static readonly SolidColorBrush SlateBtn    = Freeze(Color.FromRgb(30, 41, 59));

        private static SolidColorBrush Freeze(Color c)
        {
            SolidColorBrush b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }
    }

    internal sealed class LauncherEnv
    {
        public string RootDir;
        public string PsExe;
        public string GameDir;
        public string CacheDir;
        public string PythonExe;
        public string Mode;
        public bool AllReady;
        public bool GameDirOk;
        public bool CacheDirOk;
        public bool OrigBackupExists;
        public bool PythonOk;
        public string PythonVersion;
        public bool CertOk;
        public bool StateJunctionOk;
        public string StateTarget;
        public bool IntegrityOk;
        public string IntegrityLevel;
        public bool HostsOk;
        public bool ServerRunning;
        public int ServerPid;
        public bool GameRunning;
        public bool SkipHotfixSync;
        public bool ModStudioAvailable;
        public bool ModStudioRunning;
        public bool ComfyUiRunning;
        public bool HasAdminSummary;
        public string SummarySlotNo;
        public string SummarySlotName;
        public long SummaryGold;
        public long SummaryDia;
        public int SummaryChars;
        public int SummaryCsts;
        public string SummaryLine;
    }
}
