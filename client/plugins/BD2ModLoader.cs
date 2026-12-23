using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using HarmonyLib;
using Spine;
using Spine.Unity;
using UnityEngine;
using UnityEngine.UI;

namespace BD2ModLoader
{
    public enum ModAlphaMode
    {
        Auto = 0,
        Premultiply = 1,
        Straight = 2
    }

    public sealed class ModFileEntry
    {
        public string FullPath;
        public string RelativePath;
        public string TexKey;
        public string ScopeKey;
        public ModAlphaMode AlphaMode;
        public long LastWriteUtcTicks;
    }

    /// <summary>
    /// 纯逻辑索引、作用域匹配与 Alpha 像素变换工具，不依赖 Unity 运行时，便于独立单元测试。
    /// </summary>
    public static class ModIndexLogic
    {
        public static Dictionary<string, ModFileEntry> BuildIndex(
            string modsDir,
            Action<string> warnLogger = null)
        {
            var index = new Dictionary<string, ModFileEntry>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(modsDir) || !Directory.Exists(modsDir))
                return index;

            string rootFull = Path.GetFullPath(modsDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            var files = new List<string>();
            CollectImageFiles(rootFull, rootFull, files);
            files.Sort(StringComparer.OrdinalIgnoreCase);

            var dupTicks = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);

            for (int i = 0; i < files.Count; i++)
            {
                string full = files[i];
                string rel = full.Length > rootFull.Length + 1
                    ? full.Substring(rootFull.Length + 1)
                    : Path.GetFileName(full);

                string stem;
                ModAlphaMode mode = ParseFileName(Path.GetFileName(full), out stem);
                if (string.IsNullOrEmpty(stem)) continue;

                long mtime = 0;
                try { mtime = File.GetLastWriteTimeUtc(full).Ticks; }
                catch { mtime = 0; }

                string relDir = Path.GetDirectoryName(rel) ?? "";
                string scope = "";
                string texName = stem;

                if (!string.IsNullOrEmpty(relDir))
                {
                    string normDir = relDir.Replace('\\', '/').Trim('/');
                    int slash = normDir.IndexOf('/');
                    scope = slash >= 0 ? normDir.Substring(0, slash) : normDir;
                }
                else
                {
                    int sep = stem.IndexOf("__", StringComparison.Ordinal);
                    if (sep > 0 && sep + 2 < stem.Length)
                    {
                        scope = stem.Substring(0, sep);
                        texName = stem.Substring(sep + 2);
                    }
                }

                string normTex = NormalizeKey(texName);
                if (string.IsNullOrEmpty(normTex)) continue;

                string normScope = NormalizeKey(scope);
                string mapKey = string.IsNullOrEmpty(normScope)
                    ? normTex
                    : (normScope + "/" + normTex);

                var entry = new ModFileEntry
                {
                    FullPath = full,
                    RelativePath = rel.Replace('\\', '/'),
                    TexKey = normTex,
                    ScopeKey = normScope,
                    AlphaMode = mode,
                    LastWriteUtcTicks = mtime
                };

                long prevTicks;
                if (index.ContainsKey(mapKey))
                {
                    if (dupTicks.TryGetValue(mapKey, out prevTicks) && mtime < prevTicks)
                        continue;

                    if (warnLogger != null)
                    {
                        warnLogger(string.Format(
                            CultureInfo.InvariantCulture,
                            "[ModLoader] 发现同名贴图覆盖 key={0}: {1} 覆盖旧项",
                            mapKey, entry.RelativePath));
                    }
                }

                index[mapKey] = entry;
                dupTicks[mapKey] = mtime;
            }

            return index;
        }

        public static ModFileEntry ResolveMatch(
            Dictionary<string, ModFileEntry> index,
            string atlasOrSkeletonName,
            string textureName)
        {
            if (index == null || index.Count == 0) return null;

            string normTex = NormalizeKey(textureName);
            if (string.IsNullOrEmpty(normTex)) return null;

            if (!string.IsNullOrEmpty(atlasOrSkeletonName))
            {
                string rawScope = NormalizeScopeRaw(atlasOrSkeletonName);
                ModFileEntry hit;
                if (!string.IsNullOrEmpty(rawScope) && index.TryGetValue(rawScope + "/" + normTex, out hit))
                    return hit;

                string strippedScope = NormalizeKey(atlasOrSkeletonName);
                if (!string.IsNullOrEmpty(strippedScope) && !string.Equals(strippedScope, rawScope, StringComparison.OrdinalIgnoreCase))
                {
                    if (index.TryGetValue(strippedScope + "/" + normTex, out hit))
                        return hit;
                }
            }

            ModFileEntry globalHit;
            if (index.TryGetValue(normTex, out globalHit))
                return globalHit;

            return null;
        }

        public static ModAlphaMode ParseFileName(string fileName, out string stemOut)
        {
            stemOut = "";
            if (string.IsNullOrEmpty(fileName)) return ModAlphaMode.Auto;

            string noExt = Path.GetFileNameWithoutExtension(fileName) ?? "";
            if (noExt.EndsWith(".pma", StringComparison.OrdinalIgnoreCase))
            {
                stemOut = noExt.Substring(0, noExt.Length - 4);
                return ModAlphaMode.Premultiply;
            }
            if (noExt.EndsWith(".straight", StringComparison.OrdinalIgnoreCase))
            {
                stemOut = noExt.Substring(0, noExt.Length - 9);
                return ModAlphaMode.Straight;
            }

            stemOut = noExt;
            return ModAlphaMode.Auto;
        }

        public static string NormalizeScopeRaw(string name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            return name.Trim().ToLowerInvariant();
        }

        public static string NormalizeKey(string name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            string s = name.Trim();
            if (s.EndsWith(" (Instance)", StringComparison.OrdinalIgnoreCase))
                s = s.Substring(0, s.Length - 11).Trim();
            if (s.EndsWith("_Material", StringComparison.OrdinalIgnoreCase))
                s = s.Substring(0, s.Length - 9);
            else if (s.EndsWith("_Atlas", StringComparison.OrdinalIgnoreCase))
                s = s.Substring(0, s.Length - 6);
            else if (s.EndsWith("_SkeletonData", StringComparison.OrdinalIgnoreCase))
                s = s.Substring(0, s.Length - 13);
            return s.ToLowerInvariant();
        }

        public static void PremultiplyPixels(Color32[] pixels)
        {
            if (pixels == null) return;
            for (int i = 0; i < pixels.Length; i++)
            {
                Color32 c = pixels[i];
                if (c.a == 255) continue;
                if (c.a == 0)
                {
                    pixels[i] = new Color32(0, 0, 0, 0);
                    continue;
                }
                int a = c.a;
                pixels[i] = new Color32(
                    (byte)((c.r * a + 127) / 255),
                    (byte)((c.g * a + 127) / 255),
                    (byte)((c.b * a + 127) / 255),
                    c.a);
            }
        }

        public static void UnpremultiplyPixels(Color32[] pixels)
        {
            if (pixels == null) return;
            for (int i = 0; i < pixels.Length; i++)
            {
                Color32 c = pixels[i];
                if (c.a == 255 || c.a == 0) continue;
                int a = c.a;
                int r = (c.r * 255 + (a >> 1)) / a;
                int g = (c.g * 255 + (a >> 1)) / a;
                int b = (c.b * 255 + (a >> 1)) / a;
                if (r > 255) r = 255;
                if (g > 255) g = 255;
                if (b > 255) b = 255;
                pixels[i] = new Color32((byte)r, (byte)g, (byte)b, c.a);
            }
        }

        public static string SanitizeFilePart(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return "unnamed";
            char[] bad = Path.GetInvalidFileNameChars();
            var sb = new StringBuilder(raw.Length);
            for (int i = 0; i < raw.Length; i++)
            {
                char ch = raw[i];
                bool isBad = false;
                for (int j = 0; j < bad.Length; j++)
                {
                    if (ch == bad[j]) { isBad = true; break; }
                }
                sb.Append(isBad ? '_' : ch);
            }
            string res = sb.ToString().Trim();
            return res.Length == 0 ? "unnamed" : res;
        }

        public static Dictionary<string, List<string>> ParseHiddenSlotRules(string filePath)
        {
            var rules = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(filePath) || !File.Exists(filePath))
                return rules;

            try
            {
                string[] lines = File.ReadAllLines(filePath, Encoding.UTF8);
                for (int i = 0; i < lines.Length; i++)
                {
                    string raw = (lines[i] ?? "").Trim();
                    if (raw.Length == 0 || raw.StartsWith("#", StringComparison.Ordinal) || raw.StartsWith("//", StringComparison.Ordinal))
                        continue;

                    int colon = raw.IndexOf(':');
                    if (colon <= 0 || colon >= raw.Length - 1)
                        continue;

                    string scopeRaw = raw.Substring(0, colon).Trim();
                    string listRaw = raw.Substring(colon + 1).Trim();
                    string normScope = scopeRaw == "*" ? "*" : NormalizeKey(scopeRaw);
                    if (string.IsNullOrEmpty(normScope)) continue;

                    List<string> pats;
                    if (!rules.TryGetValue(normScope, out pats))
                    {
                        pats = new List<string>();
                        rules[normScope] = pats;
                    }

                    string[] parts = listRaw.Split(new[] { ',', ';' }, StringSplitOptions.RemoveEmptyEntries);
                    for (int j = 0; j < parts.Length; j++)
                    {
                        string p = (parts[j] ?? "").Trim().ToLowerInvariant();
                        if (p.Length > 0 && !pats.Contains(p))
                            pats.Add(p);
                    }
                }
            }
            catch
            {
            }
            return rules;
        }

        public static bool HasMatchingScope(Dictionary<string, List<string>> rules, string skeletonScope)
        {
            if (rules == null || rules.Count == 0) return false;
            if (rules.ContainsKey("*")) return true;
            if (string.IsNullOrEmpty(skeletonScope)) return false;

            string raw = NormalizeScopeRaw(skeletonScope);
            if (!string.IsNullOrEmpty(raw) && rules.ContainsKey(raw)) return true;

            string stripped = NormalizeKey(skeletonScope);
            return !string.IsNullOrEmpty(stripped) && rules.ContainsKey(stripped);
        }

        public static bool IsSlotHidden(
            Dictionary<string, List<string>> rules,
            string skeletonScope,
            string slotName,
            string attachmentName)
        {
            if (rules == null || rules.Count == 0) return false;

            string sName = (slotName ?? "").Trim().ToLowerInvariant();
            string aName = (attachmentName ?? "").Trim().ToLowerInvariant();
            if (sName.Length == 0 && aName.Length == 0) return false;

            List<string> pats;
            if (!string.IsNullOrEmpty(skeletonScope))
            {
                string raw = NormalizeScopeRaw(skeletonScope);
                if (!string.IsNullOrEmpty(raw) && rules.TryGetValue(raw, out pats) && MatchesAnyPattern(pats, sName, aName))
                    return true;

                string stripped = NormalizeKey(skeletonScope);
                if (!string.IsNullOrEmpty(stripped) && !string.Equals(stripped, raw, StringComparison.OrdinalIgnoreCase) &&
                    rules.TryGetValue(stripped, out pats) && MatchesAnyPattern(pats, sName, aName))
                    return true;
            }

            if (rules.TryGetValue("*", out pats) && MatchesAnyPattern(pats, sName, aName))
                return true;

            return false;
        }

        private static bool MatchesAnyPattern(List<string> patterns, string slotName, string attachmentName)
        {
            for (int i = 0; i < patterns.Count; i++)
            {
                string pat = patterns[i];
                if (slotName.Length > 0 && WildcardMatch(slotName, pat)) return true;
                if (attachmentName.Length > 0 && WildcardMatch(attachmentName, pat)) return true;
            }
            return false;
        }

        public static bool WildcardMatch(string text, string pattern)
        {
            if (text == null || pattern == null) return false;
            int ti = 0, pi = 0, starIdx = -1, matchIdx = 0;
            while (ti < text.Length)
            {
                if (pi < pattern.Length && (pattern[pi] == '?' || pattern[pi] == text[ti]))
                {
                    ti++;
                    pi++;
                }
                else if (pi < pattern.Length && pattern[pi] == '*')
                {
                    starIdx = pi;
                    matchIdx = ti;
                    pi++;
                }
                else if (starIdx != -1)
                {
                    pi = starIdx + 1;
                    matchIdx++;
                    ti = matchIdx;
                }
                else
                {
                    return false;
                }
            }
            while (pi < pattern.Length && pattern[pi] == '*')
                pi++;
            return pi == pattern.Length;
        }

        private static void CollectImageFiles(string rootDir, string dir, List<string> outFiles)
        {
            try
            {
                string[] subDirs = Directory.GetDirectories(dir);
                for (int i = 0; i < subDirs.Length; i++)
                {
                    string name = Path.GetFileName(subDirs[i]) ?? "";
                    if (name.StartsWith("_", StringComparison.Ordinal) || name.StartsWith(".", StringComparison.Ordinal))
                        continue;
                    CollectImageFiles(rootDir, subDirs[i], outFiles);
                }

                string[] files = Directory.GetFiles(dir);
                for (int i = 0; i < files.Length; i++)
                {
                    string ext = Path.GetExtension(files[i]) ?? "";
                    if (ext.Equals(".png", StringComparison.OrdinalIgnoreCase) ||
                        ext.Equals(".jpg", StringComparison.OrdinalIgnoreCase) ||
                        ext.Equals(".jpeg", StringComparison.OrdinalIgnoreCase))
                    {
                        outFiles.Add(files[i]);
                    }
                }
            }
            catch
            {
            }
        }
    }

    [BepInPlugin(Guid, "BD2 Mod Loader", "1.0.0")]
    public class ModLoaderPlugin : BaseUnityPlugin
    {
        public const string Guid = "bd2.modloader";
        private const string DefaultModsDir = @"D:\BD2SelfHost\mods";

        private sealed class MaterialBackup
        {
            public Material Material;
            public Texture OriginalTexture;
            public string OriginalTexName;
            public string ScopeName;
            public bool IsPma;
            public bool AppliedPma;
            public Texture2D CurrentModTexture;
            public string AppliedFilePath;
            public long AppliedFileTicks;
        }

        private sealed class DumpTarget
        {
            public Texture Texture;
            public Material Material;
            public SpineAtlasAsset AtlasAsset;
            public string ScopeName;
            public string TextureName;
            public string SourceKind;
            public bool IsPma;
        }

        internal static ManualLogSource Log;
        internal static ModLoaderPlugin Instance;

        internal static ConfigEntry<bool> Enabled;
        internal static ConfigEntry<string> ModsDir;
        internal static ConfigEntry<bool> AutoReloadOnChange;
        internal static ConfigEntry<bool> AutoPremultiplyAlpha;
        internal static ConfigEntry<bool> AutoUnpremultiplyOnDump;
        internal static ConfigEntry<bool> ShowOsdToast;

        private sealed class SlotHideBackup
        {
            public Slot Slot;
            public object OriginalAttachment;
        }

        private static readonly Dictionary<int, MaterialBackup> Backups = new Dictionary<int, MaterialBackup>();
        private static readonly Dictionary<int, Texture> TextureRemap = new Dictionary<int, Texture>();
        private static readonly List<Texture2D> PendingDestroyTextures = new List<Texture2D>();
        private static Dictionary<string, ModFileEntry> ModIndex = new Dictionary<string, ModFileEntry>(StringComparer.OrdinalIgnoreCase);
        private static Dictionary<string, List<string>> HiddenRules = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
        private static readonly HashSet<string> LoggedHiddenScopes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private static int _modIndexGeneration;
        private static readonly Dictionary<int, int> CheckedMaterialGen = new Dictionary<int, int>();
        private static readonly Dictionary<int, bool> MatchingHiddenScopeCache = new Dictionary<int, bool>();

        private static readonly FieldInfo SkeletonGraphicBaseTextureField =
            typeof(SkeletonGraphic).GetField("baseTexture", BindingFlags.Instance | BindingFlags.NonPublic);
        private static readonly FieldInfo SkeletonGraphicUsedTexturesField =
            typeof(SkeletonGraphic).GetField("usedTextures", BindingFlags.Instance | BindingFlags.NonPublic);
        private static readonly FieldInfo SlotAttachmentField =
            typeof(Slot).GetField("attachment", BindingFlags.Instance | BindingFlags.NonPublic);

        private FileSystemWatcher _watcher;
        private readonly object _watchLock = new object();
        private long _pendingReloadAtUtcTicks;

        private string _toastText = "";
        private float _toastUntilRealtime;
        private bool _f9DownPrev;
        private bool _f10DownPrev;
        private bool _activeMode;
        private bool _pendingSyncAndFlush;
        private float _nextPruneRealtime;
        private int _selfPid;

        [DllImport("user32.dll")]
        private static extern IntPtr GetForegroundWindow();

        [DllImport("user32.dll")]
        private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

        [DllImport("user32.dll")]
        private static extern short GetAsyncKeyState(int vKey);

        private const int VK_SHIFT = 0x10;
        private const int VK_F9 = 0x78;
        private const int VK_F10 = 0x79;

        private void Awake()
        {
            Instance = this;
            Log = Logger;
            _selfPid = Process.GetCurrentProcess().Id;

            Enabled = Config.Bind("General", "Enabled", true,
                "是否启用 Spine 运行时贴图 MOD 热替换（仅自建服模式生效）。");
            ModsDir = Config.Bind("General", "ModsDir", DefaultModsDir,
                "贴图 MOD 目录（放入同名 PNG 即替换，默认导出位于 _dumped 子目录）。");
            AutoReloadOnChange = Config.Bind("General", "AutoReloadOnChange", true,
                "监听 ModsDir 下图片增删改并自动热重载。");
            AutoPremultiplyAlpha = Config.Bind("General", "AutoPremultiplyAlpha", true,
                "替换 Spine PMA 材质时自动对普通透明 PNG 执行 Alpha 预乘（文件名以 .pma.png 或 .straight.png 结尾可显式覆盖）。");
            AutoUnpremultiplyOnDump = Config.Bind("General", "AutoUnpremultiplyOnDump", true,
                "按 F9 导出 Spine 原图时自动反预乘 Alpha，方便直接在画图软件中编辑。");
            ShowOsdToast = Config.Bind("General", "ShowOsdToast", true,
                "导出/重载时在屏幕左上角显示简短状态提示。");

            string mode = ReadMode(ModsDir.Value);
            if (string.Equals(mode, "official", StringComparison.OrdinalIgnoreCase))
            {
                Log.LogInfo("[ModLoader] 当前为官服模式 (mode=official)，已安全禁用。");
                return;
            }

            if (!Enabled.Value)
            {
                Log.LogInfo("[ModLoader] 插件已在配置中禁用 (Enabled=false)。");
                return;
            }

            _activeMode = true;
            try
            {
                gameObject.hideFlags |= HideFlags.HideAndDontSave;
                UnityEngine.Object.DontDestroyOnLoad(gameObject);
            }
            catch { }
            EnsureDirectory(ModsDir.Value);
            RefreshModIndex();
            StartWatcher();
            ApplyHarmonyPatches();

            Log.LogInfo(string.Format(
                CultureInfo.InvariantCulture,
                "[ModLoader] 已就绪 (mode={0}, modsDir={1}, indexed={2}, hiddenRules={3}, 热键: F9=导出当前Spine原图, Shift+F9=导出全部已加载Atlas, F10=热重载)",
                mode, ModsDir.Value, ModIndex.Count, HiddenRules.Count));
        }

        private void Update()
        {
            if (!_activeMode) return;

            long dueTicks = 0;
            lock (_watchLock)
            {
                if (_pendingReloadAtUtcTicks > 0 && DateTime.UtcNow.Ticks >= _pendingReloadAtUtcTicks)
                {
                    dueTicks = _pendingReloadAtUtcTicks;
                    _pendingReloadAtUtcTicks = 0;
                }
            }
            if (dueTicks > 0)
            {
                ReloadAllMods("文件变更自动热重载");
            }
            else if (_pendingSyncAndFlush)
            {
                _pendingSyncAndFlush = false;
                SkeletonGraphic[] graphics = Resources.FindObjectsOfTypeAll<SkeletonGraphic>();
                for (int i = 0; i < graphics.Length; i++)
                {
                    SkeletonGraphic sg = graphics[i];
                    if (sg != null) SyncSkeletonGraphicTextures(sg, true);
                }
                FlushPendingDestroyTextures();
            }
            else if (Backups.Count > 0 && Time.realtimeSinceStartup >= _nextPruneRealtime)
            {
                _nextPruneRealtime = Time.realtimeSinceStartup + 5.0f;
                PruneDeadBackups();
                if (PendingDestroyTextures.Count > 0)
                    FlushPendingDestroyTextures();
            }

            if (!IsSelfWindowFocused())
            {
                _f9DownPrev = false;
                _f10DownPrev = false;
                return;
            }

            bool f9Down = (GetAsyncKeyState(VK_F9) & 0x8000) != 0;
            bool f10Down = (GetAsyncKeyState(VK_F10) & 0x8000) != 0;

            if (f9Down && !_f9DownPrev)
            {
                bool shiftDown = (GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0;
                if (shiftDown)
                    DumpLoadedAtlasAssets();
                else
                    DumpActiveSpineTextures();
            }

            if (f10Down && !_f10DownPrev)
            {
                ReloadAllMods("F10 手动热重载");
            }

            _f9DownPrev = f9Down;
            _f10DownPrev = f10Down;
        }

        private void OnGUI()
        {
            if (!_activeMode || !ShowOsdToast.Value) return;
            if (string.IsNullOrEmpty(_toastText) || Time.realtimeSinceStartup > _toastUntilRealtime) return;

            var style = new GUIStyle(GUI.skin.box);
            style.fontSize = 14;
            style.alignment = TextAnchor.MiddleLeft;
            style.wordWrap = true;
            style.normal.textColor = Color.white;
            GUI.Box(new Rect(14f, 14f, 640f, 54f), _toastText, style);
        }

        private void OnDestroy()
        {
            StopWatcher();
            HiddenRules.Clear();
            LoggedHiddenScopes.Clear();
            RestoreAllMaterials();
        }

        private void ShowToast(string message, float seconds = 3.5f)
        {
            if (!ShowOsdToast.Value) return;
            _toastText = message;
            _toastUntilRealtime = Time.realtimeSinceStartup + seconds;
        }

        private bool IsSelfWindowFocused()
        {
            try
            {
                IntPtr fg = GetForegroundWindow();
                if (fg == IntPtr.Zero) return false;
                uint pid;
                GetWindowThreadProcessId(fg, out pid);
                return (int)pid == _selfPid;
            }
            catch
            {
                return false;
            }
        }

        private static string ReadMode(string modsDir)
        {
            try
            {
                string envPath = Environment.GetEnvironmentVariable("BD2_MODE_FILE");
                if (!string.IsNullOrEmpty(envPath) && File.Exists(envPath))
                {
                    string val = (File.ReadAllText(envPath, Encoding.UTF8) ?? "").Trim();
                    if (!string.IsNullOrEmpty(val)) return val;
                }

                if (!string.IsNullOrEmpty(modsDir))
                {
                    string rootDir = Path.GetDirectoryName(Path.GetFullPath(modsDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
                    if (!string.IsNullOrEmpty(rootDir))
                    {
                        string derived = Path.Combine(rootDir, @"client\profiles\mode.txt");
                        if (File.Exists(derived))
                        {
                            string val = (File.ReadAllText(derived, Encoding.UTF8) ?? "").Trim();
                            if (!string.IsNullOrEmpty(val)) return val;
                        }
                    }
                }

                string fallback = @"D:\BD2SelfHost\client\profiles\mode.txt";
                if (File.Exists(fallback))
                {
                    string val = (File.ReadAllText(fallback, Encoding.UTF8) ?? "").Trim();
                    if (!string.IsNullOrEmpty(val)) return val;
                }
            }
            catch
            {
            }
            return "unknown";
        }

        private static void EnsureDirectory(string dir)
        {
            try
            {
                if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                    Directory.CreateDirectory(dir);
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] 创建目录失败 " + dir + ": " + e.Message);
            }
        }

        private void StartWatcher()
        {
            StopWatcher();
            if (!AutoReloadOnChange.Value) return;
            try
            {
                string dir = ModsDir.Value;
                if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return;

                _watcher = new FileSystemWatcher(dir);
                _watcher.IncludeSubdirectories = true;
                _watcher.NotifyFilter = NotifyFilters.FileName | NotifyFilters.LastWrite | NotifyFilters.CreationTime | NotifyFilters.Size;
                _watcher.Created += OnModsDirChanged;
                _watcher.Changed += OnModsDirChanged;
                _watcher.Deleted += OnModsDirChanged;
                _watcher.Renamed += OnModsDirRenamed;
                _watcher.EnableRaisingEvents = true;
            }
            catch (Exception e)
            {
                Log.LogWarning("[ModLoader] 启动目录监听失败（仍可用 F10 手动重载）: " + e.Message);
            }
        }

        private void StopWatcher()
        {
            if (_watcher != null)
            {
                try
                {
                    _watcher.EnableRaisingEvents = false;
                    _watcher.Created -= OnModsDirChanged;
                    _watcher.Changed -= OnModsDirChanged;
                    _watcher.Deleted -= OnModsDirChanged;
                    _watcher.Renamed -= OnModsDirRenamed;
                    _watcher.Dispose();
                }
                catch { }
                _watcher = null;
            }
        }

        private void OnModsDirChanged(object sender, FileSystemEventArgs e)
        {
            ScheduleWatchReload(e.FullPath);
        }

        private void OnModsDirRenamed(object sender, RenamedEventArgs e)
        {
            ScheduleWatchReload(e.FullPath);
            ScheduleWatchReload(e.OldFullPath);
        }

        private void ScheduleWatchReload(string path)
        {
            if (string.IsNullOrEmpty(path)) return;
            string modsRoot = ModsDir.Value ?? "";
            string dumpedPrefix = Path.Combine(modsRoot, "_");
            if (path.StartsWith(dumpedPrefix, StringComparison.OrdinalIgnoreCase)) return;

            string ext = Path.GetExtension(path) ?? "";
            string fileName = Path.GetFileName(path) ?? "";
            bool isHiddenRulesFile = fileName.Equals("hidden_slots.txt", StringComparison.OrdinalIgnoreCase);
            if (!isHiddenRulesFile &&
                !ext.Equals(".png", StringComparison.OrdinalIgnoreCase) &&
                !ext.Equals(".jpg", StringComparison.OrdinalIgnoreCase) &&
                !ext.Equals(".jpeg", StringComparison.OrdinalIgnoreCase) &&
                !string.IsNullOrEmpty(ext))
                return;

            lock (_watchLock)
            {
                _pendingReloadAtUtcTicks = DateTime.UtcNow.Ticks + TimeSpan.FromMilliseconds(350).Ticks;
            }
        }

        private void ApplyHarmonyPatches()
        {
            var h = new Harmony(Guid);

            MethodInfo mAtlas = AccessTools.Method(typeof(SpineAtlasAsset), "GetAtlas", new[] { typeof(bool) });
            if (mAtlas != null)
            {
                h.Patch(
                    mAtlas,
                    prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SpineAtlasAsset_GetAtlas"),
                    postfix: new HarmonyMethod(typeof(ModLoaderPlugin), "Postfix_SpineAtlasAsset_GetAtlas"));
                Log.LogInfo("[ModLoader] 已挂钩 SpineAtlasAsset.GetAtlas");
            }
            else
            {
                Log.LogWarning("[ModLoader] 未找到 SpineAtlasAsset.GetAtlas(bool)");
            }

            MethodInfo mSkelData = AccessTools.Method(typeof(SkeletonDataAsset), "GetSkeletonData", new[] { typeof(bool) });
            if (mSkelData != null)
            {
                h.Patch(
                    mSkelData,
                    prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SkeletonDataAsset_GetSkeletonData"),
                    postfix: new HarmonyMethod(typeof(ModLoaderPlugin), "Postfix_SkeletonDataAsset_GetSkeletonData"));
                Log.LogInfo("[ModLoader] 已挂钩 SkeletonDataAsset.GetSkeletonData");
            }
            else
            {
                Log.LogWarning("[ModLoader] 未找到 SkeletonDataAsset.GetSkeletonData(bool)");
            }

            MethodInfo mSkelGraphic = AccessTools.Method(typeof(SkeletonGraphic), "Initialize", new[] { typeof(bool) });
            if (mSkelGraphic != null)
            {
                h.Patch(
                    mSkelGraphic,
                    prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SkeletonGraphic_Initialize"),
                    postfix: new HarmonyMethod(typeof(ModLoaderPlugin), "Postfix_SkeletonGraphic_Initialize"));
                Log.LogInfo("[ModLoader] 已挂钩 SkeletonGraphic.Initialize");
            }
            else
            {
                Log.LogWarning("[ModLoader] 未找到 SkeletonGraphic.Initialize(bool)");
            }

            MethodInfo mSkelRenderer = AccessTools.Method(typeof(SkeletonRenderer), "Initialize", new[] { typeof(bool), typeof(bool) })
                ?? AccessTools.Method(typeof(SkeletonRenderer), "Initialize", new[] { typeof(bool) });
            if (mSkelRenderer != null)
            {
                h.Patch(
                    mSkelRenderer,
                    prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SkeletonRenderer_Initialize"),
                    postfix: new HarmonyMethod(typeof(ModLoaderPlugin), "Postfix_SkeletonRenderer_Initialize"));
                Log.LogInfo("[ModLoader] 已挂钩 SkeletonRenderer.Initialize");
            }
            else
            {
                Log.LogWarning("[ModLoader] 未找到 SkeletonRenderer.Initialize");
            }

            if (SlotAttachmentField != null)
            {
                MethodInfo mSgUpdateMesh = AccessTools.Method(typeof(SkeletonGraphic), "UpdateMesh", Type.EmptyTypes);
                if (mSgUpdateMesh != null)
                {
                    h.Patch(
                        mSgUpdateMesh,
                        prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SkeletonGraphic_UpdateMesh"),
                        finalizer: new HarmonyMethod(typeof(ModLoaderPlugin), "Finalizer_RestoreSlots"));
                    Log.LogInfo("[ModLoader] 已挂钩 SkeletonGraphic.UpdateMesh (无损 Slot 隐藏)");
                }

                MethodInfo mSrLateUpdate = AccessTools.Method(typeof(SkeletonRenderer), "LateUpdate", Type.EmptyTypes);
                if (mSrLateUpdate != null)
                {
                    h.Patch(
                        mSrLateUpdate,
                        prefix: new HarmonyMethod(typeof(ModLoaderPlugin), "Prefix_SkeletonRenderer_LateUpdate"),
                        finalizer: new HarmonyMethod(typeof(ModLoaderPlugin), "Finalizer_RestoreSlots"));
                    Log.LogInfo("[ModLoader] 已挂钩 SkeletonRenderer.LateUpdate (无损 Slot 隐藏)");
                }
            }
            else
            {
                Log.LogWarning("[ModLoader] 未找到 Spine.Slot.attachment 字段，已跳过 Slot 隐藏挂钩");
            }
        }

        private static bool HasMatchingHiddenScopeCached(SkeletonDataAsset sda)
        {
            if (HiddenRules == null || HiddenRules.Count == 0) return false;
            if (HiddenRules.ContainsKey("*")) return true;
            if (object.ReferenceEquals(sda, null)) return false;

            int sdaId = sda.GetInstanceID();
            bool matched;
            if (MatchingHiddenScopeCache.TryGetValue(sdaId, out matched))
                return matched;

            matched = ModIndexLogic.HasMatchingScope(HiddenRules, sda.name ?? "");
            if (MatchingHiddenScopeCache.Count > 2048)
                MatchingHiddenScopeCache.Clear();
            MatchingHiddenScopeCache[sdaId] = matched;
            return matched;
        }

        private static void Prefix_SkeletonGraphic_UpdateMesh(SkeletonGraphic __instance, out List<SlotHideBackup> __state)
        {
            __state = null;
            if (HiddenRules.Count == 0) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || object.ReferenceEquals(__instance, null) || !__instance.IsValid)
                    return;
                SkeletonDataAsset sda = __instance.skeletonDataAsset;
                if (!HasMatchingHiddenScopeCached(sda))
                    return;
                string scope = !object.ReferenceEquals(sda, null) ? sda.name : "";
                __state = HideMatchedSlots(__instance.Skeleton, scope);
            }
            catch
            {
            }
        }

        private static void Prefix_SkeletonRenderer_LateUpdate(SkeletonRenderer __instance, out List<SlotHideBackup> __state)
        {
            __state = null;
            if (HiddenRules.Count == 0) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || object.ReferenceEquals(__instance, null) || !__instance.valid)
                    return;
                SkeletonDataAsset sda = __instance.skeletonDataAsset;
                if (!HasMatchingHiddenScopeCached(sda))
                    return;
                string scope = !object.ReferenceEquals(sda, null) ? sda.name : "";
                __state = HideMatchedSlots(__instance.skeleton, scope);
            }
            catch
            {
            }
        }

        private static Exception Finalizer_RestoreSlots(Exception __exception, List<SlotHideBackup> __state)
        {
            if (__state != null && SlotAttachmentField != null)
            {
                for (int i = 0; i < __state.Count; i++)
                {
                    SlotHideBackup item = __state[i];
                    if (item != null && item.Slot != null)
                    {
                        try { SlotAttachmentField.SetValue(item.Slot, item.OriginalAttachment); }
                        catch { }
                    }
                }
            }
            return __exception;
        }

        private static List<SlotHideBackup> HideMatchedSlots(Skeleton skel, string scope)
        {
            if (skel == null || skel.Slots == null || SlotAttachmentField == null) return null;
            List<SlotHideBackup> hidden = null;
            ExposedList<Slot> slots = skel.Slots;
            for (int i = 0; i < slots.Count; i++)
            {
                Slot slot = slots.Items[i];
                if (slot == null) continue;
                object curAtt = SlotAttachmentField.GetValue(slot);
                if (curAtt == null) continue;
                string slotName = slot.Data != null ? slot.Data.Name : "";
                Attachment att = curAtt as Attachment;
                string attName = att != null ? att.Name : "";
                if (ModIndexLogic.IsSlotHidden(HiddenRules, scope, slotName, attName))
                {
                    if (hidden == null) hidden = new List<SlotHideBackup>();
                    hidden.Add(new SlotHideBackup { Slot = slot, OriginalAttachment = curAtt });
                    SlotAttachmentField.SetValue(slot, null);
                }
            }
            if (hidden != null && hidden.Count > 0 && Log != null)
            {
                string logKey = ModIndexLogic.NormalizeKey(scope);
                if (!string.IsNullOrEmpty(logKey) && LoggedHiddenScopes.Add(logKey))
                {
                    var names = new List<string>(hidden.Count);
                    for (int i = 0; i < hidden.Count; i++)
                    {
                        Slot hs = hidden[i].Slot;
                        names.Add(hs != null && hs.Data != null ? hs.Data.Name : "?");
                    }
                    Log.LogInfo(string.Format(
                        CultureInfo.InvariantCulture,
                        "[ModLoader] 已无损隐藏 {0} 的 {1} 个部件: {2}",
                        scope, hidden.Count, string.Join(", ", names.ToArray())));
                }
            }
            return hidden;
        }

        private static void Prefix_SpineAtlasAsset_GetAtlas(SpineAtlasAsset __instance, out bool __state)
        {
            __state = !object.ReferenceEquals(__instance, null) && !__instance.IsLoaded;
        }

        private static void Postfix_SpineAtlasAsset_GetAtlas(SpineAtlasAsset __instance, bool __state)
        {
            if (!__state) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || __instance == null) return;
                ApplyToAtlasAsset(__instance, false);
                if (PendingDestroyTextures.Count > 0) Instance._pendingSyncAndFlush = true;
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] GetAtlas Postfix 异常: " + e.Message);
            }
        }

        private static void Prefix_SkeletonDataAsset_GetSkeletonData(SkeletonDataAsset __instance, out bool __state)
        {
            __state = !object.ReferenceEquals(__instance, null) && !__instance.IsLoaded;
        }

        private static void Postfix_SkeletonDataAsset_GetSkeletonData(SkeletonDataAsset __instance, bool __state)
        {
            if (!__state) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || __instance == null) return;
                ApplyToSkeletonDataAsset(__instance, false, null);
                if (PendingDestroyTextures.Count > 0) Instance._pendingSyncAndFlush = true;
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] GetSkeletonData Postfix 异常: " + e.Message);
            }
        }

        private static void Prefix_SkeletonGraphic_Initialize(SkeletonGraphic __instance, bool __0, out bool __state)
        {
            __state = !object.ReferenceEquals(__instance, null) && (__0 || !__instance.IsValid);
        }

        private static void Postfix_SkeletonGraphic_Initialize(SkeletonGraphic __instance, bool __state)
        {
            if (!__state) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || __instance == null) return;
                if (__instance.skeletonDataAsset != null)
                    ApplyToSkeletonDataAsset(__instance.skeletonDataAsset, false, null);
                SyncSkeletonGraphicTextures(__instance, false);
                if (PendingDestroyTextures.Count > 0) Instance._pendingSyncAndFlush = true;
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] SkeletonGraphic.Initialize Postfix 异常: " + e.Message);
            }
        }

        private static void Prefix_SkeletonRenderer_Initialize(SkeletonRenderer __instance, bool __0, out bool __state)
        {
            __state = !object.ReferenceEquals(__instance, null) && (__0 || !__instance.valid);
        }

        private static void Postfix_SkeletonRenderer_Initialize(SkeletonRenderer __instance, bool __state)
        {
            if (!__state) return;
            try
            {
                if (object.ReferenceEquals(Instance, null) || !Instance._activeMode || __instance == null) return;
                if (__instance.skeletonDataAsset != null)
                    ApplyToSkeletonDataAsset(__instance.skeletonDataAsset, false, null);
                ApplyToRendererMaterials(__instance.GetComponent<MeshRenderer>(), __instance.skeletonDataAsset != null ? __instance.skeletonDataAsset.name : "", false, null);
                if (PendingDestroyTextures.Count > 0) Instance._pendingSyncAndFlush = true;
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] SkeletonRenderer.Initialize Postfix 异常: " + e.Message);
            }
        }

        private static void RefreshModIndex()
        {
            string modsDir = ModsDir.Value;
            ModIndex = ModIndexLogic.BuildIndex(modsDir, msg =>
            {
                if (Log != null) Log.LogWarning(msg);
            });
            HiddenRules = ModIndexLogic.ParseHiddenSlotRules(Path.Combine(modsDir ?? "", "hidden_slots.txt"));
            LoggedHiddenScopes.Clear();
            _modIndexGeneration++;
            CheckedMaterialGen.Clear();
            MatchingHiddenScopeCache.Clear();
        }

        private static void ApplyToSkeletonDataAsset(SkeletonDataAsset sda, bool forceReapply, HashSet<int> visitedMats = null)
        {
            if (sda == null) return;
            string sdaScope = sda.name ?? "";

            if (sda.atlasAssets != null)
            {
                for (int i = 0; i < sda.atlasAssets.Length; i++)
                {
                    SpineAtlasAsset sa = sda.atlasAssets[i] as SpineAtlasAsset;
                    if (sa != null)
                    {
                        ApplyToAtlasAsset(sa, forceReapply, visitedMats);
                    }
                    else if (sda.atlasAssets[i] != null)
                    {
                        foreach (Material m in sda.atlasAssets[i].Materials)
                            ApplyToMaterial(m, sda.atlasAssets[i].name, forceReapply, visitedMats);
                    }
                }
            }

            if (sda.blendModeMaterials != null)
            {
                ApplyReplacementList(sda.blendModeMaterials.additiveMaterials, sdaScope, forceReapply, visitedMats);
                ApplyReplacementList(sda.blendModeMaterials.multiplyMaterials, sdaScope, forceReapply, visitedMats);
                ApplyReplacementList(sda.blendModeMaterials.screenMaterials, sdaScope, forceReapply, visitedMats);
            }
        }

        private static void ApplyReplacementList(List<BlendModeMaterials.ReplacementMaterial> list, string scope, bool forceReapply, HashSet<int> visitedMats)
        {
            if (list == null) return;
            for (int i = 0; i < list.Count; i++)
            {
                BlendModeMaterials.ReplacementMaterial rm = list[i];
                if (rm != null && rm.material != null)
                    ApplyToMaterial(rm.material, scope, forceReapply, visitedMats);
            }
        }

        private static void ApplyToAtlasAsset(SpineAtlasAsset sa, bool forceReapply, HashSet<int> visitedMats = null)
        {
            if (sa == null || sa.materials == null) return;
            string scope = sa.name ?? "";
            for (int i = 0; i < sa.materials.Length; i++)
            {
                ApplyToMaterial(sa.materials[i], scope, forceReapply, visitedMats, sa);
            }
        }

        private static void ApplyToRendererMaterials(Renderer r, string scope, bool forceReapply, HashSet<int> visitedMats = null)
        {
            if (r == null) return;
            Material[] mats = r.sharedMaterials;
            if (mats == null) return;
            for (int i = 0; i < mats.Length; i++)
            {
                ApplyToMaterial(mats[i], scope, forceReapply, visitedMats);
            }
        }

        private static void PruneDeadBackups()
        {
            if (Backups.Count == 0) return;
            var deadIds = new List<int>();
            foreach (var kv in Backups)
            {
                MaterialBackup bak = kv.Value;
                if (bak == null || bak.Material == null || bak.OriginalTexture == null)
                {
                    deadIds.Add(kv.Key);
                    if (bak != null && bak.CurrentModTexture != null)
                    {
                        PendingDestroyTextures.Add(bak.CurrentModTexture);
                        bak.CurrentModTexture = null;
                    }
                }
            }
            for (int i = 0; i < deadIds.Count; i++)
            {
                Backups.Remove(deadIds[i]);
                CheckedMaterialGen.Remove(deadIds[i]);
            }
        }

        private static void CacheMaterialChecked(int matId)
        {
            if (CheckedMaterialGen.Count > 4096)
                CheckedMaterialGen.Clear();
            CheckedMaterialGen[matId] = _modIndexGeneration;
        }

        private static bool ApplyToMaterial(Material mat, string scopeName, bool forceReapply, HashSet<int> visitedMats = null, SpineAtlasAsset atlasAsset = null)
        {
            if (mat == null) return false;
            int matId = mat.GetInstanceID();
            if (visitedMats != null && !visitedMats.Add(matId)) return false;

            if (!forceReapply)
            {
                int checkedGen;
                if (CheckedMaterialGen.TryGetValue(matId, out checkedGen) && checkedGen == _modIndexGeneration)
                {
                    MaterialBackup cachedBak;
                    if (Backups.TryGetValue(matId, out cachedBak) &&
                        cachedBak != null &&
                        cachedBak.CurrentModTexture != null &&
                        mat.mainTexture != cachedBak.CurrentModTexture)
                    {
                        SetMaterialTexture(mat, cachedBak.CurrentModTexture);
                    }
                    return false;
                }
            }

            MaterialBackup bak;
            Backups.TryGetValue(matId, out bak);

            if (bak != null)
            {
                if (bak.Material == null) bak.Material = mat;
                if (string.IsNullOrEmpty(bak.ScopeName) && !string.IsNullOrEmpty(scopeName))
                    bak.ScopeName = scopeName;
                if (bak.OriginalTexture == null)
                {
                    RestoreMaterial(bak, deferDestroy: true);
                    Backups.Remove(matId);
                    CheckedMaterialGen.Remove(matId);
                    return false;
                }
            }

            string resolvedScope = bak != null ? bak.ScopeName : (scopeName ?? "");
            Texture probeTex = bak != null ? bak.OriginalTexture : (mat.mainTexture ?? (mat.HasProperty("_MainTex") ? mat.GetTexture("_MainTex") : null));
            if (probeTex == null) return false;
            string resolvedTexName = bak != null ? bak.OriginalTexName : (!string.IsNullOrEmpty(probeTex.name) ? probeTex.name : mat.name);

            ModFileEntry match = ModIndexLogic.ResolveMatch(ModIndex, resolvedScope, resolvedTexName);
            if (match == null)
            {
                // 若此前替换过但现在删图了，恢复官方原版纹理并从 Backups 移除
                bool restored = false;
                if (bak != null)
                {
                    restored = bak.CurrentModTexture != null;
                    RestoreMaterial(bak, deferDestroy: true);
                    Backups.Remove(matId);
                }
                if (!string.IsNullOrEmpty(resolvedScope))
                    CacheMaterialChecked(matId);
                return restored;
            }

            if (bak == null)
            {
                bak = new MaterialBackup
                {
                    Material = mat,
                    OriginalTexture = probeTex,
                    OriginalTexName = resolvedTexName,
                    ScopeName = resolvedScope,
                    IsPma = IsPmaAtlas(atlasAsset, mat),
                    AppliedPma = false,
                    CurrentModTexture = null,
                    AppliedFilePath = null,
                    AppliedFileTicks = 0
                };
                Backups[matId] = bak;
            }

            long mtime = match.LastWriteUtcTicks;
            bool autoWatch = AutoReloadOnChange != null && AutoReloadOnChange.Value;
            if (mtime <= 0 || forceReapply || !autoWatch)
            {
                try { mtime = File.GetLastWriteTimeUtc(match.FullPath).Ticks; }
                catch { }
            }

            bool applyPma = ShouldApplyPma(bak.IsPma, match.AlphaMode);

            if (!forceReapply &&
                bak.CurrentModTexture != null &&
                bak.AppliedPma == applyPma &&
                string.Equals(bak.AppliedFilePath, match.FullPath, StringComparison.OrdinalIgnoreCase) &&
                bak.AppliedFileTicks == mtime)
            {
                // 确保材质当前确实仍指向我们的纹理（防止 Spine 重建时被覆盖回去）
                if (mat.mainTexture != bak.CurrentModTexture)
                    SetMaterialTexture(mat, bak.CurrentModTexture);
                TextureRemap[bak.OriginalTexture.GetInstanceID()] = bak.CurrentModTexture;
                if (!string.IsNullOrEmpty(resolvedScope))
                    CacheMaterialChecked(matId);
                return false;
            }

            Texture2D newTex = LoadModTexture(match.FullPath, bak.OriginalTexture, bak.OriginalTexName, applyPma);
            if (newTex == null) return false;

            Texture2D oldModTex = bak.CurrentModTexture;
            SetMaterialTexture(mat, newTex);
            bak.CurrentModTexture = newTex;
            bak.AppliedPma = applyPma;
            bak.AppliedFilePath = match.FullPath;
            bak.AppliedFileTicks = mtime;

            TextureRemap[bak.OriginalTexture.GetInstanceID()] = newTex;
            if (oldModTex != null && oldModTex != newTex)
            {
                TextureRemap[oldModTex.GetInstanceID()] = newTex;
                PendingDestroyTextures.Add(oldModTex);
            }

            if (!string.IsNullOrEmpty(resolvedScope))
                CacheMaterialChecked(matId);

            if (Log != null)
            {
                Log.LogInfo(string.Format(
                    CultureInfo.InvariantCulture,
                    "[ModLoader] 已应用贴图替换: tex={0} (scope={1}, pma={2}) <- {3}",
                    bak.OriginalTexName, bak.ScopeName, applyPma, match.RelativePath));
            }
            return true;
        }

        private static void SetMaterialTexture(Material mat, Texture tex)
        {
            if (mat == null) return;
            mat.mainTexture = tex;
            if (mat.HasProperty("_MainTex"))
                mat.SetTexture("_MainTex", tex);
        }

        private static void RestoreMaterial(MaterialBackup bak, bool deferDestroy)
        {
            if (bak == null) return;
            Texture2D oldModTex = bak.CurrentModTexture;
            if (bak.Material != null && bak.OriginalTexture != null)
                SetMaterialTexture(bak.Material, bak.OriginalTexture);

            if (bak.OriginalTexture != null)
                TextureRemap[bak.OriginalTexture.GetInstanceID()] = bak.OriginalTexture;
            if (oldModTex != null)
            {
                if (bak.OriginalTexture != null)
                    TextureRemap[oldModTex.GetInstanceID()] = bak.OriginalTexture;
                else
                    TextureRemap.Remove(oldModTex.GetInstanceID());
            }

            bak.CurrentModTexture = null;
            bak.AppliedPma = false;
            bak.AppliedFilePath = null;
            bak.AppliedFileTicks = 0;

            if (oldModTex != null)
            {
                if (deferDestroy)
                    PendingDestroyTextures.Add(oldModTex);
                else
                    UnityEngine.Object.Destroy(oldModTex);
            }

            if (Log != null && !string.IsNullOrEmpty(bak.OriginalTexName))
                Log.LogInfo("[ModLoader] 已还原官方原图: " + bak.OriginalTexName);
        }

        private static void FlushPendingDestroyTextures()
        {
            if (PendingDestroyTextures.Count > 0)
            {
                for (int i = 0; i < PendingDestroyTextures.Count; i++)
                {
                    Texture2D tex = PendingDestroyTextures[i];
                    if (tex != null)
                    {
                        TextureRemap.Remove(tex.GetInstanceID());
                        UnityEngine.Object.Destroy(tex);
                    }
                }
                PendingDestroyTextures.Clear();
            }

            if (TextureRemap.Count > 0)
            {
                var liveTexIds = new HashSet<int>();
                foreach (var kv in Backups)
                {
                    MaterialBackup b = kv.Value;
                    if (b == null) continue;
                    if (b.OriginalTexture != null) liveTexIds.Add(b.OriginalTexture.GetInstanceID());
                    if (b.CurrentModTexture != null) liveTexIds.Add(b.CurrentModTexture.GetInstanceID());
                }
                var stale = new List<int>();
                foreach (var kv in TextureRemap)
                {
                    if (!liveTexIds.Contains(kv.Key))
                        stale.Add(kv.Key);
                }
                for (int i = 0; i < stale.Count; i++)
                {
                    TextureRemap.Remove(stale[i]);
                }
            }
        }

        private static void RestoreAllMaterials()
        {
            foreach (var kv in Backups)
            {
                RestoreMaterial(kv.Value, deferDestroy: true);
            }
            Backups.Clear();
            FlushPendingDestroyTextures();
            TextureRemap.Clear();
            _modIndexGeneration++;
            CheckedMaterialGen.Clear();
            MatchingHiddenScopeCache.Clear();
        }

        private static bool ShouldApplyPma(bool materialIsPma, ModAlphaMode fileMode)
        {
            if (fileMode == ModAlphaMode.Premultiply) return false; // 文件本身已明确标注为 .pma.png
            if (fileMode == ModAlphaMode.Straight) return false;    // 文件明确为直通 Alpha（按实际 Straight Alpha 使用，不预乘）
            // Auto: 仅当配置开启 AutoPremultiplyAlpha 且图集明确声明 PMA 时才执行预乘
            return AutoPremultiplyAlpha != null && AutoPremultiplyAlpha.Value && materialIsPma;
        }

        private static bool IsPmaAtlas(SpineAtlasAsset atlasAsset, Material mat)
        {
            try
            {
                if (mat != null)
                {
                    if (mat.IsKeywordEnabled("_STRAIGHT_ALPHA_INPUT")) return false;
                    if (mat.HasProperty("_StraightAlphaInput") && mat.GetFloat("_StraightAlphaInput") > 0.5f)
                        return false;
                }
                if (atlasAsset != null && atlasAsset.atlasFile != null)
                {
                    string txt = atlasAsset.atlasFile.text ?? "";
                    if (txt.IndexOf("pma:true", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        txt.IndexOf("pma: true", StringComparison.OrdinalIgnoreCase) >= 0)
                        return true;
                }
            }
            catch
            {
            }
            return false;
        }

        private static Texture2D LoadModTexture(string filePath, Texture templateTex, string texName, bool applyPma)
        {
            try
            {
                byte[] bytes = File.ReadAllBytes(filePath);
                var orig2d = templateTex as Texture2D;
                bool useMip = orig2d != null && orig2d.mipmapCount > 1;

                bool markNonReadableNow = !applyPma;
                var tex = new Texture2D(2, 2, TextureFormat.RGBA32, useMip, false);
                if (!ImageConversion.LoadImage(tex, bytes, markNonReadableNow))
                {
                    UnityEngine.Object.Destroy(tex);
                    if (Log != null) Log.LogWarning("[ModLoader] PNG/JPG 解码失败: " + filePath);
                    return null;
                }

                if (applyPma)
                {
                    Color32[] pixels = tex.GetPixels32();
                    ModIndexLogic.PremultiplyPixels(pixels);
                    tex.SetPixels32(pixels);
                }

                if (templateTex != null)
                {
                    tex.filterMode = templateTex.filterMode;
                    tex.wrapModeU = templateTex.wrapModeU;
                    tex.wrapModeV = templateTex.wrapModeV;
                    tex.anisoLevel = templateTex.anisoLevel;
                    tex.mipMapBias = templateTex.mipMapBias;
                }
                tex.name = !string.IsNullOrEmpty(texName) ? texName : Path.GetFileNameWithoutExtension(filePath);
                if (applyPma)
                    tex.Apply(useMip, true);
                return tex;
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] 加载 MOD 贴图失败 " + filePath + ": " + e.Message);
                return null;
            }
        }

        private static Texture ResolveTargetTextureForOriginal(Texture curTex)
        {
            if (object.ReferenceEquals(curTex, null) || curTex == null) return null;
            Texture remapped;
            if (TextureRemap.TryGetValue(curTex.GetInstanceID(), out remapped) && remapped != null)
                return remapped;
            return null;
        }

        private static void SyncSkeletonGraphicTextures(SkeletonGraphic sg, bool triggerRebuild)
        {
            if (object.ReferenceEquals(sg, null) || TextureRemap.Count == 0 || sg == null) return;
            bool touched = false;

            if (SkeletonGraphicBaseTextureField != null)
            {
                var baseTex = SkeletonGraphicBaseTextureField.GetValue(sg) as Texture;
                Texture mapped = ResolveTargetTextureForOriginal(baseTex);
                if (mapped != null && mapped != baseTex)
                {
                    SkeletonGraphicBaseTextureField.SetValue(sg, mapped);
                    touched = true;
                }
            }

            if (sg.OverrideTexture != null)
            {
                Texture mappedOverride = ResolveTargetTextureForOriginal(sg.OverrideTexture);
                if (mappedOverride != null && mappedOverride != sg.OverrideTexture)
                {
                    sg.OverrideTexture = mappedOverride;
                    touched = true;
                }
            }

            if (SkeletonGraphicUsedTexturesField != null)
            {
                var usedList = SkeletonGraphicUsedTexturesField.GetValue(sg) as ExposedList<Texture>;
                if (usedList != null && usedList.Count > 0)
                {
                    Texture[] items = usedList.Items;
                    for (int i = 0; i < usedList.Count; i++)
                    {
                        Texture mappedItem = ResolveTargetTextureForOriginal(items[i]);
                        if (mappedItem != null && mappedItem != items[i])
                        {
                            items[i] = mappedItem;
                            touched = true;
                        }
                    }
                }
            }

            if (touched && triggerRebuild)
            {
                sg.SetMaterialDirty();
                sg.SetVerticesDirty();
                if (sg.gameObject.activeInHierarchy && sg.IsValid)
                    sg.UpdateMesh();
            }
        }

        private void ReloadAllMods(string reason)
        {
            PruneDeadBackups();
            RefreshModIndex();

            int appliedCount = 0;
            int restoredCount = 0;

            // 全程共享去重表并关闭 forceReapply：仅在路径/时间戳/PMA 状态变化时重解码，防止同帧多轮重复解码 4K 图
            var seenMatIds = new HashSet<int>();
            var backupSnapshot = new List<MaterialBackup>(Backups.Values);
            for (int i = 0; i < backupSnapshot.Count; i++)
            {
                MaterialBackup bak = backupSnapshot[i];
                if (bak == null || bak.Material == null) continue;
                bool hadMod = bak.CurrentModTexture != null;
                if (ApplyToMaterial(bak.Material, bak.ScopeName, false, seenMatIds))
                {
                    if (bak.CurrentModTexture != null) appliedCount++;
                    else if (hadMod) restoredCount++;
                }
            }

            // 扫描内存中全部 SpineAtlasAsset 与 SkeletonDataAsset
            SpineAtlasAsset[] atlases = Resources.FindObjectsOfTypeAll<SpineAtlasAsset>();
            for (int i = 0; i < atlases.Length; i++)
            {
                SpineAtlasAsset sa = atlases[i];
                if (sa == null || sa.materials == null) continue;
                for (int j = 0; j < sa.materials.Length; j++)
                {
                    Material m = sa.materials[j];
                    if (m == null) continue;
                    if (ApplyToMaterial(m, sa.name, false, seenMatIds, sa))
                        appliedCount++;
                }
            }

            SkeletonDataAsset[] skels = Resources.FindObjectsOfTypeAll<SkeletonDataAsset>();
            for (int i = 0; i < skels.Length; i++)
            {
                SkeletonDataAsset sda = skels[i];
                if (sda == null) continue;
                ApplyToSkeletonDataAsset(sda, false, seenMatIds);
            }

            // 同步内存中全部 UI Spine 实例（含暂时隐藏缓存的界面），避免切回界面时引用旧/已销毁纹理
            SkeletonGraphic[] graphics = Resources.FindObjectsOfTypeAll<SkeletonGraphic>();
            for (int i = 0; i < graphics.Length; i++)
            {
                SkeletonGraphic sg = graphics[i];
                if (sg == null) continue;
                if (sg.skeletonDataAsset != null)
                    ApplyToSkeletonDataAsset(sg.skeletonDataAsset, false, seenMatIds);
                SyncSkeletonGraphicTextures(sg, false);
                if (sg.gameObject.activeInHierarchy)
                {
                    sg.SetMaterialDirty();
                    sg.SetVerticesDirty();
                    if (sg.IsValid) sg.UpdateMesh();
                }
            }

            SkeletonRenderer[] renderers = Resources.FindObjectsOfTypeAll<SkeletonRenderer>();
            for (int i = 0; i < renderers.Length; i++)
            {
                SkeletonRenderer sr = renderers[i];
                if (sr == null) continue;
                string scope = sr.skeletonDataAsset != null ? sr.skeletonDataAsset.name : "";
                ApplyToRendererMaterials(sr.GetComponent<MeshRenderer>(), scope, false, seenMatIds);
                if (sr.gameObject.activeInHierarchy && sr.valid) sr.LateUpdate();
            }

            // 全部组件引用刷新后再统一销毁旧的动态纹理，彻底防止出现白块或悬空引用
            _pendingSyncAndFlush = false;
            FlushPendingDestroyTextures();

            string msg = string.Format(
                CultureInfo.InvariantCulture,
                "[ModLoader] {0}: indexed={1}, hidden={2}, applied={3}, restored={4}",
                reason, ModIndex.Count, HiddenRules.Count, appliedCount, restoredCount);
            Log.LogInfo(msg);
            ShowToast(msg);
        }

        private void DumpActiveSpineTextures()
        {
            PruneDeadBackups();
            FlushPendingDestroyTextures();
            var targets = new List<DumpTarget>();
            var dedup = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var activeSkeletons = new Dictionary<string, Skeleton>(StringComparer.OrdinalIgnoreCase);

            SkeletonGraphic[] graphics = UnityEngine.Object.FindObjectsOfType<SkeletonGraphic>();
            for (int i = 0; i < graphics.Length; i++)
            {
                SkeletonGraphic sg = graphics[i];
                if (sg == null || !sg.gameObject.activeInHierarchy || sg.skeletonDataAsset == null) continue;
                CollectDumpTargetsFromSkeletonData(sg.skeletonDataAsset, "SkeletonGraphic(" + sg.gameObject.name + ")", targets, dedup);
                string sname = sg.skeletonDataAsset.name ?? "";
                if (sg.Skeleton != null && !string.IsNullOrEmpty(sname) && !activeSkeletons.ContainsKey(sname))
                    activeSkeletons[sname] = sg.Skeleton;
            }

            SkeletonRenderer[] renderers = UnityEngine.Object.FindObjectsOfType<SkeletonRenderer>();
            for (int i = 0; i < renderers.Length; i++)
            {
                SkeletonRenderer sr = renderers[i];
                if (sr == null || !sr.gameObject.activeInHierarchy || sr.skeletonDataAsset == null) continue;
                CollectDumpTargetsFromSkeletonData(sr.skeletonDataAsset, "SkeletonRenderer(" + sr.gameObject.name + ")", targets, dedup);
                string sname = sr.skeletonDataAsset.name ?? "";
                if (sr.skeleton != null && !string.IsNullOrEmpty(sname) && !activeSkeletons.ContainsKey(sname))
                    activeSkeletons[sname] = sr.skeleton;
            }

            if (targets.Count == 0)
            {
                Log.LogInfo("[ModLoader] 当前画面未检测到活跃的 Spine 动画，可按 Shift+F9 导出全部已加载 Atlas。");
                ShowToast("[ModLoader] No active Spine on screen — press Shift+F9 to dump all loaded atlases");
                return;
            }

            WriteDumpBatch("active", targets, activeSkeletons);
        }

        private void DumpLoadedAtlasAssets()
        {
            PruneDeadBackups();
            FlushPendingDestroyTextures();
            var targets = new List<DumpTarget>();
            var dedup = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            SpineAtlasAsset[] atlases = Resources.FindObjectsOfTypeAll<SpineAtlasAsset>();
            for (int i = 0; i < atlases.Length; i++)
            {
                SpineAtlasAsset sa = atlases[i];
                if (sa == null || sa.materials == null) continue;
                for (int j = 0; j < sa.materials.Length; j++)
                {
                    AddDumpTarget(sa.materials[j], sa, sa.name, "SpineAtlasAsset", targets, dedup);
                }
            }

            if (targets.Count == 0)
            {
                ShowToast("[ModLoader] 内存中未找到已加载 SpineAtlasAsset");
                return;
            }

            WriteDumpBatch("all-atlases", targets, null);
        }

        private static void CollectDumpTargetsFromSkeletonData(
            SkeletonDataAsset sda,
            string sourceKind,
            List<DumpTarget> targets,
            HashSet<string> dedup)
        {
            if (sda == null || sda.atlasAssets == null) return;
            for (int i = 0; i < sda.atlasAssets.Length; i++)
            {
                SpineAtlasAsset sa = sda.atlasAssets[i] as SpineAtlasAsset;
                if (sa != null && sa.materials != null)
                {
                    for (int j = 0; j < sa.materials.Length; j++)
                        AddDumpTarget(sa.materials[j], sa, sa.name, sourceKind, targets, dedup);
                }
                else if (sda.atlasAssets[i] != null)
                {
                    foreach (Material m in sda.atlasAssets[i].Materials)
                        AddDumpTarget(m, null, sda.atlasAssets[i].name, sourceKind, targets, dedup);
                }
            }
        }

        private static void AddDumpTarget(
            Material mat,
            SpineAtlasAsset atlasAsset,
            string scopeName,
            string sourceKind,
            List<DumpTarget> targets,
            HashSet<string> dedup)
        {
            if (mat == null) return;
            MaterialBackup bak;
            Texture origTex = null;
            string origName = "";
            bool isPma = IsPmaAtlas(atlasAsset, mat);

            if (Backups.TryGetValue(mat.GetInstanceID(), out bak) && bak != null && bak.OriginalTexture != null)
            {
                origTex = bak.OriginalTexture;
                origName = bak.OriginalTexName;
                if (string.IsNullOrEmpty(scopeName)) scopeName = bak.ScopeName;
                isPma = bak.IsPma;
            }
            else
            {
                origTex = mat.mainTexture ?? (mat.HasProperty("_MainTex") ? mat.GetTexture("_MainTex") : null);
                if (origTex == null) return;
                origName = !string.IsNullOrEmpty(origTex.name) ? origTex.name : mat.name;
            }

            string cleanScope = string.IsNullOrEmpty(scopeName) ? "unknown" : scopeName;
            string key = cleanScope + "::" + origName;
            if (dedup.Contains(key)) return;
            dedup.Add(key);

            targets.Add(new DumpTarget
            {
                Texture = origTex,
                Material = mat,
                AtlasAsset = atlasAsset,
                ScopeName = cleanScope,
                TextureName = origName,
                SourceKind = sourceKind,
                IsPma = isPma
            });
        }

        private void WriteDumpBatch(string modeTag, List<DumpTarget> targets, Dictionary<string, Skeleton> activeSkeletons)
        {
            string stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture) + "-" + modeTag;
            string dumpDir = Path.Combine(Path.Combine(ModsDir.Value, "_dumped"), stamp);
            EnsureDirectory(dumpDir);

            // 若同批次存在同名贴图来自不同 Atlas，则自动加前缀区分文件名
            var texNameCounts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < targets.Count; i++)
            {
                string tn = targets[i].TextureName;
                int cnt;
                texNameCounts.TryGetValue(tn, out cnt);
                texNameCounts[tn] = cnt + 1;
            }

            var exportedAtlasTxt = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var manifest = new StringBuilder();
            manifest.AppendLine("# BD2ModLoader 导出清单 (" + stamp + ")");
            manifest.AppendLine("# 使用方法：将修改后的 PNG 按下面「推荐替换路径」放到 " + ModsDir.Value + " 下即可（无需重打包 bundle）");
            manifest.AppendLine("# 注意：不保留原名称中的 _Atlas 后缀也可以；按 <Atlas目录>/<贴图名>.png 放置可精准只替换该角色/立绘。");
            manifest.AppendLine();

            int okCount = 0;
            bool unpremul = AutoUnpremultiplyOnDump != null && AutoUnpremultiplyOnDump.Value;

            for (int i = 0; i < targets.Count; i++)
            {
                DumpTarget t = targets[i];
                string safeTex = ModIndexLogic.SanitizeFilePart(t.TextureName);
                string safeScope = ModIndexLogic.SanitizeFilePart(t.ScopeName);
                int cnt;
                bool dupTex = texNameCounts.TryGetValue(t.TextureName, out cnt) && cnt > 1;
                string outPngName = dupTex ? (safeScope + "__" + safeTex + ".png") : (safeTex + ".png");
                string outPngPath = Path.Combine(dumpDir, outPngName);

                bool doUnpremul = unpremul && t.IsPma;
                byte[] pngBytes = EncodeTextureToPngViaRt(t.Texture, doUnpremul);
                if (pngBytes == null)
                {
                    manifest.AppendLine(string.Format(CultureInfo.InvariantCulture,
                        "[SKIP] scope={0} tex={1} (纹理导出失败)", t.ScopeName, t.TextureName));
                    continue;
                }

                File.WriteAllBytes(outPngPath, pngBytes);
                okCount++;

                if (t.AtlasAsset != null && t.AtlasAsset.atlasFile != null && !exportedAtlasTxt.Contains(t.ScopeName))
                {
                    exportedAtlasTxt.Add(t.ScopeName);
                    try
                    {
                        string atlasOut = Path.Combine(dumpDir, safeScope + ".atlas.txt");
                        File.WriteAllText(atlasOut, t.AtlasAsset.atlasFile.text ?? "", Encoding.UTF8);
                    }
                    catch { }
                }

                string shaderName = (t.Material != null && t.Material.shader != null) ? t.Material.shader.name : "unknown";
                manifest.AppendLine(string.Format(CultureInfo.InvariantCulture,
                    "[OK] file={0} | size={1}x{2} | pma={3} (unpremul={4}) | shader={5} | src={6}",
                    outPngName, t.Texture.width, t.Texture.height, t.IsPma, doUnpremul, shaderName, t.SourceKind));
                manifest.AppendLine(string.Format(CultureInfo.InvariantCulture,
                    "     全局替换: {0}.png", safeTex));
                manifest.AppendLine(string.Format(CultureInfo.InvariantCulture,
                    "     精确替换: {0}/{1}.png", safeScope, safeTex));
            }

            if (activeSkeletons != null && activeSkeletons.Count > 0)
            {
                manifest.AppendLine();
                manifest.AppendLine("# 活跃骨骼 Slot 列表（可直接用于 hidden_slots.txt 无损隐藏指定部件）:");
                foreach (var kv in activeSkeletons)
                {
                    Skeleton sk = kv.Value;
                    if (sk == null || sk.Slots == null) continue;
                    string safeSkel = ModIndexLogic.SanitizeFilePart(kv.Key);
                    var sb = new StringBuilder();
                    sb.AppendLine("# Skeleton: " + kv.Key + " (规范化作用域: " + ModIndexLogic.NormalizeKey(kv.Key) + ")");
                    sb.AppendLine("# 格式: slot_name | current_attachment_name");
                    ExposedList<Slot> slots = sk.Slots;
                    for (int i = 0; i < slots.Count; i++)
                    {
                        Slot sl = slots.Items[i];
                        if (sl == null) continue;
                        string sName = sl.Data != null ? (sl.Data.Name ?? "") : "";
                        object attObj = SlotAttachmentField != null ? SlotAttachmentField.GetValue(sl) : sl.Attachment;
                        Attachment att = attObj as Attachment;
                        string aName = att != null ? (att.Name ?? "") : "";
                        sb.AppendLine(string.Format(CultureInfo.InvariantCulture, "{0} | {1}", sName, aName));
                    }
                    File.WriteAllText(Path.Combine(dumpDir, safeSkel + ".slots.txt"), sb.ToString(), new UTF8Encoding(false));
                    manifest.AppendLine("  - " + safeSkel + ".slots.txt");
                }
            }

            File.WriteAllText(Path.Combine(dumpDir, "manifest.txt"), manifest.ToString(), new UTF8Encoding(false));

            string info = string.Format(
                CultureInfo.InvariantCulture,
                "[ModLoader] Exported / 已导出 {0}/{1} Spine PNG -> {2}",
                okCount, targets.Count, dumpDir);
            Log.LogInfo(info);
            ShowToast(info, 5.0f);
        }

        private static byte[] EncodeTextureToPngViaRt(Texture srcTex, bool unpremultiplyAlpha)
        {
            if (srcTex == null || srcTex.width <= 0 || srcTex.height <= 0) return null;

            RenderTexture prevActive = RenderTexture.active;
            RenderTexture rt = null;
            Texture2D readable = null;
            try
            {
                rt = RenderTexture.GetTemporary(
                    srcTex.width, srcTex.height, 0,
                    RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
                RenderTexture.active = rt;
                GL.Clear(true, true, Color.clear);
                Graphics.Blit(srcTex, rt);

                readable = new Texture2D(srcTex.width, srcTex.height, TextureFormat.RGBA32, false, false);
                readable.ReadPixels(new Rect(0f, 0f, srcTex.width, srcTex.height), 0, 0, false);

                if (unpremultiplyAlpha)
                {
                    Color32[] pixels = readable.GetPixels32();
                    ModIndexLogic.UnpremultiplyPixels(pixels);
                    readable.SetPixels32(pixels);
                }

                readable.Apply(false, false);
                return ImageConversion.EncodeToPNG(readable);
            }
            catch (Exception e)
            {
                if (Log != null) Log.LogWarning("[ModLoader] 纹理编码 PNG 失败: " + e.Message);
                return null;
            }
            finally
            {
                RenderTexture.active = prevActive;
                if (rt != null) RenderTexture.ReleaseTemporary(rt);
                if (readable != null) UnityEngine.Object.DestroyImmediate(readable);
            }
        }
    }
}
