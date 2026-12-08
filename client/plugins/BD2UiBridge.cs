using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using BepInEx;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.SceneManagement;
using UnityEngine.UI;

namespace BD2UiBridge
{
    /// <summary>
    /// Private-mode-only UI inspection and automation HTTP bridge (127.0.0.1:18923).
    /// Self-disables when client\profiles\mode.txt is "official".
    /// </summary>
    [BepInPlugin(PluginGuid, "BD2 UI Bridge", PluginVersion)]
    public class UiBridgePlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "com.bd2.uibridge";
        public const string PluginVersion = "1.0.0";
        public const int DefaultPort = 18923;

        private sealed class ErrorEntry
        {
            public long Seq;
            public string Ts;
            public string Type;
            public string Message;
            public string Stack;
        }

        private sealed class WorkItem
        {
            public string Method;
            public string Path;
            public Dictionary<string, string> Query;
            public string Body;
            public ManualResetEvent Done;
            public int StatusCode;
            public string ContentType;
            public byte[] ResponseBytes;
        }

        private sealed class UiNode
        {
            public int Id;
            public string TypeName;
            public string Name;
            public string Path;
            public string Text;
            public int SortingOrder;
            public string CanvasName;
            public float X;
            public float Y;
            public float W;
            public float H;
            public float Cx;
            public float Cy;
            public bool Visible;
            public bool Interactable;
        }

        private sealed class TextNode
        {
            public string Text;
            public string Path;
            public int SortingOrder;
            public float X;
            public float Y;
            public float W;
            public float H;
        }

        private readonly object _errLock = new object();
        private readonly List<ErrorEntry> _errors = new List<ErrorEntry>();
        private long _errSeq;
        private const int MaxErrors = 500;

        private readonly object _queueLock = new object();
        private readonly Queue<WorkItem> _queue = new Queue<WorkItem>();

        private TcpListener _listener;
        private Thread _acceptThread;
        private volatile bool _running;
        private int _port = DefaultPort;
        private string _mode = "unknown";

        private static readonly Regex RichTextRegex = new Regex("<[^>]+>", RegexOptions.Compiled);
        private static readonly string[] BackPatterns = new string[]
        {
            "关闭", "返回", "取消", "退出",
            "Close", "Back", "Cancel", "Exit", "Return"
        };

        private void Awake()
        {
            try
            {
                _mode = ReadMode();
                if (string.Equals(_mode, "official", StringComparison.OrdinalIgnoreCase))
                {
                    Logger.LogInfo("[UiBridge] mode=official，按安全规则跳过启动。");
                    return;
                }

                string portEnv = Environment.GetEnvironmentVariable("BD2_UI_BRIDGE_PORT");
                int parsedPort;
                if (!string.IsNullOrEmpty(portEnv) && int.TryParse(portEnv, out parsedPort) && parsedPort > 0 && parsedPort < 65536)
                {
                    _port = parsedPort;
                }

                Application.runInBackground = true;
                Application.logMessageReceived += OnUnityLog;
                StartServer();
                Logger.LogInfo("[UiBridge] 已启动 127.0.0.1:" + _port + " (mode=" + _mode + ")");
            }
            catch (Exception ex)
            {
                Logger.LogError("[UiBridge] Awake 失败: " + ex);
            }
        }

        private void OnDestroy()
        {
            try
            {
                Application.logMessageReceived -= OnUnityLog;
            }
            catch { }

            _running = false;
            try
            {
                if (_listener != null) _listener.Stop();
            }
            catch { }
        }

        private void Update()
        {
            if (!_running) return;

            for (int i = 0; i < 16; i++)
            {
                WorkItem item = null;
                lock (_queueLock)
                {
                    if (_queue.Count > 0) item = _queue.Dequeue();
                }
                if (item == null) break;

                try
                {
                    if (string.Equals(item.Path, "/screenshot", StringComparison.OrdinalIgnoreCase))
                    {
                        StartCoroutine(HandleScreenshotCoroutine(item));
                    }
                    else if (string.Equals(item.Path, "/drag", StringComparison.OrdinalIgnoreCase))
                    {
                        StartCoroutine(HandleDragCoroutine(item));
                    }
                    else
                    {
                        DispatchSync(item);
                        item.Done.Set();
                    }
                }
                catch (Exception ex)
                {
                    SetJson(item, 500, "{\"ok\":false,\"error\":\"" + JsonEsc(ex.ToString()) + "\"}");
                    item.Done.Set();
                }
            }
        }

        private static string ReadMode()
        {
            try
            {
                string p = Environment.GetEnvironmentVariable("BD2_MODE_FILE");
                if (string.IsNullOrEmpty(p)) p = @"D:\BD2SelfHost\client\profiles\mode.txt";
                if (File.Exists(p))
                {
                    string s = File.ReadAllText(p, Encoding.UTF8).Trim();
                    if (!string.IsNullOrEmpty(s)) return s;
                }
            }
            catch { }
            return "unknown";
        }

        private void OnUnityLog(string condition, string stackTrace, LogType type)
        {
            if (type != LogType.Error && type != LogType.Exception && type != LogType.Assert) return;
            lock (_errLock)
            {
                _errSeq++;
                ErrorEntry e = new ErrorEntry();
                e.Seq = _errSeq;
                e.Ts = DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss.fff", CultureInfo.InvariantCulture);
                e.Type = type.ToString();
                e.Message = condition ?? "";
                e.Stack = stackTrace ?? "";
                _errors.Add(e);
                if (_errors.Count > MaxErrors)
                {
                    _errors.RemoveAt(0);
                }
            }
        }

        private void StartServer()
        {
            _listener = new TcpListener(IPAddress.Loopback, _port);
            _listener.Start();
            _running = true;
            _acceptThread = new Thread(AcceptLoop);
            _acceptThread.IsBackground = true;
            _acceptThread.Name = "BD2UiBridge-Accept";
            _acceptThread.Start();
        }

        private void AcceptLoop()
        {
            while (_running)
            {
                try
                {
                    TcpClient client = _listener.AcceptTcpClient();
                    ThreadPool.QueueUserWorkItem(HandleClient, client);
                }
                catch (SocketException)
                {
                    if (!_running) break;
                }
                catch (ObjectDisposedException)
                {
                    break;
                }
                catch (Exception ex)
                {
                    Logger.LogWarning("[UiBridge] Accept 异常: " + ex.Message);
                }
            }
        }

        private void HandleClient(object state)
        {
            TcpClient client = (TcpClient)state;
            try
            {
                client.ReceiveTimeout = 5000;
                client.SendTimeout = 8000;
                using (client)
                using (NetworkStream stream = client.GetStream())
                {
                    WorkItem item = ReadHttpRequest(stream);
                    if (item == null) return;

                    item.Done = new ManualResetEvent(false);
                    item.StatusCode = 500;
                    item.ContentType = "application/json; charset=utf-8";

                    lock (_queueLock)
                    {
                        _queue.Enqueue(item);
                    }

                    if (!item.Done.WaitOne(8000))
                    {
                        SetJson(item, 504, "{\"ok\":false,\"error\":\"main thread timeout\"}");
                    }

                    WriteHttpResponse(stream, item.StatusCode, item.ContentType, item.ResponseBytes ?? new byte[0]);
                }
            }
            catch { }
        }

        private static WorkItem ReadHttpRequest(NetworkStream stream)
        {
            MemoryStream headerBuf = new MemoryStream();
            byte[] one = new byte[1];
            int matchState = 0;
            while (headerBuf.Length < 65536)
            {
                int r = stream.Read(one, 0, 1);
                if (r <= 0) return null;
                byte b = one[0];
                headerBuf.WriteByte(b);
                if (matchState == 0 && b == '\r') matchState = 1;
                else if (matchState == 1 && b == '\n') matchState = 2;
                else if (matchState == 2 && b == '\r') matchState = 3;
                else if (matchState == 3 && b == '\n') break;
                else matchState = (b == '\r') ? 1 : 0;
            }

            string headerText = Encoding.ASCII.GetString(headerBuf.ToArray());
            string[] lines = headerText.Split(new string[] { "\r\n" }, StringSplitOptions.None);
            if (lines.Length == 0) return null;

            string[] reqParts = lines[0].Split(' ');
            if (reqParts.Length < 2) return null;

            string method = reqParts[0].ToUpperInvariant();
            string rawTarget = reqParts[1];
            int qIdx = rawTarget.IndexOf('?');
            string path = qIdx >= 0 ? rawTarget.Substring(0, qIdx) : rawTarget;
            string qs = qIdx >= 0 ? rawTarget.Substring(qIdx + 1) : "";

            int contentLength = 0;
            for (int i = 1; i < lines.Length; i++)
            {
                int colon = lines[i].IndexOf(':');
                if (colon <= 0) continue;
                string k = lines[i].Substring(0, colon).Trim();
                string v = lines[i].Substring(colon + 1).Trim();
                if (string.Equals(k, "Content-Length", StringComparison.OrdinalIgnoreCase))
                {
                    int.TryParse(v, out contentLength);
                }
            }

            string body = "";
            if (contentLength > 0 && contentLength <= 2 * 1024 * 1024)
            {
                byte[] bodyBytes = new byte[contentLength];
                int offset = 0;
                while (offset < contentLength)
                {
                    int r = stream.Read(bodyBytes, offset, contentLength - offset);
                    if (r <= 0) break;
                    offset += r;
                }
                body = Encoding.UTF8.GetString(bodyBytes, 0, offset);
            }

            WorkItem item = new WorkItem();
            item.Method = method;
            item.Path = path;
            item.Query = ParseQuery(qs);
            item.Body = body;
            return item;
        }

        private static void WriteHttpResponse(NetworkStream stream, int statusCode, string contentType, byte[] body)
        {
            string reason = "OK";
            if (statusCode == 400) reason = "Bad Request";
            else if (statusCode == 404) reason = "Not Found";
            else if (statusCode == 500) reason = "Internal Server Error";
            else if (statusCode == 504) reason = "Gateway Timeout";

            StringBuilder sb = new StringBuilder();
            sb.Append("HTTP/1.1 ").Append(statusCode).Append(' ').Append(reason).Append("\r\n");
            sb.Append("Content-Type: ").Append(contentType).Append("\r\n");
            sb.Append("Content-Length: ").Append(body.Length).Append("\r\n");
            sb.Append("Connection: close\r\n\r\n");

            byte[] head = Encoding.ASCII.GetBytes(sb.ToString());
            stream.Write(head, 0, head.Length);
            if (body.Length > 0) stream.Write(body, 0, body.Length);
            stream.Flush();
        }

        private static Dictionary<string, string> ParseQuery(string qs)
        {
            Dictionary<string, string> dict = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(qs)) return dict;
            string[] pairs = qs.Split('&');
            for (int i = 0; i < pairs.Length; i++)
            {
                if (string.IsNullOrEmpty(pairs[i])) continue;
                int eq = pairs[i].IndexOf('=');
                if (eq < 0)
                {
                    dict[UrlDecode(pairs[i])] = "";
                }
                else
                {
                    string k = UrlDecode(pairs[i].Substring(0, eq));
                    string v = UrlDecode(pairs[i].Substring(eq + 1));
                    dict[k] = v;
                }
            }
            return dict;
        }

        private static string UrlDecode(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return Uri.UnescapeDataString(s.Replace('+', ' '));
        }

        private static string GetQuery(Dictionary<string, string> q, string key, string defVal)
        {
            string val;
            if (q != null && q.TryGetValue(key, out val)) return val;
            return defVal;
        }

        private static int GetQueryInt(Dictionary<string, string> q, string key, int defVal)
        {
            string s = GetQuery(q, key, null);
            int v;
            if (!string.IsNullOrEmpty(s) && int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out v)) return v;
            return defVal;
        }

        private static float GetQueryFloat(Dictionary<string, string> q, string key, float defVal)
        {
            string s = GetQuery(q, key, null);
            float v;
            if (!string.IsNullOrEmpty(s) && float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return v;
            return defVal;
        }

        private void DispatchSync(WorkItem item)
        {
            string path = item.Path ?? "/";
            if (string.Equals(path, "/health", StringComparison.OrdinalIgnoreCase))
            {
                HandleHealth(item);
            }
            else if (string.Equals(path, "/errors", StringComparison.OrdinalIgnoreCase))
            {
                HandleErrors(item);
            }
            else if (string.Equals(path, "/scenes", StringComparison.OrdinalIgnoreCase))
            {
                HandleScenes(item);
            }
            else if (string.Equals(path, "/ui", StringComparison.OrdinalIgnoreCase))
            {
                HandleUi(item);
            }
            else if (string.Equals(path, "/texts", StringComparison.OrdinalIgnoreCase))
            {
                HandleTexts(item);
            }
            else if (string.Equals(path, "/click", StringComparison.OrdinalIgnoreCase))
            {
                HandleClick(item);
            }
            else if (string.Equals(path, "/input", StringComparison.OrdinalIgnoreCase))
            {
                HandleInput(item);
            }
            else if (string.Equals(path, "/back", StringComparison.OrdinalIgnoreCase))
            {
                HandleBack(item);
            }
            else
            {
                SetJson(item, 404, "{\"ok\":false,\"error\":\"unknown endpoint\"}");
            }
        }

        private void HandleHealth(WorkItem item)
        {
            int errCount;
            lock (_errLock) { errCount = _errors.Count; }

            Scene active = SceneManager.GetActiveScene();
            List<string> sceneNames = new List<string>();
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                Scene sc = SceneManager.GetSceneAt(i);
                sceneNames.Add(sc.name);
            }

            StringBuilder sb = new StringBuilder();
            sb.Append("{");
            sb.Append("\"ok\":true,");
            sb.Append("\"mode\":\"").Append(JsonEsc(_mode)).Append("\",");
            sb.Append("\"version\":\"").Append(PluginVersion).Append("\",");
            sb.Append("\"appVersion\":\"").Append(JsonEsc(Application.version)).Append("\",");
            sb.Append("\"scene\":\"").Append(JsonEsc(active.name)).Append("\",");
            sb.Append("\"scenes\":[");
            for (int i = 0; i < sceneNames.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append("\"").Append(JsonEsc(sceneNames[i])).Append("\"");
            }
            sb.Append("],");
            sb.Append("\"screenWidth\":").Append(Screen.width).Append(",");
            sb.Append("\"screenHeight\":").Append(Screen.height).Append(",");
            sb.Append("\"frame\":").Append(Time.frameCount).Append(",");
            sb.Append("\"errorCount\":").Append(errCount).Append(",");
            sb.Append("\"focused\":").Append(Application.isFocused ? "true" : "false");
            sb.Append("}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleErrors(WorkItem item)
        {
            long since = 0;
            string sinceStr = GetQuery(item.Query, "since", "0");
            long.TryParse(sinceStr, NumberStyles.Integer, CultureInfo.InvariantCulture, out since);
            bool clear = GetQueryInt(item.Query, "clear", 0) != 0;

            List<ErrorEntry> list = new List<ErrorEntry>();
            long latestSeq;
            lock (_errLock)
            {
                latestSeq = _errSeq;
                for (int i = 0; i < _errors.Count; i++)
                {
                    if (_errors[i].Seq > since) list.Add(_errors[i]);
                }
                if (clear) _errors.Clear();
            }

            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"count\":").Append(list.Count);
            sb.Append(",\"latestSeq\":").Append(latestSeq);
            sb.Append(",\"errors\":[");
            for (int i = 0; i < list.Count; i++)
            {
                if (i > 0) sb.Append(',');
                ErrorEntry e = list[i];
                sb.Append("{");
                sb.Append("\"seq\":").Append(e.Seq).Append(",");
                sb.Append("\"ts\":\"").Append(JsonEsc(e.Ts)).Append("\",");
                sb.Append("\"type\":\"").Append(JsonEsc(e.Type)).Append("\",");
                sb.Append("\"message\":\"").Append(JsonEsc(e.Message)).Append("\",");
                sb.Append("\"stack\":\"").Append(JsonEsc(e.Stack)).Append("\"");
                sb.Append("}");
            }
            sb.Append("]}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleScenes(WorkItem item)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"activeScene\":\"").Append(JsonEsc(SceneManager.GetActiveScene().name)).Append("\",\"scenes\":[");
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                if (i > 0) sb.Append(',');
                Scene sc = SceneManager.GetSceneAt(i);
                sb.Append("{\"name\":\"").Append(JsonEsc(sc.name)).Append("\",\"isLoaded\":").Append(sc.isLoaded ? "true" : "false").Append(",\"roots\":[");
                if (sc.isLoaded)
                {
                    GameObject[] roots = sc.GetRootGameObjects();
                    for (int r = 0; r < roots.Length; r++)
                    {
                        if (r > 0) sb.Append(',');
                        sb.Append("\"").Append(JsonEsc(roots[r].name)).Append("\"");
                    }
                }
                sb.Append("]}");
            }
            sb.Append("],\"canvases\":[");
            Canvas[] canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
            for (int i = 0; i < canvases.Length; i++)
            {
                if (i > 0) sb.Append(',');
                Canvas c = canvases[i];
                sb.Append("{");
                sb.Append("\"name\":\"").Append(JsonEsc(c.name)).Append("\",");
                sb.Append("\"path\":\"").Append(JsonEsc(GetPath(c.transform))).Append("\",");
                sb.Append("\"sortingOrder\":").Append(c.sortingOrder).Append(",");
                sb.Append("\"renderMode\":\"").Append(JsonEsc(c.renderMode.ToString())).Append("\",");
                sb.Append("\"active\":").Append(c.gameObject.activeInHierarchy && c.enabled ? "true" : "false");
                sb.Append("}");
            }
            sb.Append("]}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleUi(WorkItem item)
        {
            string query = GetQuery(item.Query, "query", "");
            int limit = GetQueryInt(item.Query, "limit", 200);
            if (limit <= 0) limit = 200;
            bool includeAll = GetQueryInt(item.Query, "all", 0) != 0;

            List<UiNode> nodes = CollectUiNodes(includeAll);
            List<UiNode> filtered = new List<UiNode>();
            for (int i = 0; i < nodes.Count; i++)
            {
                UiNode n = nodes[i];
                if (!string.IsNullOrEmpty(query))
                {
                    bool hit = ContainsIgnoreCase(n.Text, query)
                            || ContainsIgnoreCase(n.Name, query)
                            || ContainsIgnoreCase(n.Path, query)
                            || ContainsIgnoreCase(n.TypeName, query);
                    if (!hit) continue;
                }
                filtered.Add(n);
                if (filtered.Count >= limit) break;
            }

            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"total\":").Append(nodes.Count).Append(",\"count\":").Append(filtered.Count);
            sb.Append(",\"screenWidth\":").Append(Screen.width).Append(",\"screenHeight\":").Append(Screen.height);
            sb.Append(",\"elements\":[");
            for (int i = 0; i < filtered.Count; i++)
            {
                if (i > 0) sb.Append(',');
                UiNode n = filtered[i];
                sb.Append("{");
                sb.Append("\"id\":").Append(n.Id).Append(",");
                sb.Append("\"type\":\"").Append(JsonEsc(n.TypeName)).Append("\",");
                sb.Append("\"name\":\"").Append(JsonEsc(n.Name)).Append("\",");
                sb.Append("\"path\":\"").Append(JsonEsc(n.Path)).Append("\",");
                sb.Append("\"text\":\"").Append(JsonEsc(n.Text)).Append("\",");
                sb.Append("\"canvas\":\"").Append(JsonEsc(n.CanvasName)).Append("\",");
                sb.Append("\"sortingOrder\":").Append(n.SortingOrder).Append(",");
                sb.Append("\"x\":").Append(Fmt(n.X)).Append(",");
                sb.Append("\"y\":").Append(Fmt(n.Y)).Append(",");
                sb.Append("\"w\":").Append(Fmt(n.W)).Append(",");
                sb.Append("\"h\":").Append(Fmt(n.H)).Append(",");
                sb.Append("\"cx\":").Append(Fmt(n.Cx)).Append(",");
                sb.Append("\"cy\":").Append(Fmt(n.Cy)).Append(",");
                sb.Append("\"visible\":").Append(n.Visible ? "true" : "false").Append(",");
                sb.Append("\"interactable\":").Append(n.Interactable ? "true" : "false");
                sb.Append("}");
            }
            sb.Append("]}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleTexts(WorkItem item)
        {
            int limit = GetQueryInt(item.Query, "limit", 250);
            if (limit <= 0) limit = 250;

            List<TextNode> list = CollectTextNodes();
            int count = list.Count > limit ? limit : list.Count;

            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"total\":").Append(list.Count).Append(",\"count\":").Append(count);
            sb.Append(",\"texts\":[");
            for (int i = 0; i < count; i++)
            {
                if (i > 0) sb.Append(',');
                TextNode t = list[i];
                sb.Append("{");
                sb.Append("\"text\":\"").Append(JsonEsc(t.Text)).Append("\",");
                sb.Append("\"path\":\"").Append(JsonEsc(t.Path)).Append("\",");
                sb.Append("\"sortingOrder\":").Append(t.SortingOrder).Append(",");
                sb.Append("\"x\":").Append(Fmt(t.X)).Append(",");
                sb.Append("\"y\":").Append(Fmt(t.Y)).Append(",");
                sb.Append("\"w\":").Append(Fmt(t.W)).Append(",");
                sb.Append("\"h\":").Append(Fmt(t.H));
                sb.Append("}");
            }
            sb.Append("]}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleClick(WorkItem item)
        {
            Dictionary<string, string> args = ParseFlatJson(item.Body);
            GameObject target = null;
            float clickX = -1f;
            float clickY = -1f;
            List<string> raycastHits = new List<string>();
            string resolveMode = "";

            string idStr;
            string pathStr;
            string textStr;
            string xStr;
            string yStr;

            int targetId;
            if (args.TryGetValue("id", out idStr) && int.TryParse(idStr, out targetId))
            {
                resolveMode = "id";
                target = FindGameObjectById(targetId);
            }
            else if (args.TryGetValue("path", out pathStr) && !string.IsNullOrEmpty(pathStr))
            {
                resolveMode = "path";
                target = FindGameObjectByPath(pathStr);
            }
            else if (args.TryGetValue("text", out textStr) && !string.IsNullOrEmpty(textStr))
            {
                resolveMode = "text";
                int idx = 0;
                string idxStr;
                if (args.TryGetValue("index", out idxStr)) int.TryParse(idxStr, out idx);
                target = FindGameObjectByText(textStr, idx);
            }
            else if (args.TryGetValue("x", out xStr) && args.TryGetValue("y", out yStr)
                     && float.TryParse(xStr, NumberStyles.Float, CultureInfo.InvariantCulture, out clickX)
                     && float.TryParse(yStr, NumberStyles.Float, CultureInfo.InvariantCulture, out clickY))
            {
                resolveMode = "xy";
                target = RaycastTopTarget(clickX, clickY, raycastHits);
            }
            else
            {
                SetJson(item, 400, "{\"ok\":false,\"error\":\"specify id, path, text, or x/y\"}");
                return;
            }

            if (target == null)
            {
                SetJson(item, 404, "{\"ok\":false,\"resolved\":false,\"mode\":\"" + JsonEsc(resolveMode) + "\",\"error\":\"target not found\"}");
                return;
            }

            if (clickX < 0f || clickY < 0f)
            {
                Canvas c = target.GetComponentInParent<Canvas>();
                RectTransform rt = target.GetComponent<RectTransform>();
                if (rt != null)
                {
                    float x, y, w, h, cx, cy;
                    if (TryGetScreenRect(rt, c, out x, out y, out w, out h, out cx, out cy))
                    {
                        clickX = cx;
                        clickY = cy;
                    }
                }
            }

            string handlerName = DispatchPointerClick(target, clickX, clickY);
            string targetPath = GetPath(target.transform);
            string targetText = CollectDescendantText(target);

            StringBuilder sb = new StringBuilder();
            sb.Append("{");
            sb.Append("\"ok\":true,");
            sb.Append("\"resolved\":true,");
            sb.Append("\"mode\":\"").Append(JsonEsc(resolveMode)).Append("\",");
            sb.Append("\"id\":").Append(target.GetInstanceID()).Append(",");
            sb.Append("\"targetPath\":\"").Append(JsonEsc(targetPath)).Append("\",");
            sb.Append("\"targetText\":\"").Append(JsonEsc(targetText)).Append("\",");
            sb.Append("\"handler\":\"").Append(JsonEsc(handlerName)).Append("\",");
            sb.Append("\"x\":").Append(Fmt(clickX)).Append(",");
            sb.Append("\"y\":").Append(Fmt(clickY)).Append(",");
            sb.Append("\"raycastHits\":[");
            for (int i = 0; i < raycastHits.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append("\"").Append(JsonEsc(raycastHits[i])).Append("\"");
            }
            sb.Append("]}");
            SetJson(item, 200, sb.ToString());
        }

        private void HandleInput(WorkItem item)
        {
            Dictionary<string, string> args = ParseFlatJson(item.Body);
            string value;
            if (!args.TryGetValue("value", out value)) value = "";

            GameObject target = null;
            string s;
            int targetId;
            if (args.TryGetValue("id", out s) && int.TryParse(s, out targetId))
            {
                target = FindGameObjectById(targetId);
            }
            else if (args.TryGetValue("path", out s) && !string.IsNullOrEmpty(s))
            {
                target = FindGameObjectByPath(s);
            }
            else if (args.TryGetValue("text", out s) && !string.IsNullOrEmpty(s))
            {
                target = FindGameObjectByText(s, 0);
            }

            if (target == null)
            {
                SetJson(item, 404, "{\"ok\":false,\"error\":\"input target not found\"}");
                return;
            }

            TMP_InputField tmpInput = target.GetComponent<TMP_InputField>();
            if (tmpInput == null) tmpInput = target.GetComponentInParent<TMP_InputField>();
            if (tmpInput != null)
            {
                tmpInput.Select();
                tmpInput.ActivateInputField();
                tmpInput.text = value;
                tmpInput.onValueChanged.Invoke(value);
                tmpInput.onEndEdit.Invoke(value);
                SetJson(item, 200, "{\"ok\":true,\"type\":\"TMP_InputField\",\"targetPath\":\"" + JsonEsc(GetPath(tmpInput.transform)) + "\"}");
                return;
            }

            InputField uiInput = target.GetComponent<InputField>();
            if (uiInput == null) uiInput = target.GetComponentInParent<InputField>();
            if (uiInput != null)
            {
                uiInput.Select();
                uiInput.ActivateInputField();
                uiInput.text = value;
                uiInput.onValueChanged.Invoke(value);
                uiInput.onEndEdit.Invoke(value);
                SetJson(item, 200, "{\"ok\":true,\"type\":\"InputField\",\"targetPath\":\"" + JsonEsc(GetPath(uiInput.transform)) + "\"}");
                return;
            }

            SetJson(item, 400, "{\"ok\":false,\"error\":\"no TMP_InputField or InputField on target\"}");
        }

        private void HandleBack(WorkItem item)
        {
            EventSystem es = EventSystem.current;
            if (es != null && es.currentSelectedGameObject != null)
            {
                BaseEventData bed = new BaseEventData(es);
                GameObject handled = ExecuteEvents.ExecuteHierarchy(es.currentSelectedGameObject, bed, ExecuteEvents.cancelHandler);
                if (handled != null)
                {
                    SetJson(item, 200, "{\"ok\":true,\"mode\":\"cancelHandler\",\"targetPath\":\"" + JsonEsc(GetPath(handled.transform)) + "\"}");
                    return;
                }
            }

            List<UiNode> nodes = CollectUiNodes(false);
            for (int i = 0; i < nodes.Count; i++)
            {
                UiNode n = nodes[i];
                if (!n.Interactable) continue;
                bool matched = false;
                for (int p = 0; p < BackPatterns.Length; p++)
                {
                    if (ContainsIgnoreCase(n.Text, BackPatterns[p]) || ContainsIgnoreCase(n.Name, BackPatterns[p]))
                    {
                        matched = true;
                        break;
                    }
                }
                if (!matched) continue;

                GameObject go = FindGameObjectById(n.Id);
                if (go != null)
                {
                    string h = DispatchPointerClick(go, n.Cx, n.Cy);
                    SetJson(item, 200, "{\"ok\":true,\"mode\":\"button\",\"handler\":\"" + JsonEsc(h) + "\",\"targetPath\":\"" + JsonEsc(n.Path) + "\",\"targetText\":\"" + JsonEsc(n.Text) + "\"}");
                    return;
                }
            }

            SetJson(item, 404, "{\"ok\":false,\"error\":\"no cancelHandler or close/back button found\"}");
        }

        private IEnumerator HandleDragCoroutine(WorkItem item)
        {
            Dictionary<string, string> args = ParseFlatJson(item.Body);
            float fx, fy, tx, ty;
            int steps = 8;
            string s;
            if (!args.TryGetValue("fromX", out s) || !float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out fx)
                || !args.TryGetValue("fromY", out s) || !float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out fy)
                || !args.TryGetValue("toX", out s) || !float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out tx)
                || !args.TryGetValue("toY", out s) || !float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out ty))
            {
                SetJson(item, 400, "{\"ok\":false,\"error\":\"require fromX, fromY, toX, toY\"}");
                item.Done.Set();
                yield break;
            }
            if (args.TryGetValue("steps", out s)) int.TryParse(s, out steps);
            if (steps < 1) steps = 1;
            if (steps > 60) steps = 60;

            EventSystem es = EventSystem.current;
            if (es == null)
            {
                SetJson(item, 500, "{\"ok\":false,\"error\":\"EventSystem.current is null\"}");
                item.Done.Set();
                yield break;
            }

            List<string> hits = new List<string>();
            GameObject target = RaycastTopTarget(fx, fy, hits);
            if (target == null)
            {
                SetJson(item, 404, "{\"ok\":false,\"error\":\"no raycast target at fromX/fromY\"}");
                item.Done.Set();
                yield break;
            }

            Vector2 startPos = ToUnityScreenPos(fx, fy);
            Vector2 endPos = ToUnityScreenPos(tx, ty);

            PointerEventData ped = new PointerEventData(es);
            ped.button = PointerEventData.InputButton.Left;
            ped.position = startPos;
            ped.pressPosition = startPos;
            ped.delta = Vector2.zero;

            GameObject pressTarget = ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.pointerDownHandler);
            GameObject dragTarget = ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.beginDragHandler);
            if (dragTarget == null) dragTarget = pressTarget ?? target;

            for (int i = 1; i <= steps; i++)
            {
                yield return null;
                float t = (float)i / (float)steps;
                Vector2 nextPos = Vector2.Lerp(startPos, endPos, t);
                ped.delta = nextPos - ped.position;
                ped.position = nextPos;
                ExecuteEvents.ExecuteHierarchy(dragTarget, ped, ExecuteEvents.dragHandler);
            }

            yield return null;
            GameObject dropTarget = RaycastTopTarget(tx, ty, null);
            if (dropTarget != null)
            {
                ExecuteEvents.ExecuteHierarchy(dropTarget, ped, ExecuteEvents.dropHandler);
            }
            ExecuteEvents.ExecuteHierarchy(dragTarget, ped, ExecuteEvents.endDragHandler);
            if (pressTarget != null)
            {
                ExecuteEvents.ExecuteHierarchy(pressTarget, ped, ExecuteEvents.pointerUpHandler);
            }

            SetJson(item, 200, "{\"ok\":true,\"targetPath\":\"" + JsonEsc(GetPath(dragTarget.transform)) + "\",\"steps\":" + steps + "}");
            item.Done.Set();
        }

        private IEnumerator HandleScreenshotCoroutine(WorkItem item)
        {
            yield return new WaitForEndOfFrame();

            Texture2D raw = null;
            Texture2D scaled = null;
            RenderTexture rt = null;
            try
            {
                float scale = GetQueryFloat(item.Query, "scale", 0.5f);
                if (scale <= 0.05f || scale > 1.0f) scale = 1.0f;
                string outPath = GetQuery(item.Query, "out", "");

                raw = ScreenCapture.CaptureScreenshotAsTexture();
                if (raw == null)
                {
                    SetJson(item, 500, "{\"ok\":false,\"error\":\"CaptureScreenshotAsTexture returned null\"}");
                    item.Done.Set();
                    yield break;
                }

                Texture2D finalTex = raw;
                if (scale < 0.999f)
                {
                    int nw = Math.Max(1, Mathf.RoundToInt(raw.width * scale));
                    int nh = Math.Max(1, Mathf.RoundToInt(raw.height * scale));
                    rt = RenderTexture.GetTemporary(nw, nh, 0, RenderTextureFormat.ARGB32);
                    RenderTexture prev = RenderTexture.active;
                    Graphics.Blit(raw, rt);
                    RenderTexture.active = rt;
                    scaled = new Texture2D(nw, nh, TextureFormat.RGB24, false);
                    scaled.ReadPixels(new Rect(0, 0, nw, nh), 0, 0);
                    scaled.Apply();
                    RenderTexture.active = prev;
                    finalTex = scaled;
                }

                byte[] png = ImageConversion.EncodeToPNG(finalTex);
                if (!string.IsNullOrEmpty(outPath))
                {
                    string dir = Path.GetDirectoryName(outPath);
                    if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                    File.WriteAllBytes(outPath, png);
                    StringBuilder sb = new StringBuilder();
                    sb.Append("{\"ok\":true,\"path\":\"").Append(JsonEsc(outPath)).Append("\",");
                    sb.Append("\"width\":").Append(finalTex.width).Append(",");
                    sb.Append("\"height\":").Append(finalTex.height).Append(",");
                    sb.Append("\"bytes\":").Append(png.Length).Append("}");
                    SetJson(item, 200, sb.ToString());
                }
                else
                {
                    item.StatusCode = 200;
                    item.ContentType = "image/png";
                    item.ResponseBytes = png;
                }
            }
            catch (Exception ex)
            {
                SetJson(item, 500, "{\"ok\":false,\"error\":\"" + JsonEsc(ex.ToString()) + "\"}");
            }
            finally
            {
                if (rt != null) RenderTexture.ReleaseTemporary(rt);
                if (scaled != null) UnityEngine.Object.Destroy(scaled);
                if (raw != null) UnityEngine.Object.Destroy(raw);
                item.Done.Set();
            }
        }

        private List<UiNode> CollectUiNodes(bool includeAll)
        {
            List<UiNode> result = new List<UiNode>();
            HashSet<int> seen = new HashSet<int>();

            Canvas[] canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
            for (int cIdx = 0; cIdx < canvases.Length; cIdx++)
            {
                Canvas canvas = canvases[cIdx];
                if (canvas == null || !canvas.gameObject.activeInHierarchy || !canvas.enabled) continue;

                Canvas rootCanvas = canvas.rootCanvas != null ? canvas.rootCanvas : canvas;
                int sortOrder = rootCanvas.sortingOrder;
                string canvasName = rootCanvas.name;

                Selectable[] selectables = canvas.GetComponentsInChildren<Selectable>(false);
                for (int i = 0; i < selectables.Length; i++)
                {
                    Selectable sel = selectables[i];
                    if (sel == null || !sel.gameObject.activeInHierarchy) continue;
                    int id = sel.gameObject.GetInstanceID();
                    if (!seen.Add(id)) continue;

                    UiNode node = BuildUiNode(sel.gameObject, sel.GetType().Name, sel.IsInteractable(), canvas, sortOrder, canvasName);
                    if (node != null && (includeAll || node.Visible)) result.Add(node);
                }

                MonoBehaviour[] behaviours = canvas.GetComponentsInChildren<MonoBehaviour>(false);
                for (int i = 0; i < behaviours.Length; i++)
                {
                    MonoBehaviour mb = behaviours[i];
                    if (mb == null || !mb.gameObject.activeInHierarchy || !mb.enabled) continue;
                    if (!(mb is IPointerClickHandler)) continue;
                    int id = mb.gameObject.GetInstanceID();
                    if (!seen.Add(id)) continue;

                    UiNode node = BuildUiNode(mb.gameObject, mb.GetType().Name, true, canvas, sortOrder, canvasName);
                    if (node != null && (includeAll || node.Visible)) result.Add(node);
                }
            }

            result.Sort(delegate(UiNode a, UiNode b)
            {
                int cmp = b.SortingOrder.CompareTo(a.SortingOrder);
                if (cmp != 0) return cmp;
                cmp = a.Y.CompareTo(b.Y);
                if (cmp != 0) return cmp;
                return a.X.CompareTo(b.X);
            });
            return result;
        }

        private UiNode BuildUiNode(GameObject go, string typeName, bool selfInteractable, Canvas canvas, int sortOrder, string canvasName)
        {
            RectTransform rt = go.GetComponent<RectTransform>();
            if (rt == null) return null;

            bool groupVisible;
            bool groupInteractable;
            CheckCanvasGroups(go.transform, out groupVisible, out groupInteractable);

            float x, y, w, h, cx, cy;
            bool rectOk = TryGetScreenRect(rt, canvas, out x, out y, out w, out h, out cx, out cy);
            bool onScreen = rectOk && w > 1f && h > 1f
                         && (x + w) > 0f && x < Screen.width
                         && (y + h) > 0f && y < Screen.height;

            UiNode node = new UiNode();
            node.Id = go.GetInstanceID();
            node.TypeName = typeName;
            node.Name = go.name;
            node.Path = GetPath(go.transform);
            node.Text = CollectDescendantText(go);
            node.SortingOrder = sortOrder;
            node.CanvasName = canvasName;
            node.X = x;
            node.Y = y;
            node.W = w;
            node.H = h;
            node.Cx = cx;
            node.Cy = cy;
            node.Visible = groupVisible && onScreen;
            node.Interactable = selfInteractable && groupInteractable;
            return node;
        }

        private List<TextNode> CollectTextNodes()
        {
            List<TextNode> result = new List<TextNode>();
            HashSet<int> seen = new HashSet<int>();

            Canvas[] canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
            for (int cIdx = 0; cIdx < canvases.Length; cIdx++)
            {
                Canvas canvas = canvases[cIdx];
                if (canvas == null || !canvas.gameObject.activeInHierarchy || !canvas.enabled) continue;

                Canvas rootCanvas = canvas.rootCanvas != null ? canvas.rootCanvas : canvas;
                int sortOrder = rootCanvas.sortingOrder;

                TMP_Text[] tmps = canvas.GetComponentsInChildren<TMP_Text>(false);
                for (int i = 0; i < tmps.Length; i++)
                {
                    TMP_Text t = tmps[i];
                    if (t == null || !t.gameObject.activeInHierarchy || !t.enabled) continue;
                    if (!seen.Add(t.gameObject.GetInstanceID())) continue;
                    string clean = CleanText(t.text);
                    if (string.IsNullOrEmpty(clean)) continue;
                    bool gv, gi;
                    CheckCanvasGroups(t.transform, out gv, out gi);
                    if (!gv || t.color.a <= 0.01f) continue;

                    float x, y, w, h, cx, cy;
                    if (!TryGetScreenRect(t.rectTransform, canvas, out x, out y, out w, out h, out cx, out cy)) continue;
                    if (w <= 1f || h <= 1f) continue;

                    TextNode tn = new TextNode();
                    tn.Text = clean;
                    tn.Path = GetPath(t.transform);
                    tn.SortingOrder = sortOrder;
                    tn.X = x;
                    tn.Y = y;
                    tn.W = w;
                    tn.H = h;
                    result.Add(tn);
                }

                Text[] uis = canvas.GetComponentsInChildren<Text>(false);
                for (int i = 0; i < uis.Length; i++)
                {
                    Text t = uis[i];
                    if (t == null || !t.gameObject.activeInHierarchy || !t.enabled) continue;
                    if (!seen.Add(t.gameObject.GetInstanceID())) continue;
                    string clean = CleanText(t.text);
                    if (string.IsNullOrEmpty(clean)) continue;
                    bool gv, gi;
                    CheckCanvasGroups(t.transform, out gv, out gi);
                    if (!gv || t.color.a <= 0.01f) continue;

                    float x, y, w, h, cx, cy;
                    if (!TryGetScreenRect(t.rectTransform, canvas, out x, out y, out w, out h, out cx, out cy)) continue;
                    if (w <= 1f || h <= 1f) continue;

                    TextNode tn = new TextNode();
                    tn.Text = clean;
                    tn.Path = GetPath(t.transform);
                    tn.SortingOrder = sortOrder;
                    tn.X = x;
                    tn.Y = y;
                    tn.W = w;
                    tn.H = h;
                    result.Add(tn);
                }
            }

            result.Sort(delegate(TextNode a, TextNode b)
            {
                int cmp = b.SortingOrder.CompareTo(a.SortingOrder);
                if (cmp != 0) return cmp;
                cmp = a.Y.CompareTo(b.Y);
                if (cmp != 0) return cmp;
                return a.X.CompareTo(b.X);
            });
            return result;
        }

        private static void CheckCanvasGroups(Transform t, out bool visible, out bool interactable)
        {
            visible = true;
            interactable = true;
            Transform cur = t;
            while (cur != null)
            {
                CanvasGroup cg = cur.GetComponent<CanvasGroup>();
                if (cg != null)
                {
                    if (cg.alpha <= 0.01f) visible = false;
                    if (!cg.interactable) interactable = false;
                    if (cg.ignoreParentGroups) break;
                }
                cur = cur.parent;
            }
        }

        private static bool TryGetScreenRect(RectTransform rt, Canvas canvas,
            out float x, out float y, out float w, out float h, out float cx, out float cy)
        {
            x = y = w = h = cx = cy = 0f;
            if (rt == null) return false;

            Camera cam = null;
            if (canvas != null && canvas.renderMode != RenderMode.ScreenSpaceOverlay)
            {
                cam = canvas.worldCamera != null ? canvas.worldCamera : Camera.main;
            }

            Vector3[] corners = new Vector3[4];
            rt.GetWorldCorners(corners);

            float minX = float.MaxValue;
            float maxX = float.MinValue;
            float minY = float.MaxValue;
            float maxY = float.MinValue;

            for (int i = 0; i < 4; i++)
            {
                Vector2 sp = RectTransformUtility.WorldToScreenPoint(cam, corners[i]);
                float topY = Screen.height - sp.y;
                if (sp.x < minX) minX = sp.x;
                if (sp.x > maxX) maxX = sp.x;
                if (topY < minY) minY = topY;
                if (topY > maxY) maxY = topY;
            }

            x = minX;
            y = minY;
            w = maxX - minX;
            h = maxY - minY;
            cx = (minX + maxX) * 0.5f;
            cy = (minY + maxY) * 0.5f;
            return true;
        }

        private static string CollectDescendantText(GameObject go)
        {
            List<string> parts = new List<string>();
            HashSet<string> uniq = new HashSet<string>();

            TMP_Text[] tmps = go.GetComponentsInChildren<TMP_Text>(false);
            for (int i = 0; i < tmps.Length; i++)
            {
                if (tmps[i] == null || !tmps[i].gameObject.activeInHierarchy || !tmps[i].enabled) continue;
                string s = CleanText(tmps[i].text);
                if (!string.IsNullOrEmpty(s) && uniq.Add(s)) parts.Add(s);
            }

            Text[] uis = go.GetComponentsInChildren<Text>(false);
            for (int i = 0; i < uis.Length; i++)
            {
                if (uis[i] == null || !uis[i].gameObject.activeInHierarchy || !uis[i].enabled) continue;
                string s = CleanText(uis[i].text);
                if (!string.IsNullOrEmpty(s) && uniq.Add(s)) parts.Add(s);
            }

            return string.Join(" | ", parts.ToArray());
        }

        private static string CleanText(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return "";
            string stripped = RichTextRegex.Replace(raw, "");
            stripped = stripped.Replace('\r', ' ').Replace('\n', ' ').Trim();
            return stripped;
        }

        private static string GetPath(Transform t)
        {
            List<string> segs = new List<string>();
            Transform cur = t;
            while (cur != null)
            {
                segs.Add(cur.name);
                cur = cur.parent;
            }
            segs.Reverse();
            return string.Join("/", segs.ToArray());
        }

        private GameObject FindGameObjectById(int instanceId)
        {
            Canvas[] canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
            for (int c = 0; c < canvases.Length; c++)
            {
                if (canvases[c] == null) continue;
                Transform[] all = canvases[c].GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < all.Length; i++)
                {
                    if (all[i] != null && all[i].gameObject.GetInstanceID() == instanceId) return all[i].gameObject;
                }
            }
            return null;
        }

        private GameObject FindGameObjectByPath(string path)
        {
            Canvas[] canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
            for (int c = 0; c < canvases.Length; c++)
            {
                if (canvases[c] == null) continue;
                Transform[] all = canvases[c].GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < all.Length; i++)
                {
                    if (all[i] != null && string.Equals(GetPath(all[i]), path, StringComparison.Ordinal))
                    {
                        return all[i].gameObject;
                    }
                }
            }
            return null;
        }

        private GameObject FindGameObjectByText(string text, int index)
        {
            List<UiNode> nodes = CollectUiNodes(false);
            int hitIdx = 0;
            for (int i = 0; i < nodes.Count; i++)
            {
                if (ContainsIgnoreCase(nodes[i].Text, text) || ContainsIgnoreCase(nodes[i].Name, text))
                {
                    if (hitIdx == index) return FindGameObjectById(nodes[i].Id);
                    hitIdx++;
                }
            }
            return null;
        }

        private static Vector2 ToUnityScreenPos(float topLeftX, float topLeftY)
        {
            return new Vector2(topLeftX, Screen.height - topLeftY);
        }

        private static GameObject RaycastTopTarget(float topLeftX, float topLeftY, List<string> hitsOut)
        {
            EventSystem es = EventSystem.current;
            if (es == null) return null;

            PointerEventData ped = new PointerEventData(es);
            ped.position = ToUnityScreenPos(topLeftX, topLeftY);
            List<RaycastResult> results = new List<RaycastResult>();
            es.RaycastAll(ped, results);

            if (hitsOut != null)
            {
                int max = results.Count > 5 ? 5 : results.Count;
                for (int i = 0; i < max; i++)
                {
                    if (results[i].gameObject != null) hitsOut.Add(GetPath(results[i].gameObject.transform));
                }
            }

            if (results.Count > 0) return results[0].gameObject;
            return null;
        }

        private static string DispatchPointerClick(GameObject target, float topLeftX, float topLeftY)
        {
            EventSystem es = EventSystem.current;
            if (es == null)
            {
                Button fallbackBtn = target.GetComponentInParent<Button>();
                if (fallbackBtn != null && fallbackBtn.IsInteractable())
                {
                    fallbackBtn.onClick.Invoke();
                    return "Button.onClick(noEventSystem)";
                }
                return "noEventSystem";
            }

            PointerEventData ped = new PointerEventData(es);
            ped.button = PointerEventData.InputButton.Left;
            ped.clickCount = 1;
            ped.position = (topLeftX >= 0f && topLeftY >= 0f) ? ToUnityScreenPos(topLeftX, topLeftY) : Vector2.zero;
            ped.pressPosition = ped.position;

            ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.pointerEnterHandler);
            ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.pointerDownHandler);
            ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.pointerUpHandler);
            GameObject clicked = ExecuteEvents.ExecuteHierarchy(target, ped, ExecuteEvents.pointerClickHandler);

            if (clicked != null)
            {
                return "ExecuteEvents:" + clicked.name;
            }

            Button btn = target.GetComponent<Button>();
            if (btn == null) btn = target.GetComponentInParent<Button>();
            if (btn != null && btn.IsInteractable())
            {
                btn.onClick.Invoke();
                return "Button.onClick:" + btn.name;
            }
            return "none";
        }

        private static void SetJson(WorkItem item, int statusCode, string json)
        {
            item.StatusCode = statusCode;
            item.ContentType = "application/json; charset=utf-8";
            item.ResponseBytes = Encoding.UTF8.GetBytes(json);
        }

        private static bool ContainsIgnoreCase(string hay, string needle)
        {
            if (string.IsNullOrEmpty(hay) || string.IsNullOrEmpty(needle)) return false;
            return hay.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static string Fmt(float v)
        {
            return v.ToString("0.##", CultureInfo.InvariantCulture);
        }

        private static string JsonEsc(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            StringBuilder sb = new StringBuilder(s.Length + 8);
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\') sb.Append("\\\\");
                else if (c == '"') sb.Append("\\\"");
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\t') sb.Append("\\t");
                else if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                else sb.Append(c);
            }
            return sb.ToString();
        }

        private static Dictionary<string, string> ParseFlatJson(string json)
        {
            Dictionary<string, string> dict = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(json)) return dict;

            int i = 0;
            int n = json.Length;
            SkipWs(json, ref i, n);
            if (i >= n || json[i] != '{') return dict;
            i++;

            while (i < n)
            {
                SkipWs(json, ref i, n);
                if (i >= n || json[i] == '}') break;
                if (json[i] == ',') { i++; continue; }
                if (json[i] != '"') break;

                string key = ReadJsonString(json, ref i, n);
                SkipWs(json, ref i, n);
                if (i >= n || json[i] != ':') break;
                i++;
                SkipWs(json, ref i, n);
                if (i >= n) break;

                string val;
                if (json[i] == '"')
                {
                    val = ReadJsonString(json, ref i, n);
                }
                else
                {
                    int start = i;
                    while (i < n && json[i] != ',' && json[i] != '}' && !char.IsWhiteSpace(json[i])) i++;
                    val = json.Substring(start, i - start);
                }
                dict[key] = val;
            }
            return dict;
        }

        private static void SkipWs(string s, ref int i, int n)
        {
            while (i < n && char.IsWhiteSpace(s[i])) i++;
        }

        private static string ReadJsonString(string s, ref int i, int n)
        {
            StringBuilder sb = new StringBuilder();
            i++; // skip opening quote
            while (i < n)
            {
                char c = s[i++];
                if (c == '"') break;
                if (c == '\\' && i < n)
                {
                    char e = s[i++];
                    if (e == '"' || e == '\\' || e == '/') sb.Append(e);
                    else if (e == 'b') sb.Append('\b');
                    else if (e == 'f') sb.Append('\f');
                    else if (e == 'n') sb.Append('\n');
                    else if (e == 'r') sb.Append('\r');
                    else if (e == 't') sb.Append('\t');
                    else if (e == 'u' && i + 4 <= n)
                    {
                        int code;
                        if (int.TryParse(s.Substring(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out code))
                        {
                            sb.Append((char)code);
                        }
                        i += 4;
                    }
                    else sb.Append(e);
                }
                else
                {
                    sb.Append(c);
                }
            }
            return sb.ToString();
        }
    }
}
