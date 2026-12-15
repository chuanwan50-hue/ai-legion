#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace BeaverWorkshop
{
    // ======================== 第 4 页：任务记录 (TasksView · V05-V10 + V17 + V19) ========================

    internal sealed class TasksView : StackPanel
    {
        private static readonly string[] FilterNames = { "全部", "进行中", "待验收", "需处理", "已验收" };

        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly Button _newProjectBtn;
        private readonly Button _manualDispatchBtn;
        private readonly WrapPanel _filterBar;
        private readonly StackPanel _localPendingPanel;
        private readonly StackPanel _ledgerListPanel;

        private int _filterIndex;
        private string _lastLocalSig = "";

        public TasksView(ManageWindow host, LegionController controller)
        {
            _host = host;
            _controller = controller;
            MaxWidth = 1010;
            HorizontalAlignment = HorizontalAlignment.Stretch;

            // 标题与动作栏
            var headGrid = new Grid { Margin = new Thickness(0, 0, 0, 16) };
            headGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            headGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var titleCol = new StackPanel();
            titleCol.Children.Add(UiTheme.MakeText("任务记录", 25, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var sub = UiTheme.MakeText(
                "日常在主导客户端提需求；此处可确认派单、拆单并行、查看接单证据、主导验收或退回返工。",
                13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 4, 16, 0);
            titleCol.Children.Add(sub);
            Grid.SetColumn(titleCol, 0);
            headGrid.Children.Add(titleCol);

            var actionBar = new WrapPanel { VerticalAlignment = VerticalAlignment.Top };
            _newProjectBtn = UiTheme.MakeButton("＋ 新建拆单计划", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            _newProjectBtn.Margin = new Thickness(0, 0, 9, 0);
            _newProjectBtn.Click += (_, _) => OpenCreateProjectModal();
            actionBar.Children.Add(_newProjectBtn);

            _manualDispatchBtn = UiTheme.MakeButton("＋ 手动派单", ButtonTone.PrimaryDark, 13.5, new Thickness(17, 8, 17, 8));
            _manualDispatchBtn.Click += (_, _) => OpenDispatchModal();
            actionBar.Children.Add(_manualDispatchBtn);

            Grid.SetColumn(actionBar, 1);
            headGrid.Children.Add(actionBar);
            Children.Add(headGrid);

            // 本地刚确认、等待落入服务端列表的在途条
            _localPendingPanel = new StackPanel { Margin = new Thickness(0, 0, 0, 10) };
            Children.Add(_localPendingPanel);

            // 账本主卡片（筛选胶囊 + 计划与工单列表）
            var ledgerStack = new StackPanel();
            _filterBar = new WrapPanel { Margin = new Thickness(0, 4, 0, 10) };
            ledgerStack.Children.Add(_filterBar);

            _ledgerListPanel = new StackPanel();
            ledgerStack.Children.Add(_ledgerListPanel);

            var ledgerCard = UiTheme.MakePaperCard(ledgerStack, new Thickness(20, 12, 20, 16), radius: 17);
            Children.Add(ledgerCard);

            // 快捷入口卡片（真实派单表单预填任务类型，绝不塞模拟假数据）
            var quickStack = new StackPanel();
            quickStack.Children.Add(UiTheme.MakeText("协作方式快捷入口", 18, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var quickSub = UiTheme.MakeText("所有派单均经核心预览校验，二次确认后才真正发出，不会自动接管已有聊天。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            quickSub.Margin = new Thickness(0, 4, 0, 14);
            quickStack.Children.Add(quickSub);

            var quickGrid = new Grid();
            quickGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            quickGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            quickGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            quickGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            quickGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var splitBtn = MakeQuickModeButton("group", "并行拆单计划", "创建多项子单，逐单确认后合并", UiTheme.Brush(0xFA, 0xE7, 0xB7), UiTheme.Brush(0xD8, 0xB9, 0x73));
            splitBtn.Click += (_, _) => OpenCreateProjectModal();
            Grid.SetColumn(splitBtn, 0);
            quickGrid.Children.Add(splitBtn);

            var blindBtn = MakeQuickModeButton("book", "双盲独立对照", "本地固定主导稿，另一方仅收原始需求", UiTheme.Brush(0xE7, 0xEF, 0xDF), UiTheme.Brush(0xB2, 0xC2, 0xA0));
            blindBtn.Click += (_, _) => OpenDispatchModal(kind: "blind");
            Grid.SetColumn(blindBtn, 2);
            quickGrid.Children.Add(blindBtn);

            var criticBtn = MakeQuickModeButton("review", "异构合稿挑刺", "排除主导与全部作者家族，独立挑刺", UiTheme.Brush(0xEE, 0xE5, 0xF3), UiTheme.Brush(0xC4, 0xB5, 0xD2));
            criticBtn.Click += (_, _) => OpenDispatchModal(kind: "critic");
            Grid.SetColumn(criticBtn, 4);
            quickGrid.Children.Add(criticBtn);

            quickStack.Children.Add(quickGrid);
            var quickCard = UiTheme.MakePaperCard(quickStack, new Thickness(20, 16, 20, 18), radius: 17);
            quickCard.Margin = new Thickness(0, 16, 0, 0);
            Children.Add(quickCard);

            Loaded += (_, _) =>
            {
                _controller.StateUpdated += Render;
                Render();
            };
            Unloaded += (_, _) =>
            {
                _controller.StateUpdated -= Render;
            };
        }

        private static Button MakeQuickModeButton(string iconName, string title, string desc, Brush bg, Brush border)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var icon = UiTheme.MakeVectorIcon(iconName, 18, UiTheme.Ink);
            icon.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(icon, 0);
            grid.Children.Add(icon);

            var copy = new StackPanel();
            copy.Children.Add(UiTheme.MakeText(title, 14, FontWeights.Bold, UiTheme.Ink, wrap: true));
            var sub = UiTheme.MakeText(desc, 11.5, FontWeights.Normal, UiTheme.Note, wrap: true);
            sub.Margin = new Thickness(0, 2, 4, 0);
            copy.Children.Add(sub);
            Grid.SetColumn(copy, 1);
            grid.Children.Add(copy);

            var go = UiTheme.MakeVectorIcon("go", 14, UiTheme.Sub);
            Grid.SetColumn(go, 2);
            grid.Children.Add(go);

            var btn = UiTheme.MakeButton(grid, ButtonTone.Secondary, 13, new Thickness(14, 12, 14, 12), 13);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            btn.Background = bg;
            btn.BorderBrush = border;
            return btn;
        }

        public void SetFilter(int filterIndex)
        {
            _filterIndex = Math.Clamp(filterIndex, 0, FilterNames.Length - 1);
            Render();
        }

        private static bool MatchesJobFilter(JobInfo j, int filter)
        {
            return filter switch
            {
                1 => j.IsInFlight,
                2 => j.NeedsAssessment,
                3 => j.NeedsAttention,
                4 => j.IsAccepted,
                _ => true
            };
        }

        private bool MatchesProjectFilter(ProjectInfo p, int filter)
        {
            return filter switch
            {
                1 => p.EffectivePhase == "进行中",
                2 => p.Ready && !p.IsAccepted,
                3 => (p.EffectivePhase is "需处理" or "待核查" or "待返工") &&
                     !_controller.State.Jobs.Any(j => j.Project == p.Id && j.NeedsAttention),
                4 => p.IsAccepted,
                _ => true
            };
        }

        public void Render()
        {
            var st = _controller.State;
            if (!st.HasActiveTeam)
            {
                _manualDispatchBtn.Content = "先去配置分工";
                _newProjectBtn.IsEnabled = false;
            }
            else if (st.Paused)
            {
                _manualDispatchBtn.Content = "恢复派单";
                _newProjectBtn.IsEnabled = false;
            }
            else
            {
                _manualDispatchBtn.Content = "＋ 手动派单";
                _newProjectBtn.IsEnabled = true;
            }

            RenderLocalPendingRuns();

            // 五档筛选胶囊栏
            _filterBar.Children.Clear();
            for (int i = 0; i < FilterNames.Length; i++)
            {
                int idx = i;
                int count = st.Jobs.Count(j => MatchesJobFilter(j, idx)) +
                            st.Projects.Count(p => MatchesProjectFilter(p, idx));
                bool active = i == _filterIndex;

                var pillBtn = UiTheme.MakeButton(
                    FilterNames[i] + " " + count,
                    active ? ButtonTone.FilterPillActive : ButtonTone.FilterPill,
                    13,
                    new Thickness(13, 7, 13, 7),
                    18);
                pillBtn.Margin = new Thickness(0, 0, 6, 4);
                pillBtn.Click += (_, _) =>
                {
                    _filterIndex = idx;
                    Render();
                };
                _filterBar.Children.Add(pillBtn);
            }

            // 计划与工单列表
            _ledgerListPanel.Children.Clear();
            var filteredProjects = st.Projects.Where(p => MatchesProjectFilter(p, _filterIndex)).ToList();
            var filteredJobs = st.Jobs.Where(j => MatchesJobFilter(j, _filterIndex)).ToList();

            if (filteredProjects.Count == 0 && filteredJobs.Count == 0)
            {
                _ledgerListPanel.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.7 });
                var emptyRow = new StackPanel
                {
                    Orientation = Orientation.Horizontal,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    Margin = new Thickness(0, 26, 0, 22)
                };
                var icon = UiTheme.MakeVectorIcon("list", 18, UiTheme.Sub);
                icon.Margin = new Thickness(0, 0, 8, 0);
                emptyRow.Children.Add(icon);
                emptyRow.Children.Add(UiTheme.MakeText("暂无符合该筛选条件的任务记录", 13.5, FontWeights.Medium, UiTheme.Sub));
                _ledgerListPanel.Children.Add(emptyRow);
                return;
            }

            for (int i = 0; i < filteredProjects.Count; i++)
            {
                _ledgerListPanel.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                _ledgerListPanel.Children.Add(BuildProjectRow(filteredProjects[i]));
            }

            for (int i = 0; i < filteredJobs.Count; i++)
            {
                _ledgerListPanel.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                _ledgerListPanel.Children.Add(BuildJobRow(filteredJobs[i]));
            }
        }

        private void RenderLocalPendingRuns()
        {
            var sb = new StringBuilder();
            for (int i = 0; i < _controller.PendingRuns.Count; i++)
            {
                var p = _controller.PendingRuns[i];
                sb.Append(p.LocalId).Append(':').Append(p.Status).Append(':').Append(p.Finished).Append(':').Append(p.Failed).Append(':').Append(p.Answer).Append('|');
            }
            string sig = sb.ToString();
            if (string.Equals(sig, _lastLocalSig, StringComparison.Ordinal)) return;
            _lastLocalSig = sig;

            _localPendingPanel.Children.Clear();
            for (int i = 0; i < _controller.PendingRuns.Count; i++)
            {
                var p = _controller.PendingRuns[i];
                var sp = new StackPanel();
                var head = new Grid();
                head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                string title = "[" + UiTheme.FormatKindLabel(p.Kind) + "] " + p.Title +
                               (string.IsNullOrWhiteSpace(p.RequestedModel) ? "" : " · 请求 " + p.RequestedModel);
                head.Children.Add(UiTheme.MakeText(title, 13.5, FontWeights.Bold, UiTheme.Ink, wrap: true));

                var right = new StackPanel { Orientation = Orientation.Horizontal };
                right.Children.Add(UiTheme.MakeStatusPill(p.Status));
                if (p.Finished)
                {
                    var dismissBtn = UiTheme.MakeButton("收起", ButtonTone.PlainMuted, 12, new Thickness(8, 3, 8, 3));
                    dismissBtn.Margin = new Thickness(6, 0, 0, 0);
                    dismissBtn.Click += (_, _) =>
                    {
                        _controller.PendingRuns.Remove(p);
                        _lastLocalSig = "dirty";
                        RenderLocalPendingRuns();
                    };
                    right.Children.Add(dismissBtn);
                }
                Grid.SetColumn(right, 1);
                head.Children.Add(right);
                sp.Children.Add(head);

                if (!string.IsNullOrWhiteSpace(p.Answer))
                {
                    var ans = UiTheme.MakeText(p.Answer, 12.5, FontWeights.Normal, UiTheme.Note, wrap: true);
                    ans.Margin = new Thickness(0, 5, 0, 0);
                    sp.Children.Add(ans);
                }

                var card = UiTheme.MakePaperCard(
                    sp,
                    new Thickness(15, 11, 15, 11),
                    radius: 13,
                    bg: p.Failed ? UiTheme.ErrBg : UiTheme.BlueSoftBg,
                    border: p.Failed ? UiTheme.ErrBorder : UiTheme.BlueSoftBorder);
                card.Margin = new Thickness(0, 0, 0, 8);
                _localPendingPanel.Children.Add(card);
            }
        }

        private UIElement BuildProjectRow(ProjectInfo proj)
        {
            var grid = new Grid { MinHeight = 72 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var iconBox = new Border
            {
                Width = 38,
                Height = 38,
                CornerRadius = new CornerRadius(11),
                Background = UiTheme.Brush(0xFA, 0xE7, 0xB7),
                Margin = new Thickness(0, 0, 14, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = UiTheme.MakeVectorIcon("group", 18, UiTheme.LeadTagFg)
            };
            Grid.SetColumn(iconBox, 0);
            grid.Children.Add(iconBox);

            var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            string headline = "[拆单计划] " + (string.IsNullOrWhiteSpace(proj.Title) ? "#" + proj.Id : proj.Title);
            info.Children.Add(UiTheme.MakeText(headline, 15, FontWeights.Bold, UiTheme.Ink, wrap: true));

            string summary = "共 " + proj.Parts.Count + " 项子单 · " +
                             string.Join(" / ", proj.Parts.Select(p => (string.IsNullOrWhiteSpace(p.Title) ? "子项" : p.Title) + ":" + (string.IsNullOrWhiteSpace(p.Phase) ? "待派发" : p.Phase)));
            var sub = UiTheme.MakeText(summary, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 3, 0, 0);
            info.Children.Add(sub);
            Grid.SetColumn(info, 1);
            grid.Children.Add(info);

            var pill = UiTheme.MakeStatusPill(proj.EffectivePhase);
            pill.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(pill, 2);
            grid.Children.Add(pill);

            var arrow = UiTheme.MakeVectorIcon("go", 14, UiTheme.Brush(0x96, 0x7B, 0x57));
            Grid.SetColumn(arrow, 3);
            grid.Children.Add(arrow);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 10, 4, 10), 10);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string pid = proj.Id;
            btn.Click += (_, _) => OpenProjectDetailModal(pid);
            return btn;
        }

        private UIElement BuildJobRow(JobInfo job)
        {
            var grid = new Grid { MinHeight = 72 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            string iconKey = job.Kind is "review" or "blind" or "critic" ? "review" : "list";
            var iconBox = new Border
            {
                Width = 38,
                Height = 38,
                CornerRadius = new CornerRadius(11),
                Background = UiTheme.Brush(0xF3, 0xED, 0xDF),
                Margin = new Thickness(0, 0, 14, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = UiTheme.MakeVectorIcon(iconKey, 18, UiTheme.Brush(0x73, 0x51, 0x34))
            };
            Grid.SetColumn(iconBox, 0);
            grid.Children.Add(iconBox);

            var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            info.Children.Add(UiTheme.MakeText(job.DisplayHeadline, 15, FontWeights.Bold, UiTheme.Ink, wrap: true));

            var metaParts = new List<string> { UiTheme.FormatKindLabel(job.Kind) };
            if (!string.IsNullOrWhiteSpace(job.Tier))
                metaParts.Add(UiTheme.FormatTierLabel(job.Tier));
            metaParts.Add(!string.IsNullOrWhiteSpace(job.Name) ? job.Name : (string.IsNullOrWhiteSpace(job.Model) ? "未标示模型" : job.Model));
            if (!string.IsNullOrWhiteSpace(job.RetryOf))
                metaParts.Add("返工单");
            if (!string.IsNullOrWhiteSpace(job.Project))
                metaParts.Add("子项工单");
            if (job.Kind is "blind" or "critic")
                metaParts.Add("回执型号：" + (string.IsNullOrWhiteSpace(job.Served) ? "未核实" : job.Served));

            var sub = UiTheme.MakeText(string.Join(" · ", metaParts), 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 3, 0, 0);
            info.Children.Add(sub);
            Grid.SetColumn(info, 1);
            grid.Children.Add(info);

            var pill = UiTheme.MakeStatusPill(job.EffectivePhase);
            pill.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(pill, 2);
            grid.Children.Add(pill);

            var arrow = UiTheme.MakeVectorIcon("go", 14, UiTheme.Brush(0x96, 0x7B, 0x57));
            Grid.SetColumn(arrow, 3);
            grid.Children.Add(arrow);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 10, 4, 10), 10);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string jid = job.Id;
            btn.Click += (_, _) => OpenJobDetailModal(jid);
            return btn;
        }

        // ======================== 1. 手动派单弹窗 + 二次确认预览（支持返回编辑） ========================

        private sealed class DispatchDraftState
        {
            public string Kind { get; set; } = "work";
            public string MemberId { get; set; } = "";
            public string Tier { get; set; } = "normal";
            public string AuthorMode { get; set; } = "human";
            public string ReplaceJob { get; set; } = "";
            public string CustomAuthor { get; set; } = "";
            public string Prompt { get; set; } = "";
            public string LeadDraft { get; set; } = "";
            public List<string> FromJobs { get; set; } = new List<string>();
        }

        public void OpenDispatchModal(
            string kind = "work",
            string memberId = "",
            string initialPrompt = "",
            IReadOnlyList<string>? fromJobs = null,
            string initialAuthor = "", string replaceJob = "")
        {
            var st = _controller.State;
            if (!st.HasActiveTeam)
            {
                _host.NavigateToPage(LegionController.PageSetup);
                return;
            }
            if (st.Paused)
            {
                _host.ConfirmTogglePause();
                return;
            }

            var draft = new DispatchDraftState
            {
                Kind = string.IsNullOrWhiteSpace(kind) ? "work" : kind,
                MemberId = memberId ?? "",
                Prompt = initialPrompt ?? "",
                ReplaceJob = replaceJob,
                FromJobs = fromJobs != null ? fromJobs.Where(x => !string.IsNullOrWhiteSpace(x)).ToList() : new List<string>()
            };

            if (!string.IsNullOrWhiteSpace(initialAuthor))
            {
                if (initialAuthor.Contains(',') || (!string.Equals(initialAuthor, "human", StringComparison.OrdinalIgnoreCase) &&
                    !st.Members.Any(m => string.Equals(m.Family, initialAuthor, StringComparison.OrdinalIgnoreCase))))
                {
                    draft.AuthorMode = "__custom__";
                    draft.CustomAuthor = initialAuthor;
                }
                else
                {
                    draft.AuthorMode = initialAuthor;
                }
            }
            else if (draft.Kind == "critic")
            {
                if (draft.FromJobs.Count > 0)
                {
                    draft.AuthorMode = "__from_jobs__";
                }
                else
                {
                    var leadFam = st.FindMember(st.Lead)?.Family ?? "";
                    draft.AuthorMode = !string.IsNullOrWhiteSpace(leadFam) && leadFam != "unknown" ? leadFam : "human";
                }
            }

            OpenDispatchModalFromState(draft);
        }

        private void OpenDispatchModalFromState(DispatchDraftState draft)
        {
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("手动派单", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var intro = UiTheme.MakeText("先经核心计算候选与提示摘要，二次确认后才真正运行。只处理文字任务。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            intro.Margin = new Thickness(0, 4, 0, 10);
            sp.Children.Add(intro);

            // 行 1：任务类型 + 接单成员（均为 V19 PaperSelect）
            var row1 = new Grid();
            row1.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row1.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(12) });
            row1.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.2, GridUnitType.Star) });

            var kindSelect = new PaperSelect("任务类型", 160);
            kindSelect.SetOptions(new[]
            {
                new PaperOption { Key = "work", Text = "执行任务", Detail = "独立完成分配的文字任务" },
                new PaperOption { Key = "review", Text = "普通审稿", Detail = "常规审阅，允许同家自查" },
                new PaperOption { Key = "blind", Text = "双盲对照", Detail = "本地封存主导稿，对方仅收原始需求" },
                new PaperOption { Key = "critic", Text = "独立挑刺", Detail = "排除主导与全部作者家族" }
            }, draft.Kind, silent: true);

            var memberSelect = new PaperSelect("接单成员", 200);

            var col1A = MakeFieldBlock("任务类型", kindSelect);
            Grid.SetColumn(col1A, 0);
            row1.Children.Add(col1A);

            var col1B = MakeFieldBlock("接单成员", memberSelect);
            Grid.SetColumn(col1B, 2);
            row1.Children.Add(col1B);
            sp.Children.Add(row1);

            // 行 2：任务轻重（work 显示） / 作者家族与多作者（review/blind/critic 显示）
            var tierSelect = new PaperSelect("任务轻重", 180);
            tierSelect.SetOptions(new[]
            {
                new PaperOption { Key = "normal", Text = "常规 (normal)", Detail = "标准任务档位" },
                new PaperOption { Key = "light", Text = "轻活 (light)", Detail = "简短核对或轻量整理" },
                new PaperOption { Key = "heavy", Text = "重活 (heavy)", Detail = "复杂拆解或深度撰写" }
            }, draft.Tier, silent: true);
            var tierPanel = MakeFieldBlock("任务轻重", tierSelect);
            sp.Children.Add(tierPanel);
            var compareWork = new CheckBox { Content = "同文多人对照（需点名，每单分别消耗额度）", Margin = new Thickness(0, 4, 0, 8) };
            sp.Children.Add(compareWork);
            if (draft.ReplaceJob.Length > 0)
            {
                kindSelect.IsEnabled = false;
                sp.Children.Add(UiTheme.MakeNoteBanner("补做已收尾工单，请点名接收方。另开任务请返回手动派单。"));
            }
            memberSelect.SelectionChanged += (_, _) => compareWork.IsChecked = false;

            var authorSelect = new PaperSelect("参与写稿的作者", 200);
            var families = st.Members
                .Select(m => (m.Family ?? "").Trim())
                .Where(f => !string.IsNullOrEmpty(f) && !string.Equals(f, "unknown", StringComparison.OrdinalIgnoreCase) && !string.Equals(f, "human", StringComparison.OrdinalIgnoreCase))
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .ToList();

            var authorOpts = new List<PaperOption>
            {
                new PaperOption { Key = "human", Text = "本人撰写 (human)", Detail = "仅排除主导家族（独立评审时）" },
                new PaperOption { Key = "__from_jobs__", Text = "按所选来源工单保留作者", Detail = "配合下方关联来源工单 由核心自动提取作者" }
            };
            var leadFam = st.FindMember(st.Lead)?.Family ?? "";
            if (!string.IsNullOrWhiteSpace(leadFam) && !string.Equals(leadFam, "unknown", StringComparison.OrdinalIgnoreCase))
            {
                authorOpts.Add(new PaperOption { Key = leadFam, Text = "主导撰写 · " + leadFam });
            }
            for (int i = 0; i < families.Count; i++)
            {
                if (!string.Equals(families[i], leadFam, StringComparison.OrdinalIgnoreCase))
                {
                    authorOpts.Add(new PaperOption { Key = families[i], Text = "家族 · " + families[i] });
                }
            }
            authorOpts.Add(new PaperOption
            {
                Key = "__custom__",
                Text = "多作者组合 / 手填型号…",
                Detail = "支持逗号分隔多个作者型号或家族（如 gemini,claude）"
            });
            authorOpts.Add(new PaperOption
            {
                Key = "unknown",
                Text = "作者家族待核实",
                Detail = "双盲与挑刺在作者不明时不会放行"
            });
            authorSelect.SetOptions(authorOpts, draft.AuthorMode, silent: true);

            var customAuthorBox = UiTheme.MakeTextBox(draft.CustomAuthor, multiline: false, minHeight: 36);
            customAuthorBox.Margin = new Thickness(0, 6, 0, 0);
            var customAuthorHint = UiTheme.MakeText("多作者请用英文逗号分隔型号或家族（点击下方标签可快捷增删）：", 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            customAuthorHint.Margin = new Thickness(0, 3, 0, 4);
            var authorChipBar = new WrapPanel();
            var chipCandidates = new List<string> { "human" };
            foreach (var f in families)
            {
                if (!chipCandidates.Contains(f, StringComparer.OrdinalIgnoreCase)) chipCandidates.Add(f);
            }
            foreach (var m in st.Members.Where(x => x.Enabled && !string.IsNullOrWhiteSpace(x.Model)))
            {
                if (!chipCandidates.Contains(m.Model, StringComparer.OrdinalIgnoreCase) && chipCandidates.Count < 10)
                    chipCandidates.Add(m.Model);
            }
            foreach (string token in chipCandidates)
            {
                string tok = token;
                var chipBtn = UiTheme.MakeButton("+ " + tok, ButtonTone.Secondary, 11.5, new Thickness(8, 3, 8, 3), 12);
                chipBtn.Margin = new Thickness(0, 0, 5, 4);
                chipBtn.Click += (_, _) =>
                {
                    var parts = (customAuthorBox.Text ?? "")
                        .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                        .ToList();
                    int idx = parts.FindIndex(x => string.Equals(x, tok, StringComparison.OrdinalIgnoreCase));
                    if (idx >= 0) parts.RemoveAt(idx);
                    else parts.Add(tok);
                    customAuthorBox.Text = string.Join(",", parts);
                };
                authorChipBar.Children.Add(chipBtn);
            }
            var customAuthorWrap = new StackPanel { Children = { customAuthorBox, customAuthorHint, authorChipBar } };

            var authorPanel = MakeFieldBlock("参与写稿的作者", new StackPanel { Children = { authorSelect, customAuthorWrap } });
            sp.Children.Add(authorPanel);

            // 合稿挑刺可选关联来源工单
            var fromJobsChecks = new List<(string JobId, CheckBox Box)>();
            var fromJobsWrap = new StackPanel();
            var candidateFromJobs = st.Jobs
                .Where(j => !string.IsNullOrEmpty(j.Id) && j.ReceivedAt.HasValue)
                .ToList();
            if (candidateFromJobs.Count > 0)
            {
                foreach (var cj in candidateFromJobs)
                {
                    var cb = new CheckBox
                    {
                        IsChecked = draft.FromJobs.Contains(cj.Id, StringComparer.Ordinal),
                        Content = UiTheme.MakeText("#" + cj.Id.Substring(0, Math.Min(6, cj.Id.Length)) + " · " + cj.DisplayHeadline + " (" + cj.Model + ")", 12, FontWeights.Normal, UiTheme.Ink, wrap: true),
                        Margin = new Thickness(0, 2, 0, 3)
                    };
                    fromJobsChecks.Add((cj.Id, cb));
                    fromJobsWrap.Children.Add(cb);
                }
            }
            else
            {
                fromJobsWrap.Children.Add(UiTheme.MakeText("当前暂无可勾选的已完成工单（也可直接通过上方作者栏指定多作者）。", 12, FontWeights.Normal, UiTheme.Sub, wrap: true));
            }
            var fromJobsField = MakeFieldBlock("关联来源工单（可选，核心将自动保留原作者回避）", fromJobsWrap);
            sp.Children.Add(fromJobsField);

            // 双盲固定主导稿 (leadDraft)
            var leadDraftBox = UiTheme.MakeTextBox(draft.LeadDraft, multiline: true, minHeight: 82);
            leadDraftBox.MaxHeight = 160;
            var leadDraftField = MakeFieldBlock("主导的独立稿（本地固定封存，绝不发给另一方）", leadDraftBox);
            sp.Children.Add(leadDraftField);

            // 任务主文本
            var promptLabel = UiTheme.MakeText("任务说明", 13, FontWeights.SemiBold, UiTheme.Ink);
            promptLabel.Margin = new Thickness(0, 10, 0, 5);
            sp.Children.Add(promptLabel);
            var promptBox = UiTheme.MakeTextBox(draft.Prompt, multiline: true, minHeight: 105);
            promptBox.MaxHeight = 200;
            sp.Children.Add(promptBox);

            var routeBannerHost = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
            sp.Children.Add(routeBannerHost);

            var errText = UiTheme.MakeText("", 12.5, FontWeights.SemiBold, UiTheme.ErrFg, wrap: true);
            errText.Margin = new Thickness(0, 8, 0, 0);
            errText.Visibility = Visibility.Collapsed;
            sp.Children.Add(errText);

            string ResolveAuthorValue()
            {
                if (kindSelect.SelectedKey == "work") return "human";
                if (authorSelect.SelectedKey == "__from_jobs__")
                {
                    return fromJobsChecks.Any(c => c.Box.IsChecked == true) ? "__from_jobs__" : "unknown";
                }
                if (authorSelect.SelectedKey == "__custom__")
                {
                    string txt = (customAuthorBox.Text ?? "").Trim();
                    return string.IsNullOrEmpty(txt) ? "unknown" : txt;
                }
                return string.IsNullOrWhiteSpace(authorSelect.SelectedKey) ? "unknown" : authorSelect.SelectedKey;
            }

            void RefreshMemberCandidatesAndHints()
            {
                string curKind = kindSelect.SelectedKey;
                bool isWork = curKind == "work";
                bool isBlind = curKind == "blind";
                bool isCritic = curKind == "critic";

                tierPanel.Visibility = isWork ? Visibility.Visible : Visibility.Collapsed;
                compareWork.Visibility = draft.ReplaceJob.Length == 0 ? tierPanel.Visibility : Visibility.Collapsed;
                if (!isWork) compareWork.IsChecked = false;
                authorPanel.Visibility = isWork ? Visibility.Collapsed : Visibility.Visible;
                customAuthorWrap.Visibility = (!isWork && authorSelect.SelectedKey == "__custom__") ? Visibility.Visible : Visibility.Collapsed;
                fromJobsField.Visibility = isCritic ? Visibility.Visible : Visibility.Collapsed;
                leadDraftField.Visibility = isBlind ? Visibility.Visible : Visibility.Collapsed;

                promptLabel.Text = isBlind
                    ? "原始需求（仅发送给独立作者，不附带工作规则与主导稿）"
                    : isCritic
                        ? "目标与待审稿（仅发给独立挑刺方，不附带工作规则）"
                        : isWork ? "任务说明" : "待审材料";

                string needRole = isWork ? "work" : "review";
                string prevMember = memberSelect.Options.Count > 0 ? memberSelect.SelectedKey : draft.MemberId;
                string resolvedAuthor = ResolveAuthorValue();
                var authorTokens = resolvedAuthor
                    .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                    .Select(x => x.ToLowerInvariant())
                    .ToHashSet(StringComparer.OrdinalIgnoreCase);

                string leadFamily = (st.FindMember(st.Lead)?.Family ?? "unknown").ToLowerInvariant();

                var candidates = st.Members.Where(m =>
                {
                    if (!m.Enabled || !m.HasRole(needRole) || !m.HasCap(needRole)) return false;
                    if (isBlind || isCritic)
                    {
                        string mf = (m.Family ?? "").ToLowerInvariant();
                        if (string.IsNullOrEmpty(mf) || mf == "unknown") return false;
                        if (leadFamily != "unknown" && mf == leadFamily) return false;
                        if (authorTokens.Contains(mf) || authorTokens.Contains((m.Model ?? "").ToLowerInvariant())) return false;
                    }
                    return true;
                }).ToList();

                var mOpts = new List<PaperOption>
                {
                    new PaperOption { Key = "", Text = "按当前分工自动选择" }
                };
                foreach (var m in candidates)
                {
                    mOpts.Add(new PaperOption
                    {
                        Key = m.Id,
                        Text = m.Name,
                        Detail = m.Model + " · " + st.ResolveSourceName(m.Source) + (m.Verified ? " · 有回执" : " · 未试用")
                    });
                }
                memberSelect.SetOptions(mOpts, prevMember, silent: true);

                routeBannerHost.Children.Clear();
                if ((isBlind || isCritic) && authorTokens.Contains("unknown") && fromJobsChecks.All(c => c.Box.IsChecked != true))
                {
                    routeBannerHost.Children.Add(UiTheme.MakeNoteBanner("双盲与独立挑刺需要先明确参与写稿的作者（或勾选来源工单），作者不明时核心将拒绝放行。", isWarning: true));
                }
                else if ((isBlind || isCritic) && candidates.Count == 0)
                {
                    routeBannerHost.Children.Add(UiTheme.MakeNoteBanner("排除主导及所选作者家族后，当前暂无合格的异构评审成员。请先在成员管理添加并启用其他家族。", isWarning: true));
                }
                else
                {
                    string ruleNote = (isBlind || isCritic)
                        ? "独立评审不夹带自定义工作规则，具体目标与排除结果以核心预览摘要为准。"
                        : "具体派发目标、渠道与注意事项将在下一步核心预览中完整展示。";
                    routeBannerHost.Children.Add(UiTheme.MakeNoteBanner(ruleNote));
                }
            }

            kindSelect.SelectionChanged += (_, _) => RefreshMemberCandidatesAndHints();
            authorSelect.SelectionChanged += (_, _) => RefreshMemberCandidatesAndHints();
            customAuthorBox.TextChanged += (_, _) => RefreshMemberCandidatesAndHints();
            foreach (var item in fromJobsChecks)
            {
                item.Box.Click += (_, _) => RefreshMemberCandidatesAndHints();
            }
            RefreshMemberCandidatesAndHints();

            // 弹窗底部按钮
            var footer = new Grid { Margin = new Thickness(0, 18, 0, 0) };
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var cancelBtn = UiTheme.MakeButton("取消", ButtonTone.Secondary, 13.5, new Thickness(16, 8, 16, 8));
            cancelBtn.Margin = new Thickness(0, 0, 10, 0);
            cancelBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(cancelBtn, 1);
            footer.Children.Add(cancelBtn);

            var previewBtn = UiTheme.MakeButton("预览派单", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            Grid.SetColumn(previewBtn, 2);
            footer.Children.Add(previewBtn);

            previewBtn.Click += async (_, _) =>
            {
                errText.Visibility = Visibility.Collapsed;
                string curKind = kindSelect.SelectedKey;
                string prompt = (promptBox.Text ?? "").Trim();
                string leadDraft = (leadDraftBox.Text ?? "").Trim();
                string memberId = memberSelect.SelectedKey;
                string tier = curKind == "work" ? tierSelect.SelectedKey : "";
                string author = ResolveAuthorValue();
                var pickedFromJobs = curKind == "critic"
                    ? fromJobsChecks.Where(c => c.Box.IsChecked == true).Select(c => c.JobId).ToList()
                    : new List<string>();

                if (string.IsNullOrEmpty(prompt))
                {
                    errText.Text = "请先填写任务内容。";
                    errText.Visibility = Visibility.Visible;
                    promptBox.Focus();
                    return;
                }
                if (curKind == "blind" && string.IsNullOrEmpty(leadDraft))
                {
                    errText.Text = "双盲对照需先填写并固定主导的独立稿（仅本地封存，不会发给另一方）。";
                    errText.Visibility = Visibility.Visible;
                    leadDraftBox.Focus();
                    return;
                }
                if ((curKind == "blind" || curKind == "critic") &&
                    string.Equals(author, "unknown", StringComparison.OrdinalIgnoreCase) &&
                    pickedFromJobs.Count == 0)
                {
                    errText.Text = "请先说明参与写稿的作者家族，或勾选来源工单。";
                    errText.Visibility = Visibility.Visible;
                    return;
                }

                // 保存表单快照以支持预览页“返回编辑”
                draft.Kind = curKind;
                draft.MemberId = memberId;
                draft.Tier = string.IsNullOrEmpty(tier) ? "normal" : tier;
                draft.AuthorMode = authorSelect.SelectedKey;
                draft.CustomAuthor = customAuthorBox.Text ?? "";
                draft.Prompt = prompt;
                draft.LeadDraft = leadDraft;
                draft.FromJobs = pickedFromJobs;

                previewBtn.IsEnabled = false;
                cancelBtn.IsEnabled = false;
                previewBtn.Content = "正在生成预览…";

                CoreResult<PreviewData> res;
                try
                {
                    res = await _controller.Client.PreviewJobAsync(new PreviewRequest
                    {
                        Kind = curKind,
                        Prompt = prompt,
                        MemberId = memberId,
                        CompareWork = curKind == "work" && compareWork.IsChecked == true,
                        ReplaceJob = draft.ReplaceJob,
                        Author = author,
                        Tier = tier,
                        LeadDraft = leadDraft,
                        FromJobs = pickedFromJobs
                    }, _controller.ShutdownToken);
                }
                finally
                {
                    previewBtn.Content = "预览派单";
                    previewBtn.IsEnabled = true;
                    cancelBtn.IsEnabled = true;
                }

                if (!res.Ok || res.Data == null)
                {
                    errText.Text = res.Error;
                    errText.Visibility = Visibility.Visible;
                    return;
                }

                _ = _controller.RefreshStateAsync(isManual: false);
                string modelHint = "";
                if (!string.IsNullOrEmpty(res.Data.Member))
                {
                    modelHint = _controller.State.FindMember(res.Data.Member)?.Name ?? "";
                }
                else if (!string.IsNullOrEmpty(memberId))
                {
                    modelHint = _controller.State.FindMember(memberId)?.Name ?? "";
                }

                OpenTicketConfirmModal(
                    title: "核对本次派单",
                    preview: res.Data,
                    prompt: prompt,
                    kind: curKind,
                    modelHint: modelHint,
                    leadDraft: curKind == "blind" ? leadDraft : "",
                    backLabel: "返回编辑",
                    onBack: () => OpenDispatchModalFromState(draft));
            };

            sp.Children.Add(footer);
            _host.ShowModal(sp);
        }

        private void OpenTicketConfirmModal(
            string title,
            PreviewData preview,
            string prompt,
            string kind,
            string modelHint,
            string leadDraft,
            string backLabel,
            Action onBack)
        {
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText(title, 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var sub = UiTheme.MakeText("请核对核心返回的派发目标、规则范围与计费提示。点击确认后提交后台执行：", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 6, 0, 12);
            sp.Children.Add(sub);

            var summaryBox = UiTheme.MakeTextBox(
                string.IsNullOrWhiteSpace(preview.Summary) ? prompt : preview.Summary,
                multiline: true,
                minHeight: 120);
            summaryBox.IsReadOnly = true;
            summaryBox.MaxHeight = 260;
            summaryBox.Background = UiTheme.PaperBoxBg;
            sp.Children.Add(summaryBox);

            if (!string.IsNullOrWhiteSpace(leadDraft))
            {
                var sealedNote = UiTheme.MakeNoteBanner("主导独立稿已固定，仅保存在本机记录中用于交回后对照，不会随请求发出。", "已封存主导稿");
                sealedNote.Margin = new Thickness(0, 10, 0, 0);
                sp.Children.Add(sealedNote);
            }

            var warn = UiTheme.MakeNoteBanner("调用外部工具或接口可能消耗套餐额度或产生费用。确认后可继续处理其他工单。", isWarning: true);
            warn.Margin = new Thickness(0, 10, 0, 18);
            sp.Children.Add(warn);

            var foot = new Grid();
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var closeBtn = UiTheme.MakeButton("取消", ButtonTone.PlainMuted, 13, new Thickness(12, 8, 12, 8));
            closeBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(closeBtn, 0);
            foot.Children.Add(closeBtn);

            var backBtn = UiTheme.MakeButton(backLabel, ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            backBtn.Margin = new Thickness(0, 0, 10, 0);
            backBtn.Click += (_, _) => onBack();
            Grid.SetColumn(backBtn, 2);
            foot.Children.Add(backBtn);

            var sendBtn = UiTheme.MakeButton("确认派单", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            sendBtn.Click += (_, _) =>
            {
                _host.CloseModal();
                _controller.SubmitConfirmedTicketAsync(
                    preview.Ticket,
                    prompt,
                    kind,
                    modelHint,
                    fullPrompt: prompt,
                    leadDraft: leadDraft);
            };
            Grid.SetColumn(sendBtn, 3);
            foot.Children.Add(sendBtn);

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }

        // ======================== 2. 手动拆单计划：创建、逐项预览派发、全部验收后合并验收 (V07) ========================

        private sealed class DraftPartRow
        {
            public Border Root { get; init; } = new Border();
            public TextBox TitleBox { get; init; } = new TextBox();
            public TextBox PromptBox { get; init; } = new TextBox();
        }

        public void OpenCreateProjectModal()
        {
            var st = _controller.State;
            if (!st.HasActiveTeam)
            {
                _host.NavigateToPage(LegionController.PageSetup);
                return;
            }
            if (st.Paused)
            {
                _host.ConfirmTogglePause();
                return;
            }

            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("新建拆单计划", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var desc = UiTheme.MakeText("创建计划不会立即发出模型请求。创建后为每个独立子项逐单预览确认，全部验收后才可记录合并结论。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            desc.Margin = new Thickness(0, 5, 0, 12);
            sp.Children.Add(desc);

            var projectTitleBox = UiTheme.MakeTextBox("", multiline: false, minHeight: 38);
            sp.Children.Add(MakeFieldBlock("计划总标题", projectTitleBox));

            var partsContainer = new StackPanel { Margin = new Thickness(0, 8, 0, 6) };
            var partRows = new List<DraftPartRow>();

            void RebuildPartHeaders()
            {
                for (int i = 0; i < partRows.Count; i++)
                {
                    if (partRows[i].Root.Tag is TextBlock headerTb)
                    {
                        headerTb.Text = "子项 " + (i + 1);
                    }
                }
            }

            void AddPartEditor(string initTitle = "", string initPrompt = "")
            {
                var cardStack = new StackPanel();
                var top = new Grid { Margin = new Thickness(0, 0, 0, 6) };
                top.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                top.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                var hdr = UiTheme.MakeText("子项 " + (partRows.Count + 1), 13, FontWeights.Bold, UiTheme.Ink);
                Grid.SetColumn(hdr, 0);
                top.Children.Add(hdr);

                var removePartBtn = UiTheme.MakeButton("移除", ButtonTone.DangerPlain, 12, new Thickness(8, 2, 8, 2));
                Grid.SetColumn(removePartBtn, 1);
                top.Children.Add(removePartBtn);
                cardStack.Children.Add(top);

                var tBox = UiTheme.MakeTextBox(initTitle, multiline: false, minHeight: 34);
                cardStack.Children.Add(UiTheme.MakeText("子项名称", 12, FontWeights.Medium, UiTheme.Sub));
                tBox.Margin = new Thickness(0, 3, 0, 7);
                cardStack.Children.Add(tBox);

                var pBox = UiTheme.MakeTextBox(initPrompt, multiline: true, minHeight: 62);
                pBox.MaxHeight = 120;
                cardStack.Children.Add(UiTheme.MakeText("独立交付说明（发给该子单的原文）", 12, FontWeights.Medium, UiTheme.Sub));
                pBox.Margin = new Thickness(0, 3, 0, 0);
                cardStack.Children.Add(pBox);

                var card = UiTheme.MakePaperCard(cardStack, new Thickness(12, 10, 12, 10), radius: 12, bg: UiTheme.PageBg);
                card.Margin = new Thickness(0, 0, 0, 8);
                card.Tag = hdr;

                var entry = new DraftPartRow { Root = card, TitleBox = tBox, PromptBox = pBox };
                removePartBtn.Click += (_, _) =>
                {
                    if (partRows.Count <= 1) return;
                    partRows.Remove(entry);
                    partsContainer.Children.Remove(card);
                    RebuildPartHeaders();
                };

                partRows.Add(entry);
                partsContainer.Children.Add(card);
            }

            AddPartEditor();
            AddPartEditor();
            sp.Children.Add(partsContainer);

            var addPartBtn = UiTheme.MakeButton("＋ 增加子项", ButtonTone.Secondary, 12.5, new Thickness(12, 6, 12, 6));
            addPartBtn.HorizontalAlignment = HorizontalAlignment.Left;
            addPartBtn.Click += (_, _) => AddPartEditor();
            sp.Children.Add(addPartBtn);

            var errText = UiTheme.MakeText("", 12.5, FontWeights.SemiBold, UiTheme.ErrFg, wrap: true);
            errText.Margin = new Thickness(0, 10, 0, 0);
            errText.Visibility = Visibility.Collapsed;
            sp.Children.Add(errText);

            var foot = new Grid { Margin = new Thickness(0, 16, 0, 0) };
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var cancelBtn = UiTheme.MakeButton("取消", ButtonTone.Secondary, 13.5, new Thickness(16, 8, 16, 8));
            cancelBtn.Margin = new Thickness(0, 0, 10, 0);
            cancelBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(cancelBtn, 1);
            foot.Children.Add(cancelBtn);

            var createBtn = UiTheme.MakeButton("创建计划（不发请求）", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            Grid.SetColumn(createBtn, 2);
            foot.Children.Add(createBtn);

            createBtn.Click += async (_, _) =>
            {
                errText.Visibility = Visibility.Collapsed;
                string title = (projectTitleBox.Text ?? "").Trim();
                if (string.IsNullOrEmpty(title))
                {
                    errText.Text = "请填写计划总标题。";
                    errText.Visibility = Visibility.Visible;
                    projectTitleBox.Focus();
                    return;
                }

                var partsPayload = new List<(string Title, string Prompt)>();
                for (int i = 0; i < partRows.Count; i++)
                {
                    string pt = (partRows[i].TitleBox.Text ?? "").Trim();
                    string pp = (partRows[i].PromptBox.Text ?? "").Trim();
                    if (string.IsNullOrEmpty(pt) || string.IsNullOrEmpty(pp))
                    {
                        errText.Text = "请把第 " + (i + 1) + " 个子项的名称和独立交付说明填写完整。";
                        errText.Visibility = Visibility.Visible;
                        return;
                    }
                    partsPayload.Add((pt, pp));
                }

                createBtn.IsEnabled = false;
                cancelBtn.IsEnabled = false;
                CoreResult<string> res;
                try
                {
                    res = await _controller.Client.CreateProjectAsync(title, partsPayload, _controller.ShutdownToken, st.LeadEpoch, st.Revision);
                }
                finally
                {
                    createBtn.IsEnabled = true;
                    cancelBtn.IsEnabled = true;
                }

                if (!res.Ok)
                {
                    errText.Text = res.Error;
                    errText.Visibility = Visibility.Visible;
                    return;
                }

                string createdId = res.Data ?? "";
                _host.CloseModal();
                _controller.SetNotice("已创建拆单计划「" + title + "」，请逐项预览确认派发。");
                await _controller.RefreshStateAsync(isManual: true);
                if (!string.IsNullOrEmpty(createdId))
                {
                    OpenProjectDetailModal(createdId);
                }
            };

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }

        public void OpenProjectDetailModal(string projectId)
        {
            var st = _controller.State;
            var proj = st.Projects.FirstOrDefault(p => string.Equals(p.Id, projectId, StringComparison.Ordinal));
            if (proj == null)
            {
                _controller.ReportError("未找到拆单计划 #" + projectId);
                return;
            }

            var sp = new StackPanel();
            var head = new Grid();
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            head.Children.Add(UiTheme.MakeText(
                string.IsNullOrWhiteSpace(proj.Title) ? "拆单计划 #" + proj.Id : proj.Title,
                20, FontWeights.Bold, UiTheme.Ink, wrap: true, displayFont: true));
            var phasePill = UiTheme.MakeStatusPill(proj.EffectivePhase);
            Grid.SetColumn(phasePill, 1);
            head.Children.Add(phasePill);
            sp.Children.Add(head);

            var sub = UiTheme.MakeText("每个子项独立派发与验收；全部子项验收就绪后，方可填写合并核对记录结束本计划。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 6, 0, 12);
            sp.Children.Add(sub);

            // 可选子单执行人/轻重档位（均为实色纸面菜单）
            var optRow = new Grid { Margin = new Thickness(0, 0, 0, 10) };
            optRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.2, GridUnitType.Star) });
            optRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            optRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var workerSelect = new PaperSelect("子项执行成员", 180);
            var wOpts = new List<PaperOption> { new PaperOption { Key = "", Text = "按分工自动分配" } };
            foreach (var m in st.Members.Where(m => m.Enabled && m.HasRole("work") && m.HasCap("work")))
            {
                wOpts.Add(new PaperOption { Key = m.Id, Text = m.Name, Detail = m.Model + " · " + st.ResolveSourceName(m.Source) });
            }
            workerSelect.SetOptions(wOpts, "", silent: true);

            var tierSelect = new PaperSelect("子项轻重", 130);
            tierSelect.SetOptions(new[]
            {
                new PaperOption { Key = "normal", Text = "常规 (normal)" },
                new PaperOption { Key = "light", Text = "轻活 (light)" },
                new PaperOption { Key = "heavy", Text = "重活 (heavy)" }
            }, "normal", silent: true);

            var optA = MakeFieldBlock("派发子单接单人", workerSelect);
            var optB = MakeFieldBlock("任务轻重", tierSelect);
            Grid.SetColumn(optA, 0);
            Grid.SetColumn(optB, 2);
            optRow.Children.Add(optA);
            optRow.Children.Add(optB);
            if (!proj.IsAccepted)
            {
                sp.Children.Add(optRow);
            }

            var errText = UiTheme.MakeText("", 12.5, FontWeights.SemiBold, UiTheme.ErrFg, wrap: true);
            errText.Margin = new Thickness(0, 0, 0, 8);
            errText.Visibility = Visibility.Collapsed;
            sp.Children.Add(errText);

            // 子项列表
            for (int i = 0; i < proj.Parts.Count; i++)
            {
                var part = proj.Parts[i];
                var linkedJob = !string.IsNullOrEmpty(part.Job)
                    ? st.Jobs.FirstOrDefault(j => string.Equals(j.Id, part.Job, StringComparison.Ordinal))
                    : st.Jobs.FirstOrDefault(j => string.Equals(j.Project, proj.Id, StringComparison.Ordinal) && string.Equals(j.Part, part.Id, StringComparison.Ordinal));

                string partPhase = !string.IsNullOrWhiteSpace(part.Phase)
                    ? part.Phase
                    : (linkedJob != null ? linkedJob.EffectivePhase : "待派发");

                var row = new Grid { Margin = new Thickness(0, 4, 0, 4) };
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                var left = new StackPanel { Margin = new Thickness(0, 0, 10, 0) };
                left.Children.Add(UiTheme.MakeText((i + 1) + ". " + (string.IsNullOrWhiteSpace(part.Title) ? "子项 " + part.Id : part.Title), 14, FontWeights.Bold, UiTheme.Ink, wrap: true));
                var pText = UiTheme.MakeText(part.Prompt, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
                pText.Margin = new Thickness(0, 2, 0, 0);
                left.Children.Add(pText);
                Grid.SetColumn(left, 0);
                row.Children.Add(left);

                var pPill = UiTheme.MakeStatusPill(partPhase);
                pPill.Margin = new Thickness(0, 0, 8, 0);
                Grid.SetColumn(pPill, 1);
                row.Children.Add(pPill);

                if (linkedJob != null && linkedJob.Status != "已核查" && linkedJob.EffectivePhase != "已终止")
                {
                    string jid = linkedJob.Id;
                    var viewJobBtn = UiTheme.MakeButton("查看子单", ButtonTone.Secondary, 12.5, new Thickness(12, 6, 12, 6));
                    viewJobBtn.VerticalAlignment = VerticalAlignment.Center;
                    viewJobBtn.Click += (_, _) => OpenJobDetailModal(jid);
                    Grid.SetColumn(viewJobBtn, 2);
                    row.Children.Add(viewJobBtn);
                }
                else
                {
                    var dispatchPartBtn = UiTheme.MakeButton(linkedJob == null ? "派这一单" : "预览另派", ButtonTone.PrimaryDark, 12.5, new Thickness(12, 6, 12, 6));
                    dispatchPartBtn.VerticalAlignment = VerticalAlignment.Center;
                    dispatchPartBtn.IsEnabled = !st.Paused && !proj.IsAccepted;
                    string capturedProjId = proj.Id;
                    var capturedPart = part;
                    dispatchPartBtn.Click += async (_, _) =>
                    {
                        errText.Visibility = Visibility.Collapsed;
                        dispatchPartBtn.IsEnabled = false;
                        dispatchPartBtn.Content = "预览中…";
                        CoreResult<PreviewData> res;
                        try
                        {
                            res = await _controller.Client.PreviewJobAsync(new PreviewRequest
                            {
                                Kind = "work",
                                Project = capturedProjId,
                                Part = capturedPart.Id,
                                Prompt = capturedPart.Prompt,
                                MemberId = workerSelect.SelectedKey,
                                Tier = tierSelect.SelectedKey,
                                Author = "human"
                            }, _controller.ShutdownToken);
                        }
                        finally
                        {
                            dispatchPartBtn.Content = linkedJob == null ? "派这一单" : "预览另派";
                            dispatchPartBtn.IsEnabled = true;
                        }

                        if (!res.Ok || res.Data == null)
                        {
                            errText.Text = res.Error;
                            errText.Visibility = Visibility.Visible;
                            return;
                        }

                        string hint = !string.IsNullOrEmpty(res.Data.Member)
                            ? (_controller.State.FindMember(res.Data.Member)?.Name ?? "")
                            : "";
                        OpenTicketConfirmModal(
                            title: "确认子项执行单 · " + capturedPart.Title,
                            preview: res.Data,
                            prompt: capturedPart.Prompt,
                            kind: "work",
                            modelHint: hint,
                            leadDraft: "",
                            backLabel: "返回计划",
                            onBack: () => OpenProjectDetailModal(capturedProjId));
                    };
                    Grid.SetColumn(dispatchPartBtn, 2);
                    row.Children.Add(dispatchPartBtn);
                }

                var partCard = UiTheme.MakePaperCard(row, new Thickness(12, 9, 12, 9), radius: 12, bg: UiTheme.PageBg);
                partCard.Margin = new Thickness(0, 0, 0, 8);
                sp.Children.Add(partCard);
            }

            // 合并验收区 (ready == true 才允许 op=accept_project)
            if (proj.IsAccepted || !string.IsNullOrWhiteSpace(proj.Evidence))
            {
                if (string.IsNullOrEmpty(proj.Deliverable))
                    sp.Children.Add(UiTheme.MakeNoteBanner("历史计划仅有验收记录，未保存合稿正文。"));
                else
                {
                    var finalBox = UiTheme.MakeTextBox(proj.Deliverable, multiline: true, minHeight: 85);
                    finalBox.IsReadOnly = true;
                    finalBox.MaxHeight = 240;
                    sp.Children.Add(MakeFieldBlock("合稿正文（可选择复制）", finalBox));
                }
                var evNote = UiTheme.MakeNoteBanner(proj.Evidence, "计划合并验收记录");
                evNote.Margin = new Thickness(0, 6, 0, 12);
                sp.Children.Add(evNote);
            }
            else if (proj.Ready)
            {
                var mergeStack = new StackPanel { Margin = new Thickness(0, 6, 0, 8) };
                mergeStack.Children.Add(UiTheme.MakeText("全部子项已验收就绪 · 填写合并核对记录（必填）", 13.5, FontWeights.Bold, UiTheme.SageFg));
                var finalText = UiTheme.MakeTextBox("", multiline: true, minHeight: 85);
                finalText.MaxHeight = 220;
                mergeStack.Children.Add(MakeFieldBlock("可直接交付的合稿正文", finalText));
                mergeStack.Children.Add(UiTheme.MakeText("核对依据及未核实处", 13, FontWeights.Medium, UiTheme.Ink));
                var mergeEvidenceBox = UiTheme.MakeTextBox("", multiline: true, minHeight: 78);
                mergeEvidenceBox.Margin = new Thickness(0, 6, 0, 8);
                mergeStack.Children.Add(mergeEvidenceBox);

                var acceptProjBtn = UiTheme.MakeButton("确认合并并验收计划", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
                acceptProjBtn.HorizontalAlignment = HorizontalAlignment.Right;
                string pidCopy = proj.Id;
                acceptProjBtn.Click += async (_, _) =>
                {
                    string body = finalText.Text.Trim();
                    if (body.Length == 0)
                    {
                        errText.Text = "请先填写可交付的合稿正文。";
                        errText.Visibility = Visibility.Visible;
                        finalText.Focus();
                        return;
                    }
                    string ev = (mergeEvidenceBox.Text ?? "").Trim();
                    if (string.IsNullOrEmpty(ev))
                    {
                        errText.Text = "请先填写合并核对记录再确认验收计划。";
                        errText.Visibility = Visibility.Visible;
                        mergeEvidenceBox.Focus();
                        return;
                    }
                    acceptProjBtn.IsEnabled = false;
                    bool ok = await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.AcceptProjectAsync(pidCopy, body, ev, ct, st.LeadEpoch, st.Revision, proj.MergeKey),
                        "已完成拆单计划合并验收。");
                    acceptProjBtn.IsEnabled = true;
                    if (ok) OpenProjectDetailModal(pidCopy);
                    else
                    {
                        errText.Text = _controller.LastError;
                        errText.Visibility = Visibility.Visible;
                    }
                };
                mergeStack.Children.Add(acceptProjBtn);

                var mergeBox = UiTheme.MakePaperCard(mergeStack, new Thickness(14, 12, 14, 12), radius: 13, bg: UiTheme.BasisBg, border: UiTheme.SageCardBorder);
                sp.Children.Add(mergeBox);
            }
            else
            {
                var waitNote = UiTheme.MakeNoteBanner("需等待全部子项独立验收通过（ready）后，才能进行合并验收。任意单个子项失败不影响其他子项结果保留。");
                waitNote.Margin = new Thickness(0, 4, 0, 12);
                sp.Children.Add(waitNote);
            }

            var closeBtn = UiTheme.MakeButton("关闭", ButtonTone.Secondary, 13, new Thickness(16, 8, 16, 8));
            closeBtn.HorizontalAlignment = HorizontalAlignment.Right;
            closeBtn.Margin = new Thickness(0, 8, 0, 0);
            closeBtn.Click += (_, _) => _host.CloseModal();
            sp.Children.Add(closeBtn);

            _host.ShowModal(sp);
        }

        // ======================== 3. 工单详情、接单证据、主导验收/退回 (assess) 与一次返工 (retry_preview) ========================

        public void OpenJobDetailModal(string jobId)
        {
            var st = _controller.State;
            var job = st.Jobs.FirstOrDefault(j => string.Equals(j.Id, jobId, StringComparison.Ordinal));
            if (job == null)
            {
                _controller.ReportError("未找到工单 #" + jobId);
                return;
            }

            var sp = new StackPanel();

            // 头部标题与阶段胶囊
            var head = new Grid();
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            string modalTitle = UiTheme.FormatKindLabel(job.Kind) + " · #" + job.Id.Substring(0, Math.Min(8, job.Id.Length));
            head.Children.Add(UiTheme.MakeText(modalTitle, 20, FontWeights.Bold, UiTheme.Ink, wrap: true, displayFont: true));
            var statusPill = UiTheme.MakeStatusPill(job.EffectivePhase);
            Grid.SetColumn(statusPill, 1);
            head.Children.Add(statusPill);
            sp.Children.Add(head);

            // 真实阶段路径条（绝不在缺少证据时伪造“已接单”）
            var stepsList = BuildTruthfulLifecycleSteps(job);
            var pathWrap = new WrapPanel { Margin = new Thickness(0, 2, 0, 2) };
            for (int i = 0; i < stepsList.Count; i++)
            {
                if (i > 0)
                {
                    var sep = UiTheme.MakeText(" › ", 12.5, FontWeights.Normal, UiTheme.BasisFg);
                    sep.Opacity = 0.65;
                    pathWrap.Children.Add(sep);
                }
                bool isLast = i == stepsList.Count - 1;
                pathWrap.Children.Add(UiTheme.MakeText(
                    stepsList[i],
                    12.5,
                    isLast ? FontWeights.Bold : FontWeights.Medium,
                    UiTheme.BasisFg));
            }
            var pathBorder = new Border
            {
                Background = UiTheme.BasisBg,
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(12, 8, 12, 8),
                Margin = new Thickness(0, 10, 0, 10),
                Child = pathWrap
            };
            sp.Children.Add(pathBorder);

            // 证据事实列表 (V06)
            var factsStack = new StackPanel();
            AddFactRow(factsStack, "工单编号", job.Id);
            string kindAndTier = UiTheme.FormatKindLabel(job.Kind) +
                                 (string.IsNullOrWhiteSpace(job.Tier) ? "" : " · " + UiTheme.FormatTierLabel(job.Tier));
            AddFactRow(factsStack, "任务类型", kindAndTier);
            AddFactRow(factsStack, "派向目标", (!string.IsNullOrWhiteSpace(job.Name) ? job.Name + " · " : "") + (string.IsNullOrWhiteSpace(job.Model) ? "未标示" : job.Model));

            string acceptProof;
            if (job.AcceptedAt.HasValue)
            {
                acceptProof = "已记录接单 · " + UiTheme.FormatTimestamp(job.AcceptedAt) +
                              (string.IsNullOrWhiteSpace(job.Served) ? "" : " · 回执 " + job.Served);
            }
            else if (job.Phase is "已接单" or "执行中")
            {
                acceptProof = "核心阶段：" + job.Phase + (string.IsNullOrWhiteSpace(job.Served) ? "" : " · 回执 " + job.Served);
            }
            else if (job.ReceivedAt.HasValue && !job.IsInFlight)
            {
                acceptProof = "已有文字交回" + (string.IsNullOrWhiteSpace(job.Served) ? "（无独立型号回执）" : " · 回执型号 " + job.Served);
            }
            else
            {
                acceptProof = "尚未证实接单";
            }
            AddFactRow(factsStack, "接单证据", acceptProof);

            if (job.Start.HasValue) AddFactRow(factsStack, "请求时间", UiTheme.FormatTimestamp(job.Start));
            if (job.AssessedAt.HasValue) AddFactRow(factsStack, "核对时间", UiTheme.FormatTimestamp(job.AssessedAt));
            if (job.ReceiptId.Length > 0) AddFactRow(factsStack, "回执编号", job.ReceiptId);
            string recvTime = UiTheme.FormatTimestamp(job.ReceivedAt);
            if (!string.IsNullOrEmpty(recvTime))
            {
                AddFactRow(factsStack, "交回时间", recvTime);
            }
            if (!string.IsNullOrWhiteSpace(job.Author) && job.Kind != "work")
            {
                AddFactRow(factsStack, "登记作者", job.Author);
            }
            if (!string.IsNullOrWhiteSpace(job.RetryOf))
            {
                AddFactRow(factsStack, "返工来源", "原工单 #" + job.RetryOf);
            }
            if (!string.IsNullOrWhiteSpace(job.Project))
            {
                AddFactRow(factsStack, "所属拆单计划", "#" + job.Project + (string.IsNullOrWhiteSpace(job.Part) ? "" : " · 子项 " + job.Part));
            }
            sp.Children.Add(factsStack);

            if (!string.IsNullOrWhiteSpace(job.Reason))
            {
                var reasonNote = UiTheme.MakeNoteBanner(job.Reason, "分配 / 替补依据");
                reasonNote.Margin = new Thickness(0, 8, 0, 4);
                sp.Children.Add(reasonNote);
            }

            if (job.Kind is "blind" or "critic")
            {
                string heteroMsg = string.IsNullOrWhiteSpace(job.Served)
                    ? "按登记家族排除了主导与作者家族；服务端未返回独立核实的实际型号，不能认定异构已核实。"
                    : "服务端回执型号：" + job.Served + "。";
                var heteroNote = UiTheme.MakeNoteBanner(heteroMsg, isWarning: string.IsNullOrWhiteSpace(job.Served));
                heteroNote.Margin = new Thickness(0, 6, 0, 4);
                sp.Children.Add(heteroNote);
            }

            // 原始任务文字
            string fullPrompt = _controller.GetJobPrompt(job);
            if (!string.IsNullOrWhiteSpace(fullPrompt))
            {
                sp.Children.Add(MakePaperSection("任务要求", fullPrompt, maxHeight: 120));
            }

            // 双盲本地封存主导稿
            string sealedDraft = _controller.GetJobLeadDraft(job);
            if (!string.IsNullOrWhiteSpace(sealedDraft))
            {
                sp.Children.Add(MakePaperSection("主导封存稿（本机固定）", sealedDraft, maxHeight: 130));
            }

            // 交回内容
            string answerDisplay = !string.IsNullOrWhiteSpace(job.Answer)
                ? job.Answer
                : (job.IsInFlight ? "工单执行中，等待服务端交回文字结果…" : "（暂无文字交回）");
            sp.Children.Add(MakePaperSection(job.Kind == "blind" ? "独立对照交回" : "交回内容", answerDisplay, maxHeight: 220));

            if (!string.IsNullOrWhiteSpace(job.Evidence))
            {
                var evBanner = UiTheme.MakeNoteBanner(job.Evidence, job.NeedsRework ? "返工缺口记录" : "主导核对记录");
                evBanner.Margin = new Thickness(0, 8, 0, 4);
                sp.Children.Add(evBanner);
            }

            var errText = UiTheme.MakeText("", 12.5, FontWeights.SemiBold, UiTheme.ErrFg, wrap: true);
            errText.Margin = new Thickness(0, 8, 0, 0);
            errText.Visibility = Visibility.Collapsed;
            sp.Children.Add(errText);

            // 主导验收 / 退回返工输入区 (op=assess, decision=accept|rework, evidence=必填)
            bool leadDecision = job.EffectivePhase == "待主导处理";
            if (job.NeedsAssessment || leadDecision || job.NeedsRework)
            {
                var assessStack = new StackPanel { Margin = new Thickness(0, 10, 0, 6) };
                assessStack.Children.Add(UiTheme.MakeText(job.NeedsAssessment ? "主导验收或退回返工 · 填写核对依据 / 返工缺口（必填）" : "主导处理 · 填写依据。终止保留记录，不算验收通过。", 13.5, FontWeights.Bold, UiTheme.Ink));
                var evidenceBox = UiTheme.MakeTextBox("", multiline: true, minHeight: 74);
                evidenceBox.Margin = new Thickness(0, 6, 0, 8);
                assessStack.Children.Add(evidenceBox);

                var assessBtns = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Right };
                var reworkBtn = UiTheme.MakeButton(job.NeedsAssessment ? "退回返工" : "终止本单", ButtonTone.SoftWarn, 13, new Thickness(15, 7, 15, 7));
                reworkBtn.Margin = new Thickness(0, 0, 10, 0);

                var acceptBtn = UiTheme.MakeButton(leadDecision ? "补核通过" : "主导验收通过", ButtonTone.PrimaryDark, 13, new Thickness(17, 7, 17, 7));

                async Task SubmitAssessAsync(string decision)
                {
                    errText.Visibility = Visibility.Collapsed;
                    string ev = (evidenceBox.Text ?? "").Trim();
                    if (string.IsNullOrEmpty(ev))
                    {
                        errText.Text = decision == "rework" ? "请写明要补齐的缺口。" : "请填写主导处理依据。";
                        errText.Visibility = Visibility.Visible;
                        evidenceBox.Focus();
                        return;
                    }
                    reworkBtn.IsEnabled = false;
                    acceptBtn.IsEnabled = false;
                    bool ok = await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.AssessJobAsync(job.Id, decision, ev, ct, st.LeadEpoch, st.Revision, job.Receipt),
                        decision switch { "stop" => "本单已终止，原记录保留。", "rework" => "已记录缺口，请查看任务状态。", _ => "工单已完成主导验收。" });
                    reworkBtn.IsEnabled = true;
                    acceptBtn.IsEnabled = true;
                    if (ok) OpenJobDetailModal(job.Id);
                    else
                    {
                        errText.Text = _controller.LastError;
                        errText.Visibility = Visibility.Visible;
                    }
                }

                reworkBtn.Click += async (_, _) =>
                {
                    if (!job.NeedsAssessment && MessageBox.Show("终止本单并保留原记录？终止不计为验收通过。", "确认终止", MessageBoxButton.OKCancel, MessageBoxImage.Question) != MessageBoxResult.OK) return;
                    await SubmitAssessAsync(job.NeedsAssessment ? "rework" : "stop");
                };
                acceptBtn.Click += async (_, _) => await SubmitAssessAsync(leadDecision ? "approve" : "accept");

                assessBtns.Children.Add(reworkBtn);
                if (!job.NeedsRework) assessBtns.Children.Add(acceptBtn);
                assessStack.Children.Add(assessBtns);

                var assessCard = UiTheme.MakePaperCard(assessStack, new Thickness(14, 11, 14, 11), radius: 13, bg: UiTheme.PageBg);
                sp.Children.Add(assessCard);
            }

            // 底部操作按钮行
            var foot = new WrapPanel
            {
                HorizontalAlignment = HorizontalAlignment.Right,
                Margin = new Thickness(0, 14, 0, 0)
            };

            if (!string.IsNullOrWhiteSpace(job.Project))
            {
                string pid = job.Project;
                var backProjBtn = UiTheme.MakeButton("回到拆单计划", ButtonTone.PlainLink, 13, new Thickness(10, 7, 10, 7));
                backProjBtn.Margin = new Thickness(0, 0, 8, 4);
                backProjBtn.Click += (_, _) => OpenProjectDetailModal(pid);
                foot.Children.Add(backProjBtn);
            }

            if (!string.IsNullOrWhiteSpace(job.Answer))
            {
                var copyBtn = UiTheme.MakeButton("复制交回内容", ButtonTone.Secondary, 13, new Thickness(13, 7, 13, 7));
                copyBtn.Margin = new Thickness(0, 0, 8, 4);
                string ansCopy = job.Answer;
                copyBtn.Click += async (_, _) =>
                {
                    if (UiTheme.TryCopyClipboard(ansCopy))
                    {
                        copyBtn.Content = "已复制 ✓";
                        await Task.Delay(1300);
                        copyBtn.Content = "复制交回内容";
                    }
                };
                foot.Children.Add(copyBtn);
            }

            if (job.IsInFlight && job.Status != "取消中")
            {
                var cancelJobBtn = UiTheme.MakeButton("取消此单", ButtonTone.SoftWarn, 13, new Thickness(14, 7, 14, 7));
                cancelJobBtn.Margin = new Thickness(0, 0, 8, 4);
                string jid = job.Id;
                cancelJobBtn.Click += async (_, _) =>
                {
                    cancelJobBtn.IsEnabled = false;
                    bool ok = await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.CancelJobAsync(jid, ct),
                        "已发送取消请求，请核实停止情况。");
                    cancelJobBtn.IsEnabled = true;
                    if (ok) OpenJobDetailModal(jid);
                };
                foot.Children.Add(cancelJobBtn);
            }

            if (job.NeedsResolve)
            {
                var resolveBtn = UiTheme.MakeButton("标记已核查", ButtonTone.PrimaryDark, 13, new Thickness(15, 7, 15, 7));
                resolveBtn.Margin = new Thickness(0, 0, 8, 4);
                string jid = job.Id;
                resolveBtn.Click += async (_, _) =>
                {
                    resolveBtn.IsEnabled = false;
                    bool ok = await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.ResolveJobAsync(jid, ct),
                        "已核查结清工单 #" + jid + "。");
                    resolveBtn.IsEnabled = true;
                    if (ok) OpenJobDetailModal(jid);
                };
                foot.Children.Add(resolveBtn);
            }

            if (job.ReplacedBy.Length > 0) foot.Children.Add(UiTheme.MakeText("已补做 " + job.ReplacedBy, 12, FontWeights.Normal, UiTheme.Sub));
            if (job.ReplacedBy.Length == 0 && job.Kind == "work" && job.Project.Length == 0 && job.Prompt.Length > 0 &&
                job.EffectivePhase is "已核查" or "已终止")
            {
                var replace = UiTheme.MakeButton("补做预览", ButtonTone.Secondary, 13, new Thickness(15, 7, 15, 7));
                replace.Click += (_, _) => OpenDispatchModal(initialPrompt: job.Prompt, replaceJob: job.Id);
                foot.Children.Add(replace);
            }

            // V10: 待返工工单支持一次返工预览 op=retry_preview -> 逐单确认 run
            if (job.NeedsRework)
            {
                var retryBtn = UiTheme.MakeButton("预览返工单（一次）", ButtonTone.PrimaryDark, 13, new Thickness(16, 7, 16, 7));
                retryBtn.Margin = new Thickness(0, 0, 8, 4);
                retryBtn.IsEnabled = !st.Paused;
                string jid = job.Id;
                retryBtn.Click += async (_, _) =>
                {
                    errText.Visibility = Visibility.Collapsed;
                    retryBtn.IsEnabled = false;
                    retryBtn.Content = "生成返工预览…";
                    CoreResult<PreviewData> res;
                    try
                    {
                        res = await _controller.Client.RetryPreviewAsync(jid, _controller.ShutdownToken);
                    }
                    finally
                    {
                        retryBtn.Content = "预览返工单（一次）";
                        retryBtn.IsEnabled = true;
                    }

                    if (!res.Ok || res.Data == null)
                    {
                        errText.Text = res.Error;
                        errText.Visibility = Visibility.Visible;
                        return;
                    }

                    OpenTicketConfirmModal(
                        title: "确认发出返工单",
                        preview: res.Data,
                        prompt: string.IsNullOrWhiteSpace(job.Evidence) ? job.DisplayHeadline : job.Evidence,
                        kind: string.IsNullOrWhiteSpace(job.Kind) ? "work" : job.Kind,
                        modelHint: job.Name,
                        leadDraft: "",
                        backLabel: "返回工单",
                        onBack: () => OpenJobDetailModal(jid));
                };
                foot.Children.Add(retryBtn);
            }

            // V05: 合稿找第三家挑刺 (preview kind=critic + fromJobs)
            if (job.ReceivedAt.HasValue)
            {
                var criticNextBtn = UiTheme.MakeButton("合稿找第三家挑刺", ButtonTone.Secondary, 13, new Thickness(14, 7, 14, 7));
                criticNextBtn.Margin = new Thickness(0, 0, 8, 4);
                criticNextBtn.IsEnabled = !st.Paused;
                string jid = job.Id;
                criticNextBtn.Click += (_, _) => OpenMergeCriticBuilderModal(jid);
                foot.Children.Add(criticNextBtn);
            }

            var closeModalBtn = UiTheme.MakeButton("关闭", ButtonTone.Secondary, 13, new Thickness(15, 7, 15, 7));
            closeModalBtn.Margin = new Thickness(0, 0, 0, 4);
            closeModalBtn.Click += (_, _) => _host.CloseModal();
            foot.Children.Add(closeModalBtn);

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }

        private void OpenMergeCriticBuilderModal(string baseJobId)
        {
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("核对合稿并发起第三家挑刺", 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var tip = UiTheme.MakeText("勾选参与本次合稿的来源工单，核心将自动保留全部作者与主导家族并排除它们：", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            tip.Margin = new Thickness(0, 5, 0, 10);
            sp.Children.Add(tip);

            var checks = new List<(JobInfo Job, CheckBox Box)>();
            var listStack = new StackPanel();
            foreach (var j in st.Jobs.Where(x => !string.IsNullOrEmpty(x.Id) && x.ReceivedAt.HasValue))
            {
                var cb = new CheckBox
                {
                    IsChecked = j.Id == baseJobId,
                    Content = UiTheme.MakeText("#" + j.Id.Substring(0, Math.Min(6, j.Id.Length)) + " · " + j.DisplayHeadline + " (" + j.Model + ")", 12.5, FontWeights.Medium, UiTheme.Ink, wrap: true),
                    Margin = new Thickness(0, 3, 0, 3)
                };
                checks.Add((j, cb));
                listStack.Children.Add(cb);
            }
            sp.Children.Add(UiTheme.MakePaperCard(listStack, new Thickness(12, 8, 12, 8), radius: 11, bg: UiTheme.PageBg));

            // The user supplies the merged text. Never prefill a sealed draft for another recipient.
            string prefill = "";
            var mergedBox = UiTheme.MakeTextBox(prefill, multiline: true, minHeight: 120);
            mergedBox.MaxHeight = 210;
            sp.Children.Add(MakeFieldBlock("目标与合并稿（仅发送此文本给挑刺方，不附带自定义工作规则）", mergedBox));

            var foot = new Grid { Margin = new Thickness(0, 16, 0, 0) };
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var backBtn = UiTheme.MakeButton("返回工单", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            backBtn.Margin = new Thickness(0, 0, 10, 0);
            backBtn.Click += (_, _) => OpenJobDetailModal(baseJobId);
            Grid.SetColumn(backBtn, 1);
            foot.Children.Add(backBtn);

            var nextBtn = UiTheme.MakeButton("进入挑刺派单 →", ButtonTone.PrimaryDark, 13.5, new Thickness(17, 8, 17, 8));
            nextBtn.Click += (_, _) =>
            {
                var selectedJobs = checks.Where(c => c.Box.IsChecked == true).Select(c => c.Job).ToList();
                var ids = selectedJobs.Select(j => j.Id).ToList();
                if (ids.Count == 0 || string.IsNullOrWhiteSpace(mergedBox.Text))
                {
                    tip.Text = "请选中参与工单，并填写目标和核对后的合稿。";
                    return;
                }
                var authorSet = new List<string>();
                foreach (var sj in selectedJobs)
                {
                    var m = st.FindMember(sj.Member);
                    string fam = !string.IsNullOrWhiteSpace(m?.Family) ? m!.Family : sj.Model;
                    if (!string.IsNullOrWhiteSpace(fam) && !authorSet.Contains(fam, StringComparer.OrdinalIgnoreCase))
                        authorSet.Add(fam);
                }
                string combinedAuthor = authorSet.Count > 0 ? string.Join(",", authorSet) : "";
                OpenDispatchModal(
                    kind: "critic",
                    memberId: "",
                    initialPrompt: (mergedBox.Text ?? "").Trim(),
                    fromJobs: ids,
                    initialAuthor: combinedAuthor);
            };
            Grid.SetColumn(nextBtn, 2);
            foot.Children.Add(nextBtn);

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }

        private static List<string> BuildTruthfulLifecycleSteps(JobInfo job)
        {
            var steps = new List<string> { "已请求" };
            string phase = job.EffectivePhase;

            if (job.HasAcceptanceEvidence)
            {
                steps.Add("已接单");
            }
            if (phase is "执行中" or "运行中")
            {
                steps.Add("执行中");
            }
            if (job.ReceivedAt.HasValue)
            {
                steps.Add("已交回");
            }
            if (!steps.Contains(phase, StringComparer.Ordinal))
            {
                steps.Add(phase);
            }
            return steps;
        }

        private static void AddFactRow(StackPanel host, string label, string value)
        {
            var grid = new Grid { Margin = new Thickness(0, 6, 0, 6) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var k = UiTheme.MakeText(label, 12.5, FontWeights.Medium, UiTheme.Sub);
            k.Margin = new Thickness(0, 0, 16, 0);
            Grid.SetColumn(k, 0);
            grid.Children.Add(k);

            var v = UiTheme.MakeText(value, 12.5, FontWeights.Bold, UiTheme.Ink, wrap: true);
            v.TextAlignment = TextAlignment.Right;
            v.HorizontalAlignment = HorizontalAlignment.Right;
            Grid.SetColumn(v, 1);
            grid.Children.Add(v);

            host.Children.Add(grid);
            host.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.65 });
        }

        private static StackPanel MakePaperSection(string title, string content, double maxHeight)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
            var hdr = UiTheme.MakeText(title, 13.5, FontWeights.Bold, UiTheme.Ink);
            hdr.Margin = new Thickness(0, 0, 0, 5);
            sp.Children.Add(hdr);

            var tb = UiTheme.MakeTextBox(content, multiline: true, minHeight: 52);
            tb.IsReadOnly = true;
            tb.MaxHeight = maxHeight;
            tb.Background = UiTheme.PaperBoxBg;
            sp.Children.Add(tb);
            return sp;
        }

        private static StackPanel MakeFieldBlock(string label, UIElement control)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 9, 0, 0) };
            var tb = UiTheme.MakeText(label, 13, FontWeights.SemiBold, UiTheme.Ink, wrap: true);
            tb.Margin = new Thickness(0, 0, 0, 5);
            sp.Children.Add(tb);
            sp.Children.Add(control);
            return sp;
        }
    }
}
