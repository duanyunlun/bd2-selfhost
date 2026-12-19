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
    internal static partial class Backend
    {
        public static string ComputeFileSha256(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SHA256 sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(fs);
                StringBuilder sb = new StringBuilder(64);
                for (int i = 0; i < hash.Length; i++) sb.Append(hash[i].ToString("x2"));
                return sb.ToString();
            }
        }

        public static string ParseExpectedSha256(string sumsText, string targetFileName)
        {
            if (string.IsNullOrEmpty(sumsText) || string.IsNullOrEmpty(targetFileName)) return "";
            string[] lines = sumsText.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < lines.Length; i++)
            {
                string line = lines[i].Trim();
                if (line.Length < 66) continue;
                int sp = line.IndexOfAny(new char[] { ' ', '\t' });
                if (sp != 64) continue;
                string hex = line.Substring(0, 64).Trim().ToLowerInvariant();
                string fname = line.Substring(sp + 1).Trim().TrimStart('*');
                string leaf = Path.GetFileName(fname);
                if (string.Equals(leaf, targetFileName, StringComparison.OrdinalIgnoreCase))
                {
                    return hex;
                }
            }
            return "";
        }

        public static string DownloadTextWithFallback(string primaryUrl, Action<string> onLog)
        {
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            string[] candidates = BuildMirrorCandidates(primaryUrl);
            for (int i = 0; i < candidates.Length; i++)
            {
                string u = candidates[i];
                try
                {
                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(u);
                    req.Timeout = 8000;
                    req.ReadWriteTimeout = 8000;
                    req.UserAgent = "BD2SelfHost-Updater";
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    using (Stream st = resp.GetResponseStream())
                    using (StreamReader sr = new StreamReader(st, Encoding.UTF8))
                    {
                        return sr.ReadToEnd();
                    }
                }
                catch (Exception ex)
                {
                    if (onLog != null) onLog(I18n.T("[热更新] 校验清单通道失败 (", "[HotUpdate] Checksum mirror failed (") + u + "): " + ex.Message);
                }
            }
            return "";
        }

        public static void DownloadFileWithFallback(string primaryUrl, string destPath, Action<int, long, long> onProgress, Action<string> onLog)
        {
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            string[] candidates = BuildMirrorCandidates(primaryUrl);
            if (candidates.Length == 0) throw new ArgumentException(I18n.T("下载地址为空", "Download URL is empty"));
            string lastErr = I18n.T("下载失败", "Download failed");
            string partPath = destPath + ".part";

            for (int i = 0; i < candidates.Length; i++)
            {
                string u = candidates[i];
                try
                {
                    if (onLog != null) onLog(I18n.F("[热更新] 正在从通道 {0}/{1} 下载: {2}", "[HotUpdate] Downloading from mirror {0}/{1}: {2}", i + 1, candidates.Length, u));
                    if (File.Exists(partPath)) File.Delete(partPath);

                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(u);
                    req.Timeout = 15000;
                    req.ReadWriteTimeout = 15000;
                    req.UserAgent = "BD2SelfHost-Updater";
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    using (Stream rs = resp.GetResponseStream())
                    using (FileStream fs = new FileStream(partPath, FileMode.Create, FileAccess.Write, FileShare.None))
                    {
                        long total = resp.ContentLength;
                        long received = 0;
                        byte[] buf = new byte[32768];
                        int n;
                        int lastPct = -1;
                        while ((n = rs.Read(buf, 0, buf.Length)) > 0)
                        {
                            fs.Write(buf, 0, n);
                            received += n;
                            int pct = total > 0 ? (int)Math.Min(100, (received * 100L) / total) : -1;
                            if (onProgress != null && (pct != lastPct || total <= 0))
                            {
                                lastPct = pct;
                                onProgress(pct, received, total);
                            }
                        }
                    }

                    if (File.Exists(destPath)) File.Delete(destPath);
                    File.Move(partPath, destPath);
                    return;
                }
                catch (Exception ex)
                {
                    lastErr = ex.Message;
                    try { if (File.Exists(partPath)) File.Delete(partPath); } catch { }
                    if (onLog != null) onLog(I18n.T("[热更新] 通道失败 (", "[HotUpdate] Mirror failed (") + u + "): " + ex.Message);
                }
            }
            throw new IOException(I18n.T("所有下载通道均失败：", "All download mirrors failed: ") + lastErr);
        }

        public static void ExtractZipSafe(string zipPath, string destDir)
        {
            Directory.CreateDirectory(destDir);
            string baseFull = Path.GetFullPath(destDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
            using (ZipArchive zip = ZipFile.OpenRead(zipPath))
            {
                for (int i = 0; i < zip.Entries.Count; i++)
                {
                    ZipArchiveEntry entry = zip.Entries[i];
                    string rel = entry.FullName.Replace('\\', '/').TrimStart('/');
                    if (string.IsNullOrEmpty(rel)) continue;
                    string dest = Path.GetFullPath(Path.Combine(destDir, rel.Replace('/', Path.DirectorySeparatorChar)));
                    if (!dest.StartsWith(baseFull, StringComparison.OrdinalIgnoreCase))
                    {
                        throw new InvalidDataException(I18n.T("非法归档路径: ", "Invalid archive path: ") + rel);
                    }
                    if (rel.EndsWith("/"))
                    {
                        Directory.CreateDirectory(dest);
                    }
                    else
                    {
                        string dir = Path.GetDirectoryName(dest);
                        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                        entry.ExtractToFile(dest, true);
                    }
                }
            }
        }

        public static Process PrepareAndLaunchHotUpdate(
            string rootDir,
            string psExe,
            string zipPath,
            string expectedSha256,
            bool noRelaunch,
            Action<string> onLog,
            bool requireSha256 = true)
        {
            if (string.IsNullOrEmpty(zipPath) || !File.Exists(zipPath))
            {
                throw new FileNotFoundException(I18n.T("找不到热更新压缩包: ", "Hot-update archive not found: ") + zipPath);
            }
            string expNorm = (expectedSha256 ?? "").Trim();
            if (requireSha256 && expNorm.Length != 64)
            {
                throw new InvalidDataException(I18n.T("缺少有效的热更新包 SHA-256 校验值，已拒绝安装未校验更新包。", "Missing valid SHA-256 checksum; refusing to install unverified update package."));
            }
            string actualSha = ComputeFileSha256(zipPath);
            if (!string.IsNullOrEmpty(expNorm) &&
                !string.Equals(actualSha, expNorm, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(
                    I18n.F("热更新包 SHA-256 校验失败！\n期望: {0}\n实际: {1}", "Hot-update SHA-256 verification failed!\nExpected: {0}\nActual: {1}", expNorm, actualSha));
            }
            if (onLog != null) onLog(I18n.T("[热更新] SHA-256 校验通过: ", "[HotUpdate] SHA-256 verified: ") + actualSha);

            string tmpRoot = Path.Combine(Path.GetTempPath(), "BD2SelfHost-Update-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            string stageDir = Path.Combine(tmpRoot, "staged");
            Directory.CreateDirectory(stageDir);

            ExtractZipSafe(zipPath, stageDir);

            string effectiveStage = stageDir;
            string nested = Path.Combine(stageDir, "BD2SelfHost");
            if (!File.Exists(Path.Combine(effectiveStage, "VERSION")) &&
                File.Exists(Path.Combine(nested, "VERSION")))
            {
                effectiveStage = nested;
            }
            if (!File.Exists(Path.Combine(effectiveStage, "VERSION")) ||
                !File.Exists(Path.Combine(effectiveStage, "BD2Launcher.exe")))
            {
                throw new InvalidDataException(I18n.T("热更新包内容不完整（缺少 VERSION 或 BD2Launcher.exe）。", "Hot-update archive is incomplete (missing VERSION or BD2Launcher.exe)."));
            }

            string applySrc = Path.Combine(effectiveStage, "launcher", "apply_update.ps1");
            if (!File.Exists(applySrc))
            {
                applySrc = Path.Combine(rootDir, "launcher", "apply_update.ps1");
            }
            if (!File.Exists(applySrc))
            {
                throw new FileNotFoundException(I18n.T("缺少热更新应用脚本 launcher\\apply_update.ps1", "Missing hot-update applier script launcher\\apply_update.ps1"));
            }
            string runApply = Path.Combine(tmpRoot, "run_apply.ps1");
            File.Copy(applySrc, runApply, true);

            string targetFull = Path.GetFullPath(rootDir).TrimEnd('\\', '/');
            string targetLauncher = Path.Combine(targetFull, "BD2Launcher.exe");
            int curPid = Process.GetCurrentProcess().Id;

            StringBuilder args = new StringBuilder();
            args.Append("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ");
            args.Append(EscapeWinArgv(runApply));
            args.Append(" -ParentPid ").Append(curPid);
            args.Append(" -StageDir ").Append(EscapeWinArgv(effectiveStage));
            args.Append(" -TargetDir ").Append(EscapeWinArgv(targetFull));
            args.Append(" -LauncherExe ").Append(EscapeWinArgv(targetLauncher));
            args.Append(" -CleanupDir ").Append(EscapeWinArgv(tmpRoot));
            if (noRelaunch) args.Append(" -NoRelaunch");

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = string.IsNullOrEmpty(psExe) ? GetWinPowerShellExe() : psExe;
            psi.Arguments = args.ToString();
            psi.WorkingDirectory = tmpRoot;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;

            if (onLog != null) onLog(I18n.T("[热更新] 已拉起独立更新器，准备重启完成覆盖...", "[HotUpdate] Launched external updater; restarting to apply files..."));
            return Process.Start(psi);
        }


    }
}
