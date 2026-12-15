#nullable enable
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Threading;

namespace BeaverWorkshop
{
    public static class Program
    {
        [STAThread]
        public static void Main()
        {
            var app = new Application
            {
                ShutdownMode = ShutdownMode.OnExplicitShutdown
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

    // ======================== JSON v1 数据契约模型 ========================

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
        public bool StrictFamilyVerified { get; init; }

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
        public string Title { get; init; } = "";
        public string Prompt { get; init; } = "";
        public string Member { get; init; } = "";
        public string Source { get; init; } = "";
        public string Author { get; init; } = "";
        public string Lead { get; init; } = "";
        public string LeadModel { get; init; } = "";
        public string LeadDraft { get; init; } = "";
        public string Status { get; init; } = "";
        public string Phase { get; init; } = "";
        public string Served { get; init; } = "";
        public string Answer { get; init; } = "";
        public string Model { get; init; } = "";
        public string Kind { get; init; } = "";
        public string Evidence { get; init; } = "";
        public string Project { get; init; } = "";
        public string Part { get; init; } = "";
        public string RetryOf { get; init; } = "";
        public double? AcceptedAt { get; init; }
        public double? ReceivedAt { get; init; }
        public double? AssessedAt { get; init; }
        public string ReceiptId { get; init; } = "";
        public string Receipt { get; init; } = "";
        public string ReplacedBy { get; init; } = "";
        public double? Start { get; init; }
        public double? End { get; init; }
        public string Reason { get; init; } = "";
        public string Tier { get; init; } = "";
        public bool Probe { get; init; }
        public List<string> FromJobs { get; init; } = new List<string>();

        // 优先使用核心计算的 phase，旧版缺字段时回退 status
        public string EffectivePhase => !string.IsNullOrWhiteSpace(Phase)
            ? Phase
            : (string.IsNullOrWhiteSpace(Status) ? "未知" : Status);

        // V17 & 契约：没有证据不可表演接单。仅核心给出接单阶段或 takenAt 时间戳才认定实际接单
        public bool HasAcceptanceEvidence =>
            AcceptedAt.HasValue ||
            Phase is "已接单" or "执行中";

        public bool IsInFlight =>
            EffectivePhase is "已请求" or "已接单" or "执行中" or "运行中" or "取消中" ||
            UiTheme.IsRunningStatus(EffectivePhase);

        public bool NeedsAssessment
        {
            get
            {
                if (!string.IsNullOrWhiteSpace(Phase))
                {
                    return Phase is "待验收" or "已交回";
                }
                return Status is "已完成" or "异构未核实" && string.IsNullOrWhiteSpace(Evidence);
            }
        }

        public bool NeedsRework => EffectivePhase is "待返工" or "需返工";

        public bool NeedsResolve =>
            UiTheme.IsPendingResolveStatus(EffectivePhase) ||
            UiTheme.IsPendingResolveStatus(Status);

        public bool IsAccepted => EffectivePhase == "已验收";

        public bool NeedsAttention
        {
            get
            {
                if (IsAccepted || IsInFlight || NeedsAssessment) return false;
                return NeedsResolve ||
                       NeedsRework ||
                       EffectivePhase is "需处理" or "需核对" or "待补做" or "异构未核实" or "待主导处理" ||
                       (string.IsNullOrWhiteSpace(Phase) && Status == "异构未核实") ||
                       EffectivePhase.Contains("败", StringComparison.Ordinal) ||
                       EffectivePhase.Contains("错", StringComparison.Ordinal);
            }
        }

        public string DisplayHeadline
        {
            get
            {
                if (!string.IsNullOrWhiteSpace(Title)) return Title.Trim();
                if (!string.IsNullOrWhiteSpace(Prompt))
                {
                    string oneLine = Prompt.Replace("\r", " ").Replace("\n", " ").Trim();
                    return oneLine.Length > 42 ? oneLine.Substring(0, 42) + "…" : oneLine;
                }
                if (!string.IsNullOrWhiteSpace(Name)) return Name.Trim();
                return "工单 #" + Id;
            }
        }
    }

    public sealed class ProjectPartInfo
    {
        public string Id { get; init; } = "";
        public string Title { get; init; } = "";
        public string Prompt { get; init; } = "";
        public string Phase { get; init; } = "";
        public string Job { get; init; } = "";
    }

    public sealed class ProjectInfo
    {
        public string Id { get; init; } = "";
        public string Title { get; init; } = "";
        public List<ProjectPartInfo> Parts { get; init; } = new List<ProjectPartInfo>();
        public string Deliverable { get; init; } = "";
        public string MergeKey { get; init; } = "";
        public bool Ready { get; init; }
        public string Phase { get; init; } = "";
        public string Evidence { get; init; } = "";

        public string EffectivePhase
        {
            get
            {
                if (!string.IsNullOrWhiteSpace(Phase)) return Phase;
                if (!string.IsNullOrWhiteSpace(Evidence)) return "已验收";
                if (Ready) return "待合并";
                return "待派发";
            }
        }

        public bool IsAccepted => EffectivePhase == "已验收";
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
        public bool Paused { get; init; }
        public int LeadEpoch { get; init; }
        public int Revision { get; init; }
        public List<MemberInfo> Members { get; init; } = new List<MemberInfo>();
        public string Lead { get; init; } = "";
        public string Prefer { get; init; } = "";
        public string Review { get; init; } = "";
        public int Days { get; init; }
        public string Policy { get; init; } = "tested";
        public string Basis { get; init; } = "";
        public string[] Reasons { get; init; } = new[] { "", "", "" };
        public int PendingJobs { get; init; }
        public int MergeCount => Projects.Count(p => p.Ready && !p.IsAccepted);
        public int PendingCount => PendingJobs + MergeCount;
        public string InboxSummary => $"待验工单 {PendingJobs} · 待合稿 {MergeCount}";
        public int AttentionCount { get; init; }
        public bool HasServerCounts { get; init; }
        public string Notice { get; init; } = "";
        public List<SourceInfo> Sources { get; init; } = new List<SourceInfo>();
        public List<JobInfo> Jobs { get; init; } = new List<JobInfo>();
        public List<ProjectInfo> Projects { get; init; } = new List<ProjectInfo>();
        public List<ToolInfo> Tools { get; init; } = new List<ToolInfo>();

        public bool HasActiveTeam =>
            !string.IsNullOrEmpty(Lead) && Members.Any(m => string.Equals(m.Id, Lead, StringComparison.Ordinal));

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

        public MemberInfo? FindMember(string memberId)
        {
            if (string.IsNullOrEmpty(memberId)) return null;
            for (int i = 0; i < Members.Count; i++)
            {
                if (string.Equals(Members[i].Id, memberId, StringComparison.Ordinal))
                    return Members[i];
            }
            return null;
        }
    }

    public sealed class RuleGroupInfo
    {
        public string Id { get; init; } = "";
        public string Title { get; init; } = "";
        public string Text { get; init; } = "";
        public string DefaultText { get; init; } = "";
        public string Guard { get; init; } = "";
    }

    public sealed class FeatureRuleInfo
    {
        public string Title { get; init; } = "";
        public string On { get; init; } = "";
        public string Off { get; init; } = "";
        public string Limit { get; init; } = "";
    }

    public sealed class SettingsData
    {
        public bool Paused { get; init; }
        public int Rev { get; init; }
        public string[] Active { get; init; } = new[] { "", "", "" };
        public string[] ActiveNames { get; init; } = new[] { "", "", "" };
        public bool Draft { get; init; }
        public List<RuleGroupInfo> Groups { get; init; } = new List<RuleGroupInfo>();
        public List<FeatureRuleInfo> Features { get; init; } = new List<FeatureRuleInfo>();
        public string Notice { get; init; } = "";
    }

    public sealed class PlanItemInfo
    {
        public string Id { get; init; } = "";
        public string Name { get; init; } = "";
        public string Model { get; init; } = "";
        public string Family { get; init; } = "";
        public string Platform { get; init; } = "";
        public string Source { get; init; } = "";
        public string Detail { get; init; } = "";
        public string Status { get; init; } = "";
        public List<string> Roles { get; init; } = new List<string>();
        public bool Selectable { get; init; }
    }

    public sealed class PlanData
    {
        public string Token { get; init; } = "";
        public List<PlanItemInfo> Items { get; init; } = new List<PlanItemInfo>();
        public bool AgyLead { get; init; }
        public bool RoutineOps { get; init; }
        public string[] Pick { get; init; } = new[] { "", "", "" };
        public bool[] Locked { get; init; } = new[] { false, false, false };
        public List<string> Notes { get; init; } = new List<string>();
        public string Summary { get; init; } = "";
        public string Basis { get; init; } = "";
        public string[] Reasons { get; init; } = new[] { "", "", "" };
        public string Policy { get; init; } = "tested";
    }

    public sealed class PreviewRequest
    {
        public bool CompareWork { get; init; }
        public string ReplaceJob { get; init; } = "";
        public string Kind { get; init; } = "work";
        public string Prompt { get; init; } = "";
        public string MemberId { get; init; } = "";
        public string Author { get; init; } = "";
        public string Tier { get; init; } = "";
        public string LeadDraft { get; init; } = "";
        public IReadOnlyList<string>? FromJobs { get; init; }
        public string Project { get; init; } = "";
        public string Part { get; init; } = "";
    }

    public sealed class PreviewData
    {
        public string Ticket { get; init; } = "";
        public string Summary { get; init; } = "";
        public string Member { get; init; } = "";
    }

    public sealed class RunData
    {
        public string Status { get; init; } = "";
        public string Id { get; init; } = "";
        public string Answer { get; init; } = "";
        public string Served { get; init; } = "";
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

    public sealed class RoleSlotStatus
    {
        public int RoleIndex { get; init; }
        public string RoleTitle { get; init; } = "";
        public string BaseMemberId { get; init; } = "";
        public MemberInfo? BaseMember { get; init; }
        public string DisplayMemberId { get; init; } = "";
        public string DisplayName { get; init; } = "待配置";
        public string FullModelName { get; init; } = "待配置";
        public string ShortLabel { get; init; } = "待配置";
        public string SourceSummary { get; init; } = "";
        public int ExtraAcceptedCount { get; init; }
        public bool IsTemporarilySwitched { get; init; }
        public string SwitchReason { get; init; } = "";
        public string StatusText { get; init; } = "未配置";
        public bool IsLive { get; init; }
        public bool NeedsAttention { get; init; }
        public List<JobInfo> RelatedJobs { get; init; } = new List<JobInfo>();
    }

    public sealed class CoreResult<T>
    {
        public bool Ok { get; init; }
        public T? Data { get; init; }
        public string Error { get; init; } = "";

        public static CoreResult<T> Success(T data) => new CoreResult<T> { Ok = true, Data = data };
        public static CoreResult<T> Fail(string error) =>
            new CoreResult<T> { Ok = false, Error = string.IsNullOrWhiteSpace(error) ? "未知错误" : error };
    }

    // ======================== 子进程核心客户端 (JSON v1) ========================

    public sealed class CoreClient
    {
        private static readonly UTF8Encoding Utf8NoBom = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);

        public static string NormalizePolicy(string? raw)
        {
            if (string.Equals(raw, "member", StringComparison.OrdinalIgnoreCase))
                return "member";
            return "tested";
        }

        public async Task PollQuota(CancellationToken ct)
        {
            var result = await InvokeAsync(w => w.WriteString("op", "refresh"), false, TimeSpan.FromSeconds(50), ct).ConfigureAwait(false);
            result.Data?.Dispose();
        }

        public async Task<CoreResult<LegionState>> GetStateAsync(CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "state");
                w.WriteBoolean("localView", true);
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
                return CoreResult<List<string>>.Success(GetStringList(data, "models"));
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

        public Task<CoreResult<PreviewData>> PreviewJobAsync(
            string kind, string prompt, string memberId, string author, CancellationToken ct)
        {
            return PreviewJobAsync(new PreviewRequest
            {
                Kind = kind,
                Prompt = prompt,
                MemberId = memberId,
                Author = author
            }, ct);
        }

        public async Task<CoreResult<PreviewData>> PreviewJobAsync(PreviewRequest req, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                string kind = string.IsNullOrWhiteSpace(req.Kind) ? "work" : req.Kind;
                string memberId = req.MemberId ?? "";
                bool hasFromJobs = req.FromJobs != null && req.FromJobs.Any(x => !string.IsNullOrWhiteSpace(x));
                string rawAuthor = (req.Author ?? "").Trim();

                w.WriteString("op", "preview");
                w.WriteString("kind", kind);
                w.WriteString("prompt", req.Prompt ?? "");
                w.WriteString("member", memberId);
                if (!(hasFromJobs && (string.IsNullOrEmpty(rawAuthor) || rawAuthor == "__from_jobs__")))
                {
                    string author = string.IsNullOrEmpty(rawAuthor) || rawAuthor == "__from_jobs__"
                        ? (kind == "work" ? "human" : "unknown")
                        : rawAuthor;
                    w.WriteString("author", author);
                }
                w.WriteBoolean("parallel", req.CompareWork);
                w.WriteString("replaceJob", req.ReplaceJob);

                if (!string.IsNullOrWhiteSpace(req.Tier))
                {
                    w.WriteString("tier", req.Tier);
                }
                if (string.Equals(kind, "blind", StringComparison.Ordinal) && !string.IsNullOrEmpty(req.LeadDraft))
                {
                    w.WriteString("leadDraft", req.LeadDraft);
                }
                if (req.FromJobs != null && req.FromJobs.Count > 0)
                {
                    w.WritePropertyName("fromJobs");
                    w.WriteStartArray();
                    for (int i = 0; i < req.FromJobs.Count; i++)
                    {
                        if (!string.IsNullOrWhiteSpace(req.FromJobs[i]))
                        {
                            w.WriteStringValue(req.FromJobs[i]);
                        }
                    }
                    w.WriteEndArray();
                }
                if (!string.IsNullOrWhiteSpace(req.Project))
                {
                    w.WriteString("project", req.Project);
                }
                if (!string.IsNullOrWhiteSpace(req.Part))
                {
                    w.WriteString("part", req.Part);
                }
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParsePreviewResponse(raw);
        }

        public async Task<CoreResult<PreviewData>> RetryPreviewAsync(string jobId, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "retry_preview");
                w.WriteString("id", jobId);
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParsePreviewResponse(raw);
        }

        private static CoreResult<PreviewData> ParsePreviewResponse(CoreResult<JsonDocument> raw)
        {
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
                    Summary = GetString(data, "summary"),
                    Member = GetString(data, "member")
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
                    Status = GetString(data, "status"),
                    Answer = GetString(data, "answer"),
                    Served = GetString(data, "served")
                });
            }
        }

        public async Task<CoreResult<bool>> AssessJobAsync(string jobId, string decision, string evidence, CancellationToken ct, int epoch, int rev, string receipt)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "assess");
                w.WriteNumber("rev", rev);
                w.WriteString("receipt", receipt);
                w.WriteNumber("leadEpoch", epoch);
                w.WriteString("id", jobId);
                w.WriteString("decision", decision);
                w.WriteString("evidence", evidence);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<string>> CreateProjectAsync(
            string title,
            IReadOnlyList<(string Title, string Prompt)> parts,
            CancellationToken ct, int epoch, int rev)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "create_project");
                w.WriteNumber("leadEpoch", epoch);
                w.WriteNumber("rev", rev);
                w.WriteString("title", title);
                w.WritePropertyName("parts");
                w.WriteStartArray();
                for (int i = 0; i < parts.Count; i++)
                {
                    w.WriteStartObject();
                    w.WriteString("title", parts[i].Title);
                    w.WriteString("prompt", parts[i].Prompt);
                    w.WriteEndObject();
                }
                w.WriteEndArray();
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            if (!raw.Ok || raw.Data == null) return CoreResult<string>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<string>.Fail(err);
                }
                return CoreResult<string>.Success(GetString(data, "id"));
            }
        }

        public async Task<CoreResult<bool>> AcceptProjectAsync(string projectId, string deliverable, string evidence, CancellationToken ct, int epoch, int rev, string mergeKey)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "accept_project");
                w.WriteNumber("rev", rev);
                w.WriteString("mergeKey", mergeKey);
                w.WriteString("deliverable", deliverable);
                w.WriteNumber("leadEpoch", epoch);
                w.WriteString("id", projectId);
                w.WriteString("evidence", evidence);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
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

        public async Task<CoreResult<SettingsData>> GetSettingsAsync(CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "settings");
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            if (!raw.Ok || raw.Data == null) return CoreResult<SettingsData>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<SettingsData>.Fail(err);
                }
                return CoreResult<SettingsData>.Success(ParseSettings(data));
            }
        }

        public async Task<CoreResult<bool>> SetPauseAsync(bool paused, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "pause");
                w.WriteBoolean("paused", paused);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> SaveRuleGroupAsync(string groupId, string text, int rev, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "rule");
                w.WriteString("id", groupId);
                w.WriteString("text", text);
                w.WriteNumber("rev", rev);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<bool>> ResetAllRulesAsync(int rev, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "rule");
                w.WriteString("id", "*");
                w.WriteBoolean("reset", true);
                w.WriteNumber("rev", rev);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseSimpleAck(raw);
        }

        public async Task<CoreResult<PlanData>> CreatePlanAsync(
            string mode,
            bool online,
            bool reset,
            string? policy,
            CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "plan");
                w.WriteString("mode", mode);
                w.WriteBoolean("online", online);
                if (reset)
                {
                    w.WriteBoolean("reset", true);
                }
                if (!string.IsNullOrWhiteSpace(policy))
                {
                    w.WriteString("policy", NormalizePolicy(policy));
                }
            }, sensitive: false, TimeSpan.FromSeconds(120), ct).ConfigureAwait(false);

            return ParsePlanResponse(raw);
        }

        public async Task<CoreResult<PlanData>> QuotePlanAsync(
            string token,
            IReadOnlyList<string> pick,
            IReadOnlyList<bool> locked,
            string? policy,
            bool routineOps,
            CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "quote");
                w.WriteBoolean("routineOps", routineOps);
                w.WriteString("token", token);
                w.WritePropertyName("pick");
                w.WriteStartArray();
                for (int i = 0; i < 3; i++)
                {
                    w.WriteStringValue(i < pick.Count ? (pick[i] ?? "") : "");
                }
                w.WriteEndArray();
                w.WritePropertyName("locked");
                w.WriteStartArray();
                for (int i = 0; i < 3; i++)
                {
                    w.WriteBooleanValue(i < locked.Count && locked[i]);
                }
                w.WriteEndArray();
                if (!string.IsNullOrWhiteSpace(policy))
                {
                    w.WriteString("policy", NormalizePolicy(policy));
                }
            }, sensitive: false, TimeSpan.FromSeconds(60), ct).ConfigureAwait(false);

            return ParsePlanResponse(raw);
        }

        public async Task<CoreResult<string>> SavePlanAsync(string token, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "save_plan");
                w.WriteString("token", token);
            }, sensitive: false, TimeSpan.FromSeconds(30), ct).ConfigureAwait(false);

            return ParseMessageAck(raw);
        }

        public async Task<CoreResult<string>> ApplyPlanAsync(string token, CancellationToken ct)
        {
            var raw = await InvokeAsync(w =>
            {
                w.WriteString("op", "apply_plan");
                w.WriteString("token", token);
            }, sensitive: false, TimeSpan.FromSeconds(360), ct).ConfigureAwait(false);

            return ParseMessageAck(raw);
        }

        private static CoreResult<PlanData> ParsePlanResponse(CoreResult<JsonDocument> raw)
        {
            if (!raw.Ok || raw.Data == null) return CoreResult<PlanData>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<PlanData>.Fail(err);
                }
                return CoreResult<PlanData>.Success(ParsePlan(data));
            }
        }

        private static CoreResult<string> ParseMessageAck(CoreResult<JsonDocument> raw)
        {
            if (!raw.Ok || raw.Data == null) return CoreResult<string>.Fail(raw.Error);
            using (raw.Data)
            {
                if (!TryExtractData(raw.Data.RootElement, out var data, out var err))
                {
                    return CoreResult<string>.Fail(err);
                }
                string msg = data.ValueKind == JsonValueKind.Object ? GetString(data, "message") : "";
                return CoreResult<string>.Success(msg);
            }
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
            string pythonExe = Path.GetFullPath(Path.Combine(baseDir, "runtime", "python.exe"));
            string scriptPath = Path.GetFullPath(Path.Combine(baseDir, "core", "legion.py"));

            if (!File.Exists(pythonExe))
            {
                return CoreResult<JsonDocument>.Fail("未找到内置运行环境（同目录 runtime\\python.exe 不存在）。");
            }
            if (!File.Exists(scriptPath))
            {
                return CoreResult<JsonDocument>.Fail("未找到核心脚本（同目录 core\\legion.py 不存在）。");
            }

            byte[] payloadBytes;
            using (var ms = new MemoryStream())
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
                if (!proc.HasExited) proc.Kill();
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
                    bool strictVerified = GetBool(item, "verified", false);
                    bool hasReply = GetBool(item, "hasReply", strictVerified);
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
                        Verified = hasReply,
                        StrictFamilyVerified = strictVerified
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
                        Title = GetString(item, "title"),
                        Prompt = GetString(item, "prompt"),
                        Member = GetString(item, "member"),
                        Source = GetString(item, "source"),
                        Author = GetString(item, "author"),
                        Lead = GetString(item, "lead"),
                        LeadModel = GetString(item, "leadModel"),
                        LeadDraft = GetString(item, "leadDraft"),
                        Status = GetString(item, "status"),
                        Phase = GetString(item, "phase"),
                        Served = GetString(item, "served"),
                        Answer = GetString(item, "answer"),
                        Model = GetString(item, "model"),
                        Kind = GetString(item, "kind"),
                        Evidence = GetString(item, "evidence"),
                        Project = GetString(item, "project"),
                        Part = GetString(item, "part"),
                        RetryOf = GetString(item, "retryOf"),
                        AcceptedAt = GetNullableDouble(item, "takenAt"),
                        ReceivedAt = GetNullableDouble(item, "receivedAt"),
                        AssessedAt = GetNullableDouble(item, "assessedAt"),
                        ReceiptId = GetString(item, "receiptId"),
                        Receipt = GetString(item, "receipt"),
                        ReplacedBy = GetString(item, "replacedBy"),
                        Start = GetNullableDouble(item, "start"),
                        End = GetNullableDouble(item, "end"),
                        Reason = GetString(item, "reason"),
                        Tier = GetString(item, "tier"),
                        Probe = GetBool(item, "probe", false),
                        FromJobs = GetStringList(item, "fromJobs")
                    });
                }
            }

            var projects = new List<ProjectInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("projects", out var pArr) &&
                pArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in pArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    var parts = new List<ProjectPartInfo>();
                    if (item.TryGetProperty("parts", out var ptArr) && ptArr.ValueKind == JsonValueKind.Array)
                    {
                        foreach (var pt in ptArr.EnumerateArray())
                        {
                            if (pt.ValueKind != JsonValueKind.Object) continue;
                            string jobRef = "";
                            if (pt.TryGetProperty("job", out var jobProp))
                            {
                                jobRef = jobProp.ValueKind == JsonValueKind.Object
                                    ? GetString(jobProp, "id")
                                    : GetString(pt, "job");
                            }
                            parts.Add(new ProjectPartInfo
                            {
                                Id = GetString(pt, "id"),
                                Title = GetString(pt, "title"),
                                Prompt = GetString(pt, "prompt"),
                                Phase = GetString(pt, "phase"),
                                Job = jobRef
                            });
                        }
                    }

                    projects.Add(new ProjectInfo
                    {
                        Id = GetString(item, "id"),
                        Title = GetString(item, "title"),
                        Parts = parts,
                        Deliverable = GetString(item, "deliverable"),
                        MergeKey = GetString(item, "mergeKey"),
                        Ready = GetBool(item, "ready", false),
                        Phase = GetString(item, "phase"),
                        Evidence = GetString(item, "evidence")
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

            bool hasPending = data.ValueKind == JsonValueKind.Object && data.TryGetProperty("pendingCount", out _);
            bool hasAttention = data.ValueKind == JsonValueKind.Object && data.TryGetProperty("attentionCount", out _);

            int fallbackPending = jobs.Count(j => j.NeedsAssessment);
            int fallbackAttention = jobs.Count(j => j.NeedsAttention);

            return new LegionState
            {
                LeadEpoch = GetInt(data, "leadEpoch", 0),
                Revision = GetInt(data, "rev", 0),
                Paused = data.ValueKind == JsonValueKind.Object && GetBool(data, "paused", false),
                Members = members,
                Lead = data.ValueKind == JsonValueKind.Object ? GetString(data, "lead") : "",
                Prefer = data.ValueKind == JsonValueKind.Object ? GetString(data, "prefer") : "",
                Review = data.ValueKind == JsonValueKind.Object ? GetString(data, "review") : "",
                Days = data.ValueKind == JsonValueKind.Object ? GetInt(data, "days", 0) : 0,
                Policy = data.ValueKind == JsonValueKind.Object ? NormalizePolicy(GetString(data, "policy")) : "tested",
                Basis = data.ValueKind == JsonValueKind.Object ? GetString(data, "basis") : "",
                Reasons = GetFixedStringArray(data, "reasons", 3),
                PendingJobs = hasPending ? GetInt(data, "pendingCount", fallbackPending) : fallbackPending,
                AttentionCount = hasAttention ? GetInt(data, "attentionCount", fallbackAttention) : fallbackAttention,
                HasServerCounts = hasPending && hasAttention,
                Notice = data.ValueKind == JsonValueKind.Object ? GetString(data, "notice") : "",
                Sources = sources,
                Jobs = jobs,
                Projects = projects,
                Tools = tools
            };
        }

        private static SettingsData ParseSettings(JsonElement data)
        {
            var groups = new List<RuleGroupInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("groups", out var gArr) &&
                gArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in gArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    groups.Add(new RuleGroupInfo
                    {
                        Id = GetString(item, "id"),
                        Title = GetString(item, "title"),
                        Text = GetString(item, "text"),
                        DefaultText = GetString(item, "default"),
                        Guard = GetString(item, "guard")
                    });
                }
            }

            var features = new List<FeatureRuleInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("features", out var fArr) &&
                fArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in fArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    features.Add(new FeatureRuleInfo
                    {
                        Title = GetString(item, "title"),
                        On = GetString(item, "on"),
                        Off = GetString(item, "off"),
                        Limit = GetString(item, "limit")
                    });
                }
            }

            return new SettingsData
            {
                Paused = data.ValueKind == JsonValueKind.Object && GetBool(data, "paused", false),
                Rev = data.ValueKind == JsonValueKind.Object ? GetInt(data, "rev", 0) : 0,
                Active = GetFixedStringArray(data, "active", 3),
                ActiveNames = GetFixedStringArray(data, "activeNames", 3),
                Draft = data.ValueKind == JsonValueKind.Object && GetBool(data, "draft", false),
                Groups = groups,
                Features = features,
                Notice = data.ValueKind == JsonValueKind.Object ? GetString(data, "notice") : ""
            };
        }

        private static PlanData ParsePlan(JsonElement data)
        {
            var items = new List<PlanItemInfo>();
            if (data.ValueKind == JsonValueKind.Object &&
                data.TryGetProperty("items", out var iArr) &&
                iArr.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in iArr.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    string model = GetString(item, "model");
                    string fam = GetString(item, "family");
                    items.Add(new PlanItemInfo
                    {
                        Id = GetString(item, "id"),
                        Name = GetString(item, "name"),
                        Model = model,
                        Family = string.IsNullOrWhiteSpace(fam) ? InferFamilyHint(model) : fam,
                        Platform = GetString(item, "platform"),
                        Source = GetString(item, "source"),
                        Detail = GetString(item, "detail"),
                        Status = GetString(item, "status"),
                        Roles = GetStringList(item, "roles"),
                        Selectable = GetBool(item, "selectable", false)
                    });
                }
            }

            return new PlanData
            {
                Token = data.ValueKind == JsonValueKind.Object ? GetString(data, "token") : "",
                Items = items,
                AgyLead = GetBool(data, "agyLead", false),
                RoutineOps = GetBool(data, "routineOps", false),
                Pick = GetFixedStringArray(data, "pick", 3),
                Locked = GetFixedBoolArray(data, "locked", 3),
                Notes = GetStringList(data, "notes"),
                Summary = data.ValueKind == JsonValueKind.Object ? GetString(data, "summary") : "",
                Basis = data.ValueKind == JsonValueKind.Object ? GetString(data, "basis") : "",
                Reasons = GetFixedStringArray(data, "reasons", 3),
                Policy = data.ValueKind == JsonValueKind.Object && data.TryGetProperty("policy", out _)
                    ? NormalizePolicy(GetString(data, "policy"))
                    : ""
            };
        }

        private static string InferFamilyHint(string model)
        {
            string s = (model ?? "").ToLowerInvariant();
            if (s.Contains("gemini")) return "gemini";
            if (s.Contains("claude")) return "claude";
            if (s.Contains("gpt") || s.Contains("codex") || s.Contains("o1") || s.Contains("o3") || s.Contains("o4")) return "openai";
            if (s.Contains("deepseek")) return "deepseek";
            if (s.Contains("kimi") || s.Contains("moonshot")) return "kimi";
            if (s.Contains("glm")) return "glm";
            if (s.Contains("qwen")) return "qwen";
            return "";
        }

        private static string[] GetFixedStringArray(JsonElement obj, string prop, int length)
        {
            var res = new string[length];
            for (int i = 0; i < length; i++) res[i] = "";
            if (obj.ValueKind != JsonValueKind.Object ||
                !obj.TryGetProperty(prop, out var arr) ||
                arr.ValueKind != JsonValueKind.Array)
            {
                return res;
            }
            int idx = 0;
            foreach (var item in arr.EnumerateArray())
            {
                if (idx >= length) break;
                res[idx] = item.ValueKind switch
                {
                    JsonValueKind.String => item.GetString() ?? "",
                    JsonValueKind.Number => item.GetRawText(),
                    JsonValueKind.True => "true",
                    JsonValueKind.False => "false",
                    _ => ""
                };
                idx++;
            }
            return res;
        }

        private static bool[] GetFixedBoolArray(JsonElement obj, string prop, int length)
        {
            var res = new bool[length];
            if (obj.ValueKind != JsonValueKind.Object ||
                !obj.TryGetProperty(prop, out var arr) ||
                arr.ValueKind != JsonValueKind.Array)
            {
                return res;
            }
            int idx = 0;
            foreach (var item in arr.EnumerateArray())
            {
                if (idx >= length) break;
                res[idx] = item.ValueKind switch
                {
                    JsonValueKind.True => true,
                    JsonValueKind.False => false,
                    JsonValueKind.String => string.Equals(item.GetString(), "true", StringComparison.OrdinalIgnoreCase),
                    JsonValueKind.Number => item.TryGetInt32(out int n) && n != 0,
                    _ => false
                };
                idx++;
            }
            return res;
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

        private static double? GetNullableDouble(JsonElement obj, string prop)
        {
            if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty(prop, out var val))
            {
                return null;
            }
            if (val.ValueKind == JsonValueKind.Number && val.TryGetDouble(out double d) && d > 0) return d;
            if (val.ValueKind == JsonValueKind.String && double.TryParse(val.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out double sd) && sd > 0) return sd;
            return null;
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

    // ======================== 状态与业务协调器 ========================

    public sealed class LegionController
    {
        public const int PageOverview = 0;
        public const int PageSetup = 1;
        public const int PageRoster = 2;
        public const int PageTasks = 3;
        public const int PageRules = 4;

        public static readonly string[] PageTitles =
        {
            "工坊概览",
            "分工配置",
            "成员管理",
            "任务记录",
            "工作规则"
        };

        private readonly CoreClient _client = new CoreClient();
        private readonly CancellationTokenSource _shutdownCts = new CancellationTokenSource();
        private readonly DispatcherTimer _pollTimer;

        private readonly Dictionary<string, string> _sessionPrompts = new Dictionary<string, string>(StringComparer.Ordinal);
        private readonly Dictionary<string, string> _sessionLeadDrafts = new Dictionary<string, string>(StringComparer.Ordinal);

        private FloatingWindow? _floatingWindow;
        private ManageWindow? _manageWindow;

        private int _refreshBusy;
        private int _refreshQueued;
        private int _pauseBusy;
        private bool _firstLoadDone;
        private int _localSeq;

        public LegionState State { get; private set; } = new LegionState();
        public SettingsData? CachedSettings { get; private set; }
        public bool HasLoadedOnce => _firstLoadDone;
        public bool IsPauseBusy => Volatile.Read(ref _pauseBusy) != 0;
        public string LastError { get; private set; } = "";
        public string NoticeMessage { get; private set; } = "";
        public List<LocalPendingRun> PendingRuns { get; } = new List<LocalPendingRun>();

        public event Action? StateUpdated;
        public event Action? SettingsUpdated;
        public event Action? BannerUpdated;
        public event Action? PauseMutated;

        public LegionController()
        {
            _pollTimer = new DispatcherTimer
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

        public static string GetAppDataDirectory()
        {
            return Environment.GetEnvironmentVariable("LEGION_HOME")
                ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "LegionOpen");
        }

        public void AttachFloatingWindow(FloatingWindow window)
        {
            _floatingWindow = window;
        }

        public void ShowFloatingWindow()
        {
            RunOnUi(() =>
            {
                if (_floatingWindow == null || !_floatingWindow.IsLoaded)
                {
                    _floatingWindow = new FloatingWindow(this);
                }
                if (_floatingWindow.WindowState == WindowState.Minimized)
                {
                    _floatingWindow.WindowState = WindowState.Normal;
                }
                _floatingWindow.Show();
                _floatingWindow.Activate();
            });
        }

        public void CheckAllWindowsClosed()
        {
            RunOnUi(() =>
            {
                bool floatAlive = _floatingWindow != null && _floatingWindow.IsVisible;
                bool manageAlive = _manageWindow != null && _manageWindow.IsVisible;
                if (!floatAlive && !manageAlive && !_shutdownCts.IsCancellationRequested)
                {
                    Application.Current?.Shutdown();
                }
            });
        }

        public async Task InitializeAsync()
        {
            await RefreshStateAsync(isManual: true);
            await RefreshSettingsAsync();
            _pollTimer.Start();

            // V01: 首次打开进 B1 配置；采用后重开进概览
            int startPage = State.HasActiveTeam ? PageOverview : PageSetup;
            OpenManageWindow(targetPage: startPage, openAddDialog: false);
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

        public ManageWindow EnsureManageWindow(int? targetPage = null)
        {
            if (_manageWindow == null || !_manageWindow.IsLoaded)
            {
                int initialPage = targetPage ?? (State.HasActiveTeam ? PageOverview : PageSetup);
                _manageWindow = new ManageWindow(this, initialPage);
                _manageWindow.Closed += (_, _) =>
                {
                    _manageWindow = null;
                    CheckAllWindowsClosed();
                };
                _manageWindow.Show();
            }
            else
            {
                if (_manageWindow.WindowState == WindowState.Minimized)
                {
                    _manageWindow.WindowState = WindowState.Normal;
                }
                if (targetPage.HasValue)
                {
                    _manageWindow.NavigateToPage(targetPage.Value);
                }
                _manageWindow.Show();
                _manageWindow.Activate();
            }
            return _manageWindow;
        }

        public void OpenManageWindow(int? targetPage = null, bool openAddDialog = false)
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(targetPage);
                if (openAddDialog)
                {
                    win.OpenAddMemberModal();
                }
            });
        }

        public void OpenSetupRolePicker(int roleIndex)
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(PageSetup);
                win.FocusSetupRole(roleIndex);
            });
        }

        public void OpenDispatchDialog(
            string kind = "work",
            string memberId = "",
            string initialPrompt = "",
            IReadOnlyList<string>? fromJobs = null,
            string initialAuthor = "")
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(PageTasks);
                win.OpenDispatchModal(kind, memberId, initialPrompt, fromJobs, initialAuthor);
            });
        }

        public void OpenTasksWithFilter(int filterIndex)
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(PageTasks);
                win.SelectTasksFilter(filterIndex);
            });
        }

        public void OpenJobInspector(string jobId)
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(PageTasks);
                win.InspectJobById(jobId);
            });
        }

        public void OpenProjectInspector(string projectId)
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow(PageTasks);
                win.InspectProjectById(projectId);
            });
        }

        public void OpenQuotaModal()
        {
            RunOnUi(() =>
            {
                var win = EnsureManageWindow();
                win.OpenQuotaDetailsModal();
            });
        }

        public string GetJobPrompt(JobInfo job)
        {
            if (!string.IsNullOrWhiteSpace(job.Prompt)) return job.Prompt;
            if (!string.IsNullOrEmpty(job.Id) && _sessionPrompts.TryGetValue(job.Id, out var saved))
                return saved;
            return "";
        }

        public string GetJobLeadDraft(JobInfo job)
        {
            if (!string.IsNullOrWhiteSpace(job.LeadDraft)) return job.LeadDraft;
            if (!string.IsNullOrEmpty(job.Id) && _sessionLeadDrafts.TryGetValue(job.Id, out var saved))
                return saved;
            return "";
        }

        // 主界面与侧栏共用的角色实时状态（严格遵守 V17：有接单证据才临时切换执行方，交回恢复默认）
        public RoleSlotStatus GetRoleSlot(int roleIndex)
        {
            int idx = Math.Clamp(roleIndex, 0, 2);
            var st = State;
            string roleTitle = UiTheme.RoleTitles[idx];
            string baseId = idx == 0 ? st.Lead : idx == 1 ? st.Prefer : st.Review;
            MemberInfo? baseMember = st.FindMember(baseId);

            var relatedJobs = new List<JobInfo>();
            for (int i = 0; i < st.Jobs.Count; i++)
            {
                var j = st.Jobs[i];
                bool matches = idx switch
                {
                    0 => j.NeedsAssessment || (!string.IsNullOrEmpty(j.Lead) && string.Equals(j.Lead, baseId, StringComparison.Ordinal)),
                    1 => string.IsNullOrEmpty(j.Kind) || string.Equals(j.Kind, "work", StringComparison.Ordinal),
                    _ => j.Kind is "review" or "blind" or "critic"
                };
                if (matches) relatedJobs.Add(j);
            }

            var inFlight = idx == 0
                ? new List<JobInfo>()
                : relatedJobs.Where(j => j.IsInFlight).ToList();

            var acceptedJobs = inFlight.Where(j => j.HasAcceptanceEvidence).ToList();
            var acceptedWorkers = new List<string>();
            for (int i = 0; i < acceptedJobs.Count; i++)
            {
                string key = !string.IsNullOrEmpty(acceptedJobs[i].Member)
                    ? acceptedJobs[i].Member
                    : acceptedJobs[i].Model;
                if (!string.IsNullOrEmpty(key) && !acceptedWorkers.Contains(key, StringComparer.Ordinal))
                {
                    acceptedWorkers.Add(key);
                }
            }

            string displayId = baseId;
            MemberInfo? displayMember = baseMember;
            string switchReason = "";
            bool switched = false;

            if (acceptedJobs.Count > 0)
            {
                var primaryJob = acceptedJobs[0];
                if (!string.IsNullOrEmpty(primaryJob.Member))
                {
                    displayId = primaryJob.Member;
                    displayMember = st.FindMember(displayId) ?? baseMember;
                }
                switched = !string.IsNullOrEmpty(displayId) &&
                           !string.IsNullOrEmpty(baseId) &&
                           !string.Equals(displayId, baseId, StringComparison.Ordinal);
                if (switched)
                {
                    switchReason = !string.IsNullOrWhiteSpace(primaryJob.Reason)
                        ? primaryJob.Reason
                        : "本单按实际资格与偏好临时接手，交回后恢复默认分工。";
                }
            }

            string displayName;
            string fullModel;
            if (displayMember != null)
            {
                displayName = displayMember.Name;
                fullModel = string.IsNullOrWhiteSpace(displayMember.Model) ? displayMember.Name : displayMember.Model;
            }
            else if (acceptedJobs.Count > 0 && !string.IsNullOrWhiteSpace(acceptedJobs[0].Model))
            {
                displayName = acceptedJobs[0].Name.Length > 0 ? acceptedJobs[0].Name : acceptedJobs[0].Model;
                fullModel = acceptedJobs[0].Model;
            }
            else
            {
                displayName = "待配置";
                fullModel = "待配置";
            }

            string shortLabel = ShortenModelName(displayName);
            int extraCount = Math.Max(0, acceptedWorkers.Count - 1);

            string sourceSummary;
            if (displayMember == null && acceptedJobs.Count == 0)
            {
                sourceSummary = idx == 0
                    ? "理解需求，安排分工与验收"
                    : idx == 1 ? "按要求独立完成任务" : "检查结果，找出问题";
            }
            else if (switched && baseMember != null)
            {
                sourceSummary = "本单接手 · 默认 " + baseMember.Name;
            }
            else if (!string.IsNullOrWhiteSpace(st.Reasons[idx]))
            {
                sourceSummary = st.Reasons[idx];
            }
            else if (displayMember != null)
            {
                string srcName = st.ResolveSourceName(displayMember.Source);
                if (idx == 2)
                {
                    sourceSummary = srcName + " · 独立评审按作者回避";
                }
                else if (idx == 1 && st.FindMember(st.Lead) is MemberInfo leadM &&
                         !string.IsNullOrWhiteSpace(leadM.Family) &&
                         string.Equals(leadM.Family, displayMember.Family, StringComparison.OrdinalIgnoreCase))
                {
                    sourceSummary = srcName + " · 独立执行会话";
                }
                else
                {
                    sourceSummary = srcName;
                }
            }
            else
            {
                sourceSummary = "已记录接单回执";
            }

            string statusText;
            bool isLive = false;
            bool needsAttention = false;

            if (acceptedJobs.Count > 0)
            {
                bool running = acceptedJobs.Any(j => j.EffectivePhase is "执行中" or "运行中");
                statusText = running ? "执行中" : "已接单";
                isLive = true;
            }
            else if (inFlight.Count > 0)
            {
                statusText = "已请求";
                isLive = true;
            }
            else if (st.Paused)
            {
                statusText = "已暂停";
            }
            else if (baseMember == null)
            {
                statusText = "未配置";
            }
            else if (idx == 0 && st.PendingCount > 0)
            {
                statusText = st.PendingJobs == 0 ? "待合稿" : "待验收";
                needsAttention = true;
            }
            else if (relatedJobs.Any(j => j.NeedsAssessment))
            {
                statusText = "已交回";
                needsAttention = true;
            }
            else if (relatedJobs.Any(j => j.NeedsAttention))
            {
                statusText = "需处理";
                needsAttention = true;
            }
            else
            {
                statusText = "待命";
            }

            return new RoleSlotStatus
            {
                RoleIndex = idx,
                RoleTitle = roleTitle,
                BaseMemberId = baseId,
                BaseMember = baseMember,
                DisplayMemberId = displayId,
                DisplayName = displayName,
                FullModelName = fullModel,
                ShortLabel = shortLabel,
                SourceSummary = sourceSummary,
                ExtraAcceptedCount = extraCount,
                IsTemporarilySwitched = switched,
                SwitchReason = switchReason,
                StatusText = statusText,
                IsLive = isLive,
                NeedsAttention = needsAttention,
                RelatedJobs = relatedJobs
            };
        }

        private static string ShortenModelName(string name)
        {
            if (string.IsNullOrWhiteSpace(name)) return "待配置";
            string s = name.Trim();
            int slash = s.LastIndexOf('/');
            if (slash >= 0 && slash + 1 < s.Length) s = s.Substring(slash + 1);
            return s.Length > 16 ? s.Substring(0, 15) + "…" : s;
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

        public async Task RefreshSettingsAsync()
        {
            if (_shutdownCts.IsCancellationRequested) return;
            var res = await _client.GetSettingsAsync(_shutdownCts.Token);
            RunOnUi(() =>
            {
                if (res.Ok && res.Data != null)
                {
                    CachedSettings = res.Data;
                    SettingsUpdated?.Invoke();
                }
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
                if ((!string.IsNullOrEmpty(p.BoundJobId) && serverIds.Contains(p.BoundJobId)) ||
                    (!string.IsNullOrEmpty(p.LocalId) && serverIds.Contains(p.LocalId)))
                {
                    PendingRuns.RemoveAt(i);
                }
            }
        }

        public async Task<bool> TogglePauseAsync(bool targetPaused)
        {
            if (Interlocked.CompareExchange(ref _pauseBusy, 1, 0) != 0)
            {
                return false;
            }
            RunOnUi(() => StateUpdated?.Invoke());
            try
            {
                var res = await _client.SetPauseAsync(targetPaused, _shutdownCts.Token);
                if (!res.Ok)
                {
                    await RefreshStateAsync(isManual: false);
                    RunOnUi(() => PauseMutated?.Invoke());
                    ReportError(res.Error);
                    return false;
                }

                ClearError();
                SetNotice(targetPaused ? "已暂停全部新派单，原有分工与已发出任务保留。" : "已恢复新派单。");
                await RefreshStateAsync(isManual: true);
                await RefreshSettingsAsync();
                RunOnUi(() => PauseMutated?.Invoke());
                return true;
            }
            finally
            {
                Interlocked.Exchange(ref _pauseBusy, 0);
                RunOnUi(() => StateUpdated?.Invoke());
            }
        }

        public async Task<bool> ExecuteMutationAsync(Func<CancellationToken, Task<CoreResult<bool>>> action, string? successNotice = null)
        {
            var res = await action(_shutdownCts.Token);
            if (!res.Ok)
            {
                await RefreshStateAsync(isManual: false);
                ReportError(res.Error);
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

        public void SubmitConfirmedTicketAsync(
            string ticket,
            string promptSnippet,
            string kind,
            string requestedModelHint,
            string fullPrompt = "",
            string leadDraft = "")
        {
            int seq = Interlocked.Increment(ref _localSeq);
            string cleanSnippet = promptSnippet.Replace("\r", " ").Replace("\n", " ").Trim();
            if (cleanSnippet.Length > 28) cleanSnippet = cleanSnippet.Substring(0, 28) + "…";

            var pending = new LocalPendingRun
            {
                LocalId = ticket,
                Title = string.IsNullOrEmpty(cleanSnippet) ? "工单 #" + seq : cleanSnippet,
                Kind = kind,
                RequestedModel = requestedModelHint,
                Status = "已请求（等待核心回执）",
                Answer = "请求已提交核心后台执行，状态与接单证据由核心回写…"
            };

            RunOnUi(() =>
            {
                if (!string.IsNullOrWhiteSpace(fullPrompt))
                    _sessionPrompts[ticket] = fullPrompt;
                if (!string.IsNullOrWhiteSpace(leadDraft))
                    _sessionLeadDrafts[ticket] = leadDraft;

                PendingRuns.Insert(0, pending);
                NoticeMessage = "已提交工单，可在任务记录或侧栏收件箱查看后续状态。";
                StateUpdated?.Invoke();
                BannerUpdated?.Invoke();
            });

            _ = Task.Run(async () =>
            {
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
                        pending.Status = runRes.Data.Status;
                        pending.Answer = runRes.Data.Answer;
                        if (!string.IsNullOrEmpty(runRes.Data.Id))
                        {
                            if (!string.IsNullOrWhiteSpace(fullPrompt))
                                _sessionPrompts[runRes.Data.Id] = fullPrompt;
                            if (!string.IsNullOrWhiteSpace(leadDraft))
                                _sessionLeadDrafts[runRes.Data.Id] = leadDraft;
                        }
                    }
                    else
                    {
                        pending.Failed = true;
                        pending.Status = "未能完成";
                        pending.Answer = runRes.Error;
                        LastError = "工单执行异常：" + runRes.Error;
                    }
                    StateUpdated?.Invoke();
                    BannerUpdated?.Invoke();
                });

                await RefreshStateAsync(isManual: true).ConfigureAwait(false);
            });
        }

        private static void RunOnUi(Action action)
        {
            var app = Application.Current;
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
}
