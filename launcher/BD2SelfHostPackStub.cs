using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

[assembly: AssemblyTitle("棕色尘埃2 · 单机自建服整合包")]
[assembly: AssemblyDescription("棕色尘埃2 官服 / 单机自建服 一键解压与启动")]
[assembly: AssemblyVersion("1.0.0.0")]

namespace BD2SelfHostPackStub
{
    internal sealed class SubReadStream : Stream
    {
        private readonly Stream _inner;
        private readonly long _offset;
        private readonly long _length;
        private long _pos;

        public SubReadStream(Stream inner, long offset, long length)
        {
            _inner = inner;
            _offset = offset;
            _length = length;
            _pos = 0;
            _inner.Seek(_offset, SeekOrigin.Begin);
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return _length; } }

        public override long Position
        {
            get { return _pos; }
            set { Seek(value, SeekOrigin.Begin); }
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            if (_pos >= _length) return 0;
            long avail = _length - _pos;
            int toRead = count > avail ? (int)avail : count;
            if (toRead <= 0) return 0;
            long wantInner = _offset + _pos;
            if (_inner.Position != wantInner)
            {
                _inner.Seek(wantInner, SeekOrigin.Begin);
            }
            int read = _inner.Read(buffer, offset, toRead);
            _pos += read;
            return read;
        }

        public override long Seek(long offset, SeekOrigin origin)
        {
            long target = 0;
            if (origin == SeekOrigin.Begin) target = offset;
            else if (origin == SeekOrigin.Current) target = _pos + offset;
            else if (origin == SeekOrigin.End) target = _length + offset;
            if (target < 0) target = 0;
            if (target > _length) target = _length;
            _pos = target;
            _inner.Seek(_offset + _pos, SeekOrigin.Begin);
            return _pos;
        }

        public override void Flush() { }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
    }

    internal sealed class PayloadFooter
    {
        public string ExePath;
        public long ZipOffset;
        public long ZipLength;
        public string Sha256Hex;
    }

    internal sealed class ExtractWindow : Window
    {
        private readonly TextBlock _lblAction;
        private readonly TextBlock _lblDetail;
        private readonly ProgressBar _bar;

        public ExtractWindow()
        {
            Title = "棕色尘埃2 · 单机自建服";
            Width = 500;
            Height = 195;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = new SolidColorBrush(Color.FromRgb(11, 17, 32));
            Foreground = new SolidColorBrush(Color.FromRgb(241, 245, 249));
            FontFamily = new FontFamily("Microsoft YaHei UI");

            Border card = new Border();
            card.Margin = new Thickness(18);
            card.Padding = new Thickness(18, 16, 18, 16);
            card.CornerRadius = new CornerRadius(10);
            card.Background = new SolidColorBrush(Color.FromRgb(22, 32, 51));
            card.BorderBrush = new SolidColorBrush(Color.FromRgb(51, 65, 85));
            card.BorderThickness = new Thickness(1);

            StackPanel stack = new StackPanel();
            TextBlock heading = new TextBlock();
            heading.Text = "棕色尘埃2 · 单机自建服整合包";
            heading.FontSize = 17;
            heading.FontWeight = FontWeights.Bold;
            heading.Foreground = new SolidColorBrush(Color.FromRgb(241, 245, 249));
            heading.Margin = new Thickness(0, 0, 0, 6);
            stack.Children.Add(heading);

            _lblAction = new TextBlock();
            _lblAction.Text = "首次运行正在释放独立运行环境（内置 Python 与服务端）...";
            _lblAction.FontSize = 12.5;
            _lblAction.Foreground = new SolidColorBrush(Color.FromRgb(16, 185, 129));
            _lblAction.Margin = new Thickness(0, 0, 0, 12);
            stack.Children.Add(_lblAction);

            _bar = new ProgressBar();
            _bar.Height = 10;
            _bar.Minimum = 0;
            _bar.Maximum = 100;
            _bar.Value = 0;
            _bar.Background = new SolidColorBrush(Color.FromRgb(15, 23, 42));
            _bar.Foreground = new SolidColorBrush(Color.FromRgb(16, 185, 129));
            _bar.BorderThickness = new Thickness(0);
            stack.Children.Add(_bar);

            _lblDetail = new TextBlock();
            _lblDetail.Text = "正在校验资源包...";
            _lblDetail.FontSize = 11.5;
            _lblDetail.Foreground = new SolidColorBrush(Color.FromRgb(148, 163, 184));
            _lblDetail.Margin = new Thickness(0, 10, 0, 0);
            _lblDetail.TextTrimming = TextTrimming.CharacterEllipsis;
            stack.Children.Add(_lblDetail);

            card.Child = stack;
            Content = card;
        }

        public void SetProgress(int pct, string detail)
        {
            Dispatcher.BeginInvoke(new Action(delegate
            {
                if (pct >= 0 && pct <= 100) _bar.Value = pct;
                if (!string.IsNullOrEmpty(detail)) _lblDetail.Text = detail;
            }));
        }
    }

    internal static class Program
    {
        private const string Magic = "BD2SFX01";
        private const int FooterSize = 56;

        [STAThread]
        private static int Main(string[] args)
        {
            string extractDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "BD2SelfHost",
                "app");
            bool noLaunch = false;
            bool forceExtract = false;

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (a == "--extract-dir" && i + 1 < args.Length)
                {
                    extractDir = args[++i];
                }
                else if (a == "--no-launch")
                {
                    noLaunch = true;
                }
                else if (a == "--force-extract")
                {
                    forceExtract = true;
                }
            }

            PayloadFooter footer;
            try
            {
                footer = ReadFooter();
            }
            catch (Exception ex)
            {
                if (!noLaunch)
                {
                    MessageBox.Show("整合包文件头损坏，无法启动：\n" + ex.Message, "BD2SelfHost 错误", MessageBoxButton.OK, MessageBoxImage.Error);
                }
                else
                {
                    Console.Error.WriteLine("FOOTER_ERROR: " + ex.Message);
                }
                return 2;
            }

            string markerPath = Path.Combine(extractDir, ".payload_sha256");
            string launcherExe = Path.Combine(extractDir, "BD2Launcher.exe");

            if (!forceExtract && File.Exists(markerPath) && File.Exists(launcherExe))
            {
                try
                {
                    string existing = File.ReadAllText(markerPath, Encoding.ASCII).Trim().ToLowerInvariant();
                    if (existing == footer.Sha256Hex)
                    {
                        if (!noLaunch) LaunchInner(launcherExe, extractDir);
                        return 0;
                    }
                }
                catch { }
            }

            if (!forceExtract && File.Exists(launcherExe))
            {
                try
                {
                    string diskVer = ReadDiskVersion(extractDir);
                    string embVer = ReadEmbeddedVersion(footer);
                    if (!string.IsNullOrEmpty(diskVer) && !string.IsNullOrEmpty(embVer) && CompareSemVer(diskVer, embVer) > 0)
                    {
                        if (!noLaunch) LaunchInner(launcherExe, extractDir);
                        return 0;
                    }
                }
                catch { }
            }

            Application app = new Application();
            app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
            ExtractWindow win = new ExtractWindow();
            Exception extractErr = null;

            win.Loaded += delegate
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try
                    {
                        ExtractAll(footer, extractDir, win);
                    }
                    catch (Exception ex)
                    {
                        extractErr = ex;
                    }
                    win.Dispatcher.BeginInvoke(new Action(delegate
                    {
                        win.Close();
                        app.Shutdown(extractErr == null ? 0 : 1);
                    }));
                });
            };

            win.Show();
            int exitCode = app.Run();

            if (extractErr != null || exitCode != 0)
            {
                string msg = extractErr != null ? extractErr.Message : "未知解压错误";
                if (!noLaunch)
                {
                    MessageBox.Show("释放运行环境失败：\n" + msg, "BD2SelfHost 解压失败", MessageBoxButton.OK, MessageBoxImage.Error);
                }
                else
                {
                    Console.Error.WriteLine("EXTRACT_ERROR: " + msg);
                }
                return 3;
            }

            if (!noLaunch)
            {
                LaunchInner(launcherExe, extractDir);
            }
            return 0;
        }

        private static PayloadFooter ReadFooter()
        {
            string exePath = Process.GetCurrentProcess().MainModule.FileName;
            if (string.IsNullOrEmpty(exePath) || !File.Exists(exePath))
            {
                exePath = Assembly.GetExecutingAssembly().Location;
            }
            using (FileStream fs = new FileStream(exePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (fs.Length <= FooterSize)
                {
                    throw new InvalidDataException("EXE 中未嵌入运行环境数据包。");
                }
                fs.Seek(-FooterSize, SeekOrigin.End);
                byte[] buf = new byte[FooterSize];
                int got = 0;
                while (got < FooterSize)
                {
                    int r = fs.Read(buf, got, FooterSize - got);
                    if (r <= 0) break;
                    got += r;
                }
                if (got != FooterSize) throw new EndOfStreamException("读取文件尾失败。");

                string magic = Encoding.ASCII.GetString(buf, 0, 8);
                if (magic != Magic)
                {
                    throw new InvalidDataException("打包标记无效（" + magic + "），请重新下载完整单文件包。");
                }
                long zipOffset = BitConverter.ToInt64(buf, 8);
                long zipLength = BitConverter.ToInt64(buf, 16);
                if (zipOffset <= 0 || zipLength <= 0 || (zipOffset + zipLength != fs.Length - FooterSize))
                {
                    throw new InvalidDataException("内嵌数据偏移或长度校验失败，文件可能下载不完整。");
                }
                StringBuilder hex = new StringBuilder(64);
                for (int i = 24; i < 56; i++)
                {
                    hex.Append(buf[i].ToString("x2"));
                }
                return new PayloadFooter
                {
                    ExePath = exePath,
                    ZipOffset = zipOffset,
                    ZipLength = zipLength,
                    Sha256Hex = hex.ToString()
                };
            }
        }

        private static bool ShouldPreserveExisting(string relNorm)
        {
            if (relNorm.StartsWith("server/state/", StringComparison.OrdinalIgnoreCase) &&
                !relNorm.EndsWith(".py", StringComparison.OrdinalIgnoreCase)) return true;
            if (string.Equals(relNorm, "server/config/live_ops.json", StringComparison.OrdinalIgnoreCase)) return true;
            if (string.Equals(relNorm, "server/config/server.json", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("server/cert/", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("client/state/", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("client/profiles/", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("backups/", StringComparison.OrdinalIgnoreCase)) return true;
            if (string.Equals(relNorm, "launcher/config.json", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("mods/", StringComparison.OrdinalIgnoreCase) &&
                !string.Equals(relNorm, "mods/README.md", StringComparison.OrdinalIgnoreCase)) return true;
            if (relNorm.StartsWith("tools/work/", StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        private static void ExtractAll(PayloadFooter footer, string extractDir, ExtractWindow win)
        {
            Directory.CreateDirectory(extractDir);
            string baseFull = Path.GetFullPath(extractDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;

            using (FileStream fs = new FileStream(footer.ExePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SubReadStream sub = new SubReadStream(fs, footer.ZipOffset, footer.ZipLength))
            {
                // Quick integrity check on embedded zip payload
                win.SetProgress(2, "正在校验完整性...");
                using (SHA256 sha = SHA256.Create())
                {
                    byte[] actualHash = sha.ComputeHash(sub);
                    StringBuilder hex = new StringBuilder(64);
                    for (int i = 0; i < actualHash.Length; i++) hex.Append(actualHash[i].ToString("x2"));
                    if (hex.ToString() != footer.Sha256Hex)
                    {
                        throw new InvalidDataException("压缩载荷 SHA-256 校验失败，文件可能已损坏。");
                    }
                }
                sub.Seek(0, SeekOrigin.Begin);

                using (ZipArchive zip = new ZipArchive(sub, ZipArchiveMode.Read, true))
                {
                    int total = zip.Entries.Count;
                    int done = 0;
                    byte[] copyBuf = new byte[65536];
                    for (int i = 0; i < total; i++)
                    {
                        ZipArchiveEntry entry = zip.Entries[i];
                        string rel = entry.FullName.Replace('\\', '/').TrimStart('/');
                        if (string.IsNullOrEmpty(rel)) { done++; continue; }

                        string dest = Path.GetFullPath(Path.Combine(extractDir, rel.Replace('/', Path.DirectorySeparatorChar)));
                        if (!dest.StartsWith(baseFull, StringComparison.OrdinalIgnoreCase))
                        {
                            throw new InvalidDataException("非法归档路径: " + rel);
                        }

                        if (rel.EndsWith("/"))
                        {
                            Directory.CreateDirectory(dest);
                        }
                        else
                        {
                            string dir = Path.GetDirectoryName(dest);
                            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

                            if (!File.Exists(dest) || !ShouldPreserveExisting(rel))
                            {
                                using (Stream es = entry.Open())
                                using (FileStream outFs = new FileStream(dest, FileMode.Create, FileAccess.Write, FileShare.None))
                                {
                                    int n;
                                    while ((n = es.Read(copyBuf, 0, copyBuf.Length)) > 0)
                                    {
                                        outFs.Write(copyBuf, 0, n);
                                    }
                                }
                            }
                        }

                        done++;
                        if (done == total || (done % 40) == 0)
                        {
                            int pct = 5 + (int)(95.0 * done / Math.Max(1, total));
                            win.SetProgress(pct, string.Format("正在释放文件 ({0} / {1})：{2}", done, total, rel));
                        }
                    }
                }
            }

            File.WriteAllText(Path.Combine(extractDir, ".payload_sha256"), footer.Sha256Hex, Encoding.ASCII);
            win.SetProgress(100, "环境释放完成，正在启动启动器...");
        }

        private static void LaunchInner(string launcherExe, string extractDir)
        {
            if (!File.Exists(launcherExe))
            {
                throw new FileNotFoundException("未找到启动器: " + launcherExe);
            }
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = launcherExe;
            psi.WorkingDirectory = extractDir;
            psi.UseShellExecute = true;
            Process.Start(psi);
        }

        private static string ReadDiskVersion(string extractDir)
        {
            string vp = Path.Combine(extractDir, "VERSION");
            if (!File.Exists(vp)) return "";
            return (File.ReadAllText(vp, Encoding.UTF8) ?? "").Trim().TrimStart('v', 'V');
        }

        private static string ReadEmbeddedVersion(PayloadFooter footer)
        {
            using (FileStream fs = new FileStream(footer.ExePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SubReadStream sub = new SubReadStream(fs, footer.ZipOffset, footer.ZipLength))
            using (ZipArchive zip = new ZipArchive(sub, ZipArchiveMode.Read, true))
            {
                ZipArchiveEntry e = zip.GetEntry("VERSION");
                if (e == null) return "";
                using (Stream es = e.Open())
                using (StreamReader sr = new StreamReader(es, Encoding.UTF8))
                {
                    return (sr.ReadToEnd() ?? "").Trim().TrimStart('v', 'V');
                }
            }
        }

        private static int CompareSemVer(string a, string b)
        {
            int[] pa = ParseSemVer(a);
            int[] pb = ParseSemVer(b);
            int n = Math.Max(pa.Length, pb.Length);
            for (int i = 0; i < n; i++)
            {
                int va = i < pa.Length ? pa[i] : 0;
                int vb = i < pb.Length ? pb[i] : 0;
                if (va != vb) return va < vb ? -1 : 1;
            }
            return 0;
        }

        private static int[] ParseSemVer(string s)
        {
            string raw = (s ?? "").Trim().TrimStart('v', 'V');
            if (raw.Length == 0) return new int[0];
            int dash = raw.IndexOfAny(new char[] { '-', '+' });
            if (dash >= 0) raw = raw.Substring(0, dash);
            string[] parts = raw.Split('.');
            List<int> nums = new List<int>(parts.Length);
            for (int i = 0; i < parts.Length; i++)
            {
                string p = parts[i].Trim();
                int end = 0;
                while (end < p.Length && char.IsDigit(p[end])) end++;
                if (end == 0) break;
                int val;
                if (int.TryParse(p.Substring(0, end), out val)) nums.Add(val);
            }
            return nums.ToArray();
        }
    }
}
