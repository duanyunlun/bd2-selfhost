using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using Microsoft.Win32;

namespace BD2Launcher
{
    internal sealed class OfficialUpdateResult
    {
        public bool Checked;
        public string Error = "";
        public string LocalClientVersion = "";
        public string LocalBundleVersion = "";
        public string LocalGameDataVersion = "";
        public string RemoteClientVersion = "";
        public string RemoteBundleVersion = "";
        public string RemoteGameDataVersion = "";
        public string DownloadUrl = "https://www.browndust2.com/";
        public int MaintenanceType;
        public int ConnectType;
        public string LocalDllHash8 = "";
        public string ManifestOfficialHash8 = "";
        public string ManifestPatchedHash8 = "";
        public bool HasClientUpdate;
        public bool HasBundleUpdate;
        public bool HasGameDataUpdate;
        public bool HasHotfixUpdate
        {
            get { return HasBundleUpdate || HasGameDataUpdate; }
        }
        public bool LocalDllDiffersFromManifest;
    }

    internal static partial class Backend
    {
        private static void WriteVarint(MemoryStream ms, ulong value)
        {
            ulong v = value;
            while (true)
            {
                byte b = (byte)(v & 0x7FUL);
                v >>= 7;
                if (v != 0)
                {
                    ms.WriteByte((byte)(b | 0x80));
                }
                else
                {
                    ms.WriteByte(b);
                    break;
                }
            }
        }

        private static void WritePbVarintField(MemoryStream ms, int fieldNo, ulong value)
        {
            if (value == 0) return;
            WriteVarint(ms, (ulong)((fieldNo << 3) | 0));
            WriteVarint(ms, value);
        }

        private static void WritePbStringField(MemoryStream ms, int fieldNo, string value)
        {
            if (string.IsNullOrEmpty(value)) return;
            byte[] utf8 = Encoding.UTF8.GetBytes(value);
            WriteVarint(ms, (ulong)((fieldNo << 3) | 2));
            WriteVarint(ms, (ulong)utf8.Length);
            ms.Write(utf8, 0, utf8.Length);
        }

        private static bool TryReadVarint(byte[] data, ref int pos, int end, out ulong value)
        {
            value = 0;
            int shift = 0;
            while (pos < end && shift < 70)
            {
                byte b = data[pos++];
                value |= ((ulong)(b & 0x7F)) << shift;
                if ((b & 0x80) == 0) return true;
                shift += 7;
            }
            return false;
        }

        private static void SkipPbField(byte[] data, ref int pos, int end, int wireType)
        {
            if (wireType == 0)
            {
                ulong dummy;
                TryReadVarint(data, ref pos, end, out dummy);
            }
            else if (wireType == 1)
            {
                pos = Math.Min(end, pos + 8);
            }
            else if (wireType == 2)
            {
                ulong len;
                if (TryReadVarint(data, ref pos, end, out len))
                {
                    long next = (long)pos + (long)len;
                    pos = next >= end ? end : (int)next;
                }
                else
                {
                    pos = end;
                }
            }
            else if (wireType == 5)
            {
                pos = Math.Min(end, pos + 4);
            }
            else
            {
                pos = end;
            }
        }

        private static void ParseMaintenanceInfoSub(byte[] data, int start, int end, OfficialUpdateResult res)
        {
            int pos = start;
            while (pos < end)
            {
                ulong tag;
                if (!TryReadVarint(data, ref pos, end, out tag)) break;
                int fieldNo = (int)(tag >> 3);
                int wireType = (int)(tag & 7);
                if (wireType == 0)
                {
                    ulong val;
                    if (!TryReadVarint(data, ref pos, end, out val)) break;
                    if (fieldNo == 5) res.MaintenanceType = (int)val;
                }
                else if (wireType == 2)
                {
                    ulong len;
                    if (!TryReadVarint(data, ref pos, end, out len)) break;
                    if (pos + (int)len > end) break;
                    int sStart = pos;
                    int sLen = (int)len;
                    pos += sLen;
                    if (fieldNo == 2) res.RemoteClientVersion = Encoding.UTF8.GetString(data, sStart, sLen);
                    else if (fieldNo == 3) res.RemoteBundleVersion = Encoding.UTF8.GetString(data, sStart, sLen);
                    else if (fieldNo == 11)
                    {
                        string dl = Encoding.UTF8.GetString(data, sStart, sLen);
                        if (!string.IsNullOrEmpty(dl)) res.DownloadUrl = dl;
                    }
                }
                else
                {
                    SkipPbField(data, ref pos, end, wireType);
                }
            }
        }

        private static void ParseMaintenanceInfoResponse(byte[] data, OfficialUpdateResult res)
        {
            int pos = 0;
            int end = data.Length;
            while (pos < end)
            {
                ulong tag;
                if (!TryReadVarint(data, ref pos, end, out tag)) break;
                int fieldNo = (int)(tag >> 3);
                int wireType = (int)(tag & 7);
                if (fieldNo == 1 && wireType == 2)
                {
                    ulong len;
                    if (!TryReadVarint(data, ref pos, end, out len)) break;
                    int subEnd = Math.Min(end, pos + (int)len);
                    ParseMaintenanceInfoSub(data, pos, subEnd, res);
                    pos = subEnd;
                }
                else if (fieldNo == 3 && wireType == 0)
                {
                    ulong val;
                    if (!TryReadVarint(data, ref pos, end, out val)) break;
                    res.ConnectType = (int)val;
                }
                else
                {
                    SkipPbField(data, ref pos, end, wireType);
                }
            }
        }

        private static string ParseServerInfoResponseGameDataVer(byte[] data)
        {
            int pos = 0;
            int end = data.Length;
            while (pos < end)
            {
                ulong tag;
                if (!TryReadVarint(data, ref pos, end, out tag)) break;
                int fieldNo = (int)(tag >> 3);
                int wireType = (int)(tag & 7);
                if (fieldNo == 1 && wireType == 2)
                {
                    ulong len;
                    if (!TryReadVarint(data, ref pos, end, out len)) break;
                    int subPos = pos;
                    int subEnd = Math.Min(end, pos + (int)len);
                    while (subPos < subEnd)
                    {
                        ulong sTag;
                        if (!TryReadVarint(data, ref subPos, subEnd, out sTag)) break;
                        int sField = (int)(sTag >> 3);
                        int sWire = (int)(sTag & 7);
                        if (sField == 9 && sWire == 2)
                        {
                            ulong sLen;
                            if (!TryReadVarint(data, ref subPos, subEnd, out sLen)) break;
                            if (subPos + (int)sLen <= subEnd)
                            {
                                return Encoding.UTF8.GetString(data, subPos, (int)sLen);
                            }
                            break;
                        }
                        SkipPbField(data, ref subPos, subEnd, sWire);
                    }
                    pos = subEnd;
                }
                else
                {
                    SkipPbField(data, ref pos, end, wireType);
                }
            }
            return "";
        }

        private static byte[] PutOfficialPlainPacket(string url, byte[] protoPayload, int timeoutMs)
        {
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            string b64 = Convert.ToBase64String(protoPayload);
            byte[] body = Encoding.ASCII.GetBytes(b64);

            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
            req.Method = "PUT";
            req.ContentType = "application/octet-stream";
            req.ContentLength = body.Length;
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            req.UserAgent = "BD2SelfHost-OfficialCheck";
            using (Stream rs = req.GetRequestStream())
            {
                rs.Write(body, 0, body.Length);
            }
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (Stream st = resp.GetResponseStream())
            using (StreamReader sr = new StreamReader(st, Encoding.UTF8))
            {
                string json = sr.ReadToEnd();
                Dictionary<string, object> d = JsonSer.DeserializeObject(json) as Dictionary<string, object>;
                if (d == null) throw new InvalidDataException("Invalid JSON envelope from " + url);
                string dataB64 = d.ContainsKey("data") && d["data"] != null ? Convert.ToString(d["data"]) : "";
                if (string.IsNullOrEmpty(dataB64)) throw new InvalidDataException("Empty data field from " + url);
                return Convert.FromBase64String(dataB64);
            }
        }

        private static void ReadLocalServerAndManifestVersions(string rootDir, string gameDir, OfficialUpdateResult res)
        {
            try
            {
                string srvPath = Path.Combine(rootDir, "server", "config", "server.json");
                if (File.Exists(srvPath))
                {
                    string raw = File.ReadAllText(srvPath, Encoding.UTF8);
                    Dictionary<string, object> d = JsonSer.DeserializeObject(raw) as Dictionary<string, object>;
                    if (d != null)
                    {
                        Dictionary<string, object> market = d.ContainsKey("market") ? d["market"] as Dictionary<string, object> : null;
                        if (market != null && market.ContainsKey("client_version") && market["client_version"] != null)
                        {
                            res.LocalClientVersion = Convert.ToString(market["client_version"]).Trim();
                        }
                        Dictionary<string, object> cdn = d.ContainsKey("cdn") ? d["cdn"] as Dictionary<string, object> : null;
                        if (cdn != null)
                        {
                            if (cdn.ContainsKey("version") && cdn["version"] != null)
                                res.LocalBundleVersion = Convert.ToString(cdn["version"]).Trim();
                            if (cdn.ContainsKey("gamedata_version") && cdn["gamedata_version"] != null)
                                res.LocalGameDataVersion = Convert.ToString(cdn["gamedata_version"]).Trim();
                        }
                    }
                }
            }
            catch { }

            try
            {
                string mfPath = Path.Combine(rootDir, "client", "manifest.json");
                if (File.Exists(mfPath))
                {
                    string raw = File.ReadAllText(mfPath, Encoding.UTF8);
                    Dictionary<string, object> d = JsonSer.DeserializeObject(raw) as Dictionary<string, object>;
                    if (d != null)
                    {
                        if (d.ContainsKey("client_version") && d["client_version"] != null)
                        {
                            string mfVer = Convert.ToString(d["client_version"]).Trim();
                            if (!string.IsNullOrEmpty(mfVer) && (string.IsNullOrEmpty(res.LocalClientVersion) || CompareSemVer(mfVer, res.LocalClientVersion) > 0))
                            {
                                res.LocalClientVersion = mfVer;
                            }
                        }
                        if (d.ContainsKey("current_patched") && d["current_patched"] != null)
                        {
                            res.ManifestPatchedHash8 = Convert.ToString(d["current_patched"]).Trim().ToUpperInvariant();
                        }
                        if (d.ContainsKey("files") && d["files"] is IList)
                        {
                            IList files = (IList)d["files"];
                            if (files.Count > 0 && files[0] is Dictionary<string, object>)
                            {
                                Dictionary<string, object> f0 = (Dictionary<string, object>)files[0];
                                if (f0.ContainsKey("sha256") && f0["sha256"] != null)
                                {
                                    string sha = Convert.ToString(f0["sha256"]).Trim().ToUpperInvariant();
                                    res.ManifestOfficialHash8 = sha.Length >= 8 ? sha.Substring(0, 8) : sha;
                                }
                            }
                        }
                    }
                }
            }
            catch { }

            try
            {
                if (!string.IsNullOrEmpty(gameDir))
                {
                    string dllPath = Path.Combine(gameDir, @"BrownDust II_Data\Managed\Assembly-CSharp.dll");
                    if (File.Exists(dllPath))
                    {
                        string sha = ComputeFileSha256(dllPath).ToUpperInvariant();
                        res.LocalDllHash8 = sha.Length >= 8 ? sha.Substring(0, 8) : sha;
                        if (!string.IsNullOrEmpty(res.ManifestOfficialHash8))
                        {
                            bool matchesOfficial = string.Equals(res.LocalDllHash8, res.ManifestOfficialHash8, StringComparison.OrdinalIgnoreCase);
                            bool matchesPatched = !string.IsNullOrEmpty(res.ManifestPatchedHash8)
                                && string.Equals(res.LocalDllHash8, res.ManifestPatchedHash8, StringComparison.OrdinalIgnoreCase);
                            res.LocalDllDiffersFromManifest = !(matchesOfficial || matchesPatched);
                        }
                    }
                }
            }
            catch { }
        }

        public static OfficialUpdateResult CheckOfficialUpdateInfo(string rootDir, string gameDir)
        {
            OfficialUpdateResult res = new OfficialUpdateResult();
            ReadLocalServerAndManifestVersions(rootDir, gameDir, res);

            string baseUrl = Environment.GetEnvironmentVariable("BD2_OFFICIAL_CHECK_URL");
            if (string.IsNullOrEmpty(baseUrl))
            {
                baseUrl = "https://mt.bd2.pmang.cloud";
            }
            baseUrl = baseUrl.TrimEnd('/');

            string probeVer = string.IsNullOrEmpty(res.LocalClientVersion) ? "2.41.13" : res.LocalClientVersion;
            try
            {
                byte[] maintReq;
                using (MemoryStream ms = new MemoryStream())
                {
                    WritePbVarintField(ms, 1, 1);
                    WritePbVarintField(ms, 2, 12);
                    WritePbStringField(ms, 3, probeVer);
                    WritePbVarintField(ms, 6, 5);
                    maintReq = ms.ToArray();
                }
                byte[] maintResp = PutOfficialPlainPacket(baseUrl + "/MaintenanceInfo", maintReq, 4500);
                ParseMaintenanceInfoResponse(maintResp, res);
                res.Checked = !string.IsNullOrEmpty(res.RemoteClientVersion);
            }
            catch (Exception ex)
            {
                res.Error = ex.Message;
                return res;
            }

            try
            {
                byte[] srvReq;
                using (MemoryStream ms = new MemoryStream())
                {
                    WritePbVarintField(ms, 1, 1);
                    srvReq = ms.ToArray();
                }
                byte[] srvResp = PutOfficialPlainPacket(baseUrl + "/ServerInfo", srvReq, 4500);
                res.RemoteGameDataVersion = ParseServerInfoResponseGameDataVer(srvResp);
            }
            catch
            {
                // ServerInfo failure should not block client/bundle version comparison.
            }

            if (!string.IsNullOrEmpty(res.RemoteClientVersion) && !string.IsNullOrEmpty(res.LocalClientVersion))
            {
                res.HasClientUpdate = CompareSemVer(res.RemoteClientVersion, res.LocalClientVersion) > 0;
            }
            if (!string.IsNullOrEmpty(res.RemoteBundleVersion) && !string.IsNullOrEmpty(res.LocalBundleVersion))
            {
                res.HasBundleUpdate = string.Compare(res.RemoteBundleVersion, res.LocalBundleVersion, StringComparison.Ordinal) > 0;
            }
            if (!string.IsNullOrEmpty(res.RemoteGameDataVersion) && !string.IsNullOrEmpty(res.LocalGameDataVersion))
            {
                res.HasGameDataUpdate = string.Compare(res.RemoteGameDataVersion, res.LocalGameDataVersion, StringComparison.Ordinal) > 0;
            }
            return res;
        }

        public static bool LaunchOfficialStarter()
        {
            try
            {
                using (RegistryKey k = Registry.ClassesRoot.OpenSubKey("browndust2"))
                {
                    if (k == null) return false;
                }
                Process.Start(new ProcessStartInfo("browndust2:games/10000002?usn=0") { UseShellExecute = true });
                return true;
            }
            catch
            {
                return false;
            }
        }
    }
}
