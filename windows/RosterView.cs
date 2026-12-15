#nullable enable
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace BeaverWorkshop
{
    // ======================== 第 3 页：成员管理 (RosterView · V04 + V19) ========================

    internal sealed class RosterView : StackPanel
    {
        private static readonly int[] DayValues = { 0, 1, 3, 7 };
        private static readonly string[] DayLabels = { "长期", "1 天", "3 天", "7 天" };

        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly TextBlock _summarySubText;
        private readonly Border _emptyGuideCard;
        private readonly Border _tableCard;
        private readonly StackPanel _memberRowsPanel;
        private readonly Dictionary<string, RosterMemberRow> _memberRows = new Dictionary<string, RosterMemberRow>(StringComparer.Ordinal);
        private readonly List<string> _memberOrder = new List<string>();

        private readonly PaperSelect _leadQuickSelect;
        private readonly PaperSelect _preferQuickSelect;
        private readonly PaperSelect _daysQuickSelect;
        private readonly PaperSelect _reviewQuickSelect;
        private readonly TextBlock _roleHintText;

        private readonly StackPanel _sourcesPanel;
        private readonly TextBlock _sourcesEmptyText;
        private readonly Dictionary<string, RosterSourceRow> _sourceRows = new Dictionary<string, RosterSourceRow>(StringComparer.Ordinal);
        private readonly List<string> _sourceOrder = new List<string>();

        private string _lastRoleSelectSig = "";
        private bool _suppressQuickSelect;

        public RosterView(ManageWindow host, LegionController controller)
        {
            _host = host;
            _controller = controller;
            MaxWidth = 1010;
            HorizontalAlignment = HorizontalAlignment.Stretch;

            // 顶部标题行
            var topGrid = new Grid { Margin = new Thickness(0, 0, 0, 18) };
            topGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            topGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var headStack = new StackPanel();
            headStack.Children.Add(UiTheme.MakeText("成员与来源", 25, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            _summarySubText = UiTheme.MakeText(
                "点击成员名称可指派岗位或派单；在途、占岗或草稿使用中的成员停用前会先确认。",
                13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _summarySubText.Margin = new Thickness(0, 4, 16, 0);
            headStack.Children.Add(_summarySubText);
            Grid.SetColumn(headStack, 0);
            topGrid.Children.Add(headStack);

            var topActions = new WrapPanel { VerticalAlignment = VerticalAlignment.Top };
            var backSetupBtn = UiTheme.MakeButton("分工配置", ButtonTone.Secondary, 13, new Thickness(14, 8, 14, 8));
            backSetupBtn.Margin = new Thickness(0, 0, 8, 0);
            backSetupBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageSetup);
            topActions.Children.Add(backSetupBtn);

            var addTopBtn = UiTheme.MakeButton("＋ 添加成员", ButtonTone.PrimaryDark, 13.5, new Thickness(16, 8, 16, 8));
            addTopBtn.Click += (_, _) => _host.OpenAddMemberModal();
            topActions.Children.Add(addTopBtn);
            Grid.SetColumn(topActions, 1);
            topGrid.Children.Add(topActions);
            Children.Add(topGrid);

            // 空名单欢迎卡
            var guideStack = new StackPanel();
            guideStack.Children.Add(UiTheme.MakeText("欢迎使用河狸工坊 · 三步添加第一位成员", 18, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var steps = UiTheme.MakeText(
                "1. 点击「＋ 添加第一个成员」，可导入本机工具、手动填路径、连接 OpenAI 兼容接口（填到 /v1）或本地 Ollama。\n" +
                "2. 新增成员默认停用：请在总表中开启「启用」，并勾选允许担任的「主导 / 执行 / 评审」角色。\n" +
                "3. 到「分工配置」一键或手动启用分工，即可开始协作。",
                13, FontWeights.Normal, UiTheme.Note, wrap: true);
            steps.LineHeight = 22;
            steps.Margin = new Thickness(0, 10, 0, 16);
            guideStack.Children.Add(steps);

            var firstAddBtn = UiTheme.MakeButton("＋ 添加第一个成员", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 9, 18, 9));
            firstAddBtn.HorizontalAlignment = HorizontalAlignment.Left;
            firstAddBtn.Click += (_, _) => _host.OpenAddMemberModal();
            guideStack.Children.Add(firstAddBtn);

            _emptyGuideCard = UiTheme.MakePaperCard(guideStack, new Thickness(24, 22, 24, 22), radius: 17, bg: UiTheme.Brush(0xFF, 0xFC, 0xF4));
            _emptyGuideCard.Margin = new Thickness(0, 0, 0, 16);
            _emptyGuideCard.Visibility = Visibility.Collapsed;
            Children.Add(_emptyGuideCard);

            // 成员总表卡片
            var tableStack = new StackPanel();
            var headRow = MakeRosterGridRow(isHeader: true);
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("成员 / 来源（点击可指派或派单）", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 0, leftAlign: true));
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("主导", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 1));
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("执行", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 2));
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("评审", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 3));
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("启用", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 4));
            headRow.Children.Add(PlaceInCol(UiTheme.MakeText("移除", 12.5, FontWeights.SemiBold, UiTheme.TableHeadFg), 5));

            tableStack.Children.Add(new Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new CornerRadius(10),
                MinHeight = 38,
                Padding = new Thickness(12, 6, 8, 6),
                Child = headRow
            });

            _memberRowsPanel = new StackPanel();
            tableStack.Children.Add(_memberRowsPanel);

            var legend = UiTheme.MakeText(
                "横线「—」表示该连接类型不支持对应岗位。新增成员默认停用；点 × 仅从名单移除，不卸载本机工具。",
                12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            legend.Margin = new Thickness(4, 12, 0, 0);
            tableStack.Children.Add(legend);

            _tableCard = UiTheme.MakePaperCard(tableStack, new Thickness(20, 18, 20, 16), radius: 17);
            _tableCard.Margin = new Thickness(0, 0, 0, 16);
            Children.Add(_tableCard);

            // 快捷角色与优先期限栏（保留 0.1.3 全部角色直选与执行期限能力，全部升级为 V19 实色纸面菜单）
            var quickStack = new StackPanel();
            quickStack.Children.Add(UiTheme.MakeText("快捷岗位与优先执行期限", 17.5, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var quickWrap = new WrapPanel { Margin = new Thickness(0, 12, 0, 4) };

            _leadQuickSelect = new PaperSelect("全局主导者", 200);
            _leadQuickSelect.SelectionChanged += async (_, opt) =>
            {
                if (_suppressQuickSelect || opt == null) return;
                await _controller.ExecuteMutationAsync(
                    ct => _controller.Client.SelectRoleAsync("lead", opt.Key, 0, ct),
                    string.IsNullOrEmpty(opt.Key) ? "已暂停全局主导与新派单。" : "已请求切换全局主导为「" + opt.Text + "」。");
            };
            quickWrap.Children.Add(WrapLabeled("全局主导者", _leadQuickSelect));

            _preferQuickSelect = new PaperSelect("优先执行成员", 200);
            _preferQuickSelect.SelectionChanged += async (_, opt) =>
            {
                if (_suppressQuickSelect || opt == null) return;
                int days = GetSelectedDays();
                await _controller.ExecuteMutationAsync(
                    ct => _controller.Client.SelectRoleAsync("prefer", opt.Key, days, ct),
                    string.IsNullOrEmpty(opt.Key) ? "普通执行已设为智能分配。" : "已更新优先执行成员。");
            };
            quickWrap.Children.Add(WrapLabeled("优先执行", _preferQuickSelect));

            _daysQuickSelect = new PaperSelect("优先期限", 105);
            var dayOpts = new List<PaperOption>();
            for (int i = 0; i < DayValues.Length; i++)
            {
                dayOpts.Add(new PaperOption
                {
                    Key = DayValues[i].ToString(CultureInfo.InvariantCulture),
                    Text = DayLabels[i]
                });
            }
            _daysQuickSelect.SetOptions(dayOpts, "0", silent: true);
            _daysQuickSelect.SelectionChanged += async (_, _) =>
            {
                if (_suppressQuickSelect) return;
                await _controller.ExecuteMutationAsync(
                    ct => _controller.Client.SelectRoleAsync("prefer", _controller.State.Prefer, GetSelectedDays(), ct),
                    "已更新优先执行期限。");
            };
            quickWrap.Children.Add(WrapLabeled("优先期限", _daysQuickSelect));

            _reviewQuickSelect = new PaperSelect("默认评审人", 210);
            _reviewQuickSelect.SelectionChanged += async (_, opt) =>
            {
                if (_suppressQuickSelect || opt == null) return;
                await _controller.ExecuteMutationAsync(
                    ct => _controller.Client.SelectRoleAsync("review", opt.Key, 0, ct),
                    string.IsNullOrEmpty(opt.Key) ? "默认评审已设为智能分配。" : "已切换默认评审人。");
            };
            quickWrap.Children.Add(WrapLabeled("默认评审人", _reviewQuickSelect));

            quickStack.Children.Add(quickWrap);
            _roleHintText = UiTheme.MakeText("", 12.5, FontWeights.Normal, UiTheme.Note, wrap: true);
            _roleHintText.Margin = new Thickness(0, 4, 0, 0);
            quickStack.Children.Add(_roleHintText);

            var quickCard = UiTheme.MakePaperCard(quickStack, new Thickness(20, 16, 20, 16), radius: 17);
            quickCard.Margin = new Thickness(0, 0, 0, 16);
            Children.Add(quickCard);

            // 来源额度与并发上限区
            var srcStack = new StackPanel();
            srcStack.Children.Add(UiTheme.MakeText("已接入来源 · 额度与并发上限", 17.5, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            _sourcesEmptyText = UiTheme.MakeText("暂无已接入来源。添加成员后可在此查看共享额度并设置每路并发上限。", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _sourcesEmptyText.Margin = new Thickness(0, 10, 0, 4);
            srcStack.Children.Add(_sourcesEmptyText);

            _sourcesPanel = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
            srcStack.Children.Add(_sourcesPanel);

            var srcCard = UiTheme.MakePaperCard(srcStack, new Thickness(20, 16, 20, 14), radius: 17);
            Children.Add(srcCard);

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

        private int GetSelectedDays()
        {
            return int.TryParse(_daysQuickSelect.SelectedKey, NumberStyles.Integer, CultureInfo.InvariantCulture, out int d) ? d : 0;
        }

        private static StackPanel WrapLabeled(string label, FrameworkElement control)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 0, 14, 10) };
            var tb = UiTheme.MakeText(label, 12.5, FontWeights.SemiBold, UiTheme.Note);
            tb.Margin = new Thickness(0, 0, 0, 5);
            sp.Children.Add(tb);
            sp.Children.Add(control);
            return sp;
        }

        internal static Grid MakeRosterGridRow(bool isHeader)
        {
            var g = new Grid { MinHeight = isHeader ? 32 : 64 };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star), MinWidth = 220 });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(64) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(64) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(64) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(68) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(46) });
            return g;
        }

        internal static FrameworkElement PlaceInCol(FrameworkElement el, int col, bool leftAlign = false)
        {
            el.HorizontalAlignment = leftAlign ? HorizontalAlignment.Left : HorizontalAlignment.Center;
            el.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(el, col);
            return el;
        }

        public void Render()
        {
            var st = _controller.State;
            int enabledCount = st.Members.Count(m => m.Enabled);
            _summarySubText.Text = st.Members.Count == 0
                ? "当前尚未添加成员。可导入本机工具或连接 API / Ollama。"
                : "当前名单共 " + st.Members.Count + " 个模型，已启用 " + enabledCount + " 个。点击成员信息行可换人、指派或直接派单。";

            bool isEmpty = st.Members.Count == 0;
            _emptyGuideCard.Visibility = isEmpty ? Visibility.Visible : Visibility.Collapsed;
            _tableCard.Visibility = isEmpty ? Visibility.Collapsed : Visibility.Visible;

            ReconcileMembers(st);
            SyncQuickRoleSelects(st);
            ReconcileSources(st);
        }

        private void ReconcileMembers(LegionState st)
        {
            var incomingSet = new HashSet<string>(st.Members.Select(m => m.Id), StringComparer.Ordinal);
            for (int i = _memberOrder.Count - 1; i >= 0; i--)
            {
                string oldId = _memberOrder[i];
                if (!incomingSet.Contains(oldId))
                {
                    if (_memberRows.TryGetValue(oldId, out var oldView))
                    {
                        _memberRowsPanel.Children.Remove(oldView.Root);
                        _memberRows.Remove(oldId);
                    }
                    _memberOrder.RemoveAt(i);
                }
            }

            for (int i = 0; i < st.Members.Count; i++)
            {
                var m = st.Members[i];
                if (!_memberRows.TryGetValue(m.Id, out var rowView))
                {
                    rowView = new RosterMemberRow(_host, _controller, m.Id);
                    _memberRows[m.Id] = rowView;
                }
                rowView.Update(m, st);

                if (i >= _memberOrder.Count || !string.Equals(_memberOrder[i], m.Id, StringComparison.Ordinal))
                {
                    int existingIdx = _memberOrder.IndexOf(m.Id);
                    if (existingIdx >= 0)
                    {
                        _memberRowsPanel.Children.RemoveAt(existingIdx);
                        _memberOrder.RemoveAt(existingIdx);
                    }
                    _memberRowsPanel.Children.Insert(i, rowView.Root);
                    _memberOrder.Insert(i, m.Id);
                }
            }
        }

        private void SyncQuickRoleSelects(LegionState st)
        {
            if (_leadQuickSelect.IsDropDownOpen || _preferQuickSelect.IsDropDownOpen ||
                _daysQuickSelect.IsDropDownOpen || _reviewQuickSelect.IsDropDownOpen)
            {
                return;
            }

            var leadM = st.FindMember(st.Lead);
            var leads = st.Members.Where(m => m.Enabled && m.HasRole("lead") && m.HasCap("lead")).ToList();
            var workers = st.Members.Where(m => m.Enabled && m.HasRole("work") && m.HasCap("work")).ToList();
            var reviewers = st.Members.Where(m => m.Enabled && m.HasRole("review") && m.HasCap("review")).ToList();

            var sigSb = new StringBuilder();
            sigSb.Append(st.Lead).Append('|').Append(st.Prefer).Append('|').Append(st.Days).Append('|').Append(st.Review).Append('|');
            foreach (var m in st.Members)
            {
                sigSb.Append(m.Id).Append(':').Append(m.Name).Append(':').Append(m.Enabled).Append(':').Append(string.Join(",", m.Roles)).Append(';');
            }
            string sig = sigSb.ToString();

            if (!string.Equals(sig, _lastRoleSelectSig, StringComparison.Ordinal))
            {
                _lastRoleSelectSig = sig;
                _suppressQuickSelect = true;
                try
                {
                    var leadOpts = new List<PaperOption>
                    {
                        new PaperOption { Key = "", Text = "暂停主导（不接新单）" }
                    };
                    foreach (var m in leads)
                    {
                        leadOpts.Add(new PaperOption
                        {
                            Key = m.Id,
                            Text = m.Name,
                            Detail = "请求模型：" + m.Model + " · " + st.ResolveSourceName(m.Source)
                        });
                    }
                    _leadQuickSelect.SetOptions(leadOpts, st.Lead, silent: true);

                    var workOpts = new List<PaperOption>
                    {
                        new PaperOption { Key = "", Text = "智能分配" }
                    };
                    foreach (var m in workers)
                    {
                        workOpts.Add(new PaperOption
                        {
                            Key = m.Id,
                            Text = m.Name,
                            Detail = "请求模型：" + m.Model + " · " + st.ResolveSourceName(m.Source)
                        });
                    }
                    _preferQuickSelect.SetOptions(workOpts, st.Prefer, silent: true);
                    _daysQuickSelect.SelectByKey(st.Days.ToString(CultureInfo.InvariantCulture), silent: true);

                    var revOpts = new List<PaperOption>
                    {
                        new PaperOption { Key = "", Text = "智能分配" }
                    };
                    foreach (var r in reviewers)
                    {
                        bool sameFam = leadM != null && !string.IsNullOrWhiteSpace(r.Family) &&
                                       string.Equals(r.Family, leadM.Family, StringComparison.OrdinalIgnoreCase);
                        revOpts.Add(new PaperOption
                        {
                            Key = r.Id,
                            Text = r.Name + (sameFam ? "（与主导同家）" : ""),
                            Detail = "家族：" + (string.IsNullOrWhiteSpace(r.Family) ? "未知" : r.Family) + " · " + r.Model
                        });
                    }
                    _reviewQuickSelect.SetOptions(revOpts, st.Review, silent: true);
                }
                finally
                {
                    _suppressQuickSelect = false;
                }
            }

            if (st.Members.Count == 0)
            {
                _roleHintText.Text = "添加并启用成员后即可在此快速指定岗位。";
            }
            else if (leadM == null)
            {
                _roleHintText.Text = "当前未选择全局主导者，新派单暂停。可在上方下拉框或「分工配置」中选定主导。";
            }
            else
            {
                _roleHintText.Text = "当前主导：" + leadM.Name + "（请求模型：" + leadM.Model + "）。双盲与独立挑刺会自动排除主导及作者家族。";
            }
        }

        private void ReconcileSources(LegionState st)
        {
            _sourcesEmptyText.Visibility = st.Sources.Count == 0 ? Visibility.Visible : Visibility.Collapsed;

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
                    view = new RosterSourceRow(_controller, src.Id);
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
    }

    // ======================== 成员行（含点击指派弹窗 + V04 占岗/草稿/在途停用保护） ========================

    internal sealed class RosterMemberRow
    {
        private static readonly string[] RoleKeys = { "lead", "work", "review" };
        private static readonly string[] RoleNames = { "主导", "执行", "评审" };

        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly Button _identityBtn;
        private readonly Border _avatarBorder;
        private readonly TextBlock _avatarText;
        private readonly TextBlock _nameText;
        private readonly Border _roleTagBorder;
        private readonly TextBlock _roleTagText;
        private readonly Border _verifyBadge;
        private readonly TextBlock _verifyText;
        private readonly TextBlock _subMetaText;

        private readonly CheckBox[] _roleChecks = new CheckBox[3];
        private readonly TextBlock[] _roleDashes = new TextBlock[3];
        private readonly PillSwitch _enableSwitch;

        private MemberInfo _current = new MemberInfo();
        private bool _suppress;

        public Border Root { get; }

        public RosterMemberRow(ManageWindow host, LegionController controller, string memberId)
        {
            _host = host;
            _controller = controller;
            _current = new MemberInfo { Id = memberId };

            var grid = RosterView.MakeRosterGridRow(isHeader: false);

            var nameRow = new Grid();
            nameRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            nameRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _avatarText = UiTheme.MakeText("狸", 13.5, FontWeights.Bold);
            _avatarText.HorizontalAlignment = HorizontalAlignment.Center;
            _avatarText.VerticalAlignment = VerticalAlignment.Center;
            _avatarBorder = new Border
            {
                Width = 38,
                Height = 38,
                CornerRadius = new CornerRadius(12),
                Margin = new Thickness(0, 0, 12, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = _avatarText
            };
            Grid.SetColumn(_avatarBorder, 0);
            nameRow.Children.Add(_avatarBorder);

            var infoStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            var titleWrap = new WrapPanel { VerticalAlignment = VerticalAlignment.Center };

            _nameText = UiTheme.MakeText("", 14.5, FontWeights.Bold, UiTheme.Ink);
            titleWrap.Children.Add(_nameText);

            _roleTagText = UiTheme.MakeText("", 11, FontWeights.SemiBold, UiTheme.LeadTagFg);
            _roleTagBorder = new Border
            {
                Background = UiTheme.LeadTagBg,
                CornerRadius = new CornerRadius(6),
                Padding = new Thickness(6, 1, 6, 1),
                Margin = new Thickness(7, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Visibility = Visibility.Collapsed,
                Child = _roleTagText
            };
            titleWrap.Children.Add(_roleTagBorder);

            _verifyText = UiTheme.MakeText("未试用", 11, FontWeights.Medium, UiTheme.Sub);
            _verifyBadge = new Border
            {
                Background = UiTheme.TableHeadBg,
                CornerRadius = new CornerRadius(6),
                Padding = new Thickness(6, 1, 6, 1),
                Margin = new Thickness(6, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = _verifyText
            };
            titleWrap.Children.Add(_verifyBadge);

            infoStack.Children.Add(titleWrap);

            _subMetaText = UiTheme.MakeText("", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _subMetaText.Margin = new Thickness(0, 2, 8, 0);
            infoStack.Children.Add(_subMetaText);

            Grid.SetColumn(infoStack, 1);
            nameRow.Children.Add(infoStack);

            _identityBtn = UiTheme.MakeButton(nameRow, ButtonTone.PlainMuted, 13, new Thickness(4, 5, 8, 5), 10);
            _identityBtn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            _identityBtn.ToolTip = "点击指派岗位、派单或修改名称";
            _identityBtn.Click += (_, _) => OpenMemberActionModal();
            Grid.SetColumn(_identityBtn, 0);
            grid.Children.Add(_identityBtn);

            for (int r = 0; r < 3; r++)
            {
                int roleIdx = r;
                var cellHost = new Grid();
                var cb = new CheckBox
                {
                    Cursor = Cursors.Hand,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center
                };
                cb.Click += async (_, _) => await OnRoleCheckClickedAsync(roleIdx);
                _roleChecks[r] = cb;
                cellHost.Children.Add(cb);

                var dash = UiTheme.MakeText("—", 14, FontWeights.Normal, UiTheme.Sub);
                dash.HorizontalAlignment = HorizontalAlignment.Center;
                dash.ToolTip = "该连接类型不支持「" + RoleNames[r] + "」岗位";
                dash.Visibility = Visibility.Collapsed;
                _roleDashes[r] = dash;
                cellHost.Children.Add(dash);

                Grid.SetColumn(cellHost, r + 1);
                grid.Children.Add(cellHost);
            }

            _enableSwitch = new PillSwitch(false);
            _enableSwitch.Toggled += async nextOn => await OnEnableToggledAsync(nextOn);
            grid.Children.Add(RosterView.PlaceInCol(_enableSwitch, 4));

            var removeBtn = UiTheme.MakeButton("×", ButtonTone.DangerPlain, 18, new Thickness(8, 2, 8, 3));
            removeBtn.ToolTip = "从名单移除此成员";
            removeBtn.Click += (_, _) => OnRemoveClicked();
            grid.Children.Add(RosterView.PlaceInCol(removeBtn, 5));

            Root = new Border
            {
                BorderBrush = UiTheme.DashedLine,
                BorderThickness = new Thickness(0, 0, 0, 1),
                Padding = new Thickness(6, 7, 4, 7),
                Child = grid
            };
        }

        public void Update(MemberInfo m, LegionState st)
        {
            _suppress = true;
            try
            {
                _current = m;
                var (bg, fg, icon) = UiTheme.GetAvatarPalette(m.Family, m.Name);
                _avatarBorder.Background = bg;
                _avatarText.Foreground = fg;
                _avatarText.Text = icon;

                _nameText.Text = m.Name;
                _identityBtn.Opacity = m.Enabled ? 1.0 : 0.58;

                var activeRoles = new List<string>();
                if (m.Id == st.Lead) activeRoles.Add("主导");
                if (m.Id == st.Prefer) activeRoles.Add("执行");
                if (m.Id == st.Review) activeRoles.Add("评审");

                if (activeRoles.Count > 0)
                {
                    _roleTagText.Text = "当前" + string.Join("/", activeRoles);
                    _roleTagBorder.Visibility = Visibility.Visible;
                }
                else
                {
                    _roleTagBorder.Visibility = Visibility.Collapsed;
                }

                if (m.Verified)
                {
                    _verifyText.Text = m.StrictFamilyVerified ? "已核实回执" : "有回执";
                    _verifyText.Foreground = UiTheme.GreenFg;
                    _verifyBadge.Background = UiTheme.GreenBg;
                }
                else
                {
                    _verifyText.Text = "未试用";
                    _verifyText.Foreground = UiTheme.WarnFg;
                    _verifyBadge.Background = UiTheme.WarnBg;
                }

                string srcName = st.ResolveSourceName(m.Source);
                string famPart = string.IsNullOrWhiteSpace(m.Family) ? "" : " · 家族：" + m.Family;
                string offPart = m.Enabled ? "" : " · [已停用]";
                _subMetaText.Text = srcName + " · 请求模型：" + (string.IsNullOrWhiteSpace(m.Model) ? "未指定" : m.Model) + famPart + offPart;

                for (int r = 0; r < 3; r++)
                {
                    string key = RoleKeys[r];
                    bool supported = m.HasCap(key);
                    _roleChecks[r].Visibility = supported ? Visibility.Visible : Visibility.Collapsed;
                    _roleChecks[r].IsEnabled = supported;
                    _roleChecks[r].IsChecked = supported && m.HasRole(key);
                    _roleDashes[r].Visibility = supported ? Visibility.Collapsed : Visibility.Visible;
                }

                _enableSwitch.SetSilently(m.Enabled);
            }
            finally
            {
                _suppress = false;
            }
        }

        // V04: 点成员行能换人、指派、派单、改名
        private void OpenMemberActionModal()
        {
            var m = _current;
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText(m.Name, 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var meta = UiTheme.MakeText(
                st.ResolveSourceName(m.Source) + " · 请求模型：" + m.Model +
                (string.IsNullOrWhiteSpace(m.Family) ? "" : " · 家族：" + m.Family) +
                (m.Enabled ? " · 已启用" : " · 已停用"),
                12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            meta.Margin = new Thickness(0, 5, 0, 14);
            sp.Children.Add(meta);

            var assignWrap = new WrapPanel { Margin = new Thickness(0, 0, 0, 12) };

            if (m.HasCap("lead"))
            {
                var leadBtn = UiTheme.MakeButton("设为全局主导", ButtonTone.Secondary, 13, new Thickness(13, 8, 13, 8));
                leadBtn.Margin = new Thickness(0, 0, 8, 8);
                leadBtn.IsEnabled = m.Enabled && m.HasRole("lead") && !st.Paused;
                leadBtn.Click += async (_, _) =>
                {
                    _host.CloseModal();
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SelectRoleAsync("lead", m.Id, 0, ct),
                        "已请求以「" + m.Name + "」开启主导会话。");
                };
                assignWrap.Children.Add(leadBtn);
            }

            if (m.HasCap("work"))
            {
                var workBtn = UiTheme.MakeButton("设为优先执行", ButtonTone.Secondary, 13, new Thickness(13, 8, 13, 8));
                workBtn.Margin = new Thickness(0, 0, 8, 8);
                workBtn.IsEnabled = m.Enabled && m.HasRole("work");
                workBtn.Click += async (_, _) =>
                {
                    _host.CloseModal();
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SelectRoleAsync("prefer", m.Id, st.Days, ct),
                        "已将「" + m.Name + "」设为优先执行。");
                };
                assignWrap.Children.Add(workBtn);
            }

            if (m.HasCap("review"))
            {
                var revBtn = UiTheme.MakeButton("设为默认评审", ButtonTone.Secondary, 13, new Thickness(13, 8, 13, 8));
                revBtn.Margin = new Thickness(0, 0, 8, 8);
                revBtn.IsEnabled = m.Enabled && m.HasRole("review");
                revBtn.Click += async (_, _) =>
                {
                    _host.CloseModal();
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SelectRoleAsync("review", m.Id, 0, ct),
                        "已将「" + m.Name + "」设为默认评审。");
                };
                assignWrap.Children.Add(revBtn);
            }

            var renameBtn = UiTheme.MakeButton("修改显示名", ButtonTone.Secondary, 13, new Thickness(13, 8, 13, 8));
            renameBtn.Margin = new Thickness(0, 0, 8, 8);
            renameBtn.Click += (_, _) =>
            {
                _host.CloseModal();
                _host.OpenRenameMemberModal(m);
            };
            assignWrap.Children.Add(renameBtn);

            sp.Children.Add(assignWrap);

            if (!m.Enabled)
            {
                var tip = UiTheme.MakeNoteBanner("该成员当前已停用。请先开启启用并勾选对应岗位资格，再指派岗位或派单。");
                tip.Margin = new Thickness(0, 0, 0, 14);
                sp.Children.Add(tip);
            }

            var foot = new Grid { Margin = new Thickness(0, 6, 0, 0) };
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var closeBtn = UiTheme.MakeButton("关闭", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            closeBtn.Margin = new Thickness(0, 0, 10, 0);
            closeBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(closeBtn, 1);
            foot.Children.Add(closeBtn);

            var dispatchBtn = UiTheme.MakeButton(
                m.HasRole("work") ? "直接派执行单 →" : "请它审稿 →",
                ButtonTone.PrimaryDark,
                13.5,
                new Thickness(17, 8, 17, 8));
            dispatchBtn.IsEnabled = m.Enabled && (m.HasRole("work") || m.HasRole("review")) && st.HasActiveTeam && !st.Paused;
            dispatchBtn.Click += (_, _) =>
            {
                _host.CloseModal();
                _controller.OpenDispatchDialog(m.HasRole("work") ? "work" : "review", m.Id);
            };
            Grid.SetColumn(dispatchBtn, 2);
            foot.Children.Add(dispatchBtn);

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }

        private async Task OnRoleCheckClickedAsync(int roleIdx)
        {
            if (_suppress) return;
            bool wantChecked = _roleChecks[roleIdx].IsChecked == true;
            var st = _controller.State;

            var nextRoles = new List<string>();
            for (int i = 0; i < RoleKeys.Length; i++)
            {
                string k = RoleKeys[i];
                if (!_current.HasCap(k)) continue;
                bool keep = i == roleIdx ? wantChecked : _current.HasRole(k);
                if (keep) nextRoles.Add(k);
            }

            bool isOccupyingThisRole =
                (roleIdx == 0 && _current.Id == st.Lead) ||
                (roleIdx == 1 && _current.Id == st.Prefer) ||
                (roleIdx == 2 && _current.Id == st.Review);

            if (isOccupyingThisRole && !wantChecked)
            {
                _suppress = true;
                _roleChecks[roleIdx].IsChecked = true;
                _suppress = false;

                string idCopy = _current.Id;
                string roleTitle = RoleNames[roleIdx];
                _host.OpenConfirmModal(
                    "取消「" + _current.Name + "」的" + roleTitle + "资格？",
                    "该成员正担任当前" + roleTitle + "岗位。取消后需在分工配置中重新选择" + roleTitle + "，若取消主导将暂停新派单。",
                    "确认取消资格",
                    async () =>
                    {
                        await _controller.ExecuteMutationAsync(
                            ct => _controller.Client.EditMemberRolesAsync(idCopy, nextRoles, ct));
                        await _controller.RefreshSettingsAsync();
                    });
                return;
            }

            await _controller.ExecuteMutationAsync(
                ct => _controller.Client.EditMemberRolesAsync(_current.Id, nextRoles, ct));
            await _controller.RefreshSettingsAsync();
        }

        // V04: 占岗、草稿占用、运行中不得无提示停用
        private async Task OnEnableToggledAsync(bool nextOn)
        {
            if (_suppress) return;
            var st = _controller.State;

            if (!nextOn)
            {
                bool running = st.Jobs.Any(j => j.IsInFlight &&
                    (string.Equals(j.Member, _current.Id, StringComparison.Ordinal) ||
                     (string.IsNullOrEmpty(j.Member) && string.Equals(j.Model, _current.Model, StringComparison.Ordinal))));

                var occupiedRoles = new List<string>();
                if (_current.Id == st.Lead) occupiedRoles.Add("主导");
                if (_current.Id == st.Prefer) occupiedRoles.Add("执行");
                if (_current.Id == st.Review) occupiedRoles.Add("评审");
                bool hasDraft = _controller.CachedSettings?.Draft == true;

                if (running || occupiedRoles.Count > 0 || hasDraft)
                {
                    _enableSwitch.SetSilently(true);
                    var reasons = new List<string>();
                    if (running) reasons.Add("仍有进行中的工单在途");
                    if (occupiedRoles.Count > 0) reasons.Add("正担任当前「" + string.Join(" / ", occupiedRoles) + "」岗位");
                    if (hasDraft) reasons.Add("可能已被已保存的分工草稿引用");

                    string idCopy = _current.Id;
                    string nameCopy = _current.Name;
                    _host.OpenConfirmModal(
                        "停用成员「" + nameCopy + "」？",
                        "检测到该成员" + string.Join("，且", reasons) + "。停用后新派单将无法分派给它（若为主导将暂停新派单），建议先在分工配置中换人。确认仍要停用吗？",
                        "确认停用",
                        async () =>
                        {
                            await _controller.ExecuteMutationAsync(
                                ct => _controller.Client.EditMemberEnabledAsync(idCopy, false, ct));
                            await _controller.RefreshSettingsAsync();
                        });
                    return;
                }
            }

            await _controller.ExecuteMutationAsync(
                ct => _controller.Client.EditMemberEnabledAsync(_current.Id, nextOn, ct));
            await _controller.RefreshSettingsAsync();
        }

        private void OnRemoveClicked()
        {
            var st = _controller.State;
            string idCopy = _current.Id;
            string nameCopy = _current.Name;
            bool occupied = idCopy == st.Lead || idCopy == st.Prefer || idCopy == st.Review;
            string prefix = occupied ? "该成员正在当前分工占岗，移除后需重新配置对应岗位。\n" : "";

            _host.OpenConfirmModal(
                "移除成员「" + nameCopy + "」？",
                prefix + "仅从河狸工坊名单移除，不会卸载本机程序或改动原有外部账号。已发出的在途任务继续收尾。",
                "确认移除",
                async () =>
                {
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.RemoveMemberAsync(idCopy, ct),
                        "已移除成员「" + nameCopy + "」。");
                    await _controller.RefreshSettingsAsync();
                });
        }
    }

    // ======================== 来源额度与并发上限行 ========================

    internal sealed class RosterSourceRow
    {
        private readonly LegionController _controller;
        private readonly TextBlock _titleText;
        private readonly TextBlock _quotaText;
        private readonly TextBlock _metaText;
        private readonly StackPanel _meterHost;
        private readonly PaperSelect _limitSelect;

        private string _sourceId;
        private bool _suppress;

        public Border Root { get; }

        public RosterSourceRow(LegionController controller, string sourceId)
        {
            _controller = controller;
            _sourceId = sourceId;

            var outerStack = new StackPanel();
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var left = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            var topLine = new WrapPanel { VerticalAlignment = VerticalAlignment.Center };
            _titleText = UiTheme.MakeText("", 14, FontWeights.Bold, UiTheme.Ink);
            topLine.Children.Add(_titleText);
            _quotaText = UiTheme.MakeText("", 13, FontWeights.SemiBold, UiTheme.SageFg);
            _quotaText.Margin = new Thickness(10, 0, 0, 0);
            topLine.Children.Add(_quotaText);
            left.Children.Add(topLine);

            _metaText = UiTheme.MakeText("", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _metaText.Margin = new Thickness(0, 3, 12, 0);
            left.Children.Add(_metaText);

            _meterHost = new StackPanel { MaxWidth = 320, HorizontalAlignment = HorizontalAlignment.Left };
            left.Children.Add(_meterHost);

            Grid.SetColumn(left, 0);
            grid.Children.Add(left);

            var right = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center
            };
            var lbl = UiTheme.MakeText("并发上限", 12.5, FontWeights.Medium, UiTheme.Note);
            lbl.Margin = new Thickness(0, 0, 8, 0);
            right.Children.Add(lbl);

            _limitSelect = new PaperSelect("并发上限", 82);
            var limOpts = new List<PaperOption>();
            for (int n = 1; n <= 15; n++)
            {
                string key = n.ToString(CultureInfo.InvariantCulture);
                limOpts.Add(new PaperOption { Key = key, Text = key });
            }
            _limitSelect.SetOptions(limOpts, "3", silent: true);
            _limitSelect.SelectionChanged += async (_, opt) =>
            {
                if (_suppress || opt == null) return;
                if (int.TryParse(opt.Key, NumberStyles.Integer, CultureInfo.InvariantCulture, out int lim))
                {
                    string idCopy = _sourceId;
                    await _controller.ExecuteMutationAsync(
                        ct => _controller.Client.SetSourceLimitAsync(idCopy, lim, ct),
                        "已更新来源并发上限为 " + lim + "。");
                }
            };
            right.Children.Add(_limitSelect);

            Grid.SetColumn(right, 1);
            grid.Children.Add(right);
            outerStack.Children.Add(grid);

            Root = new Border
            {
                Background = UiTheme.PageBg,
                BorderBrush = UiTheme.Line,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(14, 10, 14, 10),
                Margin = new Thickness(0, 0, 0, 8),
                Child = outerStack
            };
        }

        public void Update(SourceInfo src)
        {
            _sourceId = src.Id;
            _titleText.Text = string.IsNullOrWhiteSpace(src.Name) ? src.Kind : src.Name;
            string q = string.IsNullOrWhiteSpace(src.Quota) ? "未知" : src.Quota;
            _quotaText.Text = "剩余额度：" + q;
            _metaText.Text = "类型：" + src.Kind + (string.IsNullOrWhiteSpace(src.Endpoint) ? "" : " · " + src.Endpoint);

            _meterHost.Children.Clear();
            if (UiTheme.TryParsePercent(q, out double pct))
            {
                var bar = UiTheme.MakeMeterBar(pct, 6);
                bar.Width = 220;
                _meterHost.Children.Add(bar);
            }

            if (_limitSelect.IsDropDownOpen) return;
            _suppress = true;
            try
            {
                _limitSelect.SelectByKey(src.Limit.ToString(CultureInfo.InvariantCulture), silent: true);
            }
            finally
            {
                _suppress = false;
            }
        }
    }
}
