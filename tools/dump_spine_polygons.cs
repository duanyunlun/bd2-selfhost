using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Spine;

namespace BD2PolygonTool
{
    internal sealed class PageBitmap
    {
        public string Name;
        public string FullPath;
        public int Width;
        public int Height;
        public byte[] Bgra; // Format32bppArgb: [B, G, R, A]
    }

    internal sealed class MemTextureLoader : TextureLoader
    {
        private readonly string _atlasDir;
        private readonly string _modsDir;
        public readonly Dictionary<string, PageBitmap> Pages = new Dictionary<string, PageBitmap>(StringComparer.OrdinalIgnoreCase);

        public MemTextureLoader(string atlasDir, string modsDir)
        {
            _atlasDir = atlasDir;
            _modsDir = modsDir;
        }

        public void Load(AtlasPage page, string path)
        {
            string fileName = Path.GetFileName(path);
            if (string.IsNullOrEmpty(fileName)) fileName = page.name;

            string chosen = Path.Combine(_atlasDir, fileName);
            if (!string.IsNullOrEmpty(_modsDir))
            {
                string modCandidate = Path.Combine(_modsDir, fileName);
                if (File.Exists(modCandidate))
                    chosen = modCandidate;
            }

            PageBitmap pb = null;
            if (File.Exists(chosen))
            {
                pb = LoadPngBytes(fileName, chosen);
                if (page.width <= 0) page.width = pb.Width;
                if (page.height <= 0) page.height = pb.Height;
            }
            else
            {
                pb = new PageBitmap
                {
                    Name = fileName,
                    FullPath = chosen,
                    Width = page.width > 0 ? page.width : 2048,
                    Height = page.height > 0 ? page.height : 2048,
                    Bgra = null,
                };
            }
            Pages[fileName] = pb;
            page.rendererObject = pb;
        }

        public void Unload(object texture)
        {
        }

        public static PageBitmap LoadPngBytes(string name, string filePath)
        {
            using (var src = new Bitmap(filePath))
            using (var bmp = src.PixelFormat == PixelFormat.Format32bppArgb
                ? null
                : src.Clone(new Rectangle(0, 0, src.Width, src.Height), PixelFormat.Format32bppArgb))
            {
                Bitmap use = bmp != null ? bmp : src;
                int w = use.Width;
                int h = use.Height;
                var rect = new Rectangle(0, 0, w, h);
                BitmapData bd = use.LockBits(rect, ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                byte[] buf = new byte[w * h * 4];
                try
                {
                    int stride = bd.Stride;
                    if (stride == w * 4)
                    {
                        Marshal.Copy(bd.Scan0, buf, 0, buf.Length);
                    }
                    else
                    {
                        for (int y = 0; y < h; y++)
                        {
                            Marshal.Copy(IntPtr.Add(bd.Scan0, y * stride), buf, y * w * 4, w * 4);
                        }
                    }
                }
                finally
                {
                    use.UnlockBits(bd);
                }
                return new PageBitmap
                {
                    Name = name,
                    FullPath = filePath,
                    Width = w,
                    Height = h,
                    Bgra = buf,
                };
            }
        }
    }

    internal sealed class HeaderTextureLoader : TextureLoader
    {
        public readonly Dictionary<string, int[]> PageSizes = new Dictionary<string, int[]>(StringComparer.OrdinalIgnoreCase);

        public void Load(AtlasPage page, string path)
        {
            int w = page.width > 0 ? page.width : 2048;
            int h = page.height > 0 ? page.height : 2048;
            if (File.Exists(path))
            {
                try
                {
                    using (var fs = File.OpenRead(path))
                    using (var img = Image.FromStream(fs, false, false))
                    {
                        w = img.Width;
                        h = img.Height;
                    }
                }
                catch { }
            }
            page.width = w;
            page.height = h;
            string name = Path.GetFileName(string.IsNullOrEmpty(path) ? page.name : path);
            PageSizes[name] = new[] { w, h };
            page.rendererObject = name;
        }

        public void Unload(object texture) { }
    }

    public static class Program
    {
        private static readonly int[] QuadTris = new[] { 0, 1, 2, 2, 3, 0 };

        public static int Main(string[] args)
        {
            AppDomain.CurrentDomain.AssemblyResolve += ResolveNetstandard;
            return RunMain(args);
        }

        private static System.Reflection.Assembly ResolveNetstandard(object sender, ResolveEventArgs args)
        {
            if (args != null && args.Name != null && args.Name.StartsWith("netstandard,", StringComparison.OrdinalIgnoreCase))
            {
                string fwNs = Path.Combine(
                    System.Runtime.InteropServices.RuntimeEnvironment.GetRuntimeDirectory(),
                    "netstandard.dll");
                if (File.Exists(fwNs))
                    return System.Reflection.Assembly.LoadFrom(fwNs);
            }
            return null;
        }

        private static int RunMain(string[] args)
        {
            if (args.Length >= 2 && args[0] == "--root")
            {
                string root = args[1];
                bool force = Array.IndexOf(args, "--force") >= 0;
                return RunBatch(root, force);
            }
            if (args.Length >= 3 && args[0] == "--render")
            {
                string atlasPath = args[1];
                string skelPath = args[2];
                string outPng = GetArg(args, "--out", Path.ChangeExtension(atlasPath, null).Replace(".atlas", "") + ".preview.png");
                string layoutOut = GetArg(args, "--layout-out", null);
                string animName = GetArg(args, "--anim", null);
                string modsDir = GetArg(args, "--mods-dir", null);
                int maxDim = 2560;
                int.TryParse(GetArg(args, "--size", "2560"), out maxDim);
                if (maxDim < 128) maxDim = 2560;
                RenderComposite(atlasPath, skelPath, outPng, layoutOut, animName, modsDir, maxDim);
                Console.WriteLine("RENDER_OK " + outPng);
                return 0;
            }
            if (args.Length >= 3 && args[0] == "--render-context")
            {
                string atlasPath = args[1];
                string skelPath = args[2];
                string regionName = GetArg(args, "--region", null);
                string outPng = GetArg(args, "--out", null);
                if (string.IsNullOrEmpty(regionName) || string.IsNullOrEmpty(outPng))
                {
                    Console.Error.WriteLine("--render-context requires --region and --out");
                    return 2;
                }
                string animName = GetArg(args, "--anim", null);
                string modsDir = GetArg(args, "--mods-dir", null);
                int canvasSize = 1024;
                int.TryParse(GetArg(args, "--canvas", "1024"), out canvasSize);
                if (canvasSize < 256) canvasSize = 1024;
                float targetRatio = 0.62f;
                float.TryParse(GetArg(args, "--target-ratio", "0.62"), NumberStyles.Float, CultureInfo.InvariantCulture, out targetRatio);
                if (targetRatio <= 0.1f || targetRatio >= 0.98f) targetRatio = 0.62f;
                bool ok = RenderRegionContext(atlasPath, skelPath, regionName, outPng, animName, modsDir, canvasSize, targetRatio);
                if (!ok)
                {
                    Console.WriteLine("CONTEXT_UNAVAILABLE " + regionName);
                    return 3;
                }
                Console.WriteLine("CONTEXT_OK " + outPng);
                return 0;
            }
            if (args.Length >= 3 && args[0] == "--render-box")
            {
                string atlasPath = args[1];
                string skelPath = args[2];
                string boxStr = GetArg(args, "--box", null);
                string regionsStr = GetArg(args, "--regions", "");
                string regionsFile = GetArg(args, "--regions-file", null);
                if (!string.IsNullOrEmpty(regionsFile) && File.Exists(regionsFile))
                    regionsStr = "@lines:" + string.Join("\n", File.ReadAllLines(regionsFile, Encoding.UTF8));
                string refRegionsStr = GetArg(args, "--ref-regions", "");
                string refRegionsFile = GetArg(args, "--ref-regions-file", null);
                if (!string.IsNullOrEmpty(refRegionsFile) && File.Exists(refRegionsFile))
                    refRegionsStr = "@lines:" + string.Join("\n", File.ReadAllLines(refRegionsFile, Encoding.UTF8));
                string outImg = GetArg(args, "--out-img", null);
                string outMask = GetArg(args, "--out-mask", null);
                string outMeta = GetArg(args, "--out-meta", null);
                string outRef = GetArg(args, "--out-ref", null);
                if (string.IsNullOrEmpty(boxStr) || string.IsNullOrEmpty(outImg) || string.IsNullOrEmpty(outMask) || string.IsNullOrEmpty(outMeta))
                {
                    Console.Error.WriteLine("--render-box requires --box, --out-img, --out-mask, --out-meta");
                    return 2;
                }
                string animName = GetArg(args, "--anim", null);
                string modsDir = GetArg(args, "--mods-dir", null);
                int canvasSize = 1024;
                int.TryParse(GetArg(args, "--canvas", "1024"), out canvasSize);
                if (canvasSize < 256) canvasSize = 1024;
                float padRatio = 0.28f;
                float.TryParse(GetArg(args, "--pad-ratio", "0.28"), NumberStyles.Float, CultureInfo.InvariantCulture, out padRatio);
                if (padRatio < 0f || padRatio > 1.5f) padRatio = 0.28f;
                bool expandEmpty = GetArg(args, "--expand-empty", "0") == "1";
                int previewMaxDim = 2560;
                int.TryParse(GetArg(args, "--preview-size", "2560"), out previewMaxDim);
                if (previewMaxDim < 128) previewMaxDim = 2560;
                int rc = RenderBoxInpaint(atlasPath, skelPath, boxStr, regionsStr, outImg, outMask, outMeta, animName, modsDir, canvasSize, padRatio, expandEmpty, previewMaxDim, refRegionsStr, outRef);
                return rc;
            }
            if (args.Length >= 3 && args[0] == "--backproject")
            {
                string atlasPath = args[1];
                string skelPath = args[2];
                string cropStr = GetArg(args, "--crop", null);
                string regionsStr = GetArg(args, "--regions", "");
                string regionsFile = GetArg(args, "--regions-file", null);
                if (!string.IsNullOrEmpty(regionsFile) && File.Exists(regionsFile))
                    regionsStr = "@lines:" + string.Join("\n", File.ReadAllLines(regionsFile, Encoding.UTF8));
                string editedPath = GetArg(args, "--edited", null);
                string maskPath = GetArg(args, "--mask", null);
                string outDir = GetArg(args, "--out-dir", null);
                if (string.IsNullOrEmpty(cropStr) || string.IsNullOrEmpty(editedPath) || string.IsNullOrEmpty(maskPath) || string.IsNullOrEmpty(outDir))
                {
                    Console.Error.WriteLine("--backproject requires --crop, --edited, --mask, --out-dir");
                    return 2;
                }
                string baseDir = GetArg(args, "--base-dir", null);
                string animName = GetArg(args, "--anim", null);
                bool expandEmpty = GetArg(args, "--expand-empty", "0") == "1";
                return BackprojectBox(atlasPath, skelPath, cropStr, regionsStr, editedPath, maskPath, outDir, baseDir, animName, expandEmpty);
            }
            if (args.Length == 3 && !args[0].StartsWith("-"))
            {
                DumpSinglePair(args[0], args[1], args[2], true);
                return 0;
            }

            Console.Error.WriteLine("Usage:");
            Console.Error.WriteLine("  dump_spine_polygons.exe --root <dir> [--force]");
            Console.Error.WriteLine("  dump_spine_polygons.exe <atlas.txt> <skel.bytes> <out.polygons.json>");
            Console.Error.WriteLine("  dump_spine_polygons.exe --render <atlas.txt> <skel.bytes> --out <preview.png> [--anim <name>] [--layout-out <layout.json>] [--mods-dir <dir>] [--size 2560]");
            Console.Error.WriteLine("  dump_spine_polygons.exe --render-context <atlas.txt> <skel.bytes> --region <name> --out <ctx.png> [--anim <name>] [--mods-dir <dir>] [--canvas 1024] [--target-ratio 0.62]");
            Console.Error.WriteLine("  dump_spine_polygons.exe --render-box <atlas.txt> <skel.bytes> --box x0,y0,x1,y1 --regions r1,r2 --out-img <img> --out-mask <mask> --out-meta <json>");
            Console.Error.WriteLine("  dump_spine_polygons.exe --backproject <atlas.txt> <skel.bytes> --crop x0,x1,y0,y1 --regions r1,r2 --edited <img> --mask <mask> --out-dir <dir>");
            return 2;
        }

        private static string GetArg(string[] args, string flag, string defVal)
        {
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (string.Equals(args[i], flag, StringComparison.OrdinalIgnoreCase))
                    return args[i + 1];
            }
            return defVal;
        }

        private static int RunBatch(string root, bool force)
        {
            var atlasFiles = Directory.GetFiles(root, "*.atlas.txt", SearchOption.AllDirectories);
            var pairs = new List<string[]>();
            for (int i = 0; i < atlasFiles.Length; i++)
            {
                string ap = atlasFiles[i];
                string dir = Path.GetDirectoryName(ap);
                string file = Path.GetFileName(ap);
                string stem = file.EndsWith(".atlas.txt", StringComparison.OrdinalIgnoreCase)
                    ? file.Substring(0, file.Length - ".atlas.txt".Length)
                    : Path.GetFileNameWithoutExtension(file);
                string skelPath = Path.Combine(dir, stem + ".skel.bytes");
                if (!File.Exists(skelPath))
                {
                    var skels = Directory.GetFiles(dir, "*.skel.bytes");
                    if (skels.Length == 1) skelPath = skels[0];
                    else continue;
                }
                string polyOut = Path.Combine(dir, stem + ".polygons.json");
                string prevOut = Path.Combine(dir, stem + ".preview.png");
                string layOut = Path.Combine(dir, stem + ".layout.json");
                if (!force && File.Exists(polyOut) && File.Exists(prevOut) && File.Exists(layOut))
                    continue;
                pairs.Add(new[] { ap, skelPath, polyOut, prevOut, layOut });
            }

            int ok = 0;
            int failed = 0;
            var errs = new ConcurrentBag<string>();
            var opts = new ParallelOptions { MaxDegreeOfParallelism = 4 };
            Parallel.ForEach(pairs, opts, pair =>
            {
                try
                {
                    DumpSinglePair(pair[0], pair[1], pair[2], false);
                    RenderComposite(pair[0], pair[1], pair[3], pair[4], null, null, 2560);
                    int n = Interlocked.Increment(ref ok);
                    if (n % 50 == 0)
                        Console.WriteLine("PROGRESS " + n + "/" + pairs.Count);
                }
                catch (Exception ex)
                {
                    Interlocked.Increment(ref failed);
                    errs.Add(pair[0] + " -> " + ex.Message);
                }
            });

            Console.WriteLine(string.Format(CultureInfo.InvariantCulture,
                "DUMPED_POLYGONS total={0} processed={1} ok={2} failed={3}",
                atlasFiles.Length, pairs.Count, ok, failed));
            foreach (var e in errs)
                Console.Error.WriteLine("ERR: " + e);
            return failed > 0 && ok == 0 ? 1 : 0;
        }

        private static void DumpSinglePair(string atlasPath, string skelPath, string polyOutPath, bool printMsg)
        {
            var loader = new HeaderTextureLoader();
            Atlas atlas;
            using (var sr = new StreamReader(atlasPath, Encoding.UTF8))
                atlas = new Atlas(sr, Path.GetDirectoryName(atlasPath), loader);

            SkeletonData data;
            using (var fs = File.OpenRead(skelPath))
                data = new SkeletonBinary(atlas).ReadSkeletonData(fs);

            var pageSizes = new Dictionary<string, int[]>(StringComparer.OrdinalIgnoreCase);
            var regions = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);

            foreach (var skin in data.Skins)
            {
                if (skin == null) continue;
                foreach (var entry in skin.Attachments)
                {
                    var m = entry.Attachment as MeshAttachment;
                    if (m != null && m.Region != null)
                    {
                        var ar = m.Region as AtlasRegion;
                        if (ar == null || ar.page == null) continue;
                        string pName = Path.GetFileName(ar.page.name ?? "");
                        int pw = ar.page.width > 0 ? ar.page.width : 2048;
                        int ph = ar.page.height > 0 ? ar.page.height : 2048;
                        pageSizes[pName] = new[] { pw, ph };
                        float[] uvs = m.UVs;
                        int[] tris = m.Triangles;
                        if (uvs == null || tris == null || uvs.Length < 6 || tris.Length < 3) continue;
                        AddRegionPoly(regions, ar.name, pName, pw, ph, uvs, tris);
                        continue;
                    }

                    var r = entry.Attachment as RegionAttachment;
                    if (r != null && r.Region != null)
                    {
                        var ar = r.Region as AtlasRegion;
                        if (ar == null || ar.page == null) continue;
                        string pName = Path.GetFileName(ar.page.name ?? "");
                        int pw = ar.page.width > 0 ? ar.page.width : 2048;
                        int ph = ar.page.height > 0 ? ar.page.height : 2048;
                        pageSizes[pName] = new[] { pw, ph };
                        float[] uvs = r.UVs;
                        if (uvs == null || uvs.Length < 8) continue;
                        AddRegionPoly(regions, ar.name, pName, pw, ph, uvs, QuadTris);
                    }
                }
            }

            var sb = new StringBuilder(16384);
            sb.Append("{\"pages\":{");
            bool firstP = true;
            foreach (var kv in pageSizes)
            {
                if (!firstP) sb.Append(',');
                firstP = false;
                sb.Append(JsonStr(kv.Key)).Append(":[").Append(kv.Value[0]).Append(',').Append(kv.Value[1]).Append(']');
            }
            sb.Append("},\"regions\":{");
            bool firstR = true;
            foreach (var kv in regions)
            {
                if (!firstR) sb.Append(',');
                firstR = false;
                sb.Append(JsonStr(kv.Key)).Append(":[");
                for (int i = 0; i < kv.Value.Count; i++)
                {
                    if (i > 0) sb.Append(',');
                    sb.Append(kv.Value[i]);
                }
                sb.Append(']');
            }
            sb.Append("}}");

            string tmp = polyOutPath + ".tmp." + Guid.NewGuid().ToString("N").Substring(0, 8);
            File.WriteAllText(tmp, sb.ToString(), new UTF8Encoding(false));
            if (File.Exists(polyOutPath)) File.Delete(polyOutPath);
            File.Move(tmp, polyOutPath);
            if (printMsg) Console.WriteLine("POLYGONS_OK " + polyOutPath + " regions=" + regions.Count);
        }

        private static void AddRegionPoly(
            Dictionary<string, List<string>> map,
            string regionName,
            string pageName,
            int pw,
            int ph,
            float[] uvs,
            int[] tris)
        {
            if (string.IsNullOrEmpty(regionName)) return;
            var sb = new StringBuilder(512);
            sb.Append("{\"page\":").Append(JsonStr(pageName)).Append(",\"pts\":[");
            for (int i = 0; i < uvs.Length; i += 2)
            {
                if (i > 0) sb.Append(',');
                double px = Math.Round(uvs[i] * pw, 2);
                double py = Math.Round(uvs[i + 1] * ph, 2);
                sb.Append(px.ToString("0.##", CultureInfo.InvariantCulture)).Append(',')
                  .Append(py.ToString("0.##", CultureInfo.InvariantCulture));
            }
            sb.Append("],\"tris\":[");
            for (int i = 0; i < tris.Length; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append(tris[i]);
            }
            sb.Append("]}");

            List<string> list;
            if (!map.TryGetValue(regionName, out list))
            {
                list = new List<string>();
                map[regionName] = list;
            }
            string jsonItem = sb.ToString();
            if (!list.Contains(jsonItem))
                list.Add(jsonItem);
        }

        private static Animation PickAnimation(SkeletonData data, string requested)
        {
            if (data.Animations == null || data.Animations.Count == 0) return null;
            if (!string.IsNullOrEmpty(requested))
            {
                var found = data.FindAnimation(requested);
                if (found != null) return found;
            }
            string[] exactPrefs = new[] { "idle", "idle1", "loop", "animation", "cut_A", "cut_B" };
            for (int p = 0; p < exactPrefs.Length; p++)
            {
                foreach (var a in data.Animations)
                {
                    if (string.Equals(a.Name, exactPrefs[p], StringComparison.OrdinalIgnoreCase))
                        return a;
                }
            }
            string[] prefixPrefs = new[] { "idle", "loop", "cut_a", "cut_b" };
            for (int p = 0; p < prefixPrefs.Length; p++)
            {
                foreach (var a in data.Animations)
                {
                    if (a.Name.ToLowerInvariant().StartsWith(prefixPrefs[p]))
                        return a;
                }
            }
            return data.Animations.Items[0];
        }

        private static bool IsLetterboxBar(Slot s, float bx0, float bx1, float by0, float by1)
        {
            string sName = s.Data != null ? (s.Data.Name ?? "") : "";
            string aName = s.Attachment != null ? (s.Attachment.Name ?? "") : "";
            if (sName.StartsWith("hit_cut_BG", StringComparison.OrdinalIgnoreCase) ||
                aName.StartsWith("hit_cut_BG", StringComparison.OrdinalIgnoreCase))
                return true;
            if (s.R < 0.02f && s.G < 0.02f && s.B < 0.02f && (bx1 - bx0 > 5000f || by1 - by0 > 5000f))
                return true;
            return false;
        }

        private static bool TryGetAttachmentBounds(Slot s, ref float[] vbuf, out float bx0, out float bx1, out float by0, out float by1)
        {
            bx0 = float.MaxValue; bx1 = float.MinValue;
            by0 = float.MaxValue; by1 = float.MinValue;
            int n = 0;
            var m = s.Attachment as MeshAttachment;
            if (m != null && m.A > 0.01f && m.Region != null)
            {
                n = m.WorldVerticesLength;
                if (vbuf.Length < n) vbuf = new float[n];
                m.ComputeWorldVertices(s, 0, n, vbuf, 0, 2);
            }
            else
            {
                var r = s.Attachment as RegionAttachment;
                if (r != null && r.A > 0.01f && r.Region != null)
                {
                    n = 8;
                    r.ComputeWorldVertices(s, vbuf, 0, 2);
                }
            }
            if (n == 0) return false;
            for (int k = 0; k < n; k += 2)
            {
                float wx = vbuf[k], wy = vbuf[k + 1];
                if (wx < bx0) bx0 = wx; if (wx > bx1) bx1 = wx;
                if (wy < by0) by0 = wy; if (wy > by1) by1 = wy;
            }
            return bx0 <= bx1 && by0 <= by1;
        }

        private static int CountVisibleDrawAttachments(Skeleton skel)
        {
            int c = 0;
            var order = skel.DrawOrder;
            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.A <= 0.01f || s.Attachment == null) continue;
                if (s.Attachment is MeshAttachment || s.Attachment is RegionAttachment)
                    c++;
            }
            return c;
        }

        private static void UnionBoxes(
            List<float[]> boxes,
            int skipIdx,
            HashSet<int> skipSet,
            out float minX,
            out float maxX,
            out float minY,
            out float maxY)
        {
            minX = float.MaxValue; maxX = float.MinValue;
            minY = float.MaxValue; maxY = float.MinValue;
            for (int i = 0; i < boxes.Count; i++)
            {
                if (i == skipIdx || (skipSet != null && skipSet.Contains(i))) continue;
                float[] b = boxes[i];
                if (b[0] < minX) minX = b[0];
                if (b[1] > maxX) maxX = b[1];
                if (b[2] < minY) minY = b[2];
                if (b[3] > maxY) maxY = b[3];
            }
        }

        private static void ComputePreviewViewport(
            Skeleton skel,
            int maxDim,
            out float minX,
            out float maxX,
            out float minY,
            out float maxY,
            out float scale,
            out int pad,
            out int outW,
            out int outH)
        {
            minX = float.MaxValue; maxX = float.MinValue;
            minY = float.MaxValue; maxY = float.MinValue;
            float camLeft = float.MinValue, camRight = float.MaxValue;
            float camBottom = float.MinValue, camTop = float.MaxValue;
            bool hasCamL = false, hasCamR = false, hasCamB = false, hasCamT = false;
            float[] vbuf = new float[4096];
            var boxes = new List<float[]>();
            var order = skel.DrawOrder;
            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.A <= 0.01f || s.Attachment == null) continue;
                float bx0, bx1, by0, by1;
                if (!TryGetAttachmentBounds(s, ref vbuf, out bx0, out bx1, out by0, out by1))
                    continue;
                if (IsLetterboxBar(s, bx0, bx1, by0, by1))
                {
                    if (bx1 < -200f && bx1 > -4500f && (by1 - by0) > 1500f) { camLeft = Math.Max(camLeft, bx1); hasCamL = true; }
                    if (bx0 > 200f && bx0 < 4500f && (by1 - by0) > 1500f) { camRight = Math.Min(camRight, bx0); hasCamR = true; }
                    if (by0 > 200f && by0 < 4500f && (bx1 - bx0) > 1500f) { camTop = Math.Min(camTop, by0); hasCamT = true; }
                    if (by1 < -200f && by1 > -4500f && (bx1 - bx0) > 1500f) { camBottom = Math.Max(camBottom, by1); hasCamB = true; }
                    continue;
                }
                float bArea = Math.Max(1f, (bx1 - bx0) * (by1 - by0));
                boxes.Add(new float[] { bx0, bx1, by0, by1, bArea });
            }

            pad = 14;
            if (hasCamL && hasCamR && hasCamB && hasCamT && camRight > camLeft + 200f && camTop > camBottom + 200f)
            {
                minX = camLeft; maxX = camRight; minY = camBottom; maxY = camTop;
                pad = 0;
            }
            else if (boxes.Count > 0)
            {
                int totalCount = boxes.Count;
                if (totalCount >= 6)
                {
                    int minKept = Math.Max(4, (int)Math.Ceiling(totalCount * 0.85));
                    for (int round = 0; round < 6 && boxes.Count > minKept; round++)
                    {
                        float uMinX, uMaxX, uMinY, uMaxY;
                        UnionBoxes(boxes, -1, null, out uMinX, out uMaxX, out uMinY, out uMaxY);
                        float fullArea = Math.Max(1f, (uMaxX - uMinX) * (uMaxY - uMinY));

                        int idxMaxA = 0, idxMinX = 0, idxMaxX = 0, idxMinY = 0, idxMaxY = 0;
                        for (int i = 1; i < boxes.Count; i++)
                        {
                            float[] b = boxes[i];
                            if (b[4] > boxes[idxMaxA][4]) idxMaxA = i;
                            if (b[0] < boxes[idxMinX][0]) idxMinX = i;
                            if (b[1] > boxes[idxMaxX][1]) idxMaxX = i;
                            if (b[2] < boxes[idxMinY][2]) idxMinY = i;
                            if (b[3] > boxes[idxMaxY][3]) idxMaxY = i;
                        }

                        int[] cand = new int[] { idxMaxA, idxMinX, idxMaxX, idxMinY, idxMaxY };
                        int bestIdx = -1;
                        float bestSingleArea = fullArea;
                        for (int c = 0; c < cand.Length; c++)
                        {
                            int skip = cand[c];
                            bool dup = false;
                            for (int p = 0; p < c; p++) { if (cand[p] == skip) { dup = true; break; } }
                            if (dup) continue;
                            float rMinX, rMaxX, rMinY, rMaxY;
                            UnionBoxes(boxes, skip, null, out rMinX, out rMaxX, out rMinY, out rMaxY);
                            float remArea = Math.Max(1f, (rMaxX - rMinX) * (rMaxY - rMinY));
                            if (remArea < bestSingleArea)
                            {
                                bestSingleArea = remArea;
                                bestIdx = skip;
                            }
                        }

                        if (bestIdx >= 0 && (fullArea / bestSingleArea) >= 3.0f)
                        {
                            boxes.RemoveAt(bestIdx);
                            continue;
                        }

                        bool removedGroup = false;
                        var orderByArea = new List<int>(boxes.Count);
                        for (int i = 0; i < boxes.Count; i++) orderByArea.Add(i);
                        orderByArea.Sort((a, b) => boxes[b][4].CompareTo(boxes[a][4]));
                        for (int k = 2; k <= 6; k++)
                        {
                            if (boxes.Count - k < minKept) break;
                            var skipSet = new HashSet<int>();
                            for (int j = 0; j < k; j++) skipSet.Add(orderByArea[j]);
                            float rMinX, rMaxX, rMinY, rMaxY;
                            UnionBoxes(boxes, -1, skipSet, out rMinX, out rMaxX, out rMinY, out rMaxY);
                            float remArea = Math.Max(1f, (rMaxX - rMinX) * (rMaxY - rMinY));
                            if ((fullArea / remArea) >= 4.0f)
                            {
                                for (int i = boxes.Count - 1; i >= 0; i--)
                                    if (skipSet.Contains(i)) boxes.RemoveAt(i);
                                removedGroup = true;
                                break;
                            }
                        }
                        if (!removedGroup) break;
                    }
                }
                UnionBoxes(boxes, -1, null, out minX, out maxX, out minY, out maxY);
            }
            else
            {
                minX = -100; maxX = 100; minY = -100; maxY = 100;
            }
            float spanW = Math.Max(1f, maxX - minX);
            float spanH = Math.Max(1f, maxY - minY);
            int innerMax = Math.Max(64, maxDim - pad * 2);
            scale = Math.Min(1.0f, Math.Min(innerMax / spanW, innerMax / spanH));
            outW = Math.Max(32, (int)Math.Ceiling(spanW * scale) + pad * 2);
            outH = Math.Max(32, (int)Math.Ceiling(spanH * scale) + pad * 2);
        }

        private static Skeleton LoadPosedSkeleton(
            string atlasPath,
            string skelPath,
            string requestedAnim,
            string modsDir,
            out Atlas atlas,
            out SkeletonData data,
            out Animation anim,
            out MemTextureLoader loader)
        {
            loader = new MemTextureLoader(Path.GetDirectoryName(atlasPath), modsDir);
            using (var sr = new StreamReader(atlasPath, Encoding.UTF8))
                atlas = new Atlas(sr, Path.GetDirectoryName(atlasPath), loader);

            using (var fs = File.OpenRead(skelPath))
                data = new SkeletonBinary(atlas).ReadSkeletonData(fs);

            var skel = new Skeleton(data);
            if (data.DefaultSkin != null)
                skel.SetSkin(data.DefaultSkin);
            else if (data.Skins != null && data.Skins.Count > 0)
                skel.SetSkin(data.Skins.Items[0]);

            skel.SetToSetupPose();
            anim = PickAnimation(data, requestedAnim);
            float sampleTime = 0f;
            if (anim != null)
            {
                sampleTime = anim.Duration > 0.2f ? Math.Min(0.5f, anim.Duration * 0.1f) : 0f;
                anim.Apply(skel, 0f, sampleTime, true, null, 1.0f, MixBlend.Setup, MixDirection.In);
            }

            if (CountVisibleDrawAttachments(skel) < 3 && data.Skins != null && data.Skins.Count > 1)
            {
                var combined = new Skin("combined");
                for (int i = 0; i < data.Skins.Count; i++)
                    combined.AddSkin(data.Skins.Items[i]);
                skel.SetSkin(combined);
                skel.SetToSetupPose();
                if (anim != null)
                    anim.Apply(skel, 0f, sampleTime, true, null, 1.0f, MixBlend.Setup, MixDirection.In);
            }

            skel.UpdateWorldTransform(Skeleton.Physics.None);
            return skel;
        }

        private static void RenderComposite(
            string atlasPath,
            string skelPath,
            string outPngPath,
            string layoutOutPath,
            string requestedAnim,
            string modsDir,
            int maxDim)
        {
            Atlas atlas;
            SkeletonData data;
            Animation anim;
            MemTextureLoader loader;
            var skel = LoadPosedSkeleton(atlasPath, skelPath, requestedAnim, modsDir, out atlas, out data, out anim, out loader);

            float minX, maxX, minY, maxY, scale;
            int pad, outW, outH;
            ComputePreviewViewport(skel, maxDim, out minX, out maxX, out minY, out maxY, out scale, out pad, out outW, out outH);
            float[] vbuf = new float[4096];
            var order = skel.DrawOrder;

            float[] fbR = new float[outW * outH];
            float[] fbG = new float[outW * outH];
            float[] fbB = new float[outW * outH];
            float[] fbA = new float[outW * outH];
            int[] hitIds = new int[outW * outH];
            for (int k = 0; k < hitIds.Length; k++) hitIds[k] = -1;
            var hitPalette = new List<string>();
            var hitIndexMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);

            var regionBounds = new Dictionary<string, float[]>(StringComparer.OrdinalIgnoreCase);
            var regionSrcPx = new Dictionary<string, List<float>>(StringComparer.OrdinalIgnoreCase);
            var regionSrcPy = new Dictionary<string, List<float>>(StringComparer.OrdinalIgnoreCase);
            var regionDstUx = new Dictionary<string, List<float>>(StringComparer.OrdinalIgnoreCase);
            var regionDstUy = new Dictionary<string, List<float>>(StringComparer.OrdinalIgnoreCase);
            var regionDims = new Dictionary<string, int[]>(StringComparer.OrdinalIgnoreCase);
            var clipper = new SkeletonClipping();

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.Attachment == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }
                var clip = s.Attachment as ClippingAttachment;
                if (clip != null)
                {
                    clipper.ClipStart(s, clip);
                    continue;
                }

                if (s.A <= 0.01f)
                {
                    clipper.ClipEnd(s);
                    continue;
                }

                AtlasRegion ar = null;
                float attR = 1f, attG = 1f, attB = 1f, attA = 1f;
                int vCount = 0;
                int[] tris = null;
                int triLen = 0;
                float[] uvs = null;

                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    attR = m.R; attG = m.G; attB = m.B; attA = m.A;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    tris = m.Triangles;
                    triLen = tris != null ? tris.Length : 0;
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        attR = r.R; attG = r.G; attB = r.B; attA = r.A;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        tris = QuadTris;
                        triLen = 6;
                        uvs = r.UVs;
                    }
                }

                if (ar == null || ar.page == null || tris == null || triLen < 3 || uvs == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }

                float sbx0, sbx1, sby0, sby1;
                if (TryGetAttachmentBounds(s, ref vbuf, out sbx0, out sbx1, out sby0, out sby1))
                {
                    if (IsLetterboxBar(s, sbx0, sbx1, sby0, sby1) || sbx1 < minX || sbx0 > maxX || sby1 < minY || sby0 > maxY)
                    {
                        clipper.ClipEnd(s);
                        continue;
                    }
                    // Restore vbuf in case TryGetAttachmentBounds overwrote it (for MeshAttachment > buffer or RegionAttachment)
                    var rm = s.Attachment as MeshAttachment;
                    if (rm != null) rm.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    else if (s.Attachment is RegionAttachment) ((RegionAttachment)s.Attachment).ComputeWorldVertices(s, vbuf, 0, 2);
                }

                var pb = ar.page.rendererObject as PageBitmap;
                if (pb == null || pb.Bgra == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }

                float[] drawVerts = vbuf;
                int[] drawTris = tris;
                int drawTriCount = triLen;
                float[] drawUvs = uvs;

                if (clipper.IsClipping)
                {
                    clipper.ClipTriangles(vbuf, tris, triLen, uvs);
                    drawVerts = clipper.ClippedVertices.Items;
                    drawTris = clipper.ClippedTriangles.Items;
                    drawTriCount = clipper.ClippedTriangles.Count;
                    drawUvs = clipper.ClippedUVs.Items;
                }

                float mulR = Math.Max(0f, Math.Min(1f, skel.R * s.R * attR));
                float mulG = Math.Max(0f, Math.Min(1f, skel.G * s.G * attG));
                float mulB = Math.Max(0f, Math.Min(1f, skel.B * s.B * attB));
                float mulA = Math.Max(0f, Math.Min(1f, skel.A * s.A * attA));
                BlendMode blend = s.Data != null ? s.Data.BlendMode : BlendMode.Normal;

                float rMinX = float.MaxValue, rMaxX = float.MinValue;
                float rMinY = float.MaxValue, rMaxY = float.MinValue;
                int regHitId = -1;
                if (!string.IsNullOrEmpty(ar.name))
                {
                    if (!hitIndexMap.TryGetValue(ar.name, out regHitId))
                    {
                        regHitId = hitPalette.Count;
                        hitPalette.Add(ar.name);
                        hitIndexMap[ar.name] = regHitId;
                    }
                    if (vCount >= 6 && uvs.Length >= vCount)
                    {
                        List<float> sPx, sPy, dUx, dUy;
                        if (!regionSrcPx.TryGetValue(ar.name, out sPx))
                        {
                            sPx = new List<float>(); sPy = new List<float>();
                            dUx = new List<float>(); dUy = new List<float>();
                            regionSrcPx[ar.name] = sPx; regionSrcPy[ar.name] = sPy;
                            regionDstUx[ar.name] = dUx; regionDstUy[ar.name] = dUy;
                            regionDims[ar.name] = new[] { Math.Max(1, ar.width), Math.Max(1, ar.height) };
                        }
                        else
                        {
                            sPy = regionSrcPy[ar.name];
                            dUx = regionDstUx[ar.name];
                            dUy = regionDstUy[ar.name];
                        }
                        int texW = ar.page.width > 0 ? ar.page.width : (pb.Width > 0 ? pb.Width : 2048);
                        int texH = ar.page.height > 0 ? ar.page.height : (pb.Height > 0 ? pb.Height : 2048);
                        int packedW = (ar.degrees == 90 || ar.degrees == 270) ? ar.height : ar.width;
                        int packedH = (ar.degrees == 90 || ar.degrees == 270) ? ar.width : ar.height;
                        for (int k = 0; k + 1 < vCount && k + 1 < uvs.Length; k += 2)
                        {
                            float rx = uvs[k] * texW - ar.x;
                            float ry = uvs[k + 1] * texH - ar.y;
                            float ux, uy;
                            if (ar.degrees == 90) { ux = packedH - ry; uy = rx; }
                            else if (ar.degrees == 180) { ux = packedW - rx; uy = packedH - ry; }
                            else if (ar.degrees == 270) { ux = ry; uy = packedW - rx; }
                            else { ux = rx; uy = ry; }
                            sPx.Add((vbuf[k] - minX) * scale + pad);
                            sPy.Add((maxY - vbuf[k + 1]) * scale + pad);
                            dUx.Add(ux);
                            dUy.Add(uy);
                        }
                    }
                }

                for (int t = 0; t + 2 < drawTriCount; t += 3)
                {
                    int i0 = drawTris[t] * 2;
                    int i1 = drawTris[t + 1] * 2;
                    int i2 = drawTris[t + 2] * 2;
                    if (i0 + 1 >= drawVerts.Length || i1 + 1 >= drawVerts.Length || i2 + 1 >= drawVerts.Length)
                        continue;

                    float x0 = (drawVerts[i0] - minX) * scale + pad;
                    float y0 = (maxY - drawVerts[i0 + 1]) * scale + pad;
                    float x1 = (drawVerts[i1] - minX) * scale + pad;
                    float y1 = (maxY - drawVerts[i1 + 1]) * scale + pad;
                    float x2 = (drawVerts[i2] - minX) * scale + pad;
                    float y2 = (maxY - drawVerts[i2 + 1]) * scale + pad;

                    if (x0 < rMinX) rMinX = x0; if (x0 > rMaxX) rMaxX = x0;
                    if (x1 < rMinX) rMinX = x1; if (x1 > rMaxX) rMaxX = x1;
                    if (x2 < rMinX) rMinX = x2; if (x2 > rMaxX) rMaxX = x2;
                    if (y0 < rMinY) rMinY = y0; if (y0 > rMaxY) rMaxY = y0;
                    if (y1 < rMinY) rMinY = y1; if (y1 > rMaxY) rMaxY = y1;
                    if (y2 < rMinY) rMinY = y2; if (y2 > rMaxY) rMaxY = y2;

                    RasterizeTriangle(
                        fbR, fbG, fbB, fbA, hitIds, regHitId, outW, outH,
                        x0, y0, drawUvs[i0], drawUvs[i0 + 1],
                        x1, y1, drawUvs[i1], drawUvs[i1 + 1],
                        x2, y2, drawUvs[i2], drawUvs[i2 + 1],
                        pb, mulR, mulG, mulB, mulA, blend);
                }

                if (!string.IsNullOrEmpty(ar.name) && rMinX <= rMaxX && rMinY <= rMaxY)
                {
                    float[] prev;
                    if (regionBounds.TryGetValue(ar.name, out prev))
                    {
                        if (rMinX < prev[0]) prev[0] = rMinX;
                        if (rMinY < prev[1]) prev[1] = rMinY;
                        if (rMaxX > prev[2]) prev[2] = rMaxX;
                        if (rMaxY > prev[3]) prev[3] = rMaxY;
                    }
                    else
                    {
                        regionBounds[ar.name] = new[] { rMinX, rMinY, rMaxX, rMaxY };
                    }
                }

                clipper.ClipEnd(s);
            }
            clipper.ClipEnd();

            SaveFloatBufferPng(fbR, fbG, fbB, fbA, outW, outH, outPngPath);

            if (!string.IsNullOrEmpty(layoutOutPath))
            {
                var lsb = new StringBuilder(4096);
                lsb.Append("{\"preview_width\":").Append(outW)
                   .Append(",\"preview_height\":").Append(outH)
                   .Append(",\"default_anim\":").Append(JsonStr(anim != null ? anim.Name : ""))
                   .Append(",\"animations\":[");
                if (data.Animations != null)
                {
                    for (int i = 0; i < data.Animations.Count; i++)
                    {
                        if (i > 0) lsb.Append(',');
                        lsb.Append(JsonStr(data.Animations.Items[i].Name));
                    }
                }
                lsb.Append("],\"visible_regions\":{");
                bool firstB = true;
                foreach (var kv in regionBounds)
                {
                    if (!firstB) lsb.Append(',');
                    firstB = false;
                    int x0i = Math.Max(0, (int)Math.Floor(kv.Value[0]));
                    int y0i = Math.Max(0, (int)Math.Floor(kv.Value[1]));
                    int x1i = Math.Min(outW, (int)Math.Ceiling(kv.Value[2]));
                    int y1i = Math.Min(outH, (int)Math.Ceiling(kv.Value[3]));
                    lsb.Append(JsonStr(kv.Key)).Append(":[")
                       .Append(x0i).Append(',').Append(y0i).Append(',').Append(x1i).Append(',').Append(y1i).Append(']');
                }
                lsb.Append("},\"hit_palette\":[");
                for (int i = 0; i < hitPalette.Count; i++)
                {
                    if (i > 0) lsb.Append(',');
                    lsb.Append(JsonStr(hitPalette[i]));
                }
                lsb.Append("],\"hit_rle\":\"");
                if (hitIds.Length > 0)
                {
                    int curId = hitIds[0];
                    int runLen = 1;
                    bool firstRun = true;
                    for (int hi = 1; hi < hitIds.Length; hi++)
                    {
                        if (hitIds[hi] == curId)
                        {
                            runLen++;
                        }
                        else
                        {
                            if (!firstRun) lsb.Append(',');
                            firstRun = false;
                            lsb.Append(curId).Append(':').Append(runLen);
                            curId = hitIds[hi];
                            runLen = 1;
                        }
                    }
                    if (!firstRun) lsb.Append(',');
                    lsb.Append(curId).Append(':').Append(runLen);
                }
                lsb.Append("\", \"region_transforms\":{");
                bool firstXf = true;
                foreach (var kv in regionSrcPx)
                {
                    var sPx = kv.Value;
                    if (sPx.Count < 3) continue;
                    int[] dims = regionDims[kv.Key];
                    float ma, mb, mc, md, mtx, mty, rmsErr;
                    if (!FitSimilarity2D(sPx, regionSrcPy[kv.Key], regionDstUx[kv.Key], regionDstUy[kv.Key],
                        out ma, out mb, out mc, out md, out mtx, out mty, out rmsErr))
                        continue;
                    if (rmsErr > 0.45f * Math.Max(dims[0], dims[1]))
                        continue;
                    if (!firstXf) lsb.Append(',');
                    firstXf = false;
                    lsb.Append(JsonStr(kv.Key)).Append(":[")
                       .Append(ma.ToString("0.######", CultureInfo.InvariantCulture)).Append(',')
                       .Append(mb.ToString("0.######", CultureInfo.InvariantCulture)).Append(',')
                       .Append(mtx.ToString("0.######", CultureInfo.InvariantCulture)).Append(',')
                       .Append(mc.ToString("0.######", CultureInfo.InvariantCulture)).Append(',')
                       .Append(md.ToString("0.######", CultureInfo.InvariantCulture)).Append(',')
                       .Append(mty.ToString("0.######", CultureInfo.InvariantCulture)).Append(']');
                }
                lsb.Append("}}");
                string tmpL = layoutOutPath + ".tmp." + Guid.NewGuid().ToString("N").Substring(0, 8);
                File.WriteAllText(tmpL, lsb.ToString(), new UTF8Encoding(false));
                if (File.Exists(layoutOutPath)) File.Delete(layoutOutPath);
                File.Move(tmpL, layoutOutPath);
            }
        }

        private static bool FitSimilarity2D(
            List<float> srcX, List<float> srcY,
            List<float> dstX, List<float> dstY,
            out float ma, out float mb, out float mc,
            out float md, out float mtx, out float mty,
            out float rmsErr)
        {
            ma = 1f; mb = 0f; mc = 0f; md = 1f; mtx = 0f; mty = 0f; rmsErr = float.MaxValue;
            int n = srcX.Count;
            if (n < 3) return false;
            double sx = 0, sy = 0, dx = 0, dy = 0;
            for (int i = 0; i < n; i++) { sx += srcX[i]; sy += srcY[i]; dx += dstX[i]; dy += dstY[i]; }
            double mx = sx / n, my = sy / n, mdx = dx / n, mdy = dy / n;

            double denom = 0;
            double numA1 = 0, numB1 = 0;
            double numA2 = 0, numB2 = 0;
            for (int i = 0; i < n; i++)
            {
                double xs = srcX[i] - mx;
                double ys = srcY[i] - my;
                double xd = dstX[i] - mdx;
                double yd = dstY[i] - mdy;
                denom += xs * xs + ys * ys;
                numA1 += xs * xd + ys * yd;
                numB1 += xs * yd - ys * xd;
                numA2 += xs * xd - ys * yd;
                numB2 += xs * yd + ys * xd;
            }
            if (denom < 1e-3) return false;

            double a1 = numA1 / denom, b1 = numB1 / denom;
            double a2 = numA2 / denom, b2 = numB2 / denom;
            if ((a1 * a1 + b1 * b1) < 1e-8 && (a2 * a2 + b2 * b2) < 1e-8) return false;

            double tx1 = mdx - (a1 * mx - b1 * my);
            double ty1 = mdy - (b1 * mx + a1 * my);
            double tx2 = mdx - (a2 * mx + b2 * my);
            double ty2 = mdy - (b2 * mx - a2 * my);

            double err1 = 0, err2 = 0;
            for (int i = 0; i < n; i++)
            {
                double px1 = a1 * srcX[i] - b1 * srcY[i] + tx1 - dstX[i];
                double py1 = b1 * srcX[i] + a1 * srcY[i] + ty1 - dstY[i];
                err1 += px1 * px1 + py1 * py1;

                double px2 = a2 * srcX[i] + b2 * srcY[i] + tx2 - dstX[i];
                double py2 = b2 * srcX[i] - a2 * srcY[i] + ty2 - dstY[i];
                err2 += px2 * px2 + py2 * py2;
            }

            if (err1 <= err2)
            {
                ma = (float)a1; mb = (float)(-b1); mtx = (float)tx1;
                mc = (float)b1; md = (float)a1; mty = (float)ty1;
                rmsErr = (float)Math.Sqrt(err1 / n);
            }
            else
            {
                ma = (float)a2; mb = (float)b2; mtx = (float)tx2;
                mc = (float)b2; md = (float)(-a2); mty = (float)ty2;
                rmsErr = (float)Math.Sqrt(err2 / n);
            }
            return true;
        }

        private static bool RenderRegionContext(
            string atlasPath,
            string skelPath,
            string regionName,
            string outPngPath,
            string requestedAnim,
            string modsDir,
            int canvasSize,
            float targetRatio)
        {
            var loader = new MemTextureLoader(Path.GetDirectoryName(atlasPath), modsDir);
            Atlas atlas;
            using (var sr = new StreamReader(atlasPath, Encoding.UTF8))
                atlas = new Atlas(sr, Path.GetDirectoryName(atlasPath), loader);

            SkeletonData data;
            using (var fs = File.OpenRead(skelPath))
                data = new SkeletonBinary(atlas).ReadSkeletonData(fs);

            var skel = new Skeleton(data);
            if (data.DefaultSkin != null)
                skel.SetSkin(data.DefaultSkin);
            else if (data.Skins != null && data.Skins.Count > 0)
                skel.SetSkin(data.Skins.Items[0]);

            skel.SetToSetupPose();
            Animation anim = PickAnimation(data, requestedAnim);
            if (anim != null)
            {
                float sampleTime = anim.Duration > 0.2f ? Math.Min(0.5f, anim.Duration * 0.1f) : 0f;
                anim.Apply(skel, 0f, sampleTime, true, null, 1.0f, MixBlend.Setup, MixDirection.In);
            }
            skel.UpdateWorldTransform(Skeleton.Physics.Update);

            AtlasRegion targetAtlasReg = null;
            var srcWx = new List<float>();
            var srcWy = new List<float>();
            var dstUx = new List<float>();
            var dstUy = new List<float>();
            var vbuf = new float[2048];
            var order = skel.DrawOrder;

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.A <= 0.01f || s.Attachment == null) continue;
                AtlasRegion ar = null;
                int vCount = 0;
                float[] uvs = null;
                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    if (ar == null || !string.Equals(ar.name, regionName, StringComparison.OrdinalIgnoreCase)) continue;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        if (ar == null || !string.Equals(ar.name, regionName, StringComparison.OrdinalIgnoreCase)) continue;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        uvs = r.UVs;
                    }
                }
                if (ar == null || ar.page == null || uvs == null || vCount < 6 || uvs.Length < vCount) continue;
                if (targetAtlasReg == null) targetAtlasReg = ar;
                int pw = ar.page.width > 0 ? ar.page.width : 2048;
                int ph = ar.page.height > 0 ? ar.page.height : 2048;
                int packedW = (ar.degrees == 90 || ar.degrees == 270) ? ar.height : ar.width;
                int packedH = (ar.degrees == 90 || ar.degrees == 270) ? ar.width : ar.height;
                for (int k = 0; k + 1 < vCount; k += 2)
                {
                    float rx = uvs[k] * pw - ar.x;
                    float ry = uvs[k + 1] * ph - ar.y;
                    float ux, uy;
                    if (ar.degrees == 90) { ux = packedH - ry; uy = rx; }
                    else if (ar.degrees == 180) { ux = packedW - rx; uy = packedH - ry; }
                    else if (ar.degrees == 270) { ux = ry; uy = packedW - rx; }
                    else { ux = rx; uy = ry; }
                    srcWx.Add(vbuf[k]);
                    srcWy.Add(vbuf[k + 1]);
                    dstUx.Add(ux);
                    dstUy.Add(uy);
                }
            }

            if (targetAtlasReg == null || srcWx.Count < 3) return false;
            float ma, mb, mc, md, mtx, mty, rmsErr;
            if (!FitSimilarity2D(srcWx, srcWy, dstUx, dstUy, out ma, out mb, out mc, out md, out mtx, out mty, out rmsErr))
                return false;

            int regW = Math.Max(1, targetAtlasReg.width);
            int regH = Math.Max(1, targetAtlasReg.height);
            if (rmsErr > 0.45f * Math.Max(regW, regH))
                return false;

            int targetSpan = (int)(canvasSize * targetRatio);
            float uScale = Math.Min((float)targetSpan / regW, (float)targetSpan / regH);
            int rw = Math.Max(16, (int)Math.Round(regW * uScale));
            int rh = Math.Max(16, (int)Math.Round(regH * uScale));
            int ox = (canvasSize - rw) / 2;
            int oy = (canvasSize - rh) / 2;

            float[] fbR = new float[canvasSize * canvasSize];
            float[] fbG = new float[canvasSize * canvasSize];
            float[] fbB = new float[canvasSize * canvasSize];
            float[] fbA = new float[canvasSize * canvasSize];
            var clipper = new SkeletonClipping();

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.Attachment == null) { clipper.ClipEnd(s); continue; }
                var clip = s.Attachment as ClippingAttachment;
                if (clip != null) { clipper.ClipStart(s, clip); continue; }
                if (s.A <= 0.01f) { clipper.ClipEnd(s); continue; }

                AtlasRegion ar = null;
                float attR = 1f, attG = 1f, attB = 1f, attA = 1f;
                int vCount = 0;
                int[] tris = null;
                int triLen = 0;
                float[] uvs = null;

                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    attR = m.R; attG = m.G; attB = m.B; attA = m.A;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    tris = m.Triangles;
                    triLen = tris != null ? tris.Length : 0;
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        attR = r.R; attG = r.G; attB = r.B; attA = r.A;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        tris = QuadTris;
                        triLen = 6;
                        uvs = r.UVs;
                    }
                }

                if (ar == null || ar.page == null || tris == null || triLen < 3 || uvs == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }
                if (string.Equals(ar.name, regionName, StringComparison.OrdinalIgnoreCase))
                {
                    clipper.ClipEnd(s);
                    continue;
                }
                float sbx0, sbx1, sby0, sby1;
                if (TryGetAttachmentBounds(s, ref vbuf, out sbx0, out sbx1, out sby0, out sby1))
                {
                    if (IsLetterboxBar(s, sbx0, sbx1, sby0, sby1))
                    {
                        clipper.ClipEnd(s);
                        continue;
                    }
                    var rm = s.Attachment as MeshAttachment;
                    if (rm != null) rm.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    else if (s.Attachment is RegionAttachment) ((RegionAttachment)s.Attachment).ComputeWorldVertices(s, vbuf, 0, 2);
                }

                var pb = ar.page.rendererObject as PageBitmap;
                if (pb == null || pb.Bgra == null) { clipper.ClipEnd(s); continue; }

                float[] drawVerts = vbuf;
                int[] drawTris = tris;
                int drawTriCount = triLen;
                float[] drawUvs = uvs;
                if (clipper.IsClipping)
                {
                    clipper.ClipTriangles(vbuf, tris, triLen, uvs);
                    drawVerts = clipper.ClippedVertices.Items;
                    drawTris = clipper.ClippedTriangles.Items;
                    drawTriCount = clipper.ClippedTriangles.Count;
                    drawUvs = clipper.ClippedUVs.Items;
                }

                float mulR = Math.Max(0f, Math.Min(1f, skel.R * s.R * attR));
                float mulG = Math.Max(0f, Math.Min(1f, skel.G * s.G * attG));
                float mulB = Math.Max(0f, Math.Min(1f, skel.B * s.B * attB));
                float mulA = Math.Max(0f, Math.Min(1f, skel.A * s.A * attA));
                BlendMode blend = s.Data != null ? s.Data.BlendMode : BlendMode.Normal;

                for (int t = 0; t + 2 < drawTriCount; t += 3)
                {
                    int i0 = drawTris[t] * 2;
                    int i1 = drawTris[t + 1] * 2;
                    int i2 = drawTris[t + 2] * 2;
                    if (i0 + 1 >= drawVerts.Length || i1 + 1 >= drawVerts.Length || i2 + 1 >= drawVerts.Length) continue;

                    float wx0 = drawVerts[i0], wy0 = drawVerts[i0 + 1];
                    float wx1 = drawVerts[i1], wy1 = drawVerts[i1 + 1];
                    float wx2 = drawVerts[i2], wy2 = drawVerts[i2 + 1];

                    float x0 = ox + (ma * wx0 + mb * wy0 + mtx) * uScale;
                    float y0 = oy + (mc * wx0 + md * wy0 + mty) * uScale;
                    float x1 = ox + (ma * wx1 + mb * wy1 + mtx) * uScale;
                    float y1 = oy + (mc * wx1 + md * wy1 + mty) * uScale;
                    float x2 = ox + (ma * wx2 + mb * wy2 + mtx) * uScale;
                    float y2 = oy + (mc * wx2 + md * wy2 + mty) * uScale;

                    if (Math.Max(x0, Math.Max(x1, x2)) < 0 || Math.Min(x0, Math.Min(x1, x2)) >= canvasSize) continue;
                    if (Math.Max(y0, Math.Max(y1, y2)) < 0 || Math.Min(y0, Math.Min(y1, y2)) >= canvasSize) continue;

                    RasterizeTriangle(
                        fbR, fbG, fbB, fbA, null, -1, canvasSize, canvasSize,
                        x0, y0, drawUvs[i0], drawUvs[i0 + 1],
                        x1, y1, drawUvs[i1], drawUvs[i1 + 1],
                        x2, y2, drawUvs[i2], drawUvs[i2 + 1],
                        pb, mulR, mulG, mulB, mulA, blend);
                }
                clipper.ClipEnd(s);
            }
            clipper.ClipEnd();

            SaveFloatBufferPng(fbR, fbG, fbB, fbA, canvasSize, canvasSize, outPngPath);
            return true;
        }

        private static HashSet<string> ParseRegionSet(string csv)
        {
            var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(csv)) return set;
            string[] parts = csv.StartsWith("@lines:")
                ? csv.Substring(7).Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
                : csv.Split(',');
            for (int i = 0; i < parts.Length; i++)
            {
                string t = parts[i].Trim();
                if (!string.IsNullOrEmpty(t)) set.Add(t);
            }
            return set;
        }

        private static float[] ParseFloatCsv(string csv, int expected)
        {
            string[] parts = csv.Split(',');
            if (parts.Length < expected) return null;
            float[] vals = new float[expected];
            for (int i = 0; i < expected; i++)
            {
                float v;
                if (!float.TryParse(parts[i].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out v))
                    return null;
                vals[i] = v;
            }
            return vals;
        }

        private static int RenderBoxInpaint(
            string atlasPath,
            string skelPath,
            string boxStr,
            string regionsStr,
            string outImgPath,
            string outMaskPath,
            string outMetaPath,
            string requestedAnim,
            string modsDir,
            int canvasSize,
            float padRatio,
            bool expandEmpty,
            int previewMaxDim,
            string refRegionsStr = "",
            string outRefPath = null)
        {
            float[] box = ParseFloatCsv(boxStr, 4);
            if (box == null)
            {
                Console.Error.WriteLine("Invalid --box");
                return 2;
            }
            var regionSet = ParseRegionSet(regionsStr);
            if (regionSet.Count == 0)
            {
                Console.Error.WriteLine("Invalid --regions");
                return 2;
            }
            var refRegionSet = string.IsNullOrEmpty(refRegionsStr)
                ? new HashSet<string>(StringComparer.OrdinalIgnoreCase)
                : ParseRegionSet(refRegionsStr);
            bool renderRefLayer = refRegionSet.Count > 0 && !string.IsNullOrEmpty(outRefPath);

            Atlas atlas;
            SkeletonData data;
            Animation anim;
            MemTextureLoader loader;
            var skel = LoadPosedSkeleton(atlasPath, skelPath, requestedAnim, modsDir, out atlas, out data, out anim, out loader);

            float minX, maxX, minY, maxY, prevScale;
            int prevPad, outW, outH;
            ComputePreviewViewport(skel, previewMaxDim, out minX, out maxX, out minY, out maxY, out prevScale, out prevPad, out outW, out outH);

            float bx0 = Math.Min(box[0], box[2]);
            float by0 = Math.Min(box[1], box[3]);
            float bx1 = Math.Max(box[0], box[2]);
            float by1 = Math.Max(box[1], box[3]);

            float wLeft = minX + (bx0 - prevPad) / prevScale;
            float wRight = minX + (bx1 - prevPad) / prevScale;
            float wTop = maxY - (by0 - prevPad) / prevScale;
            float wBottom = maxY - (by1 - prevPad) / prevScale;

            float wCx = 0.5f * (wLeft + wRight);
            float wCy = 0.5f * (wTop + wBottom);
            float boxSpan = Math.Max(20f, Math.Max(wRight - wLeft, wTop - wBottom));
            float cropSpan = boxSpan * (1f + 2f * padRatio);
            float cropMinX = wCx - 0.5f * cropSpan;
            float cropMaxX = wCx + 0.5f * cropSpan;
            float cropMinY = wCy - 0.5f * cropSpan;
            float cropMaxY = wCy + 0.5f * cropSpan;
            float cScale = canvasSize / cropSpan;

            int cbX0 = Math.Max(0, (int)Math.Floor((wLeft - cropMinX) * cScale));
            int cbY0 = Math.Max(0, (int)Math.Floor((cropMaxY - wTop) * cScale));
            int cbX1 = Math.Min(canvasSize - 1, (int)Math.Ceiling((wRight - cropMinX) * cScale));
            int cbY1 = Math.Min(canvasSize - 1, (int)Math.Ceiling((cropMaxY - wBottom) * cScale));

            float[] fbR = new float[canvasSize * canvasSize];
            float[] fbG = new float[canvasSize * canvasSize];
            float[] fbB = new float[canvasSize * canvasSize];
            float[] fbA = new float[canvasSize * canvasSize];
            float[] refR = renderRefLayer ? new float[canvasSize * canvasSize] : null;
            float[] refG = renderRefLayer ? new float[canvasSize * canvasSize] : null;
            float[] refB = renderRefLayer ? new float[canvasSize * canvasSize] : null;
            float[] refA = renderRefLayer ? new float[canvasSize * canvasSize] : null;
            byte[] maskBuf = new byte[canvasSize * canvasSize];
            var affectedPages = new List<string>();
            var pageSeen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            float[] vbuf = new float[4096];
            var order = skel.DrawOrder;
            var clipper = new SkeletonClipping();

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.Attachment == null) { clipper.ClipEnd(s); continue; }
                var clip = s.Attachment as ClippingAttachment;
                if (clip != null) { clipper.ClipStart(s, clip); continue; }
                if (s.A <= 0.01f) { clipper.ClipEnd(s); continue; }

                AtlasRegion ar = null;
                float attR = 1f, attG = 1f, attB = 1f, attA = 1f;
                int vCount = 0;
                int[] tris = null;
                int triLen = 0;
                float[] uvs = null;

                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    attR = m.R; attG = m.G; attB = m.B; attA = m.A;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    tris = m.Triangles;
                    triLen = tris != null ? tris.Length : 0;
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        attR = r.R; attG = r.G; attB = r.B; attA = r.A;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        tris = QuadTris;
                        triLen = 6;
                        uvs = r.UVs;
                    }
                }

                if (ar == null || ar.page == null || tris == null || triLen < 3 || uvs == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }
                float sbx0, sbx1, sby0, sby1;
                if (TryGetAttachmentBounds(s, ref vbuf, out sbx0, out sbx1, out sby0, out sby1))
                {
                    if (IsLetterboxBar(s, sbx0, sbx1, sby0, sby1) || sbx1 < cropMinX || sbx0 > cropMaxX || sby1 < cropMinY || sby0 > cropMaxY)
                    {
                        clipper.ClipEnd(s);
                        continue;
                    }
                    var rm = s.Attachment as MeshAttachment;
                    if (rm != null) rm.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    else if (s.Attachment is RegionAttachment) ((RegionAttachment)s.Attachment).ComputeWorldVertices(s, vbuf, 0, 2);
                }

                var pb = ar.page.rendererObject as PageBitmap;
                if (pb == null || pb.Bgra == null) { clipper.ClipEnd(s); continue; }

                bool isSelected = !string.IsNullOrEmpty(ar.name) && regionSet.Contains(ar.name);
                bool isRefRegion = refR != null && !string.IsNullOrEmpty(ar.name) && refRegionSet.Contains(ar.name);
                if (isSelected && !string.IsNullOrEmpty(pb.Name) && !pageSeen.Contains(pb.Name))
                {
                    pageSeen.Add(pb.Name);
                    affectedPages.Add(pb.Name);
                }

                float[] drawVerts = vbuf;
                int[] drawTris = tris;
                int drawTriCount = triLen;
                float[] drawUvs = uvs;
                if (clipper.IsClipping)
                {
                    clipper.ClipTriangles(vbuf, tris, triLen, uvs);
                    drawVerts = clipper.ClippedVertices.Items;
                    drawTris = clipper.ClippedTriangles.Items;
                    drawTriCount = clipper.ClippedTriangles.Count;
                    drawUvs = clipper.ClippedUVs.Items;
                }

                float mulR = Math.Max(0f, Math.Min(1f, skel.R * s.R * attR));
                float mulG = Math.Max(0f, Math.Min(1f, skel.G * s.G * attG));
                float mulB = Math.Max(0f, Math.Min(1f, skel.B * s.B * attB));
                float mulA = Math.Max(0f, Math.Min(1f, skel.A * s.A * attA));
                BlendMode blend = s.Data != null ? s.Data.BlendMode : BlendMode.Normal;

                for (int t = 0; t + 2 < drawTriCount; t += 3)
                {
                    int i0 = drawTris[t] * 2;
                    int i1 = drawTris[t + 1] * 2;
                    int i2 = drawTris[t + 2] * 2;
                    if (i0 + 1 >= drawVerts.Length || i1 + 1 >= drawVerts.Length || i2 + 1 >= drawVerts.Length) continue;

                    float x0 = (drawVerts[i0] - cropMinX) * cScale;
                    float y0 = (cropMaxY - drawVerts[i0 + 1]) * cScale;
                    float x1 = (drawVerts[i1] - cropMinX) * cScale;
                    float y1 = (cropMaxY - drawVerts[i1 + 1]) * cScale;
                    float x2 = (drawVerts[i2] - cropMinX) * cScale;
                    float y2 = (cropMaxY - drawVerts[i2 + 1]) * cScale;

                    if (Math.Max(x0, Math.Max(x1, x2)) < 0 || Math.Min(x0, Math.Min(x1, x2)) >= canvasSize) continue;
                    if (Math.Max(y0, Math.Max(y1, y2)) < 0 || Math.Min(y0, Math.Min(y1, y2)) >= canvasSize) continue;

                    RasterizeTriangle(
                        fbR, fbG, fbB, fbA, null, -1, canvasSize, canvasSize,
                        x0, y0, drawUvs[i0], drawUvs[i0 + 1],
                        x1, y1, drawUvs[i1], drawUvs[i1 + 1],
                        x2, y2, drawUvs[i2], drawUvs[i2 + 1],
                        pb, mulR, mulG, mulB, mulA, blend,
                        maskBuf, isSelected ? 1 : 2, expandEmpty, cbX0, cbY0, cbX1, cbY1);
                    if (isRefRegion)
                    {
                        RasterizeTriangle(
                            refR, refG, refB, refA, null, -1, canvasSize, canvasSize,
                            x0, y0, drawUvs[i0], drawUvs[i0 + 1],
                            x1, y1, drawUvs[i1], drawUvs[i1 + 1],
                            x2, y2, drawUvs[i2], drawUvs[i2 + 1],
                            pb, mulR, mulG, mulB, mulA, blend,
                            null, 0, false, 0, 0, -1, -1);
                    }
                }
                clipper.ClipEnd(s);
            }
            clipper.ClipEnd();

            int maskCount = 0;
            for (int k = 0; k < maskBuf.Length; k++)
                if (maskBuf[k] > 0) maskCount++;

            if (maskCount == 0)
            {
                Console.WriteLine("BOX_EMPTY_MASK " + outMetaPath);
                return 3;
            }

            SaveFloatBufferPng(fbR, fbG, fbB, fbA, canvasSize, canvasSize, outImgPath);
            SaveGrayMaskPng(maskBuf, canvasSize, canvasSize, outMaskPath);
            if (refR != null)
                SaveFloatBufferPng(refR, refG, refB, refA, canvasSize, canvasSize, outRefPath);

            float cropPx0 = (cropMinX - minX) * prevScale + prevPad;
            float cropPx1 = (cropMaxX - minX) * prevScale + prevPad;
            float cropPy0 = (maxY - cropMaxY) * prevScale + prevPad;
            float cropPy1 = (maxY - cropMinY) * prevScale + prevPad;

            var msb = new StringBuilder(1024);
            msb.Append("{\"atlas_path\":").Append(JsonStr(Path.GetFullPath(atlasPath)))
               .Append(",\"skel_path\":").Append(JsonStr(Path.GetFullPath(skelPath)))
               .Append(",\"anim\":").Append(JsonStr(anim != null ? anim.Name : ""))
               .Append(",\"canvas_size\":").Append(canvasSize)
               .Append(",\"expand_empty\":").Append(expandEmpty ? "true" : "false")
               .Append(",\"mask_pixels\":").Append(maskCount)
               .Append(",\"crop\":[")
               .Append(cropMinX.ToString("0.####", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropMaxX.ToString("0.####", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropMinY.ToString("0.####", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropMaxY.ToString("0.####", CultureInfo.InvariantCulture)).Append(']')
               .Append(",\"crop_preview\":[")
               .Append(cropPx0.ToString("0.##", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropPy0.ToString("0.##", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropPx1.ToString("0.##", CultureInfo.InvariantCulture)).Append(',')
               .Append(cropPy1.ToString("0.##", CultureInfo.InvariantCulture)).Append(']')
               .Append(",\"box_canvas\":[").Append(cbX0).Append(',').Append(cbY0).Append(',').Append(cbX1).Append(',').Append(cbY1).Append(']')
               .Append(",\"regions\":[");
            bool firstR = true;
            foreach (string rn in regionSet)
            {
                if (!firstR) msb.Append(',');
                firstR = false;
                msb.Append(JsonStr(rn));
            }
            msb.Append("],\"ref_regions\":[");
            bool firstRef = true;
            foreach (string rn in refRegionSet)
            {
                if (!firstRef) msb.Append(',');
                firstRef = false;
                msb.Append(JsonStr(rn));
            }
            msb.Append("],\"page_names\":[");
            for (int p = 0; p < affectedPages.Count; p++)
            {
                if (p > 0) msb.Append(',');
                msb.Append(JsonStr(affectedPages[p]));
            }
            msb.Append("]}");
            string tmpM = outMetaPath + ".tmp." + Guid.NewGuid().ToString("N").Substring(0, 8);
            File.WriteAllText(tmpM, msb.ToString(), new UTF8Encoding(false));
            if (File.Exists(outMetaPath)) File.Delete(outMetaPath);
            File.Move(tmpM, outMetaPath);

            Console.WriteLine("BOX_OK " + outImgPath + " mask_pixels=" + maskCount);
            return 0;
        }

        private static int BackprojectBox(
            string atlasPath,
            string skelPath,
            string cropStr,
            string regionsStr,
            string editedPath,
            string maskPath,
            string outDir,
            string baseDir,
            string requestedAnim,
            bool expandEmpty)
        {
            float[] crop = ParseFloatCsv(cropStr, 4);
            if (crop == null || crop[1] <= crop[0] || crop[3] <= crop[2])
            {
                Console.Error.WriteLine("Invalid --crop");
                return 2;
            }
            var regionSet = ParseRegionSet(regionsStr);
            if (regionSet.Count == 0)
            {
                Console.Error.WriteLine("Invalid --regions");
                return 2;
            }
            if (!File.Exists(editedPath) || !File.Exists(maskPath))
            {
                Console.Error.WriteLine("Edited or mask PNG not found");
                return 2;
            }

            PageBitmap editedBmp = MemTextureLoader.LoadPngBytes("edited.png", editedPath);
            PageBitmap maskBmp = MemTextureLoader.LoadPngBytes("mask.png", maskPath);
            int ew = editedBmp.Width, eh = editedBmp.Height;
            int mw = maskBmp.Width, mh = maskBmp.Height;
            if (ew != mw || eh != mh)
            {
                Console.Error.WriteLine("Edited/mask size mismatch");
                return 2;
            }

            Atlas atlas;
            SkeletonData data;
            Animation anim;
            MemTextureLoader loader;
            string effectiveBase = !string.IsNullOrEmpty(baseDir) ? baseDir : outDir;
            var skel = LoadPosedSkeleton(atlasPath, skelPath, requestedAnim, effectiveBase, out atlas, out data, out anim, out loader);

            float cropMinX = crop[0], cropMaxX = crop[1], cropMinY = crop[2], cropMaxY = crop[3];
            float cScale = ew / (cropMaxX - cropMinX);

            var selIdMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            int nextSelId = 0;
            foreach (string rn in regionSet)
            {
                if (!selIdMap.ContainsKey(rn))
                    selIdMap[rn] = nextSelId++;
            }
            float[] ownerAlphas;
            int[] ownerIds = ComputeBoxCanvasOwners(skel, cropMinX, cropMaxX, cropMinY, cropMaxY, ew, eh, selIdMap, expandEmpty, out ownerAlphas);

            var pageBuffers = new Dictionary<string, PageBitmap>(StringComparer.OrdinalIgnoreCase);
            var touchedPages = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            float[] vbuf = new float[4096];
            var order = skel.DrawOrder;
            var clipper = new SkeletonClipping();

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.Attachment == null) { clipper.ClipEnd(s); continue; }
                var clip = s.Attachment as ClippingAttachment;
                if (clip != null) { clipper.ClipStart(s, clip); continue; }
                if (s.A <= 0.01f) { clipper.ClipEnd(s); continue; }

                AtlasRegion ar = null;
                int vCount = 0;
                int[] tris = null;
                int triLen = 0;
                float[] uvs = null;

                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    tris = m.Triangles;
                    triLen = tris != null ? tris.Length : 0;
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        tris = QuadTris;
                        triLen = 6;
                        uvs = r.UVs;
                    }
                }

                if (ar == null || ar.page == null || tris == null || triLen < 3 || uvs == null || string.IsNullOrEmpty(ar.name) || !regionSet.Contains(ar.name))
                {
                    clipper.ClipEnd(s);
                    continue;
                }

                var srcPb = ar.page.rendererObject as PageBitmap;
                if (srcPb == null || srcPb.Bgra == null || string.IsNullOrEmpty(srcPb.Name))
                {
                    clipper.ClipEnd(s);
                    continue;
                }

                PageBitmap outPb;
                if (!pageBuffers.TryGetValue(srcPb.Name, out outPb))
                {
                    outPb = new PageBitmap
                    {
                        Name = srcPb.Name,
                        FullPath = srcPb.FullPath,
                        Width = srcPb.Width,
                        Height = srcPb.Height,
                        Bgra = (byte[])srcPb.Bgra.Clone(),
                    };
                    pageBuffers[srcPb.Name] = outPb;
                }
                touchedPages.Add(srcPb.Name);

                float[] drawVerts = vbuf;
                int[] drawTris = tris;
                int drawTriCount = triLen;
                float[] drawUvs = uvs;
                if (clipper.IsClipping)
                {
                    clipper.ClipTriangles(vbuf, tris, triLen, uvs);
                    drawVerts = clipper.ClippedVertices.Items;
                    drawTris = clipper.ClippedTriangles.Items;
                    drawTriCount = clipper.ClippedTriangles.Count;
                    drawUvs = clipper.ClippedUVs.Items;
                }

                int pw = outPb.Width, ph = outPb.Height;
                byte[] outBgra = outPb.Bgra;
                byte[] edBgra = editedBmp.Bgra;
                byte[] mkBgra = maskBmp.Bgra;
                int myOwnerId = -99;
                selIdMap.TryGetValue(ar.name, out myOwnerId);

                for (int t = 0; t + 2 < drawTriCount; t += 3)
                {
                    int i0 = drawTris[t] * 2;
                    int i1 = drawTris[t + 1] * 2;
                    int i2 = drawTris[t + 2] * 2;
                    if (i0 + 1 >= drawVerts.Length || i1 + 1 >= drawVerts.Length || i2 + 1 >= drawVerts.Length) continue;

                    float ax0 = drawUvs[i0] * (pw - 1);
                    float ay0 = drawUvs[i0 + 1] * (ph - 1);
                    float ax1 = drawUvs[i1] * (pw - 1);
                    float ay1 = drawUvs[i1 + 1] * (ph - 1);
                    float ax2 = drawUvs[i2] * (pw - 1);
                    float ay2 = drawUvs[i2 + 1] * (ph - 1);

                    float area = (ax1 - ax0) * (ay2 - ay0) - (ax2 - ax0) * (ay1 - ay0);
                    if (Math.Abs(area) < 1e-4f) continue;
                    float invArea = 1f / area;

                    float cx0 = (drawVerts[i0] - cropMinX) * cScale;
                    float cy0 = (cropMaxY - drawVerts[i0 + 1]) * cScale;
                    float cx1 = (drawVerts[i1] - cropMinX) * cScale;
                    float cy1 = (cropMaxY - drawVerts[i1 + 1]) * cScale;
                    float cx2 = (drawVerts[i2] - cropMinX) * cScale;
                    float cy2 = (cropMaxY - drawVerts[i2 + 1]) * cScale;

                    int minPx = Math.Max(0, (int)Math.Floor(Math.Min(ax0, Math.Min(ax1, ax2))));
                    int maxPx = Math.Min(pw - 1, (int)Math.Ceiling(Math.Max(ax0, Math.Max(ax1, ax2))));
                    int minPy = Math.Max(0, (int)Math.Floor(Math.Min(ay0, Math.Min(ay1, ay2))));
                    int maxPy = Math.Min(ph - 1, (int)Math.Ceiling(Math.Max(ay0, Math.Max(ay1, ay2))));

                    for (int py = minPy; py <= maxPy; py++)
                    {
                        float pcy = py + 0.5f;
                        int rowOff = py * pw;
                        for (int px = minPx; px <= maxPx; px++)
                        {
                            float pcx = px + 0.5f;
                            float w0 = ((ax1 - pcx) * (ay2 - pcy) - (ax2 - pcx) * (ay1 - pcy)) * invArea;
                            float w1 = ((ax2 - pcx) * (ay0 - pcy) - (ax0 - pcx) * (ay2 - pcy)) * invArea;
                            float w2 = 1f - w0 - w1;
                            if (w0 < -0.015f || w1 < -0.015f || w2 < -0.015f) continue;

                            float cw0 = w0 < 0f ? 0f : w0;
                            float cw1 = w1 < 0f ? 0f : w1;
                            float cw2 = w2 < 0f ? 0f : w2;
                            float wSum = cw0 + cw1 + cw2;
                            if (wSum > 1e-5f) { cw0 /= wSum; cw1 /= wSum; cw2 /= wSum; }

                            float sx = cw0 * cx0 + cw1 * cx1 + cw2 * cx2;
                            float sy = cw0 * cy0 + cw1 * cy1 + cw2 * cy2;
                            if (sx < 0f || sx > ew - 1 || sy < 0f || sy > eh - 1) continue;

                            int opx = Math.Max(0, Math.Min(ew - 1, (int)sx));
                            int opy = Math.Max(0, Math.Min(eh - 1, (int)sy));
                            int ownerIdx = opy * ew + opx;
                            int pixOwner = ownerIds[ownerIdx];
                            if (pixOwner < 0) continue;
                            if (pixOwner != myOwnerId)
                            {
                                bool semiTop = ownerAlphas[ownerIdx] < 0.98f;
                                if (!semiTop && !HasNearbyOwner(ownerIds, ew, eh, opx, opy, myOwnerId, 2))
                                    continue;
                            }

                            float fx = sx - 0.5f;
                            float fy = sy - 0.5f;
                            if (fx < 0f) fx = 0f; else if (fx > ew - 1) fx = ew - 1;
                            if (fy < 0f) fy = 0f; else if (fy > eh - 1) fy = eh - 1;
                            int six0 = (int)fx, siy0 = (int)fy;
                            int six1 = six0 + 1 < ew ? six0 + 1 : six0;
                            int siy1 = siy0 + 1 < eh ? siy0 + 1 : siy0;
                            float stx = fx - six0, sty = fy - siy0;
                            float sk00 = (1f - stx) * (1f - sty);
                            float sk10 = stx * (1f - sty);
                            float sk01 = (1f - stx) * sty;
                            float sk11 = stx * sty;

                            int q00 = (siy0 * mw + six0) * 4;
                            int q10 = (siy0 * mw + six1) * 4;
                            int q01 = (siy1 * mw + six0) * 4;
                            int q11 = (siy1 * mw + six1) * 4;
                            float mAlpha = (mkBgra[q00 + 2] * sk00 + mkBgra[q10 + 2] * sk10 + mkBgra[q01 + 2] * sk01 + mkBgra[q11 + 2] * sk11) / 255f;
                            if (mAlpha <= 0.01f) continue;

                            float ok00 = ownerIds[siy0 * ew + six0] >= 0 ? sk00 : 0f;
                            float ok10 = ownerIds[siy0 * ew + six1] >= 0 ? sk10 : 0f;
                            float ok01 = ownerIds[siy1 * ew + six0] >= 0 ? sk01 : 0f;
                            float ok11 = ownerIds[siy1 * ew + six1] >= 0 ? sk11 : 0f;
                            float okSum = ok00 + ok10 + ok01 + ok11;

                            float eb, eg, er;
                            if (okSum > 1e-4f)
                            {
                                float invOk = 1f / okSum;
                                int e00 = (siy0 * ew + six0) * 4;
                                int e10 = (siy0 * ew + six1) * 4;
                                int e01 = (siy1 * ew + six0) * 4;
                                int e11 = (siy1 * ew + six1) * 4;
                                eb = (edBgra[e00 + 0] * ok00 + edBgra[e10 + 0] * ok10 + edBgra[e01 + 0] * ok01 + edBgra[e11 + 0] * ok11) * invOk;
                                eg = (edBgra[e00 + 1] * ok00 + edBgra[e10 + 1] * ok10 + edBgra[e01 + 1] * ok01 + edBgra[e11 + 1] * ok11) * invOk;
                                er = (edBgra[e00 + 2] * ok00 + edBgra[e10 + 2] * ok10 + edBgra[e01 + 2] * ok01 + edBgra[e11 + 2] * ok11) * invOk;
                            }
                            else
                            {
                                int eo = (opy * ew + opx) * 4;
                                eb = edBgra[eo + 0];
                                eg = edBgra[eo + 1];
                                er = edBgra[eo + 2];
                            }

                            int off = (rowOff + px) * 4;
                            byte oldA = outBgra[off + 3];
                            if (oldA > 0)
                            {
                                float invM = 1f - mAlpha;
                                outBgra[off + 0] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, outBgra[off + 0] * invM + eb * mAlpha)));
                                outBgra[off + 1] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, outBgra[off + 1] * invM + eg * mAlpha)));
                                outBgra[off + 2] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, outBgra[off + 2] * invM + er * mAlpha)));
                            }
                            else if (expandEmpty && mAlpha > 0.2f)
                            {
                                outBgra[off + 0] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, eb)));
                                outBgra[off + 1] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, eg)));
                                outBgra[off + 2] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, er)));
                                outBgra[off + 3] = (byte)Math.Round(Math.Max(0f, Math.Min(255f, mAlpha * 255f)));
                            }
                        }
                    }
                }
                clipper.ClipEnd(s);
            }
            clipper.ClipEnd();

            if (!Directory.Exists(outDir))
                Directory.CreateDirectory(outDir);
            var savedList = new List<string>();
            foreach (string pn in touchedPages)
            {
                PageBitmap outPb;
                if (!pageBuffers.TryGetValue(pn, out outPb)) continue;
                string dest = Path.Combine(outDir, outPb.Name);
                SaveBgraBytesPng(outPb.Bgra, outPb.Width, outPb.Height, dest);
                savedList.Add(outPb.Name);
            }
            Console.WriteLine("BACKPROJECT_OK " + string.Join(",", savedList.ToArray()));
            return 0;
        }

        private static bool HasNearbyOwner(int[] ownerIds, int w, int h, int x, int y, int targetId, int radius)
        {
            int x0 = Math.Max(0, x - radius);
            int x1 = Math.Min(w - 1, x + radius);
            int y0 = Math.Max(0, y - radius);
            int y1 = Math.Min(h - 1, y + radius);
            for (int yy = y0; yy <= y1; yy++)
            {
                int row = yy * w;
                for (int xx = x0; xx <= x1; xx++)
                {
                    if (ownerIds[row + xx] == targetId)
                        return true;
                }
            }
            return false;
        }

        private static int[] ComputeBoxCanvasOwners(
            Skeleton skel,
            float cropMinX,
            float cropMaxX,
            float cropMinY,
            float cropMaxY,
            int outW,
            int outH,
            Dictionary<string, int> selIdMap,
            bool expandEmpty,
            out float[] ownerAlphas)
        {
            int[] ownerIds = new int[outW * outH];
            ownerAlphas = new float[outW * outH];
            for (int k = 0; k < ownerIds.Length; k++) ownerIds[k] = -1;
            float cScale = outW / (cropMaxX - cropMinX);
            float[] vbuf = new float[4096];
            var order = skel.DrawOrder;
            var clipper = new SkeletonClipping();

            for (int i = 0; i < order.Count; i++)
            {
                Slot s = order.Items[i];
                if (s == null || s.Attachment == null) { clipper.ClipEnd(s); continue; }
                var clip = s.Attachment as ClippingAttachment;
                if (clip != null) { clipper.ClipStart(s, clip); continue; }
                if (s.A <= 0.01f) { clipper.ClipEnd(s); continue; }

                AtlasRegion ar = null;
                float attA = 1f;
                int vCount = 0;
                int[] tris = null;
                int triLen = 0;
                float[] uvs = null;

                var m = s.Attachment as MeshAttachment;
                if (m != null && m.A > 0.01f && m.Region != null)
                {
                    ar = m.Region as AtlasRegion;
                    attA = m.A;
                    vCount = m.WorldVerticesLength;
                    if (vbuf.Length < vCount) vbuf = new float[vCount];
                    m.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    tris = m.Triangles;
                    triLen = tris != null ? tris.Length : 0;
                    uvs = m.UVs;
                }
                else
                {
                    var r = s.Attachment as RegionAttachment;
                    if (r != null && r.A > 0.01f && r.Region != null)
                    {
                        ar = r.Region as AtlasRegion;
                        attA = r.A;
                        vCount = 8;
                        r.ComputeWorldVertices(s, vbuf, 0, 2);
                        tris = QuadTris;
                        triLen = 6;
                        uvs = r.UVs;
                    }
                }

                if (ar == null || ar.page == null || tris == null || triLen < 3 || uvs == null)
                {
                    clipper.ClipEnd(s);
                    continue;
                }
                float sbx0, sbx1, sby0, sby1;
                if (TryGetAttachmentBounds(s, ref vbuf, out sbx0, out sbx1, out sby0, out sby1))
                {
                    if (IsLetterboxBar(s, sbx0, sbx1, sby0, sby1) || sbx1 < cropMinX || sbx0 > cropMaxX || sby1 < cropMinY || sby0 > cropMaxY)
                    {
                        clipper.ClipEnd(s);
                        continue;
                    }
                    var rm = s.Attachment as MeshAttachment;
                    if (rm != null) rm.ComputeWorldVertices(s, 0, vCount, vbuf, 0, 2);
                    else if (s.Attachment is RegionAttachment) ((RegionAttachment)s.Attachment).ComputeWorldVertices(s, vbuf, 0, 2);
                }

                var pb = ar.page.rendererObject as PageBitmap;
                if (pb == null || pb.Bgra == null) { clipper.ClipEnd(s); continue; }

                int assignId = -2;
                if (!string.IsNullOrEmpty(ar.name))
                {
                    int mapped;
                    if (selIdMap.TryGetValue(ar.name, out mapped))
                        assignId = mapped;
                }

                float[] drawVerts = vbuf;
                int[] drawTris = tris;
                int drawTriCount = triLen;
                float[] drawUvs = uvs;
                if (clipper.IsClipping)
                {
                    clipper.ClipTriangles(vbuf, tris, triLen, uvs);
                    drawVerts = clipper.ClippedVertices.Items;
                    drawTris = clipper.ClippedTriangles.Items;
                    drawTriCount = clipper.ClippedTriangles.Count;
                    drawUvs = clipper.ClippedUVs.Items;
                }

                float mulA = Math.Max(0f, Math.Min(1f, skel.A * s.A * attA));
                BlendMode blend = s.Data != null ? s.Data.BlendMode : BlendMode.Normal;
                bool isBlendFx = blend == BlendMode.Additive || blend == BlendMode.Multiply;
                int tw = pb.Width, th = pb.Height;
                byte[] tex = pb.Bgra;
                const float inv255 = 1f / 255f;

                for (int t = 0; t + 2 < drawTriCount; t += 3)
                {
                    int i0 = drawTris[t] * 2;
                    int i1 = drawTris[t + 1] * 2;
                    int i2 = drawTris[t + 2] * 2;
                    if (i0 + 1 >= drawVerts.Length || i1 + 1 >= drawVerts.Length || i2 + 1 >= drawVerts.Length) continue;

                    float x0 = (drawVerts[i0] - cropMinX) * cScale;
                    float y0 = (cropMaxY - drawVerts[i0 + 1]) * cScale;
                    float x1 = (drawVerts[i1] - cropMinX) * cScale;
                    float y1 = (cropMaxY - drawVerts[i1 + 1]) * cScale;
                    float x2 = (drawVerts[i2] - cropMinX) * cScale;
                    float y2 = (cropMaxY - drawVerts[i2 + 1]) * cScale;
                    float area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0);
                    if (Math.Abs(area) < 1e-4f) continue;
                    float invArea = 1f / area;

                    int minPx = Math.Max(0, (int)Math.Floor(Math.Min(x0, Math.Min(x1, x2))));
                    int maxPx = Math.Min(outW - 1, (int)Math.Ceiling(Math.Max(x0, Math.Max(x1, x2))));
                    int minPy = Math.Max(0, (int)Math.Floor(Math.Min(y0, Math.Min(y1, y2))));
                    int maxPy = Math.Min(outH - 1, (int)Math.Ceiling(Math.Max(y0, Math.Max(y1, y2))));

                    float u0 = drawUvs[i0], v0 = drawUvs[i0 + 1];
                    float u1 = drawUvs[i1], v1 = drawUvs[i1 + 1];
                    float u2 = drawUvs[i2], v2 = drawUvs[i2 + 1];

                    for (int py = minPy; py <= maxPy; py++)
                    {
                        float cy = py + 0.5f;
                        int rowOff = py * outW;
                        for (int px = minPx; px <= maxPx; px++)
                        {
                            float cx = px + 0.5f;
                            float w0 = ((x1 - cx) * (y2 - cy) - (x2 - cx) * (y1 - cy)) * invArea;
                            float w1 = ((x2 - cx) * (y0 - cy) - (x0 - cx) * (y2 - cy)) * invArea;
                            float w2 = 1f - w0 - w1;
                            if (w0 < -0.002f || w1 < -0.002f || w2 < -0.002f) continue;

                            float u = w0 * u0 + w1 * u1 + w2 * u2;
                            float v = w0 * v0 + w1 * v1 + w2 * v2;
                            float fx = u * (tw - 1);
                            float fy = v * (th - 1);
                            if (fx < 0f) fx = 0f; else if (fx > tw - 1) fx = tw - 1;
                            if (fy < 0f) fy = 0f; else if (fy > th - 1) fy = th - 1;
                            int ix0 = (int)fx, iy0 = (int)fy;
                            int ix1 = ix0 + 1 < tw ? ix0 + 1 : ix0;
                            int iy1 = iy0 + 1 < th ? iy0 + 1 : iy0;
                            float tx = fx - ix0, ty = fy - iy0;
                            float k00 = (1f - tx) * (1f - ty), k10 = tx * (1f - ty), k01 = (1f - tx) * ty, k11 = tx * ty;
                            float sa = (tex[(iy0 * tw + ix0) * 4 + 3] * k00 + tex[(iy0 * tw + ix1) * 4 + 3] * k10
                                      + tex[(iy1 * tw + ix0) * 4 + 3] * k01 + tex[(iy1 * tw + ix1) * 4 + 3] * k11) * inv255 * mulA;

                            int idx = rowOff + px;
                            if (assignId >= 0)
                            {
                                if (sa > 0.03f || (expandEmpty && ownerIds[idx] < 0))
                                {
                                    ownerIds[idx] = assignId;
                                    ownerAlphas[idx] = sa;
                                }
                            }
                            else if (!isBlendFx && sa > 0.12f)
                            {
                                ownerIds[idx] = -2;
                                ownerAlphas[idx] = sa;
                            }
                        }
                    }
                }
                clipper.ClipEnd(s);
            }
            clipper.ClipEnd();
            return ownerIds;
        }

        private static void RasterizeTriangle(
            float[] fbR, float[] fbG, float[] fbB, float[] fbA, int[] hitIds, int regHitId, int outW, int outH,
            float x0, float y0, float u0, float v0,
            float x1, float y1, float u1, float v1,
            float x2, float y2, float u2, float v2,
            PageBitmap pb, float mulR, float mulG, float mulB, float mulA, BlendMode blend)
        {
            RasterizeTriangle(
                fbR, fbG, fbB, fbA, hitIds, regHitId, outW, outH,
                x0, y0, u0, v0, x1, y1, u1, v1, x2, y2, u2, v2,
                pb, mulR, mulG, mulB, mulA, blend,
                null, 0, false, 0, 0, -1, -1);
        }

        private static void RasterizeTriangle(
            float[] fbR, float[] fbG, float[] fbB, float[] fbA, int[] hitIds, int regHitId, int outW, int outH,
            float x0, float y0, float u0, float v0,
            float x1, float y1, float u1, float v1,
            float x2, float y2, float u2, float v2,
            PageBitmap pb, float mulR, float mulG, float mulB, float mulA, BlendMode blend,
            byte[] maskBuf, int maskMode, bool expandEmpty, int bx0, int by0, int bx1, int by1)
        {
            float area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0);
            if (Math.Abs(area) < 1e-4f) return;
            float invArea = 1.0f / area;

            int minPx = Math.Max(0, (int)Math.Floor(Math.Min(x0, Math.Min(x1, x2))));
            int maxPx = Math.Min(outW - 1, (int)Math.Ceiling(Math.Max(x0, Math.Max(x1, x2))));
            int minPy = Math.Max(0, (int)Math.Floor(Math.Min(y0, Math.Min(y1, y2))));
            int maxPy = Math.Min(outH - 1, (int)Math.Ceiling(Math.Max(y0, Math.Max(y1, y2))));

            int tw = pb.Width;
            int th = pb.Height;
            byte[] tex = pb.Bgra;
            const float inv255 = 1.0f / 255.0f;

            for (int py = minPy; py <= maxPy; py++)
            {
                float cy = py + 0.5f;
                int rowOff = py * outW;
                for (int px = minPx; px <= maxPx; px++)
                {
                    float cx = px + 0.5f;
                    float w0 = ((x1 - cx) * (y2 - cy) - (x2 - cx) * (y1 - cy)) * invArea;
                    float w1 = ((x2 - cx) * (y0 - cy) - (x0 - cx) * (y2 - cy)) * invArea;
                    float w2 = 1.0f - w0 - w1;
                    if (w0 < -0.002f || w1 < -0.002f || w2 < -0.002f) continue;

                    float u = w0 * u0 + w1 * u1 + w2 * u2;
                    float v = w0 * v0 + w1 * v1 + w2 * v2;
                    float fx = u * (tw - 1);
                    float fy = v * (th - 1);
                    if (fx < 0f) fx = 0f; else if (fx > tw - 1) fx = tw - 1;
                    if (fy < 0f) fy = 0f; else if (fy > th - 1) fy = th - 1;

                    int ix0 = (int)fx;
                    int iy0 = (int)fy;
                    int ix1 = ix0 + 1 < tw ? ix0 + 1 : ix0;
                    int iy1 = iy0 + 1 < th ? iy0 + 1 : iy0;
                    float tx = fx - ix0;
                    float ty = fy - iy0;

                    int p00 = (iy0 * tw + ix0) * 4;
                    int p10 = (iy0 * tw + ix1) * 4;
                    int p01 = (iy1 * tw + ix0) * 4;
                    int p11 = (iy1 * tw + ix1) * 4;

                    float k00 = (1f - tx) * (1f - ty);
                    float k10 = tx * (1f - ty);
                    float k01 = (1f - tx) * ty;
                    float k11 = tx * ty;

                    float ta = (tex[p00 + 3] * k00 + tex[p10 + 3] * k10 + tex[p01 + 3] * k01 + tex[p11 + 3] * k11) * inv255;
                    float sa = ta * mulA;
                    int idx = rowOff + px;
                    if (maskBuf != null && maskMode == 1 && px >= bx0 && px <= bx1 && py >= by0 && py <= by1)
                    {
                        if (expandEmpty || sa > 0.03f)
                            maskBuf[idx] = 255;
                    }
                    if (sa <= 0.002f) continue;

                    // 对直线 alpha 贴图，按 alpha 加权双线性采样防止黑边渗透
                    float w00 = k00 * (tex[p00 + 3] > 0 ? 1f : 0f);
                    float w10 = k10 * (tex[p10 + 3] > 0 ? 1f : 0f);
                    float w01 = k01 * (tex[p01 + 3] > 0 ? 1f : 0f);
                    float w11 = k11 * (tex[p11 + 3] > 0 ? 1f : 0f);
                    float wSum = w00 + w10 + w01 + w11;
                    float invW = wSum > 1e-4f ? (inv255 / wSum) : inv255;
                    if (wSum <= 1e-4f) { w00 = k00; w10 = k10; w01 = k01; w11 = k11; }

                    float sr = (tex[p00 + 2] * w00 + tex[p10 + 2] * w10 + tex[p01 + 2] * w01 + tex[p11 + 2] * w11) * invW * mulR;
                    float sg = (tex[p00 + 1] * w00 + tex[p10 + 1] * w10 + tex[p01 + 1] * w01 + tex[p11 + 1] * w11) * invW * mulG;
                    float sb = (tex[p00 + 0] * w00 + tex[p10 + 0] * w10 + tex[p01 + 0] * w01 + tex[p11 + 0] * w11) * invW * mulB;

                    if (maskBuf != null && maskMode == 2 && sa > 0.12f && blend != BlendMode.Additive && blend != BlendMode.Multiply)
                        maskBuf[idx] = 0;
                    float da = fbA[idx];
                    float dr = fbR[idx];
                    float dg = fbG[idx];
                    float db = fbB[idx];

                    if (blend == BlendMode.Additive)
                    {
                        float outA = Math.Max(da, Math.Min(1f, da + sa * 0.85f));
                        float rr = Math.Min(1f, dr * da + sr * sa);
                        float gg = Math.Min(1f, dg * da + sg * sa);
                        float bb = Math.Min(1f, db * da + sb * sa);
                        float norm = outA > 1e-4f ? (1f / outA) : 0f;
                        fbR[idx] = Math.Min(1f, rr * norm);
                        fbG[idx] = Math.Min(1f, gg * norm);
                        fbB[idx] = Math.Min(1f, bb * norm);
                        fbA[idx] = outA;
                    }
                    else if (blend == BlendMode.Multiply)
                    {
                        if (da > 0.002f)
                        {
                            float mix = 1f - sa;
                            fbR[idx] = dr * (mix + sr * sa);
                            fbG[idx] = dg * (mix + sg * sa);
                            fbB[idx] = db * (mix + sb * sa);
                        }
                    }
                    else if (blend == BlendMode.Screen)
                    {
                        float outA = sa + da * (1f - sa);
                        if (outA > 1e-4f)
                        {
                            float rr = 1f - (1f - sr * sa) * (1f - dr * da);
                            float gg = 1f - (1f - sg * sa) * (1f - dg * da);
                            float bb = 1f - (1f - sb * sa) * (1f - db * da);
                            float norm = 1f / outA;
                            fbR[idx] = Math.Min(1f, rr * norm);
                            fbG[idx] = Math.Min(1f, gg * norm);
                            fbB[idx] = Math.Min(1f, bb * norm);
                            fbA[idx] = outA;
                        }
                    }
                    else
                    {
                        float invSa = 1f - sa;
                        float outA = sa + da * invSa;
                        if (outA > 1e-4f)
                        {
                            float norm = 1f / outA;
                            fbR[idx] = (sr * sa + dr * da * invSa) * norm;
                            fbG[idx] = (sg * sa + dg * da * invSa) * norm;
                            fbB[idx] = (sb * sa + db * da * invSa) * norm;
                            fbA[idx] = outA;
                        }
                    }
                    if (hitIds != null && regHitId >= 0)
                    {
                        if ((blend != BlendMode.Additive && blend != BlendMode.Multiply && sa >= 0.08f)
                            || (hitIds[idx] < 0 && sa >= 0.05f))
                        {
                            hitIds[idx] = regHitId;
                        }
                    }
                }
            }
        }

        private static void SaveBgraBytesPng(byte[] outBytes, int w, int h, string outPath)
        {
            string dir = Path.GetDirectoryName(outPath);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);
            string tmp = outPath + ".tmp." + Guid.NewGuid().ToString("N").Substring(0, 8) + ".png";

            using (var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb))
            {
                var rect = new Rectangle(0, 0, w, h);
                BitmapData bd = bmp.LockBits(rect, ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
                try
                {
                    if (bd.Stride == w * 4)
                    {
                        Marshal.Copy(outBytes, 0, bd.Scan0, outBytes.Length);
                    }
                    else
                    {
                        for (int y = 0; y < h; y++)
                            Marshal.Copy(outBytes, y * w * 4, IntPtr.Add(bd.Scan0, y * bd.Stride), w * 4);
                    }
                }
                finally
                {
                    bmp.UnlockBits(bd);
                }
                bmp.Save(tmp, ImageFormat.Png);
            }

            if (File.Exists(outPath)) File.Delete(outPath);
            File.Move(tmp, outPath);
        }

        private static void SaveGrayMaskPng(byte[] maskBuf, int w, int h, string outPath)
        {
            byte[] outBytes = new byte[w * h * 4];
            for (int i = 0; i < w * h; i++)
            {
                byte m = maskBuf[i];
                int bi = i * 4;
                outBytes[bi + 0] = m;
                outBytes[bi + 1] = m;
                outBytes[bi + 2] = m;
                outBytes[bi + 3] = 255;
            }
            SaveBgraBytesPng(outBytes, w, h, outPath);
        }

        private static void SaveFloatBufferPng(float[] fbR, float[] fbG, float[] fbB, float[] fbA, int w, int h, string outPath)
        {
            byte[] outBytes = new byte[w * h * 4];
            for (int i = 0; i < w * h; i++)
            {
                int a = (int)Math.Round(Math.Max(0f, Math.Min(1f, fbA[i])) * 255f);
                int bi = i * 4;
                if (a == 0)
                {
                    outBytes[bi] = 0; outBytes[bi + 1] = 0; outBytes[bi + 2] = 0; outBytes[bi + 3] = 0;
                }
                else
                {
                    outBytes[bi + 0] = (byte)Math.Round(Math.Max(0f, Math.Min(1f, fbB[i])) * 255f);
                    outBytes[bi + 1] = (byte)Math.Round(Math.Max(0f, Math.Min(1f, fbG[i])) * 255f);
                    outBytes[bi + 2] = (byte)Math.Round(Math.Max(0f, Math.Min(1f, fbR[i])) * 255f);
                    outBytes[bi + 3] = (byte)a;
                }
            }
            SaveBgraBytesPng(outBytes, w, h, outPath);
        }

        private static string JsonStr(string s)
        {
            if (s == null) return "\"\"";
            var sb = new StringBuilder(s.Length + 4);
            sb.Append('"');
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\' || c == '"') { sb.Append('\\').Append(c); }
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\t') sb.Append("\\t");
                else if (c < 32) sb.Append("\\u").Append(((int)c).ToString("x4"));
                else sb.Append(c);
            }
            sb.Append('"');
            return sb.ToString();
        }
    }
}
