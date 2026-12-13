#nullable enable
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace AiLegion
{
    public static class Program
    {
        [STAThread]
        public static void Main()
        {
            var app = new System.Windows.Application
            {
                ShutdownMode = System.Windows.ShutdownMode.OnExplicitShutdown
            };

            var controller = new LegionController();

            app.DispatcherUnhandledException += (_, e) =>
            {
                e.Handled = true;
                controller.ReportError("界面运行时错误：" + e.Exception.Message);
            };

            TaskScheduler.UnobservedTaskException += (_, e) =>
            {
                e.SetObserved();
            };

            app.Exit += (_, _) =>
            {
                controller.Shutdown();
            };

            var floating = new FloatingWindow(controller);
            controller.AttachFloatingWindow(floating);
            floating.Show();

            _ = controller.InitializeAsync();

            app.Run();
        }
    }

    // ======================== 数据模型 ========================

    public sealed class MemberInfo
    {
        public string Id { get; init; } = "";
        public string Name { get; init; } = "";
        public string Source { get; init; } = "";
        public string Model { get; init; } = "";
        public string Family { get; init; } = "";
        public List<string> Roles { get; init; } = new List<string>();
        public List<string> Caps { get; init; } = new List<string>();
        public bool Enabled { get; init; }
        public bool Verified { get; init; }

        public bool HasRole(string role) => Roles.Contains(role);
        public bool HasCap(string role) => Caps.Contains(role);
    }

    public sealed class SourceInfo
    {
        public string Id { get; init; } = "";
        public string Name { get; init; } = "";
        public string Kind { get; init; } = "";
        public string Endpoint { get; init; } = "";
        public int Limit { get; init; } = 3;
        public string Quota { get; init; } = "未知";
    }

    public sealed class JobInfo
    {
        public string Id { get; init; } = "";
        public string Name { get; init; } = "";
        public string Status { get; init; } = "";
        public string Answer { get; init; } = "";
        public string Model { get; init; } = "";
        public string Kind { get; init; } = "";
    }

    public sealed class ToolInfo
    {
        public string Kind { get; init; } = "";
        public string Name { get; init; } = "";
        public string Path { get; init; } = "";
        public string Url { get; init; } = "";
    }

    public sealed class LegionState
    {
        public List<MemberInfo> Members { get; init; } = new List<MemberInfo>();
        public string Lead { get; init; } = "";
        public string Prefer { get; init; } = "";
        public string Review { get; init; } = "";
        public int Days { get; init; }
        public List<SourceInfo> Sources { get; init; } = new List<SourceInfo>();
        public List<JobInfo> Jobs { get; init; } = new List<JobInfo>();
        public List<ToolInfo> Tools { get; init; } = new List<ToolInfo>();

        public string ResolveSourceName(string sourceIdOrName)
        {
            if (string.IsNullOrEmpty(sourceIdOrName)) return "未知来源";
            for (int i = 0; i < Sources.Count; i++)
            {
                if (string.Equals(Sources[i].Id, sourceIdOrName, StringComparison.Ordinal))
                {
                    return string.IsNullOrWhiteSpace(Sources[i].Name) ? sourceIdOrName : Sources[i].Name;
                }
            }
            return sourceIdOrName;
        }
    }

    public sealed class PreviewData
    {
        public string Ticket { get; init; } = "";
        public string Summary { get; init; } = "";
    }

    public sealed class RunData
    {
        public string Id { get; init; } = "";
        public string Answer { get; init; } = "";
    }

    public sealed class LocalPendingRun
    {
        public string LocalId { get; init; } = "";
        public string Title { get; init; } = "";
        public string Kind { get; init; } = "";
        public string RequestedModel { get; init; } = "";
        public string Status { get; set; } = "提交中";
        public string Answer { get; set; } = "";
        public string BoundJobId { get; set; } = "";
        public bool Finished { get; set; }
        public bool Failed { get; set; }
    }

    public sealed class CoreResult<T>
    {
        public bool Ok { get; init; }
        public T? Data { get; init; }
        public string Error { get; init; } = "";

        public static CoreResult<T> Success(T data) => new CoreResult<T> { Ok = true, Data = data };
        public static CoreResult<T> Fail(string error) => new CoreResult<T> { Ok = false, Error = string.IsNullOrWhiteSpace(error) ? "未知错误" : error };
    }

    // ======================== 子进程核心客户端 ========================

    public sealed class CoreClient
    {
        private static readonly UTF8Encoding Utf8NoBom = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);

        public async Task PollQuota(CancellationToken ct)
        {
            var result = await InvokeAsync(w => w.WriteString("op","refresh"), false, TimeSpan.FromSeconds(50), ct).ConfigureAwait(false);
            result.Data?.Dispose();
        }
        public async Task<CoreResult<LegionState>> GetStateAsync(CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "state");
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            if (!raw.Ok || raw.Data == null) return CoreResult<LegionState>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<LegionState>.Fail(err);
                }
                return CoreResult<LegionState>.Success(ParseState(data));
            }
        }

        public async Task<CoreResult<List<string>>> DiscoverByConnectionAsync(string kind, string endpoint, string key, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "discover");
                w.WriteString("kind", kind);
                w.WriteString("endpoint", endpoint);
                w.WriteString("key", key);
            }, sensitive: true, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParseDiscoverResponse(raw);
        }

        public async Task<CoreResult<List<string>>> DiscoverBySourceAsync(string sourceId, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "discover");
                w.WriteString("source", sourceId);
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParseDiscoverResponse(raw);
        }

        private static CoreResult<List<string>> ParseDiscoverResponse(CoreResult<JsonDocument> raw)
        {
            if (!raw.Ok || raw.Data == null) return CoreResult<List<string>>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<List<string>>.Fail(err);
                }
                var list = GetStringList(data, "models");
                return CoreResult<List<string>>.Success(list);
            }
        }

        public async Task<CoreResult<bool>> AddNewConnectionMemberAsync(
            string kind, string name, string endpoint, string model, string key, int limit, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "add");
                w.WriteString("kind", kind);
                w.WriteString("name", name);
                w.WriteString("endpoint", endpoint);
                w.WriteString("model", model);
                w.WriteString("key", key);
                w.WriteNumber("limit", limit);
            }, sensitive: true, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> AddExistingSourceMemberAsync(
            string sourceId, string name, string model, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "add");
                w.WriteString("source", sourceId);
                w.WriteString("name", name);
                w.WriteString("model", model);
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> SetSourceLimitAsync(string sourceId, int limit, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "limit");
                w.WriteString("id", sourceId);
                w.WriteNumber("limit", limit);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> EditMemberRolesAsync(string memberId, IReadOnlyList<string> roles, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "edit");
                w.WriteString("id", memberId);
                w.WritePropertyName("roles");
                w.WriteStartArray();
                for (int i = 0; i < roles.Count; i++)
                {
                    w.WriteStringValue(roles[i]);
                }
                w.WriteEndArray();
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> EditMemberEnabledAsync(string memberId, bool enabled, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "edit");
                w.WriteString("id", memberId);
                w.WriteBoolean("enabled", enabled);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> EditMemberNameAsync(string memberId, string name, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "edit");
                w.WriteString("id", memberId);
                w.WriteString("name", name);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> RemoveMemberAsync(string memberId, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "remove");
                w.WriteString("id", memberId);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> SelectRoleAsync(string role, string memberId, int days, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "select");
                w.WriteString("role", role);
                w.WriteString("id", memberId);
                w.WriteNumber("days", days);
            }, sensitive: false, TimeSpan.FromSeconds(90), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<PreviewData>> PreviewJobAsync(
            string kind, string prompt, string memberId, string author, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "preview");
                w.WriteString("kind", kind);
                w.WriteString("prompt", prompt);
                w.WriteString("member", memberId);
                w.WriteString("author", author);
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            if (!raw.Ok || raw.Data == null) return CoreResult<PreviewData>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<PreviewData>.Fail(err);
                }
                return CoreResult<PreviewData>.Success(new PreviewData
                {
                    Ticket = GetString(data, "ticket"),
                    Summary = GetString(data, "summary")
                });
            }
        }

        public async Task<CoreResult<RunData>> RunTicketAsync(string ticket, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "run");
                w.WriteString("ticket", ticket);
            }, sensitive: false, TimeSpan.FromMinutes(60), ct).ConfigureAwait(false);

            if (!raw.Ok || raw.Data == null) return CoreResult<RunData>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<RunData>.Fail(err);
                }
                return CoreResult<RunData>.Success(new RunData
                {
                    Id = GetString(data, "id"),
                    Answer = GetString(data, "answer")
                });
            }
        }

        public async Task<CoreResult<bool>> CancelJobAsync(string jobId, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "cancel");
                w.WriteString("id", jobId);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> ResolveJobAsync(string jobId, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "resolve");
                w.WriteString("id", jobId);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        private static CoreResult<bool> ParseSimpleAck(CoreResult<JsonDocument> raw)
        {
            if (!raw.Ok || raw.Data == null) return CoreResult<bool>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out _, out var err))
                {
                    return CoreResult<bool>.Fail(err);
                }
                return CoreResult<bool>.Success(true);
            }
        }

        private static bool TryExtractData(JsonElement root, out JsonElement data, out string error)
        {
            data = default;
            error = "";
            if (root.ValueKind != JsonValueKind.Object)
            {
                error = "核心返回格式异常（非 JSON 对象）。";
                return false;
            }
            bool ok = GetBool(root, "ok", false);
            if (!ok)
            {
                string msg = GetString(root, "error");
                error = string.IsNullOrWhiteSpace(msg) ? "核心未返回具体错误原因。" : msg;
                return false;
            }
            if (root.TryGetProperty("data", out var d) && d.ValueKind == JsonValueKind.Object)
            {
                data = d;
            }
            return true;
        }

        private static async Task<CoreResult<JsonDocument>> InvokeAsync(
            Action<Utf8JsonWriter> writeBody,
            bool sensitive,
            TimeSpan timeout,
            CancellationToken appCt)
        {
            string baseDir = AppContext.BaseDirectory;
            string pythonExe = System.IO.Path.GetFullPath(System.IO.Path.Combine(baseDir, "runtime", "python.exe"));
            string scriptPath = System.IO.Path.GetFullPath(System.IO.Path.Combine(baseDir, "core", "legion.py"));

            if (!System.IO.File.Exists(pythonExe))
            {
                return CoreResult<JsonDocument>.Fail("未找到内置运行环境（同目录 runtime\\python.exe 不存在）。");
            }
            if (!System.IO.File.Exists(scriptPath))
            {
                return CoreResult<JsonDocument>.Fail("未找到核心脚本（同目录 core\\legion.py 不存在）。");
            }

            byte[] payloadBytes;
            using (var ms = new System.IO.MemoryStream())
            {
                using (var writer = new Utf8JsonWriter(ms))
                {
                    writer.WriteStartObject();
                    writer.WriteNumber("v", 1);
                    writeBody(writer);
                    writer.WriteEndObject();
                }
                ms.WriteByte((byte)'\n');
                payloadBytes = ms.ToArray();
                if (sensitive && ms.TryGetBuffer(out var seg) && seg.Array != null)
                {
                    Array.Clear(seg.Array, 0, seg.Array.Length);
                }
            }

            using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(appCt);
            timeoutCts.CancelAfter(timeout);
            CancellationToken ct = timeoutCts.Token;

            var psi = new ProcessStartInfo
            {
                FileName = pythonExe,
                WorkingDirectory = baseDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardInputEncoding = Utf8NoBom,
                StandardOutputEncoding = Utf8NoBom,
                StandardErrorEncoding = Utf8NoBom
            };
            psi.ArgumentList.Add("-I");
            psi.ArgumentList.Add("-B");
            psi.ArgumentList.Add(scriptPath);

            Process? proc = null;
            try
            {
                proc = Process.Start(psi);
                if (proc == null)
                {
                    return CoreResult<JsonDocument>.Fail("无法启动核心子进程。");
                }

                Task<string> stderrTask = proc.StandardError.ReadToEndAsync();

                await proc.StandardInput.BaseStream.WriteAsync(payloadBytes.AsMemory(0, payloadBytes.Length), ct).ConfigureAwait(false);
                await proc.StandardInput.BaseStream.FlushAsync(ct).ConfigureAwait(false);
                proc.StandardInput.Close();

                if (sensitive)
                {
                    Array.Clear(payloadBytes, 0, payloadBytes.Length);
                    payloadBytes = Array.Empty<byte>();
                }

                string? responseLine = null;
                while (true)
                {
                    string? line = await proc.StandardOutput.ReadLineAsync(ct).ConfigureAwait(false);
                    if (line == null) break;
                    string trimmed = line.Trim();
                    if (trimmed.Length > 0)
                    {
                        responseLine = trimmed;
                        break;
                    }
                }

                if (string.IsNullOrEmpty(responseLine))
                {
                    string errText = "";
                    try
                    {
                        var finished = await Task.WhenAny(stderrTask, Task.Delay(800, CancellationToken.None)).ConfigureAwait(false);
                        if (finished == stderrTask)
                        {
                            errText = (await stderrTask.ConfigureAwait(false)).Trim();
                        }
                    }
                    catch
                    {
                        // 忽略读取 stderr 异常
                    }

                    if (errText.Length > 240) errText = errText.Substring(errText.Length - 240);
                    return CoreResult<JsonDocument>.Fail(
                        string.IsNullOrWhiteSpace(errText)
                            ? "核心未返回任何数据，请检查 core\\legion.py 运行状态。"
                            : "核心进程报错：" + errText);
                }

                // 给子进程短暂退出窗口，但不因可能唤起的客户端继承句柄而永久阻塞
                try
                {
                    using var exitWaitCts = new CancellationTokenSource(400);
                    await proc.WaitForExitAsync(exitWaitCts.Token).ConfigureAwait(false);
                }
                catch
                {
                    // 已读完完整 JSON 行，允许返回
                }

                try
                {
                    var doc = JsonDocument.Parse(responseLine);
                    return CoreResult<JsonDocument>.Success(doc);
                }
                catch (JsonException)
                {
                    return CoreResult<JsonDocument>.Fail("核心返回了无法解析的 JSON 内容。");
                }
            }
            catch (OperationCanceledException)
            {
                TryKillProcess(proc);
                if (appCt.IsCancellationRequested)
                {
                    return CoreResult<JsonDocument>.Fail("程序正在退出，已中止请求。");
                }
                return CoreResult<JsonDocument>.Fail("等待核心响应超时，请稍后重试。");
            }
            catch (Exception ex)
            {
                TryKillProcess(proc);
                return CoreResult<JsonDocument>.Fail("调用核心失败：" + ex.Message);
            }
            finally
            {
                if (sensitive && payloadBytes.Length > 0)
                {
                    Array.Clear(payloadBytes, 0, payloadBytes.Length);
                }
                proc?.Dispose();
            }
        }

        private static void TryKillProcess(Process? proc)
        {
            if (proc == null) return;
            try
            {
                if (!proc.HasExited)
                {
                    proc.Kill();
                }
            }
            catch
            {
                // 忽略清理异常
            }
        }

        private static LegionState ParseState(JsonElement data)
        {
            var members = new List<MemberInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("members", out var mArr) &&
                mArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in mArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    members.Add(new MemberInfo
                    {
                        Id = GetString(item, "id"),
                        Name = GetString(item, "name"),
                        Source = GetString(item, "source"),
                        Model = GetString(item, "model"),
                        Family = GetString(item, "family"),
                        Roles = GetStringList(item, "roles"),
                        Caps = GetStringList(item, "caps"),
                        Enabled = GetBool(item, "enabled", false),
                        Verified = GetBool(item, "verified", false)
                    });
                }
            }

            var sources = new List<SourceInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("sources", out var sArr) &&
                sArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in sArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    sources.Add(new SourceInfo
                    {
                        Id = GetString(item, "id"),
                        Name = GetString(item, "name"),
                        Kind = GetString(item, "kind"),
                        Endpoint = GetString(item, "endpoint"),
                        Limit = GetInt(item, "limit", 3),
                        Quota = GetString(item, "quota", "未知")
                    });
                }
            }

            var jobs = new List<JobInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("jobs", out var jArr) &&
                jArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in jArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    jobs.Add(new JobInfo
                    {
                        Id = GetString(item, "id"),
                        Name = GetString(item, "name"),
                        Status = GetString(item, "status"),
                        Answer = GetString(item, "answer"),
                        Model = GetString(item, "model"),
                        Kind = GetString(item, "kind")
                    });
                }
            }

            var tools = new List<ToolInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("tools", out var tArr) &&
                tArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in tArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    tools.Add(new ToolInfo
                    {
                        Kind = GetString(item, "kind"),
                        Name = GetString(item, "name"),
                        Path = GetString(item, "path"),
                        Url = GetString(item, "url")
                    });
                }
            }

            return new LegionState
            {
                Members = members,
                Lead = data.ValueKind == JsonValueKind.Object ? GetString(data, "lead") : "",
                Prefer = data.ValueKind == JsonValueKind.Object ? GetString(data, "prefer") : "",
                Review = data.ValueKind == JsonValueKind.Object ? GetString(data, "review") : "",
                Days = data.ValueKind == JsonValueKind.Object ? GetInt(data, "days", 0) : 0,
                Sources = sources,
                Jobs = jobs,
                Tools = tools
            };
        }

        private static string GetString(JsonElement obj, string prop, string fallback = "")
        {
            if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty(prop, out var val))
            {
                return fallback;
            }
            return val.ValueKind switch
            {
                JsonValueKind.String => val.GetString() ?? fallback,
                JsonValueKind.Number => val.GetRawText(),
                JsonValueKind.True => "true",
                JsonValueKind.False => "false",
                _ => fallback
            };
        }

        private static int GetInt(JsonElement obj, string prop, int fallback)
        {
            if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty(prop, out var val))
            {
                return fallback;
            }
            if (val.ValueKind == JsonValueKind.Number && val.TryGetInt32(out int n)) return n;
            if (val.ValueKind == JsonValueKind.String && int.TryParse(val.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int s)) return s;
            return fallback;
        }

        private static bool GetBool(JsonElement obj, string prop, bool fallback)
        {
            if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty(prop, out var val))
            {
                return fallback;
            }
            return val.ValueKind switch
            {
                JsonValueKind.True => true,
                JsonValueKind.False => false,
                JsonValueKind.String => string.Equals(val.GetString(), "true", StringComparison.OrdinalIgnoreCase),
                JsonValueKind.Number => val.TryGetInt32(out int n) && n != 0,
                _ => fallback
            };
        }

        private static List<string> GetStringList(JsonElement obj, string prop)
        {
            var result = new List<string>();
            if (obj.ValueKind != JsonValueKind.Object ||
                !obj.TryGetProperty(prop, out var arr) ||
                arr.ValueKind != JsonValueKind.Array)
            {
                return result;
            }
            foreach (var item in arr.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String)
                {
                    string? s = item.GetString();
                    if (!string.IsNullOrEmpty(s)) result.Add(s);
                }
                else if (item.ValueKind == JsonValueKind.Number)
                {
                    result.Add(item.GetRawText());
                }
            }
            return result;
        }
    }

    // ======================== 主题与原生控件工厂 ========================

    public enum ButtonTone
    {
        PrimaryBlue,
        Secondary,
        PlainBlue,
        PlainMuted,
        DangerPlain,
        TrackItem,
        TrackActiveWhite,
        TrackActiveBlue
    }

    public static class UiTheme
    {
        public static readonly System.Windows.Media.FontFamily FontMain =
            new System.Windows.Media.FontFamily("Microsoft YaHei UI, Microsoft YaHei, PingFang SC, Segoe UI");

        public static readonly System.Windows.Media.SolidColorBrush PageBg = Brush(0xF2, 0xF5, 0xF9);
        public static readonly System.Windows.Media.SolidColorBrush CardBg = Brush(0xFF, 0xFF, 0xFF);
        public static readonly System.Windows.Media.SolidColorBrush CardBorder = Brush(0xDA, 0xE1, 0xE9);
        public static readonly System.Windows.Media.SolidColorBrush FloatBg = Brush(0xF7, 0xF8, 0xFA);
        public static readonly System.Windows.Media.SolidColorBrush FloatBorder = Brush(0xC5, 0xCD, 0xD7);
        public static readonly System.Windows.Media.SolidColorBrush FloatLine = Brush(0xDF, 0xE3, 0xE9);
        public static readonly System.Windows.Media.SolidColorBrush Line = Brush(0xE4, 0xE9, 0xEE);
        public static readonly System.Windows.Media.SolidColorBrush TableHeadBg = Brush(0xF6, 0xF8, 0xFA);
        public static readonly System.Windows.Media.SolidColorBrush TableHeadFg = Brush(0x56, 0x65, 0x7A);

        public static readonly System.Windows.Media.SolidColorBrush Ink = Brush(0x17, 0x26, 0x3B);
        public static readonly System.Windows.Media.SolidColorBrush Sub = Brush(0x63, 0x72, 0x87);
        public static readonly System.Windows.Media.SolidColorBrush Note = Brush(0x52, 0x62, 0x76);

        public static readonly System.Windows.Media.SolidColorBrush Blue = Brush(0x14, 0x67, 0xCE);
        public static readonly System.Windows.Media.SolidColorBrush BlueHover = Brush(0x08, 0x57, 0xB7);
        public static readonly System.Windows.Media.SolidColorBrush BlueSoftBg = Brush(0xE8, 0xF1, 0xFD);
        public static readonly System.Windows.Media.SolidColorBrush BlueSoftBorder = Brush(0xBF, 0xD7, 0xF8);

        public static readonly System.Windows.Media.SolidColorBrush InputBorder = Brush(0xDC, 0xE2, 0xEA);
        public static readonly System.Windows.Media.SolidColorBrush InputHoverBorder = Brush(0x93, 0xAE, 0xD2);
        public static readonly System.Windows.Media.SolidColorBrush TrackBg = Brush(0xE2, 0xE5, 0xE9);
        public static readonly System.Windows.Media.SolidColorBrush MeterTrack = Brush(0xDC, 0xE3, 0xEE);
        public static readonly System.Windows.Media.SolidColorBrush MeterFill = Brush(0x35, 0x6F, 0xCD);

        public static readonly System.Windows.Media.SolidColorBrush SwitchOn = Brush(0x21, 0x80, 0x63);
        public static readonly System.Windows.Media.SolidColorBrush SwitchOff = Brush(0xCE, 0xD5, 0xDF);

        public static readonly System.Windows.Media.SolidColorBrush GreenFg = Brush(0x15, 0x70, 0x51);
        public static readonly System.Windows.Media.SolidColorBrush GreenBg = Brush(0xE6, 0xF6, 0xEF);
        public static readonly System.Windows.Media.SolidColorBrush WarnFg = Brush(0x9A, 0x45, 0x0E);
        public static readonly System.Windows.Media.SolidColorBrush WarnBg = Brush(0xFF, 0xF6, 0xEB);
        public static readonly System.Windows.Media.SolidColorBrush WarnBorder = Brush(0xF8, 0xD5, 0xA8);
        public static readonly System.Windows.Media.SolidColorBrush ErrFg = Brush(0xB4, 0x23, 0x18);
        public static readonly System.Windows.Media.SolidColorBrush ErrBg = Brush(0xFE, 0xF2, 0xF2);
        public static readonly System.Windows.Media.SolidColorBrush ErrBorder = Brush(0xFD, 0xC6, 0xC6);
        public static readonly System.Windows.Media.SolidColorBrush Backdrop = BrushArgb(0x66, 0x17, 0x2B, 0x45);

        public static System.Windows.Media.SolidColorBrush Brush(byte r, byte g, byte b)
        {
            var br = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(r, g, b));
            br.Freeze();
            return br;
        }

        public static System.Windows.Media.SolidColorBrush BrushArgb(byte a, byte r, byte g, byte b)
        {
            var br = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromArgb(a, r, g, b));
            br.Freeze();
            return br;
        }

        public static (System.Windows.Media.SolidColorBrush Bg, System.Windows.Media.SolidColorBrush Fg, string Icon) GetAvatarPalette(string family, string name)
        {
            string key = (family + " " + name).ToLowerInvariant();
            string icon = BuildShortIcon(name, family);
            if (key.Contains("gpt") || key.Contains("openai") || key.Contains("codex") || key.Contains("o1") || key.Contains("o3"))
            {
                return (Brush(0xDC, 0xF4, 0xEB), Brush(0x16, 0x78, 0x5A), icon);
            }
            if (key.Contains("claude") || key.Contains("anthropic"))
            {
                return (Brush(0xFC, 0xEB, 0xE1), Brush(0xAD, 0x52, 0x27), icon);
            }
            if (key.Contains("gemini") || key.Contains("google"))
            {
                return (Brush(0xE2, 0xEB, 0xFF), Brush(0x27, 0x5A, 0xC9), icon);
            }
            if (key.Contains("deepseek"))
            {
                return (Brush(0xE7, 0xEA, 0xFF), Brush(0x46, 0x55, 0xBE), icon);
            }
            if (key.Contains("qwen") || key.Contains("千问") || key.Contains("通义"))
            {
                return (Brush(0xEE, 0xE8, 0xFE), Brush(0x69, 0x3A, 0xBD), icon);
            }
            return (Brush(0xF9, 0xEB, 0xCF), Brush(0x87, 0x55, 0x12), icon);
        }

        private static string BuildShortIcon(string name, string family)
        {
            string src = !string.IsNullOrWhiteSpace(name) ? name.Trim() : family.Trim();
            if (string.IsNullOrEmpty(src)) return "AI";
            char first = src[0];
            if (first > 127)
            {
                return first.ToString();
            }
            return char.ToUpperInvariant(first).ToString();
        }

        public static System.Windows.Controls.Border MakeLogoMark(double size, double cornerRadius)
        {
            var path = new System.Windows.Shapes.Path
            {
                Data = System.Windows.Media.Geometry.Parse("M 4.5,9 L 10,5 L 15.5,9 M 4.5,14 L 10,10 L 15.5,14"),
                Stroke = System.Windows.Media.Brushes.White,
                StrokeThickness = 1.8,
                StrokeStartLineCap = System.Windows.Media.PenLineCap.Round,
                StrokeEndLineCap = System.Windows.Media.PenLineCap.Round,
                StrokeLineJoin = System.Windows.Media.PenLineJoin.Round,
                Stretch = System.Windows.Media.Stretch.Uniform,
                Margin = new System.Windows.Thickness(size * 0.18)
            };
            return new System.Windows.Controls.Border
            {
                Width = size,
                Height = size,
                CornerRadius = new System.Windows.CornerRadius(cornerRadius),
                Background = Blue,
                Child = path,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
        }

        public static System.Windows.Controls.TextBlock MakeText(
            string text,
            double size = 14,
            System.Windows.FontWeight? weight = null,
            System.Windows.Media.Brush? fg = null,
            bool wrap = false)
        {
            return new System.Windows.Controls.TextBlock
            {
                Text = text,
                FontFamily = FontMain,
                FontSize = size,
                FontWeight = weight ?? System.Windows.FontWeights.Normal,
                Foreground = fg ?? Ink,
                TextWrapping = wrap ? System.Windows.TextWrapping.Wrap : System.Windows.TextWrapping.NoWrap,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
        }

        public static System.Windows.Controls.TextBox MakeTextBox(string initial = "", bool multiline = false, double minHeight = 34)
        {
            var tb = new System.Windows.Controls.TextBox
            {
                Text = initial,
                FontFamily = FontMain,
                FontSize = 13.5,
                Foreground = Ink,
                Background = CardBg,
                BorderBrush = InputBorder,
                BorderThickness = new System.Windows.Thickness(1),
                Padding = new System.Windows.Thickness(9, 6, 9, 6),
                MinHeight = minHeight,
                AcceptsReturn = multiline,
                TextWrapping = multiline ? System.Windows.TextWrapping.Wrap : System.Windows.TextWrapping.NoWrap,
                VerticalContentAlignment = multiline ? System.Windows.VerticalAlignment.Top : System.Windows.VerticalAlignment.Center,
                VerticalScrollBarVisibility = multiline ? System.Windows.Controls.ScrollBarVisibility.Auto : System.Windows.Controls.ScrollBarVisibility.Hidden
            };
            return tb;
        }

        public static System.Windows.Controls.ComboBox MakeComboBox(double minWidth = 120, bool editable = false)
        {
            return new System.Windows.Controls.ComboBox
            {
                FontFamily = FontMain,
                FontSize = 13,
                Foreground = Ink,
                Background = CardBg,
                BorderBrush = InputBorder,
                BorderThickness = new System.Windows.Thickness(1),
                Padding = new System.Windows.Thickness(8, 5, 8, 5),
                MinWidth = minWidth,
                IsEditable = editable,
                VerticalContentAlignment = System.Windows.VerticalAlignment.Center
            };
        }

        public static System.Windows.Controls.Button MakeButton(
            string content,
            ButtonTone tone = ButtonTone.Secondary,
            double fontSize = 13.5,
            System.Windows.Thickness? padding = null,
            double cornerRadius = 8)
        {
            var btn = new System.Windows.Controls.Button
            {
                Content = content,
                FontFamily = FontMain,
                FontSize = fontSize,
                Cursor = System.Windows.Input.Cursors.Hand,
                Padding = padding ?? new System.Windows.Thickness(12, 6, 12, 6)
            };
            ApplyButtonTone(btn, tone, cornerRadius);
            return btn;
        }

        public static void ApplyButtonTone(System.Windows.Controls.Button btn, ButtonTone tone, double cornerRadius = 8)
        {
            System.Windows.Media.Brush bg;
            System.Windows.Media.Brush hoverBg;
            System.Windows.Media.Brush fg;
            System.Windows.Media.Brush border;
            System.Windows.Thickness borderThickness = new System.Windows.Thickness(1);
            System.Windows.FontWeight weight = System.Windows.FontWeights.Medium;

            switch (tone)
            {
                case ButtonTone.PrimaryBlue:
                    bg = Blue;
                    hoverBg = BlueHover;
                    fg = System.Windows.Media.Brushes.White;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    weight = System.Windows.FontWeights.SemiBold;
                    break;
                case ButtonTone.PlainBlue:
                    bg = System.Windows.Media.Brushes.Transparent;
                    hoverBg = BlueSoftBg;
                    fg = Blue;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    break;
                case ButtonTone.PlainMuted:
                    bg = System.Windows.Media.Brushes.Transparent;
                    hoverBg = Brush(0xEA, 0xEE, 0xF4);
                    fg = Sub;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    break;
                case ButtonTone.DangerPlain:
                    bg = System.Windows.Media.Brushes.Transparent;
                    hoverBg = ErrBg;
                    fg = ErrFg;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    break;
                case ButtonTone.TrackItem:
                    bg = System.Windows.Media.Brushes.Transparent;
                    hoverBg = Brush(0xEC, 0xEF, 0xF4);
                    fg = Ink;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    cornerRadius = 7;
                    break;
                case ButtonTone.TrackActiveWhite:
                    bg = CardBg;
                    hoverBg = CardBg;
                    fg = Ink;
                    border = Brush(0xD5, 0xDC, 0xE6);
                    weight = System.Windows.FontWeights.SemiBold;
                    cornerRadius = 7;
                    break;
                case ButtonTone.TrackActiveBlue:
                    bg = Blue;
                    hoverBg = BlueHover;
                    fg = System.Windows.Media.Brushes.White;
                    border = System.Windows.Media.Brushes.Transparent;
                    borderThickness = new System.Windows.Thickness(0);
                    weight = System.Windows.FontWeights.SemiBold;
                    cornerRadius = 7;
                    break;
                default:
                    bg = CardBg;
                    hoverBg = Brush(0xF5, 0xF8, 0xFC);
                    fg = Ink;
                    border = InputBorder;
                    break;
            }

            btn.Background = bg;
            btn.Foreground = fg;
            btn.BorderBrush = border;
            btn.BorderThickness = borderThickness;
            btn.FontWeight = weight;

            var tpl = new System.Windows.Controls.ControlTemplate(typeof(System.Windows.Controls.Button));
            var bd = new System.Windows.FrameworkElementFactory(typeof(System.Windows.Controls.Border));
            bd.Name = "Bd";
            bd.SetBinding(System.Windows.Controls.Border.BackgroundProperty,
                new System.Windows.Data.Binding("Background") { RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent });
            bd.SetBinding(System.Windows.Controls.Border.BorderBrushProperty,
                new System.Windows.Data.Binding("BorderBrush") { RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent });
            bd.SetBinding(System.Windows.Controls.Border.BorderThicknessProperty,
                new System.Windows.Data.Binding("BorderThickness") { RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent });
            bd.SetBinding(System.Windows.Controls.Border.PaddingProperty,
                new System.Windows.Data.Binding("Padding") { RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent });
            bd.SetValue(System.Windows.Controls.Border.CornerRadiusProperty, new System.Windows.CornerRadius(cornerRadius));

            var cp = new System.Windows.FrameworkElementFactory(typeof(System.Windows.Controls.ContentPresenter));
            cp.SetValue(System.Windows.FrameworkElement.HorizontalAlignmentProperty, System.Windows.HorizontalAlignment.Center);
            cp.SetValue(System.Windows.FrameworkElement.VerticalAlignmentProperty, System.Windows.VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var hoverTrigger = new System.Windows.Trigger
            {
                Property = System.Windows.UIElement.IsMouseOverProperty,
                Value = true
            };
            hoverTrigger.Setters.Add(new System.Windows.Setter(System.Windows.Controls.Border.BackgroundProperty, hoverBg, "Bd"));
            if (tone == ButtonTone.Secondary)
            {
                hoverTrigger.Setters.Add(new System.Windows.Setter(System.Windows.Controls.Border.BorderBrushProperty, InputHoverBorder, "Bd"));
            }
            tpl.Triggers.Add(hoverTrigger);

            var disabledTrigger = new System.Windows.Trigger
            {
                Property = System.Windows.UIElement.IsEnabledProperty,
                Value = false
            };
            disabledTrigger.Setters.Add(new System.Windows.Setter(System.Windows.UIElement.OpacityProperty, 0.48));
            tpl.Triggers.Add(disabledTrigger);

            btn.Template = tpl;
        }

        public static bool TryCopyClipboard(string text)
        {
            try
            {
                System.Windows.Clipboard.SetDataObject(text ?? "", true);
                return true;
            }
            catch
            {
                try
                {
                    System.Windows.Clipboard.SetText(text ?? "");
                    return true;
                }
                catch
                {
                    return false;
                }
            }
        }

        public static string FormatKindLabel(string kind)
        {
            return kind switch
            {
                "work" => "执行",
                "review" => "审稿",
                "critic" => "挑刺",
                "blind" => "双盲",
                _ => string.IsNullOrWhiteSpace(kind) ? "任务" : kind
            };
        }

        public static bool IsRunningStatus(string status)
        {
            if (string.IsNullOrWhiteSpace(status)) return false;
            return status.Contains("运行", StringComparison.Ordinal) ||
                   status.Contains("执行", StringComparison.Ordinal) ||
                   status.Contains("排队", StringComparison.Ordinal) ||
                   status.Contains("进行", StringComparison.Ordinal) ||
                   status.Contains("处理", StringComparison.Ordinal) ||
                   status.Contains("提交", StringComparison.Ordinal);
        }

        public static bool IsPendingResolveStatus(string status)
        {
            if (string.IsNullOrWhiteSpace(status)) return false;
            return status.Contains("核查", StringComparison.Ordinal);
        }
    }

    public sealed class PillSwitch : System.Windows.Controls.Border
    {
        private readonly System.Windows.Controls.Border _knob;
        private bool _isOn;

        public event Action<bool>? Toggled;

        public bool IsOn => _isOn;

        public PillSwitch(bool initial = false)
        {
            Width = 36;
            Height = 20;
            CornerRadius = new System.Windows.CornerRadius(10);
            Cursor = System.Windows.Input.Cursors.Hand;
            Focusable = true;
            VerticalAlignment = System.Windows.VerticalAlignment.Center;
            HorizontalAlignment = System.Windows.HorizontalAlignment.Center;

            _knob = new System.Windows.Controls.Border
            {
                Width = 14,
                Height = 14,
                CornerRadius = new System.Windows.CornerRadius(7),
                Background = System.Windows.Media.Brushes.White,
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Margin = new System.Windows.Thickness(3, 0, 3, 0)
            };
            Child = _knob;

            SetSilently(initial);

            MouseLeftButtonDown += (_, e) =>
            {
                if (!IsEnabled) return;
                e.Handled = true;
                bool next = !_isOn;
                SetSilently(next);
                Toggled?.Invoke(next);
            };

            KeyDown += (_, e) =>
            {
                if (!IsEnabled) return;
                if (e.Key == System.Windows.Input.Key.Space || e.Key == System.Windows.Input.Key.Enter)
                {
                    e.Handled = true;
                    bool next = !_isOn;
                    SetSilently(next);
                    Toggled?.Invoke(next);
                }
            };
        }

        public void SetSilently(bool on)
        {
            _isOn = on;
            Background = on ? UiTheme.SwitchOn : UiTheme.SwitchOff;
            _knob.HorizontalAlignment = on ? System.Windows.HorizontalAlignment.Right : System.Windows.HorizontalAlignment.Left;
        }
    }

    // ======================== 状态与业务协调器 ========================

    public sealed class LegionController
    {
        private readonly CoreClient _client = new CoreClient();
        private readonly CancellationTokenSource _shutdownCts = new CancellationTokenSource();
        private readonly System.Windows.Threading.DispatcherTimer _pollTimer;

        private FloatingWindow? _floatingWindow;
        private ManageWindow? _manageWindow;

        private int _refreshBusy;
        private int _refreshQueued;
        private bool _firstLoadDone;
        private int _localSeq;

        public LegionState State { get; private set; } = new LegionState();
        public bool HasLoadedOnce => _firstLoadDone;
        public string LastError { get; private set; } = "";
        public string NoticeMessage { get; private set; } = "";
        public List<LocalPendingRun> PendingRuns { get; } = new List<LocalPendingRun>();

        public event Action? StateUpdated;
        public event Action? BannerUpdated;

        public LegionController()
        {
            _pollTimer = new System.Windows.Threading.DispatcherTimer
            {
                Interval = TimeSpan.FromSeconds(6)
            };
            _pollTimer.Tick += async (_, _) =>
            {
                await RefreshStateAsync(isManual: false);
                if (State.Sources.Count > 0) await _client.PollQuota(ShutdownToken);
            };
        }

        public CoreClient Client => _client;
        public CancellationToken ShutdownToken => _shutdownCts.Token;

        public void AttachFloatingWindow(FloatingWindow window)
        {
            _floatingWindow = window;
        }

        public void ShowFloatingWindow()
        {
            RunOnUi(() =>
            {
                if (_floatingWindow == null) return;
                if (_floatingWindow.WindowState == System.Windows.WindowState.Minimized)
                {
                    _floatingWindow.WindowState = System.Windows.WindowState.Normal;
                }
                _floatingWindow.Show();
                _floatingWindow.Activate();
            });
        }

        public async Task InitializeAsync()
        {
            await RefreshStateAsync(isManual: true);
            _pollTimer.Start();

            // 首次空名单自动显示独立管理窗口（若首次状态读取报错也打开方便排查）
            if (State.Members.Count == 0 || !string.IsNullOrEmpty(LastError))
            {
                OpenManageWindow(openAddDialog: false);
            }
        }

        public void Shutdown()
        {
            _pollTimer.Stop();
            try
            {
                _shutdownCts.Cancel();
            }
            catch
            {
                // 忽略取消异常
            }
        }

        public void OpenManageWindow(bool openAddDialog = false)
        {
            RunOnUi(() =>
            {
                if (_manageWindow == null || !_manageWindow.IsLoaded)
                {
                    _manageWindow = new ManageWindow(this);
                    _manageWindow.Closed += (_, _) => _manageWindow = null;
                    _manageWindow.Show();
                }
                else
                {
                    if (_manageWindow.WindowState == System.Windows.WindowState.Minimized)
                    {
                        _manageWindow.WindowState = System.Windows.WindowState.Normal;
                    }
                    _manageWindow.Show();
                    _manageWindow.Activate();
                }

                if (openAddDialog)
                {
                    _manageWindow.OpenAddMemberModal();
                }
            });
        }

        public void ReportError(string error)
        {
            RunOnUi(() =>
            {
                LastError = error;
                BannerUpdated?.Invoke();
            });
        }

        public void ClearError()
        {
            RunOnUi(() =>
            {
                LastError = "";
                BannerUpdated?.Invoke();
            });
        }

        public void SetNotice(string notice)
        {
            RunOnUi(() =>
            {
                NoticeMessage = notice;
                BannerUpdated?.Invoke();
            });
        }

        public async Task RefreshStateAsync(bool isManual)
        {
            if (_shutdownCts.IsCancellationRequested) return;

            if (Interlocked.CompareExchange(ref _refreshBusy, 1, 0) != 0)
            {
                if (isManual)
                {
                    Interlocked.Exchange(ref _refreshQueued, 1);
                }
                return;
            }

            try
            {
                do
                {
                    Interlocked.Exchange(ref _refreshQueued, 0);
                    var res = await _client.GetStateAsync(_shutdownCts.Token);
                    RunOnUi(() =>
                    {
                        _firstLoadDone = true;
                        if (res.Ok && res.Data != null)
                        {
                            State = res.Data;
                            CleanupBoundLocalRuns(res.Data.Jobs);
                            if (isManual)
                            {
                                LastError = "";
                            }
                            StateUpdated?.Invoke();
                            BannerUpdated?.Invoke();
                        }
                        else if (isManual || string.IsNullOrEmpty(LastError))
                        {
                            LastError = res.Error;
                            StateUpdated?.Invoke();
                            BannerUpdated?.Invoke();
                        }
                    });
                }
                while (Interlocked.CompareExchange(ref _refreshQueued, 0, 1) == 1 && !_shutdownCts.IsCancellationRequested);
            }
            finally
            {
                Interlocked.Exchange(ref _refreshBusy, 0);
            }
        }

        private void CleanupBoundLocalRuns(List<JobInfo> serverJobs)
        {
            if (PendingRuns.Count == 0) return;
            var serverIds = new HashSet<string>(StringComparer.Ordinal);
            for (int i = 0; i < serverJobs.Count; i++)
            {
                if (!string.IsNullOrEmpty(serverJobs[i].Id))
                {
                    serverIds.Add(serverJobs[i].Id);
                }
            }
            for (int i = PendingRuns.Count - 1; i >= 0; i--)
            {
                var p = PendingRuns[i];
                if (!string.IsNullOrEmpty(p.BoundJobId) && serverIds.Contains(p.BoundJobId))
                {
                    PendingRuns.RemoveAt(i);
                }
            }
        }

        public async Task<bool> ExecuteMutationAsync(Func<CancellationToken, Task<CoreResult<bool>>> action, string? successNotice = null)
        {
            var res = await action(_shutdownCts.Token);
            if (!res.Ok)
            {
                ReportError(res.Error);
                await RefreshStateAsync(isManual: false);
                return false;
            }

            ClearError();
            if (!string.IsNullOrEmpty(successNotice))
            {
                SetNotice(successNotice);
            }
            await RefreshStateAsync(isManual: true);
            return true;
        }

        public void SubmitConfirmedTicketAsync(string ticket, string promptSnippet, string kind, string requestedModelHint)
        {
            int seq = Interlocked.Increment(ref _localSeq);
            string cleanSnippet = promptSnippet.Replace("\r", " ").Replace("\n", " ").Trim();
            if (cleanSnippet.Length > 26) cleanSnippet = cleanSnippet.Substring(0, 26) + "…";

            var pending = new LocalPendingRun
            {
                LocalId = "local_" + seq.ToString(CultureInfo.InvariantCulture),
                Title = string.IsNullOrEmpty(cleanSnippet) ? "异步工单 #" + seq : cleanSnippet,
                Kind = kind,
                RequestedModel = requestedModelHint,
                Status = "运行中（异步等待返回）",
                Answer = "工单已提交后台执行，可继续在本窗口派发其他工单…"
            };

            RunOnUi(() =>
            {
                PendingRuns.Insert(0, pending);
                NoticeMessage = "已提交异步执行，可在下方历史查看进度，同时可继续派下一单。";
                StateUpdated?.Invoke();
                BannerUpdated?.Invoke();
            });

            _ = Task.Run(async () =>
            {
                // 延迟触发一次状态拉取，以便尽早同步服务端创建的运行中工单编号
                _ = Task.Run(async () =>
                {
                    try
                    {
                        await Task.Delay(500, _shutdownCts.Token).ConfigureAwait(false);
                        await RefreshStateAsync(isManual: false).ConfigureAwait(false);
                    }
                    catch
                    {
                        // 忽略
                    }
                });

                var runRes = await _client.RunTicketAsync(ticket, _shutdownCts.Token).ConfigureAwait(false);

                RunOnUi(() =>
                {
                    pending.Finished = true;
                    if (runRes.Ok && runRes.Data != null)
                    {
                        pending.Failed = false;
                        pending.BoundJobId = runRes.Data.Id;
                        pending.Status = "已完成";
                        pending.Answer = runRes.Data.Answer;
                    }
                    else
                    {
                        pending.Failed = true;
                        pending.Status = "执行失败";
                        pending.Answer = runRes.Error;
                        LastError = "工单执行失败：" + runRes.Error;
                    }
                    StateUpdated?.Invoke();
                    BannerUpdated?.Invoke();
                });

                await RefreshStateAsync(isManual: true).ConfigureAwait(false);
            });
        }

        private static void RunOnUi(Action action)
        {
            var app = System.Windows.Application.Current;
            if (app == null) return;
            if (app.Dispatcher.CheckAccess())
            {
                action();
            }
            else
            {
                app.Dispatcher.Invoke(action);
            }
        }
    }

    // ======================== 320宽置顶可收起悬浮窗 ========================

    public sealed class FloatingWindow : System.Windows.Window
    {
        private readonly LegionController _controller;

        private readonly System.Windows.Controls.Button _collapseBtn;
        private readonly System.Windows.Controls.Border _collapsedBar;
        private readonly System.Windows.Controls.TextBlock _collapsedSummaryText;
        private readonly System.Windows.Controls.ScrollViewer _expandedScroll;

        private readonly System.Windows.Controls.Border _warnBanner;
        private readonly System.Windows.Controls.TextBlock _warnBannerText;
        private readonly System.Windows.Controls.Border _errBanner;
        private readonly System.Windows.Controls.TextBlock _errBannerText;

        private readonly System.Windows.Controls.WrapPanel _leadersPanel;
        private readonly System.Windows.Controls.TextBlock _leadHintText;
        private readonly System.Windows.Controls.WrapPanel _workersPanel;
        private readonly System.Windows.Controls.ComboBox _daysCombo;
        private readonly System.Windows.Controls.StackPanel _metersPanel;
        private readonly System.Windows.Controls.TextBlock _taskStatusText;
        private readonly System.Windows.Controls.TextBlock _taskSubText;

        private bool _isCollapsed;
        private bool _suppressDaysEvent;
        private string _lastLeadersSig = "";
        private string _lastWorkersSig = "";
        private string _lastMetersSig = "";

        private static readonly int[] DayValues = new[] { 0, 1, 3, 7 };
        private static readonly string[] DayLabels = new[] { "长期", "1 天", "3 天", "7 天" };

        public FloatingWindow(LegionController controller)
        {
            _controller = controller;

            Title = "AI 军团 · 悬浮窗";
            Width = 320;
            SizeToContent = System.Windows.SizeToContent.Height;
            Topmost = true;
            WindowStyle = System.Windows.WindowStyle.None;
            ResizeMode = System.Windows.ResizeMode.NoResize;
            AllowsTransparency = true;
            Background = System.Windows.Media.Brushes.Transparent;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;

            var workArea = System.Windows.SystemParameters.WorkArea;
            WindowStartupLocation = System.Windows.WindowStartupLocation.Manual;
            Left = Math.Max(workArea.Left + 16, workArea.Right - 344);
            Top = Math.Max(workArea.Top + 16, workArea.Top + 36);

            var outer = new System.Windows.Controls.Border
            {
                Width = 320,
                Background = UiTheme.FloatBg,
                BorderBrush = UiTheme.FloatBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(15),
                Padding = new System.Windows.Thickness(14, 0, 14, 0)
            };

            var rootStack = new System.Windows.Controls.StackPanel();

            // 顶部可拖动标题栏
            var headerGrid = new System.Windows.Controls.Grid
            {
                Margin = new System.Windows.Thickness(0, 11, 0, 11),
                Background = System.Windows.Media.Brushes.Transparent
            };
            headerGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            headerGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var brandRow = new System.Windows.Controls.StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            brandRow.Children.Add(UiTheme.MakeLogoMark(21, 6));
            var titleText = UiTheme.MakeText("AI 军团", 14.5, System.Windows.FontWeights.Bold);
            titleText.Margin = new System.Windows.Thickness(8, 0, 6, 0);
            brandRow.Children.Add(titleText);
            brandRow.Children.Add(UiTheme.MakeText("开源版", 12, System.Windows.FontWeights.Normal, UiTheme.Sub));
            System.Windows.Controls.Grid.SetColumn(brandRow, 0);
            headerGrid.Children.Add(brandRow);

            var winActions = new System.Windows.Controls.StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            _collapseBtn = UiTheme.MakeButton("收起 ▲", ButtonTone.PlainMuted, 12, new System.Windows.Thickness(7, 3, 7, 3));
            _collapseBtn.Click += (_, _) => ToggleCollapse();
            winActions.Children.Add(_collapseBtn);

            var quitBtn = UiTheme.MakeButton("退出", ButtonTone.PlainMuted, 12, new System.Windows.Thickness(7, 3, 7, 3));
            quitBtn.Margin = new System.Windows.Thickness(2, 0, 0, 0);
            quitBtn.ToolTip = "关闭悬浮窗并退出程序";
            quitBtn.Click += (_, _) => System.Windows.Application.Current?.Shutdown();
            winActions.Children.Add(quitBtn);

            System.Windows.Controls.Grid.SetColumn(winActions, 1);
            headerGrid.Children.Add(winActions);

            outer.MouseLeftButtonDown += (_, e) =>
            {
                if (e.ButtonState == System.Windows.Input.MouseButtonState.Pressed &&
                    !IsInteractiveElement(e.OriginalSource as System.Windows.DependencyObject))
                {
                    try { DragMove(); } catch { }
                }
            };

            rootStack.Children.Add(headerGrid);
            rootStack.Children.Add(MakeDivider());

            // 收起态紧凑摘要栏
            var collapsedGrid = new System.Windows.Controls.Grid();
            collapsedGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            collapsedGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            _collapsedSummaryText = UiTheme.MakeText("加载状态中…", 12.5, System.Windows.FontWeights.Normal, UiTheme.Note);
            _collapsedSummaryText.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis;
            System.Windows.Controls.Grid.SetColumn(_collapsedSummaryText, 0);
            collapsedGrid.Children.Add(_collapsedSummaryText);

            var quickManageBtn = UiTheme.MakeButton("管理", ButtonTone.PlainBlue, 12.5, new System.Windows.Thickness(8, 3, 8, 3));
            quickManageBtn.Click += (_, _) => _controller.OpenManageWindow();
            System.Windows.Controls.Grid.SetColumn(quickManageBtn, 1);
            collapsedGrid.Children.Add(quickManageBtn);

            _collapsedBar = new System.Windows.Controls.Border
            {
                Padding = new System.Windows.Thickness(0, 9, 0, 11),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = collapsedGrid
            };
            rootStack.Children.Add(_collapsedBar);

            // 展开态主体（带最大高度滚动保护）
            var bodyStack = new System.Windows.Controls.StackPanel();

            _warnBannerText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Medium, UiTheme.WarnFg, wrap: true);
            _warnBanner = new System.Windows.Controls.Border
            {
                Background = UiTheme.WarnBg,
                BorderBrush = UiTheme.WarnBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(8),
                Padding = new System.Windows.Thickness(9, 6, 9, 6),
                Margin = new System.Windows.Thickness(0, 10, 0, 0),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = _warnBannerText
            };
            bodyStack.Children.Add(_warnBanner);

            _errBannerText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Normal, UiTheme.ErrFg, wrap: true);
            _errBanner = new System.Windows.Controls.Border
            {
                Background = UiTheme.ErrBg,
                BorderBrush = UiTheme.ErrBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(8),
                Padding = new System.Windows.Thickness(9, 6, 9, 6),
                Margin = new System.Windows.Thickness(0, 8, 0, 0),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = _errBannerText
            };
            bodyStack.Children.Add(_errBanner);

            // 1. 全局主导者
            var leadSection = MakeSectionPanel();
            var leadHeader = MakeSplitRow(
                UiTheme.MakeText("全局主导者", 13.5, System.Windows.FontWeights.SemiBold),
                _leadHintText = UiTheme.MakeText("当前仅一位", 12, System.Windows.FontWeights.Normal, UiTheme.Sub));
            leadSection.Children.Add(leadHeader);

            _leadersPanel = new System.Windows.Controls.WrapPanel();
            leadSection.Children.Add(MakeTrackContainer(_leadersPanel));
            bodyStack.Children.Add(leadSection);
            bodyStack.Children.Add(MakeDivider());

            // 2. 优先执行 + 期限
            var workSection = MakeSectionPanel();
            _daysCombo = UiTheme.MakeComboBox(74, editable: false);
            _daysCombo.FontSize = 12;
            _daysCombo.Padding = new System.Windows.Thickness(6, 3, 6, 3);
            for (int i = 0; i < DayLabels.Length; i++)
            {
                _daysCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = DayLabels[i],
                    Tag = DayValues[i]
                });
            }
            _daysCombo.SelectedIndex = 0;
            _daysCombo.SelectionChanged += async (_, _) =>
            {
                if (_suppressDaysEvent) return;
                int days = GetSelectedDays();
                await SelectRoleFromFloatAsync("prefer", _controller.State.Prefer, days);
            };

            workSection.Children.Add(MakeSplitRow(
                UiTheme.MakeText("优先执行", 13.5, System.Windows.FontWeights.SemiBold),
                _daysCombo));

            _workersPanel = new System.Windows.Controls.WrapPanel();
            workSection.Children.Add(MakeTrackContainer(_workersPanel));
            bodyStack.Children.Add(workSection);
            bodyStack.Children.Add(MakeDivider());

            // 3. 来源额度
            var quotaSection = MakeSectionPanel();
            quotaSection.Children.Add(MakeSplitRow(
                UiTheme.MakeText("剩余额度", 13.5, System.Windows.FontWeights.SemiBold),
                UiTheme.MakeText("按来源显示", 12, System.Windows.FontWeights.Normal, UiTheme.Sub)));
            _metersPanel = new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(0, 4, 0, 0)
            };
            quotaSection.Children.Add(_metersPanel);
            bodyStack.Children.Add(quotaSection);
            bodyStack.Children.Add(MakeDivider());

            // 4. 任务状态 & 打开军团管理
            var footSection = MakeSectionPanel();
            _taskStatusText = UiTheme.MakeText("正在连接核心…", 13, System.Windows.FontWeights.Medium, UiTheme.Ink, wrap: true);
            _taskSubText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            _taskSubText.Margin = new System.Windows.Thickness(0, 3, 0, 10);
            footSection.Children.Add(_taskStatusText);
            footSection.Children.Add(_taskSubText);

            var actionGrid = new System.Windows.Controls.Grid();
            actionGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            actionGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var openManageBtn = UiTheme.MakeButton("打开军团管理", ButtonTone.PrimaryBlue, 13, new System.Windows.Thickness(12, 7, 12, 7));
            openManageBtn.HorizontalAlignment = System.Windows.HorizontalAlignment.Stretch;
            openManageBtn.Click += (_, _) => _controller.OpenManageWindow(openAddDialog: false);
            System.Windows.Controls.Grid.SetColumn(openManageBtn, 0);
            actionGrid.Children.Add(openManageBtn);

            var addQuickBtn = UiTheme.MakeButton("＋ 成员", ButtonTone.Secondary, 13, new System.Windows.Thickness(10, 7, 10, 7));
            addQuickBtn.Margin = new System.Windows.Thickness(8, 0, 0, 0);
            addQuickBtn.Click += (_, _) => _controller.OpenManageWindow(openAddDialog: true);
            System.Windows.Controls.Grid.SetColumn(addQuickBtn, 1);
            actionGrid.Children.Add(addQuickBtn);

            footSection.Children.Add(actionGrid);
            bodyStack.Children.Add(footSection);

            _expandedScroll = new System.Windows.Controls.ScrollViewer
            {
                Focusable = false,
                VerticalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Disabled,
                MaxHeight = Math.Max(360, workArea.Height - 110),
                Content = bodyStack
            };
            rootStack.Children.Add(_expandedScroll);

            outer.Child = rootStack;
            Content = outer;

            _controller.StateUpdated += RenderFromState;
            _controller.BannerUpdated += RenderBanners;
        }

        private void ToggleCollapse()
        {
            _isCollapsed = !_isCollapsed;
            _collapseBtn.Content = _isCollapsed ? "展开 ▼" : "收起 ▲";
            _collapsedBar.Visibility = _isCollapsed ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
            _expandedScroll.Visibility = _isCollapsed ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;
        }

        private int GetSelectedDays()
        {
            if (_daysCombo.SelectedItem is System.Windows.Controls.ComboBoxItem item && item.Tag is int d)
            {
                return d;
            }
            return 0;
        }

        private async Task SelectRoleFromFloatAsync(string role, string memberId, int days)
        {
            if (role == "lead" && !string.IsNullOrEmpty(memberId))
            {
                _leadHintText.Text = "切换中（可能唤起客户端）…";
            }
            await _controller.ExecuteMutationAsync(
                ct => _controller.Client.SelectRoleAsync(role, memberId, days, ct));
            _leadHintText.Text = "当前仅一位";
        }

        private void RenderBanners()
        {
            var st = _controller.State;
            if (_controller.HasLoadedOnce && st.Members.Count == 0)
            {
                _warnBannerText.Text = "暂无成员，请点击下方「＋ 成员」接入第一个模型。";
                _warnBanner.Visibility = System.Windows.Visibility.Visible;
            }
            else if (_controller.HasLoadedOnce && string.IsNullOrEmpty(st.Lead))
            {
                _warnBannerText.Text = "未选择全局主导者，新派单已暂停。";
                _warnBanner.Visibility = System.Windows.Visibility.Visible;
            }
            else
            {
                _warnBanner.Visibility = System.Windows.Visibility.Collapsed;
            }

            if (!string.IsNullOrWhiteSpace(_controller.LastError))
            {
                _errBannerText.Text = _controller.LastError;
                _errBanner.Visibility = System.Windows.Visibility.Visible;
            }
            else
            {
                _errBanner.Visibility = System.Windows.Visibility.Collapsed;
            }
        }

        private void RenderFromState()
        {
            var st = _controller.State;
            RenderBanners();

            // 1. 全局主导候选（启用 + roles 含 lead + caps 含 lead，附带“暂停”空串选项）
            var leadCandidates = st.Members
                .Where(m => m.Enabled && m.HasRole("lead") && m.HasCap("lead"))
                .ToList();

            var leadSigBuilder = new StringBuilder();
            leadSigBuilder.Append("cur=").Append(st.Lead).Append('|');
            for (int i = 0; i < leadCandidates.Count; i++)
            {
                var m = leadCandidates[i];
                leadSigBuilder.Append(m.Id).Append(':').Append(m.Name).Append(':').Append(m.Model).Append(':').Append(m.Verified).Append(';');
            }
            string leadSig = leadSigBuilder.ToString();
            if (!string.Equals(leadSig, _lastLeadersSig, StringComparison.Ordinal))
            {
                _lastLeadersSig = leadSig;
                _leadersPanel.Children.Clear();
                if (leadCandidates.Count == 0)
                {
                    var empty = UiTheme.MakeText("暂无可用主导（请在管理页启用并勾选主导）", 12, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
                    empty.Margin = new System.Windows.Thickness(4, 3, 4, 3);
                    _leadersPanel.Children.Add(empty);
                }
                else
                {
                    var pauseBtn = UiTheme.MakeButton(
                        "暂停",
                        string.IsNullOrEmpty(st.Lead) ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem,
                        12.5,
                        new System.Windows.Thickness(9, 5, 9, 5));
                    pauseBtn.Margin = new System.Windows.Thickness(1);
                    pauseBtn.ToolTip = "暂停全局主导与新派单";
                    pauseBtn.Click += async (_, _) => await SelectRoleFromFloatAsync("lead", "", 0);
                    _leadersPanel.Children.Add(pauseBtn);

                    for (int i = 0; i < leadCandidates.Count; i++)
                    {
                        var m = leadCandidates[i];
                        bool active = string.Equals(m.Id, st.Lead, StringComparison.Ordinal);
                        var btn = UiTheme.MakeButton(
                            m.Name,
                            active ? ButtonTone.TrackActiveBlue : ButtonTone.TrackItem,
                            12.5,
                            new System.Windows.Thickness(10, 5, 10, 5));
                        btn.Margin = new System.Windows.Thickness(1);
                        btn.ToolTip = "请求模型：" + m.Model + (m.Verified ? "（有回执）" : "（未试用）") + " · 选主导可能唤起客户端";
                        string idCopy = m.Id;
                        btn.Click += async (_, _) => await SelectRoleFromFloatAsync("lead", idCopy, 0);
                        _leadersPanel.Children.Add(btn);
                    }
                }
            }

            // 2. 优先执行候选（含“智能”空串 + 启用且具备 work 角色的成员）
            var workCandidates = st.Members
                .Where(m => m.Enabled && m.HasRole("work") && m.HasCap("work"))
                .ToList();

            var workSigBuilder = new StringBuilder();
            workSigBuilder.Append("cur=").Append(st.Prefer).Append('|');
            for (int i = 0; i < workCandidates.Count; i++)
            {
                var m = workCandidates[i];
                workSigBuilder.Append(m.Id).Append(':').Append(m.Name).Append(':').Append(m.Model).Append(':').Append(m.Verified).Append(';');
            }
            string workSig = workSigBuilder.ToString();
            if (!string.Equals(workSig, _lastWorkersSig, StringComparison.Ordinal))
            {
                _lastWorkersSig = workSig;
                _workersPanel.Children.Clear();
                if (workCandidates.Count == 0)
                {
                    var empty = UiTheme.MakeText("暂无可执行成员", 12, System.Windows.FontWeights.Normal, UiTheme.Sub);
                    empty.Margin = new System.Windows.Thickness(4, 3, 4, 3);
                    _workersPanel.Children.Add(empty);
                }
                else
                {
                    bool smartOn = string.IsNullOrEmpty(st.Prefer) || !workCandidates.Any(x => x.Id == st.Prefer);
                    var smartBtn = UiTheme.MakeButton(
                        "智能",
                        smartOn ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem,
                        12.5,
                        new System.Windows.Thickness(10, 5, 10, 5));
                    smartBtn.Margin = new System.Windows.Thickness(1);
                    smartBtn.Click += async (_, _) => await SelectRoleFromFloatAsync("prefer", "", 0);
                    _workersPanel.Children.Add(smartBtn);

                    for (int i = 0; i < workCandidates.Count; i++)
                    {
                        var m = workCandidates[i];
                        bool active = string.Equals(m.Id, st.Prefer, StringComparison.Ordinal);
                        var btn = UiTheme.MakeButton(
                            m.Name,
                            active ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem,
                            12.5,
                            new System.Windows.Thickness(10, 5, 10, 5));
                        btn.Margin = new System.Windows.Thickness(1);
                        btn.ToolTip = "请求模型：" + m.Model + (m.Verified ? "（有回执）" : "（未试用）");
                        string idCopy = m.Id;
                        btn.Click += async (_, _) => await SelectRoleFromFloatAsync("prefer", idCopy, GetSelectedDays());
                        _workersPanel.Children.Add(btn);
                    }
                }
            }

            // 同步优先期限下拉（不在用户展开下拉时打断）
            _daysCombo.IsEnabled = workCandidates.Count > 0;
            if (!_daysCombo.IsDropDownOpen)
            {
                int targetIdx = Array.IndexOf(DayValues, st.Days);
                if (targetIdx < 0) targetIdx = 0;
                if (_daysCombo.SelectedIndex != targetIdx)
                {
                    _suppressDaysEvent = true;
                    _daysCombo.SelectedIndex = targetIdx;
                    _suppressDaysEvent = false;
                }
            }

            // 3. 来源额度
            var meterSigBuilder = new StringBuilder();
            for (int i = 0; i < st.Sources.Count; i++)
            {
                var s = st.Sources[i];
                meterSigBuilder.Append(s.Id).Append(':').Append(s.Name).Append(':').Append(s.Quota).Append(':').Append(s.Limit).Append(';');
            }
            string meterSig = meterSigBuilder.ToString();
            if (!string.Equals(meterSig, _lastMetersSig, StringComparison.Ordinal))
            {
                _lastMetersSig = meterSig;
                _metersPanel.Children.Clear();
                if (st.Sources.Count == 0)
                {
                    var noSrc = UiTheme.MakeText("暂无已接入来源", 12.5, System.Windows.FontWeights.Normal, UiTheme.Sub);
                    noSrc.Margin = new System.Windows.Thickness(0, 4, 0, 0);
                    _metersPanel.Children.Add(noSrc);
                }
                else
                {
                    for (int i = 0; i < st.Sources.Count; i++)
                    {
                        var s = st.Sources[i];
                        var itemPanel = new System.Windows.Controls.StackPanel
                        {
                            Margin = new System.Windows.Thickness(0, 6, 0, 0)
                        };
                        string quotaLabel = string.IsNullOrWhiteSpace(s.Quota) ? "未知" : s.Quota;
                        itemPanel.Children.Add(MakeSplitRow(
                            UiTheme.MakeText(string.IsNullOrWhiteSpace(s.Name) ? s.Kind : s.Name, 12.5, System.Windows.FontWeights.Normal, UiTheme.Sub),
                            UiTheme.MakeText(quotaLabel, 12.5, System.Windows.FontWeights.SemiBold, UiTheme.Ink)));

                        if (TryParsePercent(quotaLabel, out double pct))
                        {
                            itemPanel.Children.Add(MakeMeterBar(pct));
                        }
                        _metersPanel.Children.Add(itemPanel);
                    }
                }
            }

            // 4. 任务状态与收起栏摘要
            int runningCount = st.Jobs.Count(j => UiTheme.IsRunningStatus(j.Status)) +
                               _controller.PendingRuns.Count(p => !p.Finished);
            int resolveCount = st.Jobs.Count(j => UiTheme.IsPendingResolveStatus(j.Status));
            var leadMember = st.Members.FirstOrDefault(m => m.Id == st.Lead);

            string headline;
            if (st.Members.Count == 0)
            {
                headline = "待初始化 · 请添加首位成员";
            }
            else if (string.IsNullOrEmpty(st.Lead) || leadMember == null)
            {
                headline = "新派单已暂停（未选主导）";
            }
            else if (runningCount > 0)
            {
                headline = "运行中 " + runningCount + " 单" + (resolveCount > 0 ? " · 待核查 " + resolveCount + " 单" : "");
            }
            else if (resolveCount > 0)
            {
                headline = "待核查 " + resolveCount + " 单 · 空闲";
            }
            else if (workCandidates.Count == 0)
            {
                headline = "暂无执行者（请勾选执行角色）";
            }
            else
            {
                headline = "空闲 · " + workCandidates.Count + " 位可执行";
            }

            _taskStatusText.Text = headline;
            _taskSubText.Text = "主导：" + (leadMember != null ? leadMember.Name : "未选") +
                                "　·　历史工单 " + st.Jobs.Count + " 条";
            _collapsedSummaryText.Text = (leadMember != null ? leadMember.Name : "未选主导") + " · " + headline;
        }

        private static bool TryParsePercent(string quota, out double pct)
        {
            pct = 0;
            if (string.IsNullOrWhiteSpace(quota)) return false;
            string s = quota.Trim();
            if (!s.EndsWith("%", StringComparison.Ordinal)) return false;
            string num = s.Substring(0, s.Length - 1).Trim();
            if (double.TryParse(num, NumberStyles.Float, CultureInfo.InvariantCulture, out double v))
            {
                pct = Math.Clamp(v, 0, 100);
                return true;
            }
            return false;
        }

        private static System.Windows.Controls.Border MakeMeterBar(double pct)
        {
            var grid = new System.Windows.Controls.Grid();
            grid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition
            {
                Width = new System.Windows.GridLength(Math.Max(0, pct), System.Windows.GridUnitType.Star)
            });
            grid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition
            {
                Width = new System.Windows.GridLength(Math.Max(0, 100 - pct), System.Windows.GridUnitType.Star)
            });

            var fill = new System.Windows.Controls.Border
            {
                Background = UiTheme.MeterFill,
                CornerRadius = new System.Windows.CornerRadius(2.5)
            };
            System.Windows.Controls.Grid.SetColumn(fill, 0);
            grid.Children.Add(fill);

            return new System.Windows.Controls.Border
            {
                Height = 5,
                CornerRadius = new System.Windows.CornerRadius(2.5),
                Background = UiTheme.MeterTrack,
                Margin = new System.Windows.Thickness(0, 5, 0, 2),
                Child = grid
            };
        }

        private static System.Windows.Controls.StackPanel MakeSectionPanel()
        {
            return new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(0, 12, 0, 12)
            };
        }

        private static System.Windows.Controls.Border MakeDivider()
        {
            return new System.Windows.Controls.Border
            {
                Height = 1,
                Background = UiTheme.FloatLine
            };
        }

        private static System.Windows.Controls.Border MakeTrackContainer(System.Windows.UIElement child)
        {
            return new System.Windows.Controls.Border
            {
                Background = UiTheme.TrackBg,
                CornerRadius = new System.Windows.CornerRadius(9),
                Padding = new System.Windows.Thickness(3),
                Margin = new System.Windows.Thickness(0, 8, 0, 0),
                Child = child
            };
        }

        private static bool IsInteractiveElement(System.Windows.DependencyObject? source)
        {
            while (source != null)
            {
                if (source is System.Windows.Controls.Primitives.ButtonBase ||
                    source is System.Windows.Controls.ComboBox ||
                    source is System.Windows.Controls.ComboBoxItem ||
                    source is System.Windows.Controls.Primitives.TextBoxBase ||
                    source is System.Windows.Controls.PasswordBox ||
                    source is System.Windows.Controls.Primitives.ScrollBar ||
                    source is System.Windows.Controls.Primitives.Thumb)
                {
                    return true;
                }
                if (source is System.Windows.Media.Visual || source is System.Windows.Media.Media3D.Visual3D)
                {
                    source = System.Windows.Media.VisualTreeHelper.GetParent(source);
                }
                else
                {
                    source = System.Windows.LogicalTreeHelper.GetParent(source);
                }
            }
            return false;
        }

        private static System.Windows.Controls.Grid MakeSplitRow(System.Windows.UIElement left, System.Windows.UIElement right)
        {
            var g = new System.Windows.Controls.Grid();
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            System.Windows.Controls.Grid.SetColumn(left, 0);
            System.Windows.Controls.Grid.SetColumn(right, 1);
            g.Children.Add(left);
            g.Children.Add(right);
            return g;
        }
    }

    // ======================== 独立军团管理主窗口（A总表 + 派单与历史） ========================

    public sealed class ManageWindow : System.Windows.Window
    {
        private readonly LegionController _controller;

        // 顶部状态与提醒横幅
        private readonly System.Windows.Controls.Border _leadAlertBar;
        private readonly System.Windows.Controls.TextBlock _leadAlertText;
        private readonly System.Windows.Controls.WrapPanel _leadQuickPickPanel;
        private readonly System.Windows.Controls.Border _errorBar;
        private readonly System.Windows.Controls.TextBlock _errorBarText;
        private readonly System.Windows.Controls.Border _noticeBar;
        private readonly System.Windows.Controls.TextBlock _noticeBarText;

        // A 总表
        private readonly System.Windows.Controls.Border _emptyGuideCard;
        private readonly System.Windows.Controls.Border _tableContainer;
        private readonly System.Windows.Controls.StackPanel _tableRowsPanel;
        private readonly Dictionary<string, MemberRowView> _memberRows = new Dictionary<string, MemberRowView>(StringComparer.Ordinal);
        private readonly List<string> _memberOrder = new List<string>();

        // 审稿人与底部说明
        private readonly System.Windows.Controls.ComboBox _reviewCombo;
        private readonly System.Windows.Controls.TextBlock _footerNoteText;
        private bool _suppressReviewEvent;
        private string _lastReviewComboSig = "";
        private string _lastLeadAlertSig = "";
        private string _lastLocalRunsSig = "";

        // 来源并发与额度列表
        private readonly System.Windows.Controls.StackPanel _sourcesPanel;
        private readonly System.Windows.Controls.TextBlock _sourcesEmptyText;
        private readonly Dictionary<string, SourceRowView> _sourceRows = new Dictionary<string, SourceRowView>(StringComparer.Ordinal);
        private readonly List<string> _sourceOrder = new List<string>();

        // 发一单表单（刷新绝不清空输入）
        private readonly System.Windows.Controls.ComboBox _dispatchKindCombo;
        private readonly System.Windows.Controls.ComboBox _dispatchMemberCombo;
        private readonly System.Windows.Controls.ComboBox _dispatchAuthorCombo;
        private readonly System.Windows.Controls.TextBox _dispatchPromptBox;
        private readonly System.Windows.Controls.Button _previewSubmitBtn;
        private string _lastDispatchMemberSig = "";
        private string _lastDispatchAuthorSig = "";

        // 结果历史（原地对账更新，不跳滚动条）
        private readonly System.Windows.Controls.StackPanel _localRunsPanel;
        private readonly System.Windows.Controls.StackPanel _jobsPanel;
        private readonly System.Windows.Controls.TextBlock _jobsEmptyText;
        private readonly Dictionary<string, JobRowView> _jobRows = new Dictionary<string, JobRowView>(StringComparer.Ordinal);
        private readonly List<string> _jobOrder = new List<string>();

        // 窗口内模态层（如 HTML <dialog> 清爽卡片，不弹原生丑框）
        private readonly System.Windows.Controls.Grid _modalOverlay;
        private readonly System.Windows.Controls.Border _modalCardHost;
        private Action? _onModalCloseCleanup;

        public ManageWindow(LegionController controller)
        {
            _controller = controller;

            Title = "AI 军团 · 成员管理与派单";
            Width = 1040;
            Height = 780;
            MinWidth = 700;
            MinHeight = 520;
            WindowStartupLocation = System.Windows.WindowStartupLocation.CenterScreen;
            Background = UiTheme.PageBg;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;

            var rootOverlayGrid = new System.Windows.Controls.Grid();

            var mainDock = new System.Windows.Controls.DockPanel { LastChildFill = true };

            // 顶部导航栏
            var topHeader = BuildTopHeader();
            System.Windows.Controls.DockPanel.SetDock(topHeader, System.Windows.Controls.Dock.Top);
            mainDock.Children.Add(topHeader);

            // 主滚动内容区
            var contentStack = new System.Windows.Controls.StackPanel
            {
                MaxWidth = 1060,
                Margin = new System.Windows.Thickness(24, 20, 24, 32)
            };

            // 1. 未选主导醒目提示条
            var leadAlertStack = new System.Windows.Controls.StackPanel();
            _leadAlertText = UiTheme.MakeText(
                "当前未选择全局主导者，新派单已暂停。请先在下方总表为成员勾选「主导」并启用，再在悬浮窗或直接点击下方按钮选定一位主导：",
                13, System.Windows.FontWeights.Medium, UiTheme.WarnFg, wrap: true);
            leadAlertStack.Children.Add(_leadAlertText);
            _leadQuickPickPanel = new System.Windows.Controls.WrapPanel
            {
                Margin = new System.Windows.Thickness(0, 8, 0, 0)
            };
            leadAlertStack.Children.Add(_leadQuickPickPanel);

            _leadAlertBar = new System.Windows.Controls.Border
            {
                Background = UiTheme.WarnBg,
                BorderBrush = UiTheme.WarnBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(12),
                Padding = new System.Windows.Thickness(16, 12, 16, 12),
                Margin = new System.Windows.Thickness(0, 0, 0, 14),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = leadAlertStack
            };
            contentStack.Children.Add(_leadAlertBar);

            // 2. 错误提示横幅
            var errGrid = new System.Windows.Controls.Grid();
            errGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            errGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            _errorBarText = UiTheme.MakeText("", 13, System.Windows.FontWeights.Medium, UiTheme.ErrFg, wrap: true);
            System.Windows.Controls.Grid.SetColumn(_errorBarText, 0);
            errGrid.Children.Add(_errorBarText);
            var dismissErrBtn = UiTheme.MakeButton("知道了", ButtonTone.DangerPlain, 12.5, new System.Windows.Thickness(8, 3, 8, 3));
            dismissErrBtn.Click += (_, _) => _controller.ClearError();
            System.Windows.Controls.Grid.SetColumn(dismissErrBtn, 1);
            errGrid.Children.Add(dismissErrBtn);

            _errorBar = new System.Windows.Controls.Border
            {
                Background = UiTheme.ErrBg,
                BorderBrush = UiTheme.ErrBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(12),
                Padding = new System.Windows.Thickness(16, 10, 14, 10),
                Margin = new System.Windows.Thickness(0, 0, 0, 14),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = errGrid
            };
            contentStack.Children.Add(_errorBar);

            // 3. 操作反馈提示条
            var noticeGrid = new System.Windows.Controls.Grid();
            noticeGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            noticeGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            _noticeBarText = UiTheme.MakeText("", 13, System.Windows.FontWeights.Normal, UiTheme.Blue, wrap: true);
            System.Windows.Controls.Grid.SetColumn(_noticeBarText, 0);
            noticeGrid.Children.Add(_noticeBarText);
            var dismissNoticeBtn = UiTheme.MakeButton("关闭", ButtonTone.PlainMuted, 12, new System.Windows.Thickness(8, 2, 8, 2));
            dismissNoticeBtn.Click += (_, _) => _controller.SetNotice("");
            System.Windows.Controls.Grid.SetColumn(dismissNoticeBtn, 1);
            noticeGrid.Children.Add(dismissNoticeBtn);

            _noticeBar = new System.Windows.Controls.Border
            {
                Background = UiTheme.BlueSoftBg,
                BorderBrush = UiTheme.BlueSoftBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(12),
                Padding = new System.Windows.Thickness(16, 9, 14, 9),
                Margin = new System.Windows.Thickness(0, 0, 0, 14),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = noticeGrid
            };
            contentStack.Children.Add(_noticeBar);

            // 4. 卡片一：A 分工总表 + 审稿人 + 来源并发设置
            contentStack.Children.Add(BuildRosterCard(
                out _emptyGuideCard,
                out _tableContainer,
                out _tableRowsPanel,
                out _reviewCombo,
                out _footerNoteText,
                out _sourcesPanel,
                out _sourcesEmptyText));

            // 5. 卡片二：发一单（预览二次确认 + 多单异步提交）+ 结果历史
            contentStack.Children.Add(BuildDispatchAndJobsCard(
                out _dispatchKindCombo,
                out _dispatchMemberCombo,
                out _dispatchAuthorCombo,
                out _dispatchPromptBox,
                out _previewSubmitBtn,
                out _localRunsPanel,
                out _jobsPanel,
                out _jobsEmptyText));

            var mainScroll = new System.Windows.Controls.ScrollViewer
            {
                VerticalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Disabled,
                Content = contentStack
            };
            mainDock.Children.Add(mainScroll);
            rootOverlayGrid.Children.Add(mainDock);

            // 模态弹窗覆盖层
            _modalCardHost = new System.Windows.Controls.Border
            {
                Width = 480,
                MaxWidth = 530,
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.CardBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(17),
                Padding = new System.Windows.Thickness(24),
                HorizontalAlignment = System.Windows.HorizontalAlignment.Center,
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Margin = new System.Windows.Thickness(20)
            };

            var modalScroll = new System.Windows.Controls.ScrollViewer
            {
                VerticalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = System.Windows.Controls.ScrollBarVisibility.Disabled,
                Content = _modalCardHost
            };

            _modalOverlay = new System.Windows.Controls.Grid
            {
                Background = UiTheme.Backdrop,
                Visibility = System.Windows.Visibility.Collapsed
            };
            _modalOverlay.Children.Add(modalScroll);
            rootOverlayGrid.Children.Add(_modalOverlay);

            Content = rootOverlayGrid;

            PreviewKeyDown += (_, e) =>
            {
                if (e.Key == System.Windows.Input.Key.Escape &&
                    _modalOverlay.Visibility == System.Windows.Visibility.Visible)
                {
                    e.Handled = true;
                    CloseModal();
                }
            };

            _controller.StateUpdated += RenderFromState;
            _controller.BannerUpdated += RenderBanners;
            Closed += (_, _) =>
            {
                CloseModal();
                _controller.StateUpdated -= RenderFromState;
                _controller.BannerUpdated -= RenderBanners;
            };

            RenderFromState();
            RenderBanners();
        }

        private System.Windows.Controls.Border BuildTopHeader()
        {
            var wrap = new System.Windows.Controls.Grid
            {
                MaxWidth = 1060,
                Margin = new System.Windows.Thickness(24, 0, 24, 0),
                MinHeight = 62
            };
            wrap.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            wrap.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var left = new System.Windows.Controls.StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            left.Children.Add(UiTheme.MakeLogoMark(29, 8));
            var b = UiTheme.MakeText("AI 军团", 17.5, System.Windows.FontWeights.Bold);
            b.Margin = new System.Windows.Thickness(10, 0, 10, 0);
            left.Children.Add(b);
            left.Children.Add(UiTheme.MakeText("开源版　/　分工总表与派单管理", 13, System.Windows.FontWeights.Normal, UiTheme.Sub));
            System.Windows.Controls.Grid.SetColumn(left, 0);
            wrap.Children.Add(left);

            var right = new System.Windows.Controls.StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            var hint = UiTheme.MakeText("每 6 秒自动同步状态", 12.5, System.Windows.FontWeights.Normal, UiTheme.Sub);
            hint.Margin = new System.Windows.Thickness(0, 0, 12, 0);
            right.Children.Add(hint);

            var floatBtn = UiTheme.MakeButton("定位悬浮窗", ButtonTone.Secondary, 13, new System.Windows.Thickness(11, 6, 11, 6));
            floatBtn.Margin = new System.Windows.Thickness(0, 0, 8, 0);
            floatBtn.Click += (_, _) => _controller.ShowFloatingWindow();
            right.Children.Add(floatBtn);

            var refreshBtn = UiTheme.MakeButton("刷新状态", ButtonTone.Secondary, 13, new System.Windows.Thickness(11, 6, 11, 6));
            refreshBtn.Click += async (_, _) => await _controller.RefreshStateAsync(isManual: true);
            right.Children.Add(refreshBtn);

            System.Windows.Controls.Grid.SetColumn(right, 1);
            wrap.Children.Add(right);

            return new System.Windows.Controls.Border
            {
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.Line,
                BorderThickness = new System.Windows.Thickness(0, 0, 0, 1),
                Child = wrap
            };
        }

        private System.Windows.Controls.Border BuildRosterCard(
            out System.Windows.Controls.Border emptyGuideCard,
            out System.Windows.Controls.Border tableContainer,
            out System.Windows.Controls.StackPanel tableRowsPanel,
            out System.Windows.Controls.ComboBox reviewCombo,
            out System.Windows.Controls.TextBlock footerNoteText,
            out System.Windows.Controls.StackPanel sourcesPanel,
            out System.Windows.Controls.TextBlock sourcesEmptyText)
        {
            var cardStack = new System.Windows.Controls.StackPanel();

            // 标题行
            var topSplit = new System.Windows.Controls.Grid();
            topSplit.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            topSplit.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var titleStack = new System.Windows.Controls.StackPanel();
            titleStack.Children.Add(UiTheme.MakeText("军团管理", 22, System.Windows.FontWeights.Bold));
            var sub = UiTheme.MakeText(
                "先勾选每个模型能做的事，再到悬浮窗选一位主导。下方展示的均为配置中的请求模型，以服务端实际调用为准。",
                13.5, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new System.Windows.Thickness(0, 5, 16, 0);
            titleStack.Children.Add(sub);
            System.Windows.Controls.Grid.SetColumn(titleStack, 0);
            topSplit.Children.Add(titleStack);

            var addBtn = UiTheme.MakeButton("＋ 添加成员", ButtonTone.PrimaryBlue, 14, new System.Windows.Thickness(15, 8, 15, 8));
            addBtn.VerticalAlignment = System.Windows.VerticalAlignment.Top;
            addBtn.Click += (_, _) => OpenAddMemberModal();
            System.Windows.Controls.Grid.SetColumn(addBtn, 1);
            topSplit.Children.Add(addBtn);

            cardStack.Children.Add(topSplit);

            // 新用户空名单清晰引导卡片
            var guideStack = new System.Windows.Controls.StackPanel();
            guideStack.Children.Add(UiTheme.MakeText("欢迎使用 AI 军团 · 三步添加第一位成员", 16.5, System.Windows.FontWeights.Bold));
            var stepsText = UiTheme.MakeText(
                "1. 点击「＋ 添加第一个成员」，可导入本机已发现的工具、手动指定工具路径、接入 OpenAI 兼容接口（填到 /v1）或本地 Ollama。\n" +
                "2. 新增成员默认处于停用状态：请在总表中打开「启用」开关，并勾选允许担任的「主导 / 执行 / 审稿」角色。\n" +
                "3. 在桌面置顶悬浮窗（或页面顶部提示条）选定一位「全局主导者」，即可开始派单。",
                13.5, System.Windows.FontWeights.Normal, UiTheme.Note, wrap: true);
            stepsText.LineHeight = 23;
            stepsText.Margin = new System.Windows.Thickness(0, 10, 0, 14);
            guideStack.Children.Add(stepsText);

            var firstAddBtn = UiTheme.MakeButton("＋ 添加第一个成员", ButtonTone.PrimaryBlue, 14, new System.Windows.Thickness(18, 9, 18, 9));
            firstAddBtn.HorizontalAlignment = System.Windows.HorizontalAlignment.Left;
            firstAddBtn.Click += (_, _) => OpenAddMemberModal();
            guideStack.Children.Add(firstAddBtn);

            emptyGuideCard = new System.Windows.Controls.Border
            {
                Background = UiTheme.TableHeadBg,
                BorderBrush = UiTheme.BlueSoftBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(13),
                Padding = new System.Windows.Thickness(22, 18, 22, 18),
                Margin = new System.Windows.Thickness(0, 20, 0, 12),
                Visibility = System.Windows.Visibility.Collapsed,
                Child = guideStack
            };
            cardStack.Children.Add(emptyGuideCard);

            // A 总表表头 + 行容器
            var tableOuterStack = new System.Windows.Controls.StackPanel();
            var headGrid = MakeRosterGridRow(isHeader: true);
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("模型 / 来源（静态请求模型）", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 0, leftAlign: true));
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("主导", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 1));
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("执行", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 2));
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("审稿", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 3));
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("启用", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 4));
            headGrid.Children.Add(PlaceInCol(UiTheme.MakeText("移除", 13, System.Windows.FontWeights.SemiBold, UiTheme.TableHeadFg), 5));

            var headBorder = new System.Windows.Controls.Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new System.Windows.CornerRadius(8),
                MinHeight = 40,
                Padding = new System.Windows.Thickness(10, 6, 6, 6),
                Child = headGrid
            };
            tableOuterStack.Children.Add(headBorder);

            tableRowsPanel = new System.Windows.Controls.StackPanel();
            tableOuterStack.Children.Add(tableRowsPanel);

            var legend = UiTheme.MakeText(
                "灰色横线「—」表示该成员能力不支持此分工。新增成员默认停用。停用会保留原分工，点 × 仅从军团名单移除。",
                12.5, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            legend.Margin = new System.Windows.Thickness(2, 12, 0, 0);
            tableOuterStack.Children.Add(legend);

            tableContainer = new System.Windows.Controls.Border
            {
                Margin = new System.Windows.Thickness(0, 20, 0, 6),
                Child = tableOuterStack
            };
            cardStack.Children.Add(tableContainer);

            // 审稿人设置栏（手动 / 智能审稿）
            var footDivider = new System.Windows.Controls.Border
            {
                Height = 1,
                Background = UiTheme.Line,
                Margin = new System.Windows.Thickness(0, 14, 0, 16)
            };
            cardStack.Children.Add(footDivider);

            var reviewRow = new System.Windows.Controls.WrapPanel
            {
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            var revLabel = UiTheme.MakeText("默认审稿人", 14, System.Windows.FontWeights.SemiBold);
            revLabel.Margin = new System.Windows.Thickness(0, 0, 10, 0);
            reviewRow.Children.Add(revLabel);

            reviewCombo = UiTheme.MakeComboBox(200, editable: false);
            reviewCombo.SelectionChanged += async (_, _) =>
            {
                if (_suppressReviewEvent) return;
                if (_reviewCombo.SelectedItem is System.Windows.Controls.ComboBoxItem item && item.Tag is string revId)
                {
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SelectRoleAsync("review", revId, 0, ct),
                        string.IsNullOrEmpty(revId) ? "审稿人已设为智能分配。" : "已切换审稿人。");
                }
            };
            reviewRow.Children.Add(reviewCombo);
            cardStack.Children.Add(reviewRow);

            footerNoteText = UiTheme.MakeText("", 13, System.Windows.FontWeights.Normal, UiTheme.Note, wrap: true);
            footerNoteText.Margin = new System.Windows.Thickness(0, 8, 0, 0);
            cardStack.Children.Add(footerNoteText);

            // 来源额度与并发上限调整区
            var srcHeader = UiTheme.MakeText("已接入来源 · 额度与并发上限", 14, System.Windows.FontWeights.SemiBold);
            srcHeader.Margin = new System.Windows.Thickness(0, 18, 0, 8);
            cardStack.Children.Add(srcHeader);

            sourcesEmptyText = UiTheme.MakeText("暂无已接入来源，添加成员后将在此显示来源额度与并发上限设置。", 12.5, System.Windows.FontWeights.Normal, UiTheme.Sub);
            cardStack.Children.Add(sourcesEmptyText);

            sourcesPanel = new System.Windows.Controls.StackPanel();
            cardStack.Children.Add(sourcesPanel);

            return new System.Windows.Controls.Border
            {
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.CardBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(17),
                Padding = new System.Windows.Thickness(26),
                Margin = new System.Windows.Thickness(0, 0, 0, 22),
                Child = cardStack
            };
        }

        private System.Windows.Controls.Border BuildDispatchAndJobsCard(
            out System.Windows.Controls.ComboBox kindCombo,
            out System.Windows.Controls.ComboBox memberCombo,
            out System.Windows.Controls.ComboBox authorCombo,
            out System.Windows.Controls.TextBox promptBox,
            out System.Windows.Controls.Button previewBtn,
            out System.Windows.Controls.StackPanel localRunsPanel,
            out System.Windows.Controls.StackPanel jobsPanel,
            out System.Windows.Controls.TextBlock jobsEmptyText)
        {
            var stack = new System.Windows.Controls.StackPanel();

            stack.Children.Add(UiTheme.MakeText("发一单", 20, System.Windows.FontWeights.Bold));
            var sub = UiTheme.MakeText(
                "先生成派单预览，核对请求模型与可能产生的计费说明后再确认执行。支持同一窗口连续异步提交多单。",
                13.5, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new System.Windows.Thickness(0, 4, 0, 16);
            stack.Children.Add(sub);

            // 选项行：任务类型 / 可点名成员 / 作者家族
            var optionsWrap = new System.Windows.Controls.WrapPanel
            {
                Margin = new System.Windows.Thickness(0, 0, 0, 12)
            };

            kindCombo = UiTheme.MakeComboBox(145, editable: false);
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "执行任务 (work)", Tag = "work" });
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "常规审稿 (review)", Tag = "review" });
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "异构挑刺 (critic)", Tag = "critic" });
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "双盲互审 (blind)", Tag = "blind" });
            kindCombo.SelectedIndex = 0;
            optionsWrap.Children.Add(MakeLabeledControl("任务类型", kindCombo));

            memberCombo = UiTheme.MakeComboBox(250, editable: false);
            memberCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "不点名（按当前策略自动分配）", Tag = "" });
            memberCombo.SelectedIndex = 0;
            optionsWrap.Children.Add(MakeLabeledControl("点名接单模型（可选）", memberCombo));

            authorCombo = UiTheme.MakeComboBox(175, editable: true);
            authorCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "human", Tag = "human" });
            authorCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "unknown", Tag = "unknown" });
            authorCombo.SelectedIndex = 0;
            authorCombo.ToolTip = "用于审稿/挑刺/双盲时排除作者所属模型家族，可选 human / unknown 或输入模型家族";
            optionsWrap.Children.Add(MakeLabeledControl("作者家族", authorCombo));

            stack.Children.Add(optionsWrap);

            // 任务文本输入框
            promptBox = UiTheme.MakeTextBox("", multiline: true, minHeight: 118);
            promptBox.MaxHeight = 240;
            stack.Children.Add(promptBox);

            var submitRow = new System.Windows.Controls.Grid
            {
                Margin = new System.Windows.Thickness(0, 12, 0, 0)
            };
            submitRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            submitRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var submitHint = UiTheme.MakeText(
                "点击右侧按钮先做预览校验，二次确认后才真正执行。",
                12.5, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            System.Windows.Controls.Grid.SetColumn(submitHint, 0);
            submitRow.Children.Add(submitHint);

            previewBtn = UiTheme.MakeButton("预览并确认派单", ButtonTone.PrimaryBlue, 14, new System.Windows.Thickness(18, 8, 18, 8));
            previewBtn.Click += async (_, _) => await HandlePreviewOrderAsync();
            System.Windows.Controls.Grid.SetColumn(previewBtn, 1);
            submitRow.Children.Add(previewBtn);

            stack.Children.Add(submitRow);

            // 结果历史区
            var histDivider = new System.Windows.Controls.Border
            {
                Height = 1,
                Background = UiTheme.Line,
                Margin = new System.Windows.Thickness(0, 22, 0, 18)
            };
            stack.Children.Add(histDivider);

            stack.Children.Add(UiTheme.MakeText("结果历史与运行中工单", 17, System.Windows.FontWeights.Bold));

            localRunsPanel = new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(0, 10, 0, 0)
            };
            stack.Children.Add(localRunsPanel);

            jobsEmptyText = UiTheme.MakeText("暂无工单记录。", 13, System.Windows.FontWeights.Normal, UiTheme.Sub);
            jobsEmptyText.Margin = new System.Windows.Thickness(0, 10, 0, 0);
            stack.Children.Add(jobsEmptyText);

            jobsPanel = new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(0, 8, 0, 0)
            };
            stack.Children.Add(jobsPanel);

            return new System.Windows.Controls.Border
            {
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.CardBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(17),
                Padding = new System.Windows.Thickness(26),
                Child = stack
            };
        }

        private static System.Windows.Controls.StackPanel MakeLabeledControl(string label, System.Windows.FrameworkElement control)
        {
            var sp = new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(0, 0, 14, 8)
            };
            var lbl = UiTheme.MakeText(label, 12.5, System.Windows.FontWeights.Medium, UiTheme.Note);
            lbl.Margin = new System.Windows.Thickness(0, 0, 0, 4);
            sp.Children.Add(lbl);
            sp.Children.Add(control);
            return sp;
        }

        internal static System.Windows.Controls.Grid MakeRosterGridRow(bool isHeader)
        {
            var g = new System.Windows.Controls.Grid
            {
                MinHeight = isHeader ? 34 : 62
            };
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star), MinWidth = 220 });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(68) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(68) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(68) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(68) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(46) });
            return g;
        }

        internal static System.Windows.FrameworkElement PlaceInCol(System.Windows.FrameworkElement el, int col, bool leftAlign = false)
        {
            el.HorizontalAlignment = leftAlign ? System.Windows.HorizontalAlignment.Left : System.Windows.HorizontalAlignment.Center;
            el.VerticalAlignment = System.Windows.VerticalAlignment.Center;
            System.Windows.Controls.Grid.SetColumn(el, col);
            return el;
        }

        // ======================== 状态对账渲染（防滚动跳动与防丢输入） ========================

        private void RenderBanners()
        {
            if (!string.IsNullOrWhiteSpace(_controller.LastError))
            {
                _errorBarText.Text = _controller.LastError;
                _errorBar.Visibility = System.Windows.Visibility.Visible;
            }
            else
            {
                _errorBar.Visibility = System.Windows.Visibility.Collapsed;
            }

            if (!string.IsNullOrWhiteSpace(_controller.NoticeMessage))
            {
                _noticeBarText.Text = _controller.NoticeMessage;
                _noticeBar.Visibility = System.Windows.Visibility.Visible;
            }
            else
            {
                _noticeBar.Visibility = System.Windows.Visibility.Collapsed;
            }
        }

        private void RenderFromState()
        {
            var st = _controller.State;

            // 1. 空名单引导 vs 总表显隐
            bool isEmpty = st.Members.Count == 0;
            _emptyGuideCard.Visibility = isEmpty ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
            _tableContainer.Visibility = isEmpty ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;

            // 2. 未选主导提醒条（带一键选定按钮，签名对比防刷新重建打断点击）
            if (!isEmpty && string.IsNullOrEmpty(st.Lead))
            {
                _leadAlertBar.Visibility = System.Windows.Visibility.Visible;
                var leadCandidates = st.Members.Where(m => m.Enabled && m.HasRole("lead") && m.HasCap("lead")).ToList();
                string alertSig = string.Join("|", leadCandidates.Select(m => m.Id + ":" + m.Name));
                if (!string.Equals(alertSig, _lastLeadAlertSig, StringComparison.Ordinal) ||
                    (_leadQuickPickPanel.Children.Count == 0 && leadCandidates.Count > 0))
                {
                    _lastLeadAlertSig = alertSig;
                    _leadQuickPickPanel.Children.Clear();
                    if (leadCandidates.Count == 0)
                    {
                        _leadAlertText.Text = "当前未选择全局主导者，新派单已暂停。请先在下方总表中启用至少一位成员并勾选「主导」角色。";
                    }
                    else
                    {
                        _leadAlertText.Text = "当前未选择全局主导者，新派单已暂停。可在悬浮窗选择，或直接点选下方候选设为主导（可能会唤起对应客户端）：";
                        for (int i = 0; i < leadCandidates.Count; i++)
                        {
                            var m = leadCandidates[i];
                            var btn = UiTheme.MakeButton("设为主导：" + m.Name, ButtonTone.PrimaryBlue, 12.5, new System.Windows.Thickness(11, 5, 11, 5));
                            btn.Margin = new System.Windows.Thickness(0, 0, 8, 4);
                            string idCopy = m.Id;
                            string nameCopy = m.Name;
                            btn.Click += async (_, _) =>
                            {
                                await _controller.ExecuteMutationAsync(
                                    ct => _controller.Client.SelectRoleAsync("lead", idCopy, 0, ct),
                                    "已将「" + nameCopy + "」设为全局主导。");
                            };
                            _leadQuickPickPanel.Children.Add(btn);
                        }
                    }
                }
                else if (leadCandidates.Count == 0)
                {
                    _leadAlertText.Text = "当前未选择全局主导者，新派单已暂停。请先在下方总表中启用至少一位成员并勾选「主导」角色。";
                }
            }
            else
            {
                _lastLeadAlertSig = "";
                _leadAlertBar.Visibility = System.Windows.Visibility.Collapsed;
            }

            // 3. 原地对账更新 A 总表成员行
            ReconcileMemberRows(st);

            // 4. 原地同步审稿人下拉框
            SyncReviewCombo(st);

            // 5. 底部说明文字
            var leadMember = st.Members.FirstOrDefault(m => m.Id == st.Lead);
            var eligibleReviewers = st.Members.Where(m =>
                m.Enabled && m.HasRole("review") && m.HasCap("review") &&
                (leadMember == null || !string.Equals(m.Family, leadMember.Family, StringComparison.OrdinalIgnoreCase)) &&
                !string.IsNullOrWhiteSpace(m.Family) && m.Family != "未知").ToList();

            if (isEmpty)
            {
                _footerNoteText.Text = "请先添加成员。";
            }
            else if (leadMember == null)
            {
                _footerNoteText.Text = "已暂停新派单：请先选择全局主导者。";
            }
            else if (eligibleReviewers.Count == 0)
            {
                _footerNoteText.Text = "当前主导：" + leadMember.Name + "（请求模型：" + leadMember.Model + "）。提示：目前没有其他已识别家族的审稿成员可供异构双盲/挑刺。";
            }
            else
            {
                _footerNoteText.Text = "当前主导：" + leadMember.Name + "（请求模型：" + leadMember.Model + "）。双盲和挑刺会自动排除主导与作者所属的模型家族。";
            }

            // 6. 原地对账更新来源列表
            ReconcileSourceRows(st);

            // 7. 同步发一单下拉候选（绝不触碰用户正在输入的 prompt 和已选值）
            SyncDispatchCombos(st);

            // 8. 原地对账更新结果历史
            ReconcileJobs(st);
        }

        private void ReconcileMemberRows(LegionState st)
        {
            var incomingIds = new List<string>(st.Members.Count);
            var incomingSet = new HashSet<string>(StringComparer.Ordinal);

            for (int i = 0; i < st.Members.Count; i++)
            {
                string id = st.Members[i].Id;
                incomingIds.Add(id);
                incomingSet.Add(id);
            }

            // 移除已不存在的行
            for (int i = _memberOrder.Count - 1; i >= 0; i--)
            {
                string oldId = _memberOrder[i];
                if (!incomingSet.Contains(oldId))
                {
                    if (_memberRows.TryGetValue(oldId, out var oldView))
                    {
                        _tableRowsPanel.Children.Remove(oldView.Root);
                        _memberRows.Remove(oldId);
                    }
                    _memberOrder.RemoveAt(i);
                }
            }

            // 更新或插入行
            for (int i = 0; i < st.Members.Count; i++)
            {
                var m = st.Members[i];
                string srcName = st.ResolveSourceName(m.Source);
                bool isLead = !string.IsNullOrEmpty(st.Lead) && string.Equals(m.Id, st.Lead, StringComparison.Ordinal);

                if (!_memberRows.TryGetValue(m.Id, out var rowView))
                {
                    rowView = new MemberRowView(this, _controller, m.Id);
                    _memberRows[m.Id] = rowView;
                }
                rowView.Update(m, srcName, isLead);

                if (i >= _memberOrder.Count || !string.Equals(_memberOrder[i], m.Id, StringComparison.Ordinal))
                {
                    int existingIdx = _memberOrder.IndexOf(m.Id);
                    if (existingIdx >= 0)
                    {
                        _tableRowsPanel.Children.RemoveAt(existingIdx);
                        _memberOrder.RemoveAt(existingIdx);
                    }
                    _tableRowsPanel.Children.Insert(i, rowView.Root);
                    _memberOrder.Insert(i, m.Id);
                }
            }
        }

        private void SyncReviewCombo(LegionState st)
        {
            if (_reviewCombo.IsDropDownOpen) return;

            var leadMember = st.Members.FirstOrDefault(m => m.Id == st.Lead);
            var reviewers = st.Members.Where(m => m.Enabled && m.HasRole("review") && m.HasCap("review")).ToList();

            var sigSb = new StringBuilder();
            for (int i = 0; i < reviewers.Count; i++)
            {
                var r = reviewers[i];
                bool sameFam = leadMember != null &&
                               !string.IsNullOrWhiteSpace(r.Family) &&
                               string.Equals(r.Family, leadMember.Family, StringComparison.OrdinalIgnoreCase);
                sigSb.Append(r.Id).Append(':').Append(r.Name).Append(':').Append(r.Family).Append(':').Append(sameFam).Append(';');
            }
            string sig = sigSb.ToString();

            if (!string.Equals(sig, _lastReviewComboSig, StringComparison.Ordinal))
            {
                _lastReviewComboSig = sig;
                _suppressReviewEvent = true;
                _reviewCombo.Items.Clear();
                _reviewCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = "智能分配",
                    Tag = ""
                });
                for (int i = 0; i < reviewers.Count; i++)
                {
                    var r = reviewers[i];
                    bool sameFam = leadMember != null &&
                                   !string.IsNullOrWhiteSpace(r.Family) &&
                                   string.Equals(r.Family, leadMember.Family, StringComparison.OrdinalIgnoreCase);
                    string label = r.Name +
                                   (!string.IsNullOrWhiteSpace(r.Family) ? " · " + r.Family : "") +
                                   (sameFam ? "（与主导同家族）" : "");
                    _reviewCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                    {
                        Content = label,
                        Tag = r.Id
                    });
                }
                _suppressReviewEvent = false;
            }

            // 同步当前选中值
            string targetId = st.Review ?? "";
            int targetIdx = 0;
            for (int i = 0; i < _reviewCombo.Items.Count; i++)
            {
                if (_reviewCombo.Items[i] is System.Windows.Controls.ComboBoxItem cbi &&
                    string.Equals(cbi.Tag as string, targetId, StringComparison.Ordinal))
                {
                    targetIdx = i;
                    break;
                }
            }
            if (_reviewCombo.SelectedIndex != targetIdx)
            {
                _suppressReviewEvent = true;
                _reviewCombo.SelectedIndex = targetIdx;
                _suppressReviewEvent = false;
            }
        }

        private void ReconcileSourceRows(LegionState st)
        {
            _sourcesEmptyText.Visibility = st.Sources.Count == 0 ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;

            var incomingSet = new HashSet<string>(st.Sources.Select(s => s.Id), StringComparer.Ordinal);
            for (int i = _sourceOrder.Count - 1; i >= 0; i--)
            {
                string oldId = _sourceOrder[i];
                if (!incomingSet.Contains(oldId))
                {
                    if (_sourceRows.TryGetValue(oldId, out var oldView))
                    {
                        _sourcesPanel.Children.Remove(oldView.Root);
                        _sourceRows.Remove(oldId);
                    }
                    _sourceOrder.RemoveAt(i);
                }
            }

            for (int i = 0; i < st.Sources.Count; i++)
            {
                var src = st.Sources[i];
                if (!_sourceRows.TryGetValue(src.Id, out var view))
                {
                    view = new SourceRowView(_controller, src.Id);
                    _sourceRows[src.Id] = view;
                }
                view.Update(src);

                if (i >= _sourceOrder.Count || !string.Equals(_sourceOrder[i], src.Id, StringComparison.Ordinal))
                {
                    int existingIdx = _sourceOrder.IndexOf(src.Id);
                    if (existingIdx >= 0)
                    {
                        _sourcesPanel.Children.RemoveAt(existingIdx);
                        _sourceOrder.RemoveAt(existingIdx);
                    }
                    _sourcesPanel.Children.Insert(i, view.Root);
                    _sourceOrder.Insert(i, src.Id);
                }
            }
        }

        private void SyncDispatchCombos(LegionState st)
        {
            // 点名成员下拉：保留用户当前选中的成员 id
            if (!_dispatchMemberCombo.IsDropDownOpen)
            {
                var enabledMembers = st.Members.Where(m => m.Enabled).ToList();
                var sigSb = new StringBuilder();
                for (int i = 0; i < enabledMembers.Count; i++)
                {
                    var m = enabledMembers[i];
                    sigSb.Append(m.Id).Append(':').Append(m.Name).Append(':').Append(m.Model).Append(':').Append(m.Verified).Append(';');
                }
                string sig = sigSb.ToString();
                if (!string.Equals(sig, _lastDispatchMemberSig, StringComparison.Ordinal))
                {
                    string prevSelected = GetComboTag(_dispatchMemberCombo);
                    _lastDispatchMemberSig = sig;
                    _dispatchMemberCombo.Items.Clear();
                    _dispatchMemberCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                    {
                        Content = "不点名（按当前策略自动分配）",
                        Tag = ""
                    });

                    int restoreIdx = 0;
                    for (int i = 0; i < enabledMembers.Count; i++)
                    {
                        var m = enabledMembers[i];
                        string label = m.Name + "（请求模型：" + m.Model + " · " + (m.Verified ? "有回执" : "未试用") + "）";
                        _dispatchMemberCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                        {
                            Content = label,
                            Tag = m.Id
                        });
                        if (!string.IsNullOrEmpty(prevSelected) && string.Equals(m.Id, prevSelected, StringComparison.Ordinal))
                        {
                            restoreIdx = i + 1;
                        }
                    }
                    _dispatchMemberCombo.SelectedIndex = restoreIdx;
                }
            }

            // 作者家族下拉：不覆盖用户正在编辑的自定义文本
            if (!_dispatchAuthorCombo.IsDropDownOpen && !_dispatchAuthorCombo.IsKeyboardFocusWithin)
            {
                var families = st.Members
                    .Select(m => m.Family.Trim())
                    .Where(f => !string.IsNullOrEmpty(f) &&
                                !string.Equals(f, "human", StringComparison.OrdinalIgnoreCase) &&
                                !string.Equals(f, "unknown", StringComparison.OrdinalIgnoreCase))
                    .Distinct(StringComparer.OrdinalIgnoreCase)
                    .ToList();
                string famSig = string.Join("|", families);
                if (!string.Equals(famSig, _lastDispatchAuthorSig, StringComparison.Ordinal))
                {
                    string currentText = _dispatchAuthorCombo.Text;
                    _lastDispatchAuthorSig = famSig;
                    _dispatchAuthorCombo.Items.Clear();
                    _dispatchAuthorCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "human", Tag = "human" });
                    _dispatchAuthorCombo.Items.Add(new System.Windows.Controls.ComboBoxItem { Content = "unknown", Tag = "unknown" });
                    for (int i = 0; i < families.Count; i++)
                    {
                        _dispatchAuthorCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                        {
                            Content = families[i],
                            Tag = families[i]
                        });
                    }
                    _dispatchAuthorCombo.Text = string.IsNullOrWhiteSpace(currentText) ? "human" : currentText;
                }
            }
        }

        private void ReconcileJobs(LegionState st)
        {
            // 本地刚确认、尚未并入服务端 jobs 列表的异步运行单（签名对比防无效重建）
            var localSigSb = new StringBuilder();
            for (int i = 0; i < _controller.PendingRuns.Count; i++)
            {
                var p = _controller.PendingRuns[i];
                localSigSb.Append(p.LocalId).Append(':').Append(p.Status).Append(':').Append(p.Finished).Append(':').Append(p.Failed).Append(':').Append(p.Answer).Append('|');
            }
            string localSig = localSigSb.ToString();
            if (!string.Equals(localSig, _lastLocalRunsSig, StringComparison.Ordinal))
            {
                _lastLocalRunsSig = localSig;
                _localRunsPanel.Children.Clear();
                for (int i = 0; i < _controller.PendingRuns.Count; i++)
                {
                    var p = _controller.PendingRuns[i];
                    _localRunsPanel.Children.Add(BuildLocalRunBanner(p));
                }
            }

            // 服务端 jobs 原地对账（新单排前或保持核心返回顺序）
            bool anyJobs = st.Jobs.Count > 0 || _controller.PendingRuns.Count > 0;
            _jobsEmptyText.Visibility = anyJobs ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;

            var incomingSet = new HashSet<string>(st.Jobs.Select(j => j.Id), StringComparer.Ordinal);
            for (int i = _jobOrder.Count - 1; i >= 0; i--)
            {
                string oldId = _jobOrder[i];
                if (!incomingSet.Contains(oldId))
                {
                    if (_jobRows.TryGetValue(oldId, out var oldView))
                    {
                        _jobsPanel.Children.Remove(oldView.Root);
                        _jobRows.Remove(oldId);
                    }
                    _jobOrder.RemoveAt(i);
                }
            }

            for (int i = 0; i < st.Jobs.Count; i++)
            {
                var job = st.Jobs[i];
                if (!_jobRows.TryGetValue(job.Id, out var view))
                {
                    view = new JobRowView(_controller, job.Id);
                    _jobRows[job.Id] = view;
                }
                view.Update(job);

                if (i >= _jobOrder.Count || !string.Equals(_jobOrder[i], job.Id, StringComparison.Ordinal))
                {
                    int existingIdx = _jobOrder.IndexOf(job.Id);
                    if (existingIdx >= 0)
                    {
                        _jobsPanel.Children.RemoveAt(existingIdx);
                        _jobOrder.RemoveAt(existingIdx);
                    }
                    _jobsPanel.Children.Insert(i, view.Root);
                    _jobOrder.Insert(i, job.Id);
                }
            }
        }

        private System.Windows.Controls.Border BuildLocalRunBanner(LocalPendingRun p)
        {
            var sp = new System.Windows.Controls.StackPanel();
            var head = new System.Windows.Controls.Grid();
            head.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            head.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            string title = "[" + UiTheme.FormatKindLabel(p.Kind) + "] " + p.Title +
                           (!string.IsNullOrWhiteSpace(p.RequestedModel) ? "　·　请求模型：" + p.RequestedModel : "");
            var t = UiTheme.MakeText(title, 13.5, System.Windows.FontWeights.SemiBold, UiTheme.Ink, wrap: true);
            System.Windows.Controls.Grid.SetColumn(t, 0);
            head.Children.Add(t);

            var right = new System.Windows.Controls.StackPanel { Orientation = System.Windows.Controls.Orientation.Horizontal };
            var statusBrush = p.Failed ? UiTheme.ErrFg : (p.Finished ? UiTheme.GreenFg : UiTheme.Blue);
            var stLbl = UiTheme.MakeText(p.Status, 12, System.Windows.FontWeights.SemiBold, statusBrush);
            stLbl.Margin = new System.Windows.Thickness(8, 0, 8, 0);
            right.Children.Add(stLbl);

            if (p.Finished)
            {
                var copyBtn = UiTheme.MakeButton("复制", ButtonTone.Secondary, 12, new System.Windows.Thickness(8, 3, 8, 3));
                copyBtn.Click += (_, _) => UiTheme.TryCopyClipboard(p.Answer);
                right.Children.Add(copyBtn);

                var dismissBtn = UiTheme.MakeButton("收起", ButtonTone.PlainMuted, 12, new System.Windows.Thickness(8, 3, 8, 3));
                dismissBtn.Margin = new System.Windows.Thickness(4, 0, 0, 0);
                dismissBtn.Click += (_, _) =>
                {
                    _controller.PendingRuns.Remove(p);
                    RenderFromState();
                };
                right.Children.Add(dismissBtn);
            }
            System.Windows.Controls.Grid.SetColumn(right, 1);
            head.Children.Add(right);
            sp.Children.Add(head);

            if (!string.IsNullOrWhiteSpace(p.Answer))
            {
                var ans = UiTheme.MakeText(p.Answer, 12.5, System.Windows.FontWeights.Normal, UiTheme.Note, wrap: true);
                ans.Margin = new System.Windows.Thickness(0, 6, 0, 0);
                sp.Children.Add(ans);
            }

            return new System.Windows.Controls.Border
            {
                Background = p.Failed ? UiTheme.ErrBg : (p.Finished ? UiTheme.GreenBg : UiTheme.BlueSoftBg),
                BorderBrush = p.Failed ? UiTheme.ErrBorder : (p.Finished ? UiTheme.SwitchOn : UiTheme.BlueSoftBorder),
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(10),
                Padding = new System.Windows.Thickness(14, 10, 14, 10),
                Margin = new System.Windows.Thickness(0, 0, 0, 8),
                Child = sp
            };
        }

        private static string GetComboTag(System.Windows.Controls.ComboBox combo)
        {
            if (combo.SelectedItem is System.Windows.Controls.ComboBoxItem item && item.Tag is string s)
            {
                return s;
            }
            return "";
        }

        // ======================== 预览与二次确认派单 ========================

        private async Task HandlePreviewOrderAsync()
        {
            string prompt = _dispatchPromptBox.Text ?? "";
            if (string.IsNullOrWhiteSpace(prompt))
            {
                _controller.ReportError("请先输入任务文本再预览派单。");
                return;
            }

            string kind = GetComboTag(_dispatchKindCombo);
            if (string.IsNullOrEmpty(kind)) kind = "work";
            string memberId = GetComboTag(_dispatchMemberCombo);
            string author = (_dispatchAuthorCombo.Text ?? "").Trim();
            if (string.IsNullOrEmpty(author)) author = "unknown";

            string requestedModelHint = "";
            if (!string.IsNullOrEmpty(memberId))
            {
                var picked = _controller.State.Members.FirstOrDefault(m => m.Id == memberId);
                if (picked != null)
                {
                    requestedModelHint = picked.Model + (picked.Verified ? "（有回执）" : "（未试用）");
                }
            }

            _previewSubmitBtn.IsEnabled = false;
            string oldBtnLabel = (_previewSubmitBtn.Content as string) ?? "预览并确认派单";
            _previewSubmitBtn.Content = "正在生成预览…";

            CoreResult<PreviewData> res;
            try
            {
                res = await _controller.Client.PreviewJobAsync(kind, prompt, memberId, author, _controller.ShutdownToken);
            }
            finally
            {
                _previewSubmitBtn.Content = oldBtnLabel;
                _previewSubmitBtn.IsEnabled = true;
            }

            if (!res.Ok || res.Data == null)
            {
                _controller.ReportError(res.Error);
                return;
            }

            _controller.ClearError();
            // 预览成功后按约定同步一次最新 state（不影响当前弹窗与表单输入）
            _ = _controller.RefreshStateAsync(isManual: false);

            OpenPreviewConfirmModal(res.Data, prompt, kind, requestedModelHint);
        }

        private void OpenPreviewConfirmModal(PreviewData preview, string prompt, string kind, string requestedModelHint)
        {
            var sp = new System.Windows.Controls.StackPanel();
            sp.Children.Add(UiTheme.MakeText("确认派发工单", 18.5, System.Windows.FontWeights.Bold));

            var tip = UiTheme.MakeText(
                "请仔细核对核心返回的请求模型与可能产生的计费提示。以服务端实际调用为准，点击「确认执行」后立即在后台异步运行：",
                13, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            tip.Margin = new System.Windows.Thickness(0, 8, 0, 14);
            sp.Children.Add(tip);

            var summaryBox = UiTheme.MakeTextBox(
                string.IsNullOrWhiteSpace(preview.Summary) ? "（核心未提供额外摘要，确认后将按当前策略执行）" : preview.Summary,
                multiline: true,
                minHeight: 110);
            summaryBox.IsReadOnly = true;
            summaryBox.MaxHeight = 260;
            summaryBox.Background = UiTheme.TableHeadBg;
            sp.Children.Add(summaryBox);

            var warnNote = UiTheme.MakeText(
                "提示：调用外部 API 或商业工具可能产生接口费用或消耗套餐额度。确认提交后仍可在本窗口继续派下一单。",
                12.5, System.Windows.FontWeights.Medium, UiTheme.WarnFg, wrap: true);
            warnNote.Margin = new System.Windows.Thickness(0, 12, 0, 18);
            sp.Children.Add(warnNote);

            var actions = MakeModalFooterButtons("取消", "确认执行", out var cancelBtn, out var okBtn);
            cancelBtn.Click += (_, _) => CloseModal();
            okBtn.Click += (_, _) =>
            {
                CloseModal();
                _dispatchPromptBox.Clear();
                _controller.SubmitConfirmedTicketAsync(preview.Ticket, prompt, kind, requestedModelHint);
            };
            sp.Children.Add(actions);

            ShowModal(sp, cleanup: null);
        }

        // ======================== 模态框：移除/取消主导确认、改名、添加成员 ========================

        internal void OpenConfirmModal(string title, string message, string confirmLabel, Func<Task> onConfirm)
        {
            var sp = new System.Windows.Controls.StackPanel();
            sp.Children.Add(UiTheme.MakeText(title, 18, System.Windows.FontWeights.Bold));

            var body = UiTheme.MakeText(message, 13.5, System.Windows.FontWeights.Normal, UiTheme.Note, wrap: true);
            body.LineHeight = 22;
            body.Margin = new System.Windows.Thickness(0, 10, 0, 20);
            sp.Children.Add(body);

            var actions = MakeModalFooterButtons("取消", confirmLabel, out var cancelBtn, out var okBtn);
            cancelBtn.Click += (_, _) => CloseModal();
            okBtn.Click += async (_, _) =>
            {
                okBtn.IsEnabled = false;
                cancelBtn.IsEnabled = false;
                try
                {
                    await onConfirm();
                }
                finally
                {
                    CloseModal();
                }
            };
            sp.Children.Add(actions);

            ShowModal(sp, cleanup: null);
        }

        internal void OpenRenameMemberModal(MemberInfo member)
        {
            var sp = new System.Windows.Controls.StackPanel();
            sp.Children.Add(UiTheme.MakeText("修改成员显示名", 18, System.Windows.FontWeights.Bold));

            var nameBox = UiTheme.MakeTextBox(member.Name);
            nameBox.Margin = new System.Windows.Thickness(0, 14, 0, 18);
            sp.Children.Add(nameBox);

            var errText = UiTheme.MakeText("", 12.5, System.Windows.FontWeights.Medium, UiTheme.ErrFg, wrap: true);
            errText.Margin = new System.Windows.Thickness(0, 0, 0, 10);
            errText.Visibility = System.Windows.Visibility.Collapsed;
            sp.Children.Add(errText);

            var actions = MakeModalFooterButtons("取消", "保存", out var cancelBtn, out var okBtn);
            cancelBtn.Click += (_, _) => CloseModal();
            okBtn.Click += async (_, _) =>
            {
                string newName = (nameBox.Text ?? "").Trim();
                if (string.IsNullOrEmpty(newName))
                {
                    errText.Text = "成员名称不能为空。";
                    errText.Visibility = System.Windows.Visibility.Visible;
                    return;
                }
                okBtn.IsEnabled = false;
                bool ok = await _controller.ExecuteMutationAsync(
                    ct => _controller.Client.EditMemberNameAsync(member.Id, newName, ct),
                    "已重命名为「" + newName + "」。");
                okBtn.IsEnabled = true;
                if (ok) CloseModal();
                else
                {
                    errText.Text = _controller.LastError;
                    errText.Visibility = System.Windows.Visibility.Visible;
                }
            };
            sp.Children.Add(actions);

            ShowModal(sp, cleanup: null);
        }

        public void OpenAddMemberModal()
        {
            var st = _controller.State;
            var sp = new System.Windows.Controls.StackPanel();

            var topRow = new System.Windows.Controls.Grid();
            topRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            topRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            var h = UiTheme.MakeText("添加军团成员", 19, System.Windows.FontWeights.Bold);
            System.Windows.Controls.Grid.SetColumn(h, 0);
            topRow.Children.Add(h);
            var closeTopBtn = UiTheme.MakeButton("关闭", ButtonTone.PlainMuted, 13, new System.Windows.Thickness(8, 4, 8, 4));
            System.Windows.Controls.Grid.SetColumn(closeTopBtn, 1);
            topRow.Children.Add(closeTopBtn);
            sp.Children.Add(topRow);

            var intro = UiTheme.MakeText(
                "支持本机工具、兼容 OpenAI 接口（填到 /v1）及本地 Ollama，也可直接复用已接入来源添加更多模型。新增成员默认停用，密钥仅单次传给核心且绝不落盘保存。",
                12.5, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            intro.Margin = new System.Windows.Thickness(0, 6, 0, 14);
            sp.Children.Add(intro);

            // 模式切换：新建连接 vs 复用已有来源
            bool hasExistingSources = st.Sources.Count > 0;
            bool reuseMode = false;

            var modeBar = new System.Windows.Controls.Border
            {
                Background = UiTheme.TrackBg,
                CornerRadius = new System.Windows.CornerRadius(9),
                Padding = new System.Windows.Thickness(3),
                Margin = new System.Windows.Thickness(0, 0, 0, 14)
            };
            var modeGrid = new System.Windows.Controls.Grid();
            modeGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            modeGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });

            var tabNewBtn = UiTheme.MakeButton("新建连接并添加成员", ButtonTone.TrackActiveWhite, 13, new System.Windows.Thickness(10, 6, 10, 6));
            var tabReuseBtn = UiTheme.MakeButton(
                hasExistingSources ? "复用已有来源 (" + st.Sources.Count + ")" : "复用已有来源（暂无）",
                ButtonTone.TrackItem, 13, new System.Windows.Thickness(10, 6, 10, 6));
            tabReuseBtn.IsEnabled = hasExistingSources;

            System.Windows.Controls.Grid.SetColumn(tabNewBtn, 0);
            System.Windows.Controls.Grid.SetColumn(tabReuseBtn, 1);
            modeGrid.Children.Add(tabNewBtn);
            modeGrid.Children.Add(tabReuseBtn);
            modeBar.Child = modeGrid;
            sp.Children.Add(modeBar);

            // -------- 新建连接面板 --------
            var newConnPanel = new System.Windows.Controls.StackPanel();

            var kindCombo = UiTheme.MakeComboBox(320, editable: false);
            ToolInfo? openaiTool = null;
            ToolInfo? ollamaTool = null;
            for (int i = 0; i < st.Tools.Count; i++)
            {
                var tool = st.Tools[i];
                if (string.Equals(tool.Kind, "openai", StringComparison.OrdinalIgnoreCase))
                {
                    openaiTool = tool;
                    continue;
                }
                if (string.Equals(tool.Kind, "ollama", StringComparison.OrdinalIgnoreCase))
                {
                    ollamaTool = tool;
                    continue;
                }
                bool found = !string.IsNullOrWhiteSpace(tool.Path);
                string label = (string.IsNullOrWhiteSpace(tool.Name) ? tool.Kind : tool.Name) +
                               " (" + tool.Kind + ") · " + (found ? "本机已发现" : "本机未发现");
                kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = label,
                    Tag = new AddKindOption { Kind = tool.Kind, DisplayName = string.IsNullOrWhiteSpace(tool.Name) ? tool.Kind : tool.Name, Tool = tool }
                });
            }
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
            {
                Content = "OpenAI 兼容接口 (openai · 地址填到 /v1)",
                Tag = new AddKindOption { Kind = "openai", DisplayName = openaiTool != null && !string.IsNullOrWhiteSpace(openaiTool.Name) ? openaiTool.Name : "兼容 API", Tool = openaiTool }
            });
            kindCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
            {
                Content = "Ollama 本地模型服务 (ollama)",
                Tag = new AddKindOption { Kind = "ollama", DisplayName = ollamaTool != null && !string.IsNullOrWhiteSpace(ollamaTool.Name) ? ollamaTool.Name : "Ollama", Tool = ollamaTool }
            });

            newConnPanel.Children.Add(MakeFieldLabel("连接类型"));
            newConnPanel.Children.Add(kindCombo);

            // 工具发现状态与可选官网按钮（不自动安装）
            var toolHintBorder = new System.Windows.Controls.Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new System.Windows.CornerRadius(8),
                Padding = new System.Windows.Thickness(10, 8, 10, 8),
                Margin = new System.Windows.Thickness(0, 8, 0, 4),
                Visibility = System.Windows.Visibility.Collapsed
            };
            var toolHintStack = new System.Windows.Controls.StackPanel();
            var toolHintText = UiTheme.MakeText("", 12.5, System.Windows.FontWeights.Normal, UiTheme.Note, wrap: true);
            toolHintStack.Children.Add(toolHintText);
            var toolUrlRow = new System.Windows.Controls.WrapPanel { Margin = new System.Windows.Thickness(0, 6, 0, 0) };
            toolHintStack.Children.Add(toolUrlRow);
            toolHintBorder.Child = toolHintStack;
            newConnPanel.Children.Add(toolHintBorder);

            var endpointLabel = MakeFieldLabel("工具绝对路径或接口地址");
            newConnPanel.Children.Add(endpointLabel);
            var endpointBox = UiTheme.MakeTextBox();
            newConnPanel.Children.Add(endpointBox);

            newConnPanel.Children.Add(MakeFieldLabel("接口密钥（可选，严禁持久化，关闭即销毁）"));
            var keyPasswordBox = new System.Windows.Controls.PasswordBox
            {
                FontFamily = UiTheme.FontMain,
                FontSize = 13.5,
                Foreground = UiTheme.Ink,
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.InputBorder,
                BorderThickness = new System.Windows.Thickness(1),
                Padding = new System.Windows.Thickness(9, 6, 9, 6),
                MinHeight = 34,
                VerticalContentAlignment = System.Windows.VerticalAlignment.Center
            };
            newConnPanel.Children.Add(keyPasswordBox);

            // -------- 复用已有来源面板 --------
            var reusePanel = new System.Windows.Controls.StackPanel
            {
                Visibility = System.Windows.Visibility.Collapsed
            };
            reusePanel.Children.Add(MakeFieldLabel("选择已接入来源"));
            var sourceCombo = UiTheme.MakeComboBox(320, editable: false);
            for (int i = 0; i < st.Sources.Count; i++)
            {
                var s = st.Sources[i];
                string lbl = (string.IsNullOrWhiteSpace(s.Name) ? s.Kind : s.Name) +
                             (string.IsNullOrWhiteSpace(s.Endpoint) ? "" : " · " + s.Endpoint);
                sourceCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = lbl,
                    Tag = s
                });
            }
            if (sourceCombo.Items.Count > 0) sourceCombo.SelectedIndex = 0;
            reusePanel.Children.Add(sourceCombo);

            sp.Children.Add(newConnPanel);
            sp.Children.Add(reusePanel);

            // -------- 共用字段：请求模型（支持探测 + 手填）& 成员昵称 & 并发上限 --------
            sp.Children.Add(MakeFieldLabel("请求模型原名（可点右侧探测，也可直接手填。以服务端回执为准）"));
            var modelGrid = new System.Windows.Controls.Grid();
            modelGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            modelGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var modelCombo = UiTheme.MakeComboBox(220, editable: true);
            System.Windows.Controls.Grid.SetColumn(modelCombo, 0);
            modelGrid.Children.Add(modelCombo);

            var discoverBtn = UiTheme.MakeButton("探测模型", ButtonTone.Secondary, 13, new System.Windows.Thickness(12, 6, 12, 6));
            discoverBtn.Margin = new System.Windows.Thickness(8, 0, 0, 0);
            System.Windows.Controls.Grid.SetColumn(discoverBtn, 1);
            modelGrid.Children.Add(discoverBtn);
            sp.Children.Add(modelGrid);

            var nameLimitGrid = new System.Windows.Controls.Grid();
            nameLimitGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            nameLimitGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var namePanel = new System.Windows.Controls.StackPanel();
            namePanel.Children.Add(MakeFieldLabel("成员显示昵称"));
            var nameBox = UiTheme.MakeTextBox();
            namePanel.Children.Add(nameBox);
            System.Windows.Controls.Grid.SetColumn(namePanel, 0);
            nameLimitGrid.Children.Add(namePanel);

            var limitPanel = new System.Windows.Controls.StackPanel
            {
                Margin = new System.Windows.Thickness(12, 0, 0, 0),
                Width = 104
            };
            limitPanel.Children.Add(MakeFieldLabel("并发上限"));
            var limitCombo = UiTheme.MakeComboBox(90, editable: false);
            int[] limits = new[] { 1, 2, 3, 4, 5, 8, 10, 15 };
            for (int i = 0; i < limits.Length; i++)
            {
                limitCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = limits[i].ToString(CultureInfo.InvariantCulture),
                    Tag = limits[i]
                });
            }
            limitCombo.SelectedIndex = 2; // 默认 3
            limitPanel.Children.Add(limitCombo);
            System.Windows.Controls.Grid.SetColumn(limitPanel, 1);
            nameLimitGrid.Children.Add(limitPanel);

            sp.Children.Add(nameLimitGrid);

            var modalMsgText = UiTheme.MakeText("", 12.5, System.Windows.FontWeights.Medium, UiTheme.ErrFg, wrap: true);
            modalMsgText.Margin = new System.Windows.Thickness(0, 12, 0, 0);
            modalMsgText.Visibility = System.Windows.Visibility.Collapsed;
            sp.Children.Add(modalMsgText);

            var footer = MakeModalFooterButtons("取消", "添加成员（默认停用）", out var cancelBtn, out var submitBtn);
            footer.Margin = new System.Windows.Thickness(0, 18, 0, 0);
            sp.Children.Add(footer);

            void UpdateModeUi()
            {
                UiTheme.ApplyButtonTone(tabNewBtn, reuseMode ? ButtonTone.TrackItem : ButtonTone.TrackActiveWhite, 7);
                UiTheme.ApplyButtonTone(tabReuseBtn, reuseMode ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem, 7);
                newConnPanel.Visibility = reuseMode ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;
                reusePanel.Visibility = reuseMode ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
                limitPanel.Visibility = reuseMode ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;
                modalMsgText.Visibility = System.Windows.Visibility.Collapsed;
            }

            endpointBox.TextChanged += (_, _) => { keyPasswordBox.Clear(); modelCombo.Items.Clear(); modelCombo.Text = ""; nameBox.Text = ""; };

            void AppendOptionalWebsiteButtons(ToolInfo? tool)
            {
                if (tool == null || string.IsNullOrWhiteSpace(tool.Url)) return;
                string url = tool.Url.Trim();
                var copyUrlBtn = UiTheme.MakeButton("复制官网地址", ButtonTone.Secondary, 12, new System.Windows.Thickness(9, 4, 9, 4));
                copyUrlBtn.Margin = new System.Windows.Thickness(0, 0, 8, 0);
                copyUrlBtn.Click += (_, _) =>
                {
                    if (UiTheme.TryCopyClipboard(url))
                    {
                        modalMsgText.Foreground = UiTheme.GreenFg;
                        modalMsgText.Text = "已复制官网地址：" + url;
                        modalMsgText.Visibility = System.Windows.Visibility.Visible;
                    }
                };
                toolUrlRow.Children.Add(copyUrlBtn);

                if (Uri.TryCreate(url, UriKind.Absolute, out var uri) &&
                    (string.Equals(uri.Scheme, "https", StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(uri.Scheme, "http", StringComparison.OrdinalIgnoreCase)))
                {
                    var openUrlBtn = UiTheme.MakeButton("打开官网", ButtonTone.PlainBlue, 12, new System.Windows.Thickness(8, 4, 8, 4));
                    openUrlBtn.Click += (_, _) =>
                    {
                        try
                        {
                            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
                        }
                        catch (Exception ex)
                        {
                            modalMsgText.Foreground = UiTheme.ErrFg;
                            modalMsgText.Text = "无法打开浏览器：" + ex.Message;
                            modalMsgText.Visibility = System.Windows.Visibility.Visible;
                        }
                    };
                    toolUrlRow.Children.Add(openUrlBtn);
                }
            }

            void ApplySelectedKindDefaults()
            {
                if (kindCombo.SelectedItem is not System.Windows.Controls.ComboBoxItem cbi ||
                    cbi.Tag is not AddKindOption opt)
                {
                    return;
                }

                toolUrlRow.Children.Clear();
                if (opt.Kind == "openai")
                {
                    endpointLabel.Text = "兼容接口地址（请填到 /v1，例如 https://api.example.com/v1）";
                    endpointBox.Text = "";
                    toolHintText.Text = "提示：兼容 OpenAI 接口请填写到 /v1 结尾，并输入对应接口密钥。";
                    AppendOptionalWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = System.Windows.Visibility.Visible;
                }
                else if (opt.Kind == "ollama")
                {
                    endpointLabel.Text = "Ollama 服务地址（默认 http://127.0.0.1:11434）";
                    endpointBox.Text = opt.Tool != null && opt.Tool.Path.StartsWith("http", StringComparison.OrdinalIgnoreCase)
                        ? opt.Tool.Path
                        : "http://127.0.0.1:11434";
                    toolHintText.Text = "默认连接本机 11434 端口，无密码可留空密钥，点「探测模型」即可读取已拉取模型。";
                    AppendOptionalWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = System.Windows.Visibility.Visible;
                }
                else if (opt.Tool != null)
                {
                    bool found = !string.IsNullOrWhiteSpace(opt.Tool.Path);
                    endpointLabel.Text = "工具可执行文件绝对路径";
                    endpointBox.Text = found ? opt.Tool.Path : "";
                    toolHintText.Text = found
                        ? "已自动填入本机检测到的路径，如需更换版本可手动修改。"
                        : "本机暂未自动发现「" + opt.DisplayName + "」（不会自动下载安装）。若已安装请手填绝对路径，也可前往官网查看：";
                    AppendOptionalWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = System.Windows.Visibility.Visible;
                }

            }

            tabNewBtn.Click += (_, _) => { reuseMode = false; UpdateModeUi(); };
            tabReuseBtn.Click += (_, _) => { reuseMode = true; UpdateModeUi(); };
            kindCombo.SelectionChanged += (_, _) => ApplySelectedKindDefaults();

            // 默认优先选中第一个本机已发现工具，否则选第一项
            int defaultKindIdx = 0;
            for (int i = 0; i < kindCombo.Items.Count; i++)
            {
                if (kindCombo.Items[i] is System.Windows.Controls.ComboBoxItem cbi &&
                    cbi.Tag is AddKindOption opt &&
                    opt.Tool != null &&
                    !string.IsNullOrWhiteSpace(opt.Tool.Path))
                {
                    defaultKindIdx = i;
                    break;
                }
            }
            if (kindCombo.Items.Count > 0)
            {
                kindCombo.SelectedIndex = defaultKindIdx;
            }

            // 探测模型按钮
            discoverBtn.Click += async (_, _) =>
            {
                modalMsgText.Visibility = System.Windows.Visibility.Collapsed;
                discoverBtn.IsEnabled = false;
                discoverBtn.Content = "探测中…";

                CoreResult<List<string>> discRes;
                try
                {
                    if (reuseMode)
                    {
                        if (sourceCombo.SelectedItem is not System.Windows.Controls.ComboBoxItem sItem ||
                            sItem.Tag is not SourceInfo src)
                        {
                            modalMsgText.Foreground = UiTheme.ErrFg;
                            modalMsgText.Text = "请先选择要复用的来源。";
                            modalMsgText.Visibility = System.Windows.Visibility.Visible;
                            return;
                        }
                        discRes = await _controller.Client.DiscoverBySourceAsync(src.Id, _controller.ShutdownToken);
                    }
                    else
                    {
                        if (kindCombo.SelectedItem is not System.Windows.Controls.ComboBoxItem kItem ||
                            kItem.Tag is not AddKindOption opt)
                        {
                            return;
                        }
                        string ep = (endpointBox.Text ?? "").Trim();
                        string pwd = keyPasswordBox.Password ?? "";
                        discRes = await _controller.Client.DiscoverByConnectionAsync(opt.Kind, ep, pwd, _controller.ShutdownToken);
                    }
                }
                finally
                {
                    discoverBtn.Content = "探测模型";
                    discoverBtn.IsEnabled = true;
                }

                if (!discRes.Ok || discRes.Data == null)
                {
                    modalMsgText.Foreground = UiTheme.ErrFg;
                    modalMsgText.Text = "探测失败：" + discRes.Error + "（仍可直接手填模型原名添加）";
                    modalMsgText.Visibility = System.Windows.Visibility.Visible;
                    return;
                }

                _ = _controller.RefreshStateAsync(isManual: false);

                string prevModel = (modelCombo.Text ?? "").Trim();
                modelCombo.Items.Clear();
                for (int i = 0; i < discRes.Data.Count; i++)
                {
                    modelCombo.Items.Add(discRes.Data[i]);
                }

                if (discRes.Data.Count > 0)
                {
                    modelCombo.Text = string.IsNullOrEmpty(prevModel) ? discRes.Data[0] : prevModel;
                    modalMsgText.Foreground = UiTheme.GreenFg;
                    modalMsgText.Text = "已探测到 " + discRes.Data.Count + " 个模型，可下拉选择或自行手填修改。";
                }
                else
                {
                    modalMsgText.Foreground = UiTheme.WarnFg;
                    modalMsgText.Text = "未返回模型列表，请直接在输入框手填模型原名。";
                }
                modalMsgText.Visibility = System.Windows.Visibility.Visible;
            };

            // 提交新增成员
            submitBtn.Click += async (_, _) =>
            {
                modalMsgText.Visibility = System.Windows.Visibility.Collapsed;
                string model = (modelCombo.Text ?? "").Trim();
                string memberName = (nameBox.Text ?? "").Trim();

                if (string.IsNullOrEmpty(model))
                {
                    modalMsgText.Foreground = UiTheme.ErrFg;
                    modalMsgText.Text = "请填写或选择请求模型原名。";
                    modalMsgText.Visibility = System.Windows.Visibility.Visible;
                    return;
                }
                if (string.IsNullOrEmpty(memberName))
                {
                    memberName = model;
                }

                submitBtn.IsEnabled = false;
                cancelBtn.IsEnabled = false;

                CoreResult<bool> addRes;
                try
                {
                    if (reuseMode)
                    {
                        if (sourceCombo.SelectedItem is not System.Windows.Controls.ComboBoxItem sItem ||
                            sItem.Tag is not SourceInfo src)
                        {
                            modalMsgText.Foreground = UiTheme.ErrFg;
                            modalMsgText.Text = "请选择已有来源。";
                            modalMsgText.Visibility = System.Windows.Visibility.Visible;
                            return;
                        }
                        addRes = await _controller.Client.AddExistingSourceMemberAsync(src.Id, memberName, model, _controller.ShutdownToken);
                    }
                    else
                    {
                        if (kindCombo.SelectedItem is not System.Windows.Controls.ComboBoxItem kItem ||
                            kItem.Tag is not AddKindOption opt)
                        {
                            return;
                        }
                        string ep = (endpointBox.Text ?? "").Trim();
                        string pwd = keyPasswordBox.Password ?? "";
                        int lim = 3;
                        if (limitCombo.SelectedItem is System.Windows.Controls.ComboBoxItem lItem && lItem.Tag is int lv)
                        {
                            lim = lv;
                        }
                        addRes = await _controller.Client.AddNewConnectionMemberAsync(
                            opt.Kind, memberName, ep, model, pwd, lim, _controller.ShutdownToken);
                    }
                }
                finally
                {
                    submitBtn.IsEnabled = true;
                    cancelBtn.IsEnabled = true;
                }

                if (!addRes.Ok)
                {
                    modalMsgText.Foreground = UiTheme.ErrFg;
                    modalMsgText.Text = addRes.Error;
                    modalMsgText.Visibility = System.Windows.Visibility.Visible;
                    return;
                }

                // 成功后立即擦除密码框并刷新 state
                keyPasswordBox.Clear();
                CloseModal();
                _controller.ClearError();
                _controller.SetNotice("已添加成员「" + memberName + "」（默认停用，请在总表中勾选分工并开启启用）。");
                await _controller.RefreshStateAsync(isManual: true);
            };

            closeTopBtn.Click += (_, _) => CloseModal();
            cancelBtn.Click += (_, _) => CloseModal();

            ShowModal(sp, cleanup: () =>
            {
                keyPasswordBox.Clear();
            });
        }

        private sealed class AddKindOption
        {
            public string Kind { get; init; } = "";
            public string DisplayName { get; init; } = "";
            public ToolInfo? Tool { get; init; }
        }

        private static System.Windows.Controls.TextBlock MakeFieldLabel(string text)
        {
            var tb = UiTheme.MakeText(text, 12.5, System.Windows.FontWeights.SemiBold, UiTheme.Note, wrap: true);
            tb.Margin = new System.Windows.Thickness(0, 10, 0, 5);
            return tb;
        }

        private static System.Windows.Controls.Grid MakeModalFooterButtons(
            string cancelLabel,
            string okLabel,
            out System.Windows.Controls.Button cancelBtn,
            out System.Windows.Controls.Button okBtn)
        {
            var g = new System.Windows.Controls.Grid();
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            g.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            cancelBtn = UiTheme.MakeButton(cancelLabel, ButtonTone.Secondary, 13.5, new System.Windows.Thickness(16, 8, 16, 8));
            cancelBtn.Margin = new System.Windows.Thickness(0, 0, 10, 0);
            System.Windows.Controls.Grid.SetColumn(cancelBtn, 1);
            g.Children.Add(cancelBtn);

            okBtn = UiTheme.MakeButton(okLabel, ButtonTone.PrimaryBlue, 13.5, new System.Windows.Thickness(18, 8, 18, 8));
            System.Windows.Controls.Grid.SetColumn(okBtn, 2);
            g.Children.Add(okBtn);
            return g;
        }

        private void ShowModal(System.Windows.UIElement content, Action? cleanup)
        {
            CloseModal();
            _onModalCloseCleanup = cleanup;
            _modalCardHost.Child = content;
            _modalOverlay.Visibility = System.Windows.Visibility.Visible;
        }

        private void CloseModal()
        {
            try
            {
                _onModalCloseCleanup?.Invoke();
            }
            catch
            {
                // 忽略清理异常
            }
            _onModalCloseCleanup = null;
            _modalCardHost.Child = null;
            _modalOverlay.Visibility = System.Windows.Visibility.Collapsed;
        }
    }

    // ======================== A总表成员行视图（原地更新防抖） ========================

    internal sealed class MemberRowView
    {
        private static readonly string[] RoleKeys = new[] { "lead", "work", "review" };
        private static readonly string[] RoleNames = new[] { "主导", "执行", "审稿" };

        private readonly ManageWindow _owner;
        private readonly LegionController _controller;

        private readonly System.Windows.Controls.Panel _nameCellPanel;
        private readonly System.Windows.Controls.Border _avatarBorder;
        private readonly System.Windows.Controls.TextBlock _avatarText;
        private readonly System.Windows.Controls.TextBlock _nameText;
        private readonly System.Windows.Controls.Border _leadBadge;
        private readonly System.Windows.Controls.Border _verifyBadge;
        private readonly System.Windows.Controls.TextBlock _verifyText;
        private readonly System.Windows.Controls.TextBlock _subMetaText;

        private readonly System.Windows.Controls.CheckBox[] _roleChecks = new System.Windows.Controls.CheckBox[3];
        private readonly System.Windows.Controls.TextBlock[] _roleDashes = new System.Windows.Controls.TextBlock[3];
        private readonly PillSwitch _enableSwitch;

        private MemberInfo _current = new MemberInfo();
        private bool _isCurrentLead;
        private bool _suppress;

        public System.Windows.Controls.Border Root { get; }

        public MemberRowView(ManageWindow owner, LegionController controller, string memberId)
        {
            _owner = owner;
            _controller = controller;
            _current = new MemberInfo { Id = memberId };

            var grid = ManageWindow.MakeRosterGridRow(isHeader: false);

            // 第 0 列：头像 + 名字 + 改名 + 有回执/未试用徽章 + 来源/请求模型静态标识
            var nameRow = new System.Windows.Controls.Grid();
            nameRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });
            nameRow.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });

            _avatarText = UiTheme.MakeText("A", 13.5, System.Windows.FontWeights.Bold);
            _avatarText.HorizontalAlignment = System.Windows.HorizontalAlignment.Center;
            _avatarText.VerticalAlignment = System.Windows.VerticalAlignment.Center;
            _avatarBorder = new System.Windows.Controls.Border
            {
                Width = 36,
                Height = 36,
                CornerRadius = new System.Windows.CornerRadius(11),
                Margin = new System.Windows.Thickness(0, 0, 12, 0),
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Child = _avatarText
            };
            System.Windows.Controls.Grid.SetColumn(_avatarBorder, 0);
            nameRow.Children.Add(_avatarBorder);

            var infoStack = new System.Windows.Controls.StackPanel
            {
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };

            var titleWrap = new System.Windows.Controls.WrapPanel
            {
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            _nameText = UiTheme.MakeText("", 14, System.Windows.FontWeights.Bold);
            titleWrap.Children.Add(_nameText);

            _leadBadge = new System.Windows.Controls.Border
            {
                Background = UiTheme.BlueSoftBg,
                BorderBrush = UiTheme.BlueSoftBorder,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(5),
                Padding = new System.Windows.Thickness(6, 1, 6, 1),
                Margin = new System.Windows.Thickness(7, 0, 0, 0),
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Visibility = System.Windows.Visibility.Collapsed,
                Child = UiTheme.MakeText("当前主导", 11, System.Windows.FontWeights.SemiBold, UiTheme.Blue)
            };
            titleWrap.Children.Add(_leadBadge);

            _verifyText = UiTheme.MakeText("未试用", 11, System.Windows.FontWeights.Medium, UiTheme.Sub);
            _verifyBadge = new System.Windows.Controls.Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new System.Windows.CornerRadius(5),
                Padding = new System.Windows.Thickness(6, 1, 6, 1),
                Margin = new System.Windows.Thickness(6, 0, 0, 0),
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Child = _verifyText
            };
            titleWrap.Children.Add(_verifyBadge);

            var renameBtn = UiTheme.MakeButton("改名", ButtonTone.PlainMuted, 11.5, new System.Windows.Thickness(6, 1, 6, 1));
            renameBtn.Margin = new System.Windows.Thickness(4, 0, 0, 0);
            renameBtn.Click += (_, _) => _owner.OpenRenameMemberModal(_current);
            titleWrap.Children.Add(renameBtn);

            infoStack.Children.Add(titleWrap);

            _subMetaText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            _subMetaText.Margin = new System.Windows.Thickness(0, 2, 8, 0);
            infoStack.Children.Add(_subMetaText);

            System.Windows.Controls.Grid.SetColumn(infoStack, 1);
            nameRow.Children.Add(infoStack);

            _nameCellPanel = nameRow;
            System.Windows.Controls.Grid.SetColumn(nameRow, 0);
            grid.Children.Add(nameRow);

            // 第 1..3 列：主导 / 执行 / 审稿 复选框（不支持的角色按 caps 灰掉显示 —）
            for (int r = 0; r < 3; r++)
            {
                int roleIdx = r;
                var cellHost = new System.Windows.Controls.Grid();

                var cb = new System.Windows.Controls.CheckBox
                {
                    Cursor = System.Windows.Input.Cursors.Hand,
                    HorizontalAlignment = System.Windows.HorizontalAlignment.Center,
                    VerticalAlignment = System.Windows.VerticalAlignment.Center
                };
                cb.Click += async (_, _) => await OnRoleCheckClickedAsync(roleIdx);
                _roleChecks[r] = cb;
                cellHost.Children.Add(cb);

                var dash = UiTheme.MakeText("—", 14, System.Windows.FontWeights.Normal, UiTheme.Sub);
                dash.HorizontalAlignment = System.Windows.HorizontalAlignment.Center;
                dash.ToolTip = "该成员能力不支持「" + RoleNames[r] + "」角色";
                dash.Visibility = System.Windows.Visibility.Collapsed;
                _roleDashes[r] = dash;
                cellHost.Children.Add(dash);

                System.Windows.Controls.Grid.SetColumn(cellHost, r + 1);
                grid.Children.Add(cellHost);
            }

            // 第 4 列：启用 / 停用开关
            _enableSwitch = new PillSwitch(false);
            _enableSwitch.Toggled += async nextOn => await OnEnableToggledAsync(nextOn);
            grid.Children.Add(ManageWindow.PlaceInCol(_enableSwitch, 4));

            // 第 5 列：移除按钮 ×（必须确认）
            var removeBtn = UiTheme.MakeButton("×", ButtonTone.DangerPlain, 18, new System.Windows.Thickness(8, 2, 8, 3));
            removeBtn.ToolTip = "从军团移除此成员";
            removeBtn.Click += (_, _) => OnRemoveClicked();
            grid.Children.Add(ManageWindow.PlaceInCol(removeBtn, 5));

            Root = new System.Windows.Controls.Border
            {
                BorderBrush = UiTheme.Line,
                BorderThickness = new System.Windows.Thickness(0, 0, 0, 1),
                Padding = new System.Windows.Thickness(10, 8, 6, 8),
                Child = grid
            };
        }

        public void Update(MemberInfo m, string sourceDisplayName, bool isLead)
        {
            _suppress = true;
            try
            {
                _current = m;
                _isCurrentLead = isLead;

                var (bg, fg, icon) = UiTheme.GetAvatarPalette(m.Family, m.Name);
                _avatarBorder.Background = bg;
                _avatarText.Foreground = fg;
                _avatarText.Text = icon;

                _nameText.Text = m.Name;
                _nameCellPanel.Opacity = m.Enabled ? 1.0 : 0.55;
                _leadBadge.Visibility = isLead ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;

                if (m.Verified)
                {
                    _verifyText.Text = "有回执";
                    _verifyText.Foreground = UiTheme.GreenFg;
                    _verifyBadge.Background = UiTheme.GreenBg;
                }
                else
                {
                    _verifyText.Text = "未试用";
                    _verifyText.Foreground = UiTheme.WarnFg;
                    _verifyBadge.Background = UiTheme.WarnBg;
                }

                string famPart = string.IsNullOrWhiteSpace(m.Family) ? "" : "　·　家族：" + m.Family;
                string statusPart = m.Enabled ? "" : "　·　[已停用]";
                _subMetaText.Text = sourceDisplayName + "　·　请求模型：" + (string.IsNullOrWhiteSpace(m.Model) ? "未指定" : m.Model) + famPart + statusPart;

                for (int r = 0; r < 3; r++)
                {
                    string key = RoleKeys[r];
                    bool supported = m.HasCap(key);
                    _roleChecks[r].Visibility = supported ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
                    _roleChecks[r].IsEnabled = supported;
                    _roleChecks[r].IsChecked = supported && m.HasRole(key);
                    _roleDashes[r].Visibility = supported ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;
                }

                _enableSwitch.SetSilently(m.Enabled);
            }
            finally
            {
                _suppress = false;
            }
        }

        private async Task OnRoleCheckClickedAsync(int roleIdx)
        {
            if (_suppress) return;
            bool wantChecked = _roleChecks[roleIdx].IsChecked == true;

            var nextRoles = new List<string>();
            for (int i = 0; i < RoleKeys.Length; i++)
            {
                string k = RoleKeys[i];
                if (!_current.HasCap(k)) continue;
                bool keep = i == roleIdx ? wantChecked : _current.HasRole(k);
                if (keep) nextRoles.Add(k);
            }

            // 如果正在取消当前主导者的“主导”资格，需二次确认
            if (_isCurrentLead && roleIdx == 0 && !wantChecked)
            {
                _suppress = true;
                _roleChecks[0].IsChecked = true;
                _suppress = false;

                string idCopy = _current.Id;
                string nameCopy = _current.Name;
                _owner.OpenConfirmModal(
                    "取消主导资格：" + nameCopy + "？",
                    "该成员是当前全局主导者。取消主导资格后当前主导将退出，新派单会暂停，直到您在悬浮窗重新选定一位主导。已开始的工单继续收尾。",
                    "确认取消主导",
                    async () =>
                    {
                        await _controller.ExecuteMutationAsync(
                            ct => _controller.Client.EditMemberRolesAsync(idCopy, nextRoles, ct));
                    });
                return;
            }

            await _controller.ExecuteMutationAsync(
                ct => _controller.Client.EditMemberRolesAsync(_current.Id, nextRoles, ct));
        }

        private async Task OnEnableToggledAsync(bool nextOn)
        {
            if (_suppress) return;

            if (_isCurrentLead && !nextOn)
            {
                _enableSwitch.SetSilently(true);
                string idCopy = _current.Id;
                string nameCopy = _current.Name;
                _owner.OpenConfirmModal(
                    "停用当前主导：" + nameCopy + "？",
                    "停用后当前全局主导将退出，请在悬浮窗重新选择一位主导。选好前暂停新派单，原有分工勾选会保留。",
                    "确认停用",
                    async () =>
                    {
                        await _controller.ExecuteMutationAsync(
                            ct => _controller.Client.EditMemberEnabledAsync(idCopy, false, ct));
                    });
                return;
            }

            await _controller.ExecuteMutationAsync(
                ct => _controller.Client.EditMemberEnabledAsync(_current.Id, nextOn, ct));
        }

        private void OnRemoveClicked()
        {
            string idCopy = _current.Id;
            string nameCopy = _current.Name;
            string extra = _isCurrentLead
                ? "该成员是当前全局主导者，移除后新派单将暂停，需重新选择全局主导。\n"
                : "";

            _owner.OpenConfirmModal(
                "移除成员「" + nameCopy + "」？",
                extra + "仅从 AI 军团名单中移除，不会卸载本机软件或删除原有账号。已开始的工单将继续收尾。",
                "确认移除",
                async () =>
                {
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.RemoveMemberAsync(idCopy, ct),
                        "已移除成员「" + nameCopy + "」。");
                });
        }
    }

    // ======================== 来源并发与额度行视图 ========================

    internal sealed class SourceRowView
    {
        private readonly LegionController _controller;
        private readonly System.Windows.Controls.TextBlock _titleText;
        private readonly System.Windows.Controls.TextBlock _metaText;
        private readonly System.Windows.Controls.ComboBox _limitCombo;

        private string _sourceId;
        private bool _suppress;

        public System.Windows.Controls.Border Root { get; }

        public SourceRowView(LegionController controller, string sourceId)
        {
            _controller = controller;
            _sourceId = sourceId;

            var grid = new System.Windows.Controls.Grid();
            grid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var left = new System.Windows.Controls.StackPanel { VerticalAlignment = System.Windows.VerticalAlignment.Center };
            _titleText = UiTheme.MakeText("", 13.5, System.Windows.FontWeights.SemiBold);
            _metaText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            _metaText.Margin = new System.Windows.Thickness(0, 2, 12, 0);
            left.Children.Add(_titleText);
            left.Children.Add(_metaText);
            System.Windows.Controls.Grid.SetColumn(left, 0);
            grid.Children.Add(left);

            var right = new System.Windows.Controls.StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };
            var lbl = UiTheme.MakeText("并发上限", 12.5, System.Windows.FontWeights.Normal, UiTheme.Note);
            lbl.Margin = new System.Windows.Thickness(0, 0, 8, 0);
            right.Children.Add(lbl);

            _limitCombo = UiTheme.MakeComboBox(74, editable: false);
            for (int n = 1; n <= 15; n++)
            {
                _limitCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                {
                    Content = n.ToString(CultureInfo.InvariantCulture),
                    Tag = n
                });
            }
            _limitCombo.SelectionChanged += async (_, _) =>
            {
                if (_suppress) return;
                if (_limitCombo.SelectedItem is System.Windows.Controls.ComboBoxItem item && item.Tag is int lim)
                {
                    string idCopy = _sourceId;
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SetSourceLimitAsync(idCopy, lim, ct),
                        "已更新来源并发上限为 " + lim + "。");
                }
            };
            right.Children.Add(_limitCombo);
            System.Windows.Controls.Grid.SetColumn(right, 1);
            grid.Children.Add(right);

            Root = new System.Windows.Controls.Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new System.Windows.CornerRadius(10),
                Padding = new System.Windows.Thickness(14, 9, 14, 9),
                Margin = new System.Windows.Thickness(0, 0, 0, 8),
                Child = grid
            };
        }

        public void Update(SourceInfo src)
        {
            _sourceId = src.Id;
            _titleText.Text = (string.IsNullOrWhiteSpace(src.Name) ? src.Kind : src.Name) +
                              "　·　剩余额度：" + (string.IsNullOrWhiteSpace(src.Quota) ? "未知" : src.Quota);
            _metaText.Text = "类型：" + src.Kind + (string.IsNullOrWhiteSpace(src.Endpoint) ? "" : "　·　" + src.Endpoint);

            if (_limitCombo.IsDropDownOpen) return;

            _suppress = true;
            try
            {
                int foundIdx = -1;
                for (int i = 0; i < _limitCombo.Items.Count; i++)
                {
                    if (_limitCombo.Items[i] is System.Windows.Controls.ComboBoxItem cbi &&
                        cbi.Tag is int v && v == src.Limit)
                    {
                        foundIdx = i;
                        break;
                    }
                }
                if (foundIdx < 0 && src.Limit > 0)
                {
                    _limitCombo.Items.Add(new System.Windows.Controls.ComboBoxItem
                    {
                        Content = src.Limit.ToString(CultureInfo.InvariantCulture),
                        Tag = src.Limit
                    });
                    foundIdx = _limitCombo.Items.Count - 1;
                }
                if (foundIdx >= 0 && _limitCombo.SelectedIndex != foundIdx)
                {
                    _limitCombo.SelectedIndex = foundIdx;
                }
            }
            finally
            {
                _suppress = false;
            }
        }
    }

    // ======================== 工单历史行视图（支持复制 / 取消 / 核查） ========================

    internal sealed class JobRowView
    {
        private readonly LegionController _controller;

        private readonly System.Windows.Controls.TextBlock _titleText;
        private readonly System.Windows.Controls.TextBlock _metaText;
        private readonly System.Windows.Controls.Border _statusBadge;
        private readonly System.Windows.Controls.TextBlock _statusText;
        private readonly System.Windows.Controls.Button _copyBtn;
        private readonly System.Windows.Controls.Button _cancelBtn;
        private readonly System.Windows.Controls.Button _resolveBtn;
        private readonly System.Windows.Controls.TextBox _answerBox;

        private string _jobId;
        private string _rawAnswer = "";

        public System.Windows.Controls.Border Root { get; }

        public JobRowView(LegionController controller, string jobId)
        {
            _controller = controller;
            _jobId = jobId;

            var stack = new System.Windows.Controls.StackPanel();

            var topGrid = new System.Windows.Controls.Grid();
            topGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = new System.Windows.GridLength(1, System.Windows.GridUnitType.Star) });
            topGrid.ColumnDefinitions.Add(new System.Windows.Controls.ColumnDefinition { Width = System.Windows.GridLength.Auto });

            var leftInfo = new System.Windows.Controls.StackPanel();
            _titleText = UiTheme.MakeText("", 14, System.Windows.FontWeights.Bold, UiTheme.Ink, wrap: true);
            _metaText = UiTheme.MakeText("", 12, System.Windows.FontWeights.Normal, UiTheme.Sub, wrap: true);
            _metaText.Margin = new System.Windows.Thickness(0, 2, 10, 0);
            leftInfo.Children.Add(_titleText);
            leftInfo.Children.Add(_metaText);
            System.Windows.Controls.Grid.SetColumn(leftInfo, 0);
            topGrid.Children.Add(leftInfo);

            var actions = new System.Windows.Controls.WrapPanel
            {
                VerticalAlignment = System.Windows.VerticalAlignment.Center
            };

            _statusText = UiTheme.MakeText("", 12, System.Windows.FontWeights.SemiBold);
            _statusBadge = new System.Windows.Controls.Border
            {
                CornerRadius = new System.Windows.CornerRadius(6),
                Padding = new System.Windows.Thickness(8, 3, 8, 3),
                Margin = new System.Windows.Thickness(0, 0, 8, 0),
                VerticalAlignment = System.Windows.VerticalAlignment.Center,
                Child = _statusText
            };
            actions.Children.Add(_statusBadge);

            _copyBtn = UiTheme.MakeButton("复制结果", ButtonTone.Secondary, 12, new System.Windows.Thickness(10, 4, 10, 4));
            _copyBtn.Margin = new System.Windows.Thickness(0, 0, 6, 0);
            _copyBtn.Click += async (_, _) =>
            {
                if (UiTheme.TryCopyClipboard(_rawAnswer))
                {
                    _copyBtn.Content = "已复制 ✓";
                    await Task.Delay(1400);
                    _copyBtn.Content = "复制结果";
                }
            };
            actions.Children.Add(_copyBtn);

            _resolveBtn = UiTheme.MakeButton("标记已核查", ButtonTone.PrimaryBlue, 12, new System.Windows.Thickness(10, 4, 10, 4));
            _resolveBtn.Margin = new System.Windows.Thickness(0, 0, 6, 0);
            _resolveBtn.Click += async (_, _) =>
            {
                string idCopy = _jobId;
                _resolveBtn.IsEnabled = false;
                try
                {
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.ResolveJobAsync(idCopy, ct),
                        "已核查工单 #" + idCopy + "。");
                }
                finally
                {
                    _resolveBtn.IsEnabled = true;
                }
            };
            actions.Children.Add(_resolveBtn);

            _cancelBtn = UiTheme.MakeButton("取消", ButtonTone.DangerPlain, 12, new System.Windows.Thickness(9, 4, 9, 4));
            _cancelBtn.Click += async (_, _) =>
            {
                string idCopy = _jobId;
                _cancelBtn.IsEnabled = false;
                try
                {
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.CancelJobAsync(idCopy, ct),
                        "已发送取消请求（工单 #" + idCopy + "）。");
                }
                finally
                {
                    _cancelBtn.IsEnabled = true;
                }
            };
            actions.Children.Add(_cancelBtn);

            System.Windows.Controls.Grid.SetColumn(actions, 1);
            topGrid.Children.Add(actions);
            stack.Children.Add(topGrid);

            _answerBox = UiTheme.MakeTextBox("", multiline: true, minHeight: 54);
            _answerBox.IsReadOnly = true;
            _answerBox.MaxHeight = 220;
            _answerBox.Background = UiTheme.TableHeadBg;
            _answerBox.Margin = new System.Windows.Thickness(0, 9, 0, 0);
            stack.Children.Add(_answerBox);

            Root = new System.Windows.Controls.Border
            {
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.Line,
                BorderThickness = new System.Windows.Thickness(1),
                CornerRadius = new System.Windows.CornerRadius(12),
                Padding = new System.Windows.Thickness(15, 12, 15, 12),
                Margin = new System.Windows.Thickness(0, 0, 0, 10),
                Child = stack
            };
        }

        public void Update(JobInfo job)
        {
            _jobId = job.Id;
            _rawAnswer = job.Answer ?? "";

            string jobTitle = string.IsNullOrWhiteSpace(job.Name) ? "工单 #" + job.Id : job.Name;
            _titleText.Text = "[" + UiTheme.FormatKindLabel(job.Kind) + "] " + jobTitle;
            _metaText.Text = "编号：" + job.Id +
                             "　·　请求模型：" + (string.IsNullOrWhiteSpace(job.Model) ? "未标示" : job.Model);

            string st = string.IsNullOrWhiteSpace(job.Status) ? "未知" : job.Status;
            _statusText.Text = st;

            bool isRunning = UiTheme.IsRunningStatus(st);
            bool isPendingResolve = UiTheme.IsPendingResolveStatus(st);
            bool isFailed = st.Contains("败", StringComparison.Ordinal) ||
                            st.Contains("错", StringComparison.Ordinal) ||
                            st.Contains("取消", StringComparison.Ordinal);

            if (isRunning)
            {
                _statusBadge.Background = UiTheme.BlueSoftBg;
                _statusText.Foreground = UiTheme.Blue;
            }
            else if (isPendingResolve)
            {
                _statusBadge.Background = UiTheme.WarnBg;
                _statusText.Foreground = UiTheme.WarnFg;
            }
            else if (isFailed)
            {
                _statusBadge.Background = UiTheme.ErrBg;
                _statusText.Foreground = UiTheme.ErrFg;
            }
            else
            {
                _statusBadge.Background = UiTheme.GreenBg;
                _statusText.Foreground = UiTheme.GreenFg;
            }

            _cancelBtn.Visibility = isRunning ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
            _resolveBtn.Visibility = isPendingResolve ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
            _copyBtn.IsEnabled = !string.IsNullOrEmpty(_rawAnswer);

            string displayAnswer = !string.IsNullOrEmpty(_rawAnswer)
                ? _rawAnswer
                : (isRunning ? "工单运行中，等待输出…" : "（暂无输出内容）");

            // 仅在文本确实变化时才更新，保留用户框选与框内滚动位置
            if (!string.Equals(_answerBox.Text, displayAnswer, StringComparison.Ordinal))
            {
                _answerBox.Text = displayAnswer;
            }
        }
    }
}
