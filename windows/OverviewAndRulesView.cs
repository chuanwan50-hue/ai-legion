#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace BeaverWorkshop
{
    // ======================== 第 1 页：工坊概览 (OverviewView) ========================

    internal sealed class OverviewView : Grid
    {
        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly Border _emptyHost;
        private readonly TextBlock _emptyTitleText;
        private readonly TextBlock _emptyDescText;
        private readonly Button _emptyGoSetupBtn;

        private readonly Grid _liveGrid;
        private readonly StackPanel _leftCol;
        private readonly StackPanel _rightCol;

        private readonly Border _heroCard;
        private readonly TextBlock _heroTitleText;
        private readonly TextBlock _heroBriefText;
        private readonly Button _heroActionBtn;

        private readonly Button _pendingStatBtn;
        private readonly TextBlock _pendingCountText;
        private readonly Button _attentionStatBtn;
        private readonly TextBlock _attentionCountText;

        private readonly TextBlock _policyValueText;
        private readonly TextBlock _rulesSummaryText;

        private readonly Border _draftReminderBar;
        private readonly Border _basisStrip;
        private readonly TextBlock _basisStripText;
        private readonly StackPanel _teamRowsHost;
        private readonly StackPanel _recentRowsHost;

        private bool _isCompactWidth;

        public OverviewView(ManageWindow host, LegionController controller)
        {
            _host = host;
            _controller = controller;
            MaxWidth = 1010;
            HorizontalAlignment = HorizontalAlignment.Stretch;

            // -------- 未配置空态引导 --------
            var emptyStack = new StackPanel { HorizontalAlignment = HorizontalAlignment.Center, MaxWidth = 460 };
            emptyStack.Children.Add(UiTheme.MakeCrewBanner(220));
            _emptyTitleText = UiTheme.MakeText("先组建你的团队", 24, FontWeights.Bold, UiTheme.Ink, wrap: true, displayFont: true);
            _emptyTitleText.HorizontalAlignment = HorizontalAlignment.Center;
            _emptyTitleText.Margin = new Thickness(0, 6, 0, 6);
            emptyStack.Children.Add(_emptyTitleText);

            _emptyDescText = UiTheme.MakeText("一键配置或手动选择主导、执行与评审模型，确认采用后即可派单。", 13.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _emptyDescText.TextAlignment = TextAlignment.Center;
            _emptyDescText.HorizontalAlignment = HorizontalAlignment.Center;
            _emptyDescText.Margin = new Thickness(0, 0, 0, 18);
            emptyStack.Children.Add(_emptyDescText);

            _emptyGoSetupBtn = UiTheme.MakeButton("去分工配置 →", ButtonTone.PrimaryDark, 14, new Thickness(22, 10, 22, 10), 20);
            _emptyGoSetupBtn.HorizontalAlignment = HorizontalAlignment.Center;
            _emptyGoSetupBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageSetup);
            emptyStack.Children.Add(_emptyGoSetupBtn);

            _emptyHost = UiTheme.MakePaperCard(emptyStack, new Thickness(32, 34, 32, 34), radius: 18, bg: UiTheme.Brush(0xFF, 0xFC, 0xF4));
            _emptyHost.Visibility = Visibility.Collapsed;
            Children.Add(_emptyHost);

            // -------- 已配置双栏概览 --------
            _liveGrid = new Grid();
            _liveGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(262) });
            _liveGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(16) });
            _liveGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            _liveGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            _liveGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            _leftCol = new StackPanel();
            _rightCol = new StackPanel();

            // 左 1：主状态横幅卡 (.homeHero)
            var heroStack = new StackPanel { HorizontalAlignment = HorizontalAlignment.Stretch };
            heroStack.Children.Add(UiTheme.MakeCrewBanner(205));

            _heroTitleText = UiTheme.MakeText("工坊已就位", 24, FontWeights.Bold, UiTheme.Ink, wrap: true, displayFont: true);
            _heroTitleText.TextAlignment = TextAlignment.Center;
            _heroTitleText.HorizontalAlignment = HorizontalAlignment.Center;
            heroStack.Children.Add(_heroTitleText);

            _heroBriefText = UiTheme.MakeText("", 13, FontWeights.Normal, UiTheme.Brush(0x60, 0x48, 0x26), wrap: true);
            _heroBriefText.TextAlignment = TextAlignment.Center;
            _heroBriefText.HorizontalAlignment = HorizontalAlignment.Center;
            _heroBriefText.Margin = new Thickness(0, 4, 0, 16);
            heroStack.Children.Add(_heroBriefText);

            _heroActionBtn = UiTheme.MakeButton("查看任务记录 →", ButtonTone.PrimaryDark, 14, new Thickness(16, 10, 16, 10), 22);
            _heroActionBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
            _heroActionBtn.Click += async (_, _) =>
            {
                if (_controller.State.Paused)
                    await _controller.TogglePauseAsync(false);
                else
                    _host.NavigateToPage(LegionController.PageTasks);
            };
            heroStack.Children.Add(_heroActionBtn);

            _heroCard = new Border
            {
                Background = UiTheme.GoldCardBg,
                BorderBrush = UiTheme.GoldCardBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(17),
                Padding = new Thickness(20, 14, 20, 20),
                Margin = new Thickness(0, 0, 0, 14),
                Child = heroStack
            };
            _leftCol.Children.Add(_heroCard);

            // 左 2：需要关注 (.homeStats) + 额度明细次级入口
            var statsStack = new StackPanel();
            var statsHead = new Grid { MinHeight = 44 };
            statsHead.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            statsHead.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            statsHead.Children.Add(UiTheme.MakeText("需要关注", 17.5, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var quotaLink = UiTheme.MakeButton("额度明细 ›", ButtonTone.PlainLink, 12.5, new Thickness(6, 3, 6, 3));
            quotaLink.Click += (_, _) => _host.OpenQuotaDetailsModal();
            Grid.SetColumn(quotaLink, 1);
            statsHead.Children.Add(quotaLink);
            statsStack.Children.Add(statsHead);

            var statsPair = new Grid { Margin = new Thickness(0, 4, 0, 0) };
            statsPair.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            statsPair.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(8) });
            statsPair.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _pendingCountText = UiTheme.MakeText("0", 18, FontWeights.Bold, UiTheme.Brush(0x37, 0x5F, 0x4E));
            var pendingRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Center };
            _pendingCountText.Margin = new Thickness(0, 0, 5, 0);
            pendingRow.Children.Add(_pendingCountText);
            pendingRow.Children.Add(UiTheme.MakeText("待验收", 13, FontWeights.SemiBold, UiTheme.Brush(0x37, 0x5F, 0x4E)));
            _pendingStatBtn = UiTheme.MakeButton(pendingRow, ButtonTone.SoftGreen, 13, new Thickness(8, 10, 8, 10), 11);
            _pendingStatBtn.Click += (_, _) => _controller.OpenTasksWithFilter(2);
            Grid.SetColumn(_pendingStatBtn, 0);
            statsPair.Children.Add(_pendingStatBtn);

            _attentionCountText = UiTheme.MakeText("0", 18, FontWeights.Bold, UiTheme.Brush(0x83, 0x48, 0x30));
            var attentionRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Center };
            _attentionCountText.Margin = new Thickness(0, 0, 5, 0);
            attentionRow.Children.Add(_attentionCountText);
            attentionRow.Children.Add(UiTheme.MakeText("需处理", 13, FontWeights.SemiBold, UiTheme.Brush(0x83, 0x48, 0x30)));
            _attentionStatBtn = UiTheme.MakeButton(attentionRow, ButtonTone.SoftWarn, 13, new Thickness(8, 10, 8, 10), 11);
            _attentionStatBtn.Click += (_, _) => _controller.OpenTasksWithFilter(3);
            Grid.SetColumn(_attentionStatBtn, 2);
            statsPair.Children.Add(_attentionStatBtn);

            statsStack.Children.Add(statsPair);
            var statsCard = UiTheme.MakePaperCard(statsStack, new Thickness(16, 8, 16, 15), radius: 17);
            statsCard.Margin = new Thickness(0, 0, 0, 14);
            _leftCol.Children.Add(statsCard);

            // 左 3：执行偏好入口
            var policyRow = new Grid();
            policyRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            policyRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var policyInfo = new StackPanel();
            policyInfo.Children.Add(UiTheme.MakeText("执行偏好", 14, FontWeights.SemiBold, UiTheme.Ink));
            _policyValueText = UiTheme.MakeText("按已测分工推荐", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _policyValueText.Margin = new Thickness(0, 2, 0, 0);
            policyInfo.Children.Add(_policyValueText);
            Grid.SetColumn(policyInfo, 0);
            policyRow.Children.Add(policyInfo);
            var policyArrow = UiTheme.MakeVectorIcon("go", 15, UiTheme.Sub);
            Grid.SetColumn(policyArrow, 1);
            policyRow.Children.Add(policyArrow);

            var policyCardBtn = UiTheme.MakeButton(policyRow, ButtonTone.Secondary, 13, new Thickness(16, 12, 16, 12), 15);
            policyCardBtn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            policyCardBtn.BorderBrush = UiTheme.CardBorder;
            policyCardBtn.Margin = new Thickness(0, 0, 0, 14);
            policyCardBtn.Click += (_, _) => _host.OpenSetupPolicyModal();
            _leftCol.Children.Add(policyCardBtn);

            // 左 4：工作规则入口
            var ruleRow = new Grid();
            ruleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            ruleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            ruleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            ruleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var bookIcon = UiTheme.MakeVectorIcon("book", 16, UiTheme.Ink);
            bookIcon.Margin = new Thickness(0, 0, 8, 0);
            Grid.SetColumn(bookIcon, 0);
            ruleRow.Children.Add(bookIcon);

            var ruleLbl = UiTheme.MakeText("工作规则", 14.5, FontWeights.SemiBold, UiTheme.Ink);
            Grid.SetColumn(ruleLbl, 1);
            ruleRow.Children.Add(ruleLbl);

            _rulesSummaryText = UiTheme.MakeText("7 组基础规则", 12, FontWeights.Normal, UiTheme.Sub);
            _rulesSummaryText.Margin = new Thickness(6, 0, 5, 0);
            Grid.SetColumn(_rulesSummaryText, 2);
            ruleRow.Children.Add(_rulesSummaryText);

            var ruleArrow = UiTheme.MakeVectorIcon("go", 15, UiTheme.Sub);
            Grid.SetColumn(ruleArrow, 3);
            ruleRow.Children.Add(ruleArrow);

            var ruleBtn = UiTheme.MakeButton(ruleRow, ButtonTone.Secondary, 13, new Thickness(16, 14, 16, 14), 15);
            ruleBtn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            ruleBtn.BorderBrush = UiTheme.CardBorder;
            ruleBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageRules);
            _leftCol.Children.Add(ruleBtn);

            // 右 0：草稿提示条
            var draftRow = new Grid();
            draftRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            draftRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            draftRow.Children.Add(UiTheme.MakeText("有一份未采用的分工草稿", 13, FontWeights.SemiBold, UiTheme.Ink));
            var viewDraftBtn = UiTheme.MakeButton("查看草稿 →", ButtonTone.PlainLink, 13, new Thickness(8, 3, 8, 3));
            viewDraftBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageSetup);
            Grid.SetColumn(viewDraftBtn, 1);
            draftRow.Children.Add(viewDraftBtn);

            _draftReminderBar = new Border
            {
                Background = UiTheme.TopBarBg,
                BorderBrush = UiTheme.Brush(0xC9, 0xA9, 0x71),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(13),
                Padding = new Thickness(14, 9, 12, 9),
                Margin = new Thickness(0, 0, 0, 14),
                Visibility = Visibility.Collapsed,
                Child = draftRow
            };
            _rightCol.Children.Add(_draftReminderBar);

            // 右 1：当前分工 (.homePanel)
            var teamStack = new StackPanel();
            var teamHead = new Grid { MinHeight = 56 };
            teamHead.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            teamHead.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            teamHead.Children.Add(UiTheme.MakeText("当前分工", 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var adjustTeamLink = UiTheme.MakeButton("调整分工 →", ButtonTone.PlainLink, 13, new Thickness(8, 4, 8, 4));
            adjustTeamLink.Click += (_, _) => _host.NavigateToPage(LegionController.PageSetup);
            Grid.SetColumn(adjustTeamLink, 1);
            teamHead.Children.Add(adjustTeamLink);
            teamStack.Children.Add(teamHead);

            _basisStripText = UiTheme.MakeText("", 12.5, FontWeights.Medium, UiTheme.BasisFg, wrap: true);
            _basisStrip = new Border
            {
                Background = UiTheme.BasisBg,
                CornerRadius = new CornerRadius(9),
                Padding = new Thickness(11, 5, 11, 5),
                Margin = new Thickness(0, 0, 0, 6),
                Visibility = Visibility.Collapsed,
                Child = _basisStripText
            };
            teamStack.Children.Add(_basisStrip);

            _teamRowsHost = new StackPanel();
            teamStack.Children.Add(_teamRowsHost);

            var teamCard = UiTheme.MakePaperCard(teamStack, new Thickness(22, 4, 22, 10), radius: 17);
            teamCard.Margin = new Thickness(0, 0, 0, 15);
            _rightCol.Children.Add(teamCard);

            // 右 2：最近任务 (.homePanel.recent)
            var recentStack = new StackPanel();
            var recentHead = new Grid { MinHeight = 56 };
            recentHead.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            recentHead.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            recentHead.Children.Add(UiTheme.MakeText("最近任务", 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var allTasksLink = UiTheme.MakeButton("全部记录 →", ButtonTone.PlainLink, 13, new Thickness(8, 4, 8, 4));
            allTasksLink.Click += (_, _) => _host.NavigateToPage(LegionController.PageTasks);
            Grid.SetColumn(allTasksLink, 1);
            recentHead.Children.Add(allTasksLink);
            recentStack.Children.Add(recentHead);

            _recentRowsHost = new StackPanel();
            recentStack.Children.Add(_recentRowsHost);

            var recentCard = UiTheme.MakePaperCard(recentStack, new Thickness(22, 4, 22, 12), radius: 17);
            _rightCol.Children.Add(recentCard);

            Grid.SetColumn(_leftCol, 0);
            Grid.SetRow(_leftCol, 0);
            Grid.SetColumn(_rightCol, 2);
            Grid.SetRow(_rightCol, 0);
            _liveGrid.Children.Add(_leftCol);
            _liveGrid.Children.Add(_rightCol);
            Children.Add(_liveGrid);

            SizeChanged += (_, e) => ApplyResponsiveColumns(e.NewSize.Width);
            Loaded += (_, _) =>
            {
                _controller.StateUpdated += Render;
                _controller.SettingsUpdated += Render;
                Render();
            };
            Unloaded += (_, _) =>
            {
                _controller.StateUpdated -= Render;
                _controller.SettingsUpdated -= Render;
            };
        }

        private void ApplyResponsiveColumns(double width)
        {
            bool compact = width > 0 && width < 740;
            if (compact == _isCompactWidth) return;
            _isCompactWidth = compact;

            if (compact)
            {
                _liveGrid.ColumnDefinitions[0].Width = new GridLength(1, GridUnitType.Star);
                _liveGrid.ColumnDefinitions[1].Width = new GridLength(0);
                _liveGrid.ColumnDefinitions[2].Width = new GridLength(0);
                Grid.SetColumn(_leftCol, 0);
                Grid.SetRow(_leftCol, 0);
                _leftCol.Margin = new Thickness(0, 0, 0, 15);
                Grid.SetColumn(_rightCol, 0);
                Grid.SetRow(_rightCol, 1);
            }
            else
            {
                _liveGrid.ColumnDefinitions[0].Width = new GridLength(262);
                _liveGrid.ColumnDefinitions[1].Width = new GridLength(16);
                _liveGrid.ColumnDefinitions[2].Width = new GridLength(1, GridUnitType.Star);
                Grid.SetColumn(_leftCol, 0);
                Grid.SetRow(_leftCol, 0);
                _leftCol.Margin = new Thickness(0);
                Grid.SetColumn(_rightCol, 2);
                Grid.SetRow(_rightCol, 0);
            }
        }

        public void Render()
        {
            var st = _controller.State;
            var settings = _controller.CachedSettings;
            bool hasDraft = settings?.Draft == true;

            if (!st.HasActiveTeam)
            {
                _liveGrid.Visibility = Visibility.Collapsed;
                _emptyHost.Visibility = Visibility.Visible;
                _emptyTitleText.Text = hasDraft ? "继续上次的分工" : "先组建你的团队";
                _emptyDescText.Text = hasDraft
                    ? "草稿已保存，确认验证并采用后即可开始派单。"
                    : "一键配置或手动选择模型，确认采用后即可派单。";
                _emptyGoSetupBtn.Content = hasDraft ? "查看草稿 →" : "去配置 →";
                return;
            }

            _emptyHost.Visibility = Visibility.Collapsed;
            _liveGrid.Visibility = Visibility.Visible;

            int inFlightCount = st.Jobs.Count(j => j.IsInFlight) +
                                _controller.PendingRuns.Count(p => !p.Finished);
            int enabledCount = st.Members.Count(m => m.Enabled);
            int distinctAssigned = new[] { st.Lead, st.Prefer, st.Review }
                .Where(id => !string.IsNullOrEmpty(id))
                .Distinct(StringComparer.Ordinal)
                .Count();

            if (st.Paused)
            {
                _heroCard.Background = UiTheme.Brush(0xED, 0xE3, 0xCB);
                _heroCard.BorderBrush = UiTheme.CardBorder;
                _heroTitleText.Text = "新派单已暂停";
                _heroBriefText.Text = "已发出的任务继续执行，原分工保留。";
                _heroActionBtn.Content = "恢复派单";
                UiTheme.ApplyButtonTone(_heroActionBtn, ButtonTone.PrimaryGreen, 22);
            }
            else
            {
                _heroCard.Background = UiTheme.GoldCardBg;
                _heroCard.BorderBrush = UiTheme.GoldCardBorder;
                _heroTitleText.Text = inFlightCount > 0 ? "有 " + inFlightCount + " 项正在处理" : "工坊已就位";
                _heroBriefText.Text = inFlightCount > 0
                    ? "可在最近任务或悬浮侧栏查看进度。"
                    : "已分配 " + distinctAssigned + " 个模型 · 可用 " + enabledCount + " 个";
                _heroActionBtn.Content = "查看任务记录 →";
                UiTheme.ApplyButtonTone(_heroActionBtn, ButtonTone.PrimaryDark, 22);
            }

            _pendingCountText.Text = st.PendingCount.ToString();
            _attentionCountText.Text = st.AttentionCount.ToString();
            _policyValueText.Text = UiTheme.FormatPolicyLabel(st.Policy);

            if (settings != null)
            {
                int modCount = settings.Groups.Count(g => !string.Equals(g.Text, g.DefaultText, StringComparison.Ordinal));
                _rulesSummaryText.Text = modCount > 0 ? "已修改 " + modCount + " 组" : settings.Groups.Count + " 组基础规则";
            }

            _draftReminderBar.Visibility = hasDraft ? Visibility.Visible : Visibility.Collapsed;

            if (!string.IsNullOrWhiteSpace(st.Basis))
            {
                _basisStripText.Text = st.Basis;
                _basisStrip.Visibility = Visibility.Visible;
            }
            else
            {
                _basisStrip.Visibility = Visibility.Collapsed;
            }

            // 当前分工三行
            _teamRowsHost.Children.Clear();
            for (int i = 0; i < 3; i++)
            {
                _teamRowsHost.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                _teamRowsHost.Children.Add(BuildRoleRow(i));
            }

            // 最近任务（前 3 项，包含手动拆单计划与普通工单）
            _recentRowsHost.Children.Clear();
            int rendered = 0;
            for (int i = 0; i < st.Projects.Count && rendered < 3; i++)
            {
                var proj = st.Projects[i];
                _recentRowsHost.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                _recentRowsHost.Children.Add(BuildRecentProjectRow(proj));
                rendered++;
            }
            for (int i = 0; i < st.Jobs.Count && rendered < 3; i++)
            {
                var job = st.Jobs[i];
                _recentRowsHost.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                _recentRowsHost.Children.Add(BuildRecentJobRow(job));
                rendered++;
            }
            if (rendered == 0)
            {
                _recentRowsHost.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.75 });
                var emptyRow = UiTheme.MakeText("暂无工单记录。可在主导客户端发起，或在任务记录页手动派单。", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
                emptyRow.Margin = new Thickness(4, 18, 4, 14);
                _recentRowsHost.Children.Add(emptyRow);
            }
        }

        private UIElement BuildRoleRow(int roleIndex)
        {
            var slot = _controller.GetRoleSlot(roleIndex);
            var grid = new Grid { MinHeight = 76 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(62) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var coin = UiTheme.MakeRoleMedallion(roleIndex, 48, isLive: slot.IsLive, isAttention: slot.NeedsAttention);
            coin.ToolTip = slot.RoleTitle + " · " + slot.FullModelName + " · " + slot.StatusText;
            Grid.SetColumn(coin, 0);
            grid.Children.Add(coin);

            var badge = UiTheme.MakeRoleBadge(roleIndex);
            badge.Margin = new Thickness(4, 0, 14, 0);
            Grid.SetColumn(badge, 1);
            grid.Children.Add(badge);

            var idStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            string nameWithExtra = slot.DisplayName + (slot.ExtraAcceptedCount > 0 ? " 等 " + (slot.ExtraAcceptedCount + 1) + " 个" : "");
            idStack.Children.Add(UiTheme.MakeText(nameWithExtra, 16, FontWeights.Bold, UiTheme.Ink, wrap: true));
            var sub = UiTheme.MakeText(slot.SourceSummary, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 3, 0, 0);
            idStack.Children.Add(sub);
            Grid.SetColumn(idStack, 2);
            grid.Children.Add(idStack);

            Brush dotBrush = (slot.IsLive || slot.NeedsAttention)
                ? UiTheme.Brush(0xE5, 0xA1, 0x40)
                : (_controller.State.Paused ? UiTheme.Brush(0xBF, 0x81, 0x35) : UiTheme.Brush(0x3C, 0x8D, 0x65));
            Brush statusFg = (slot.IsLive || slot.NeedsAttention)
                ? UiTheme.Brush(0x93, 0x52, 0x12)
                : (_controller.State.Paused ? UiTheme.Brush(0x76, 0x52, 0x31) : UiTheme.Brush(0x35, 0x63, 0x4D));

            var statusRow = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 10, 0)
            };
            statusRow.Children.Add(new Border
            {
                Width = 7,
                Height = 7,
                CornerRadius = new CornerRadius(3.5),
                Background = dotBrush,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 6, 0)
            });
            statusRow.Children.Add(UiTheme.MakeText(slot.StatusText, 12.5, FontWeights.SemiBold, statusFg));
            Grid.SetColumn(statusRow, 3);
            grid.Children.Add(statusRow);

            var arrow = UiTheme.MakeVectorIcon("go", 14, UiTheme.Brush(0x96, 0x7B, 0x57));
            Grid.SetColumn(arrow, 4);
            grid.Children.Add(arrow);

            var rowBtn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 8, 4, 8), 10);
            rowBtn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            int captured = roleIndex;
            rowBtn.Click += (_, _) => OpenRoleInspectModal(captured);
            return rowBtn;
        }

        private UIElement BuildRecentJobRow(JobInfo job)
        {
            var grid = new Grid { MinHeight = 66 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            string iconName = job.Kind is "review" or "blind" or "critic" ? "review" : "list";
            var kindBox = new Border
            {
                Width = 36,
                Height = 36,
                CornerRadius = new CornerRadius(10),
                Background = UiTheme.Brush(0xF3, 0xED, 0xDF),
                Margin = new Thickness(0, 0, 13, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = UiTheme.MakeVectorIcon(iconName, 17, UiTheme.Brush(0x73, 0x51, 0x34))
            };
            Grid.SetColumn(kindBox, 0);
            grid.Children.Add(kindBox);

            var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            var title = UiTheme.MakeText(job.DisplayHeadline, 14.5, FontWeights.Bold, UiTheme.Ink);
            title.TextTrimming = TextTrimming.CharacterEllipsis;
            info.Children.Add(title);

            string sub = UiTheme.FormatKindLabel(job.Kind) + " · " +
                         (!string.IsNullOrWhiteSpace(job.Name) ? job.Name : job.Model);
            if (!string.IsNullOrWhiteSpace(job.Reason))
                sub += " · " + job.Reason;
            var subTb = UiTheme.MakeText(sub, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            subTb.Margin = new Thickness(0, 2, 0, 0);
            info.Children.Add(subTb);
            Grid.SetColumn(info, 1);
            grid.Children.Add(info);

            var pill = UiTheme.MakeStatusPill(job.EffectivePhase);
            pill.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(pill, 2);
            grid.Children.Add(pill);

            var arrow = UiTheme.MakeVectorIcon("go", 14, UiTheme.Brush(0x96, 0x7B, 0x57));
            Grid.SetColumn(arrow, 3);
            grid.Children.Add(arrow);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 7, 4, 7), 10);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string jobId = job.Id;
            btn.Click += (_, _) => _controller.OpenJobInspector(jobId);
            return btn;
        }

        private UIElement BuildRecentProjectRow(ProjectInfo proj)
        {
            var grid = new Grid { MinHeight = 66 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var kindBox = new Border
            {
                Width = 36,
                Height = 36,
                CornerRadius = new CornerRadius(10),
                Background = UiTheme.Brush(0xF3, 0xED, 0xDF),
                Margin = new Thickness(0, 0, 13, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = UiTheme.MakeVectorIcon("group", 17, UiTheme.Brush(0x73, 0x51, 0x34))
            };
            Grid.SetColumn(kindBox, 0);
            grid.Children.Add(kindBox);

            var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            var title = UiTheme.MakeText(string.IsNullOrWhiteSpace(proj.Title) ? "拆单计划 #" + proj.Id : proj.Title, 14.5, FontWeights.Bold, UiTheme.Ink);
            title.TextTrimming = TextTrimming.CharacterEllipsis;
            info.Children.Add(title);

            string partStates = proj.Parts.Count > 0
                ? string.Join(" / ", proj.Parts.Select(p => string.IsNullOrWhiteSpace(p.Phase) ? "待派发" : p.Phase))
                : "拆单计划";
            var subTb = UiTheme.MakeText("并行拆单 · " + partStates, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            subTb.Margin = new Thickness(0, 2, 0, 0);
            info.Children.Add(subTb);
            Grid.SetColumn(info, 1);
            grid.Children.Add(info);

            var pill = UiTheme.MakeStatusPill(proj.EffectivePhase);
            pill.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(pill, 2);
            grid.Children.Add(pill);

            var arrow = UiTheme.MakeVectorIcon("go", 14, UiTheme.Brush(0x96, 0x7B, 0x57));
            Grid.SetColumn(arrow, 3);
            grid.Children.Add(arrow);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 7, 4, 7), 10);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string pid = proj.Id;
            btn.Click += (_, _) => _controller.OpenProjectInspector(pid);
            return btn;
        }

        private void OpenRoleInspectModal(int roleIndex)
        {
            var slot = _controller.GetRoleSlot(roleIndex);
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText(slot.RoleTitle + " · " + slot.DisplayName, 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));

            var profileRow = new Grid { Margin = new Thickness(0, 14, 0, 12) };
            profileRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            profileRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var coin = UiTheme.MakeRoleMedallion(roleIndex, 54, isLive: slot.IsLive, isAttention: slot.NeedsAttention);
            coin.Margin = new Thickness(0, 0, 14, 0);
            Grid.SetColumn(coin, 0);
            profileRow.Children.Add(coin);

            var metaStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            metaStack.Children.Add(UiTheme.MakeText("请求型号：" + slot.FullModelName, 13.5, FontWeights.SemiBold, UiTheme.Ink, wrap: true));
            var srcLine = UiTheme.MakeText(slot.SourceSummary + " · 当前状态：" + slot.StatusText, 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            srcLine.Margin = new Thickness(0, 3, 0, 0);
            metaStack.Children.Add(srcLine);
            Grid.SetColumn(metaStack, 1);
            profileRow.Children.Add(metaStack);
            sp.Children.Add(profileRow);

            if (slot.IsTemporarilySwitched && slot.BaseMember != null)
            {
                var swNote = UiTheme.MakeNoteBanner(
                    "默认" + slot.RoleTitle + "为 " + slot.BaseMember.Name + "。" + slot.SwitchReason,
                    "本单临时接手");
                swNote.Margin = new Thickness(0, 0, 0, 10);
                sp.Children.Add(swNote);
            }

            string roleResponsibility = roleIndex switch
            {
                0 => "负责判断目标、拆单、合并成果与主导验收。普通执行可交给同家独立会话。",
                1 => "只完成分配的独立工作并交回，执行会话不再向外转派。",
                _ => "独立评审会排除主导、全部作者与未知家族。双盲只看原始需求，挑刺只看目标与待审稿。"
            };
            var descText = UiTheme.MakeText(roleResponsibility, 13, FontWeights.Normal, UiTheme.Note, wrap: true);
            descText.LineHeight = 21;
            sp.Children.Add(descText);

            int acceptedCount = slot.RelatedJobs.Count(j => j.IsAccepted);
            var statLine = UiTheme.MakeText(
                "相关工单 " + slot.RelatedJobs.Count + " 条，其中已验收/核查 " + acceptedCount + " 条。",
                12.5, FontWeights.Medium, UiTheme.Sub);
            statLine.Margin = new Thickness(0, 10, 0, 18);
            sp.Children.Add(statLine);

            var foot = new Grid();
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var closeBtn = UiTheme.MakeButton("关闭", ButtonTone.PlainMuted, 13, new Thickness(12, 8, 12, 8));
            closeBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(closeBtn, 0);
            foot.Children.Add(closeBtn);

            var replaceBtn = UiTheme.MakeButton("换模型", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            replaceBtn.Margin = new Thickness(0, 0, 10, 0);
            replaceBtn.Click += (_, _) =>
            {
                _host.CloseModal();
                _controller.OpenSetupRolePicker(roleIndex);
            };
            Grid.SetColumn(replaceBtn, 2);
            foot.Children.Add(replaceBtn);

            string primaryText = st.Paused
                ? "恢复派单"
                : (roleIndex == 0 ? "查看待验收任务" : (roleIndex == 2 ? "请它审稿" : "交给它做"));
            var primaryBtn = UiTheme.MakeButton(primaryText, ButtonTone.PrimaryDark, 13.5, new Thickness(17, 8, 17, 8));
            primaryBtn.Click += async (_, _) =>
            {
                _host.CloseModal();
                if (st.Paused)
                {
                    await _controller.TogglePauseAsync(false);
                }
                else if (roleIndex == 0)
                {
                    _controller.OpenTasksWithFilter(st.PendingCount > 0 ? 2 : 0);
                }
                else
                {
                    _controller.OpenDispatchDialog(roleIndex == 2 ? "review" : "work", slot.DisplayMemberId);
                }
            };
            Grid.SetColumn(primaryBtn, 3);
            foot.Children.Add(primaryBtn);

            sp.Children.Add(foot);
            _host.ShowModal(sp);
        }
    }

    // ======================== 第 5 页：工作规则 (RulesView · V11) ========================

    internal sealed class RulesView : StackPanel
    {
        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly StackPanel _groupListPanel;
        private readonly TextBlock _editorTitleText;
        private readonly TextBox _editorTextBox;
        private readonly TextBlock _guardText;
        private readonly TextBlock _changeStatusText;
        private readonly Button _saveCurrentBtn;
        private readonly Button _saveAllBtn;
        private readonly StackPanel _featuresHost;

        private readonly Dictionary<string, string> _drafts = new Dictionary<string, string>(StringComparer.Ordinal);
        private SettingsData? _settings;
        private int _selectedIndex;
        private bool _suppressTextEvent;
        private bool _busy;

        public RulesView(ManageWindow host, LegionController controller)
        {
            _host = host;
            _controller = controller;
            MaxWidth = 1010;
            HorizontalAlignment = HorizontalAlignment.Stretch;

            // 顶部标题与全部恢复按钮
            var headGrid = new Grid { Margin = new Thickness(0, 0, 0, 18) };
            headGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            headGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var headStack = new StackPanel();
            headStack.Children.Add(UiTheme.MakeText("工作规则", 25, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var sub = UiTheme.MakeText("七组基础规则默认生效，可逐组修改、撤销、保存或恢复。双盲与独立挑刺不附带自定义工作规则。", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 4, 16, 0);
            headStack.Children.Add(sub);
            Grid.SetColumn(headStack, 0);
            headGrid.Children.Add(headStack);

            var resetAllBtn = UiTheme.MakeButton("恢复全部默认", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
            resetAllBtn.VerticalAlignment = VerticalAlignment.Top;
            resetAllBtn.Click += (_, _) => ConfirmResetAllRules();
            Grid.SetColumn(resetAllBtn, 1);
            headGrid.Children.Add(resetAllBtn);
            Children.Add(headGrid);

            // 左右分栏编辑器
            var ruleGrid = new Grid();
            ruleGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(235) });
            ruleGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(18) });
            ruleGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _groupListPanel = new StackPanel();
            var listCard = UiTheme.MakePaperCard(_groupListPanel, new Thickness(9), radius: 17);
            listCard.VerticalAlignment = VerticalAlignment.Top;
            Grid.SetColumn(listCard, 0);
            ruleGrid.Children.Add(listCard);

            var editorStack = new StackPanel();
            var editorHead = new Grid { MinHeight = 52 };
            editorHead.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            editorHead.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _editorTitleText = UiTheme.MakeText("规则内容", 19, FontWeights.Bold, UiTheme.Ink, displayFont: true);
            Grid.SetColumn(_editorTitleText, 0);
            editorHead.Children.Add(_editorTitleText);

            var restoreGroupBtn = UiTheme.MakeButton("填入本组默认值", ButtonTone.PlainLink, 12.5, new Thickness(8, 4, 8, 4));
            restoreGroupBtn.Click += (_, _) => FillCurrentDefault();
            Grid.SetColumn(restoreGroupBtn, 1);
            editorHead.Children.Add(restoreGroupBtn);
            editorStack.Children.Add(editorHead);

            _editorTextBox = UiTheme.MakeTextBox("", multiline: true, minHeight: 200);
            _editorTextBox.MaxLength = 3000;
            _editorTextBox.FontSize = 14;
            _editorTextBox.TextChanged += (_, _) => OnEditorTextChanged();
            editorStack.Children.Add(_editorTextBox);

            var guardRow = new Grid();
            guardRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            guardRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var guardIcon = UiTheme.MakeVectorIcon("info", 15, UiTheme.ProtectFg);
            guardIcon.VerticalAlignment = VerticalAlignment.Top;
            guardIcon.Margin = new Thickness(0, 2, 8, 0);
            Grid.SetColumn(guardIcon, 0);
            guardRow.Children.Add(guardIcon);
            _guardText = UiTheme.MakeText("", 12.5, FontWeights.Normal, UiTheme.ProtectFg, wrap: true);
            _guardText.LineHeight = 19;
            Grid.SetColumn(_guardText, 1);
            guardRow.Children.Add(_guardText);

            var guardBorder = new Border
            {
                Background = UiTheme.ProtectBg,
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(12, 10, 12, 10),
                Margin = new Thickness(0, 11, 0, 16),
                Child = guardRow
            };
            editorStack.Children.Add(guardBorder);

            var actionRow = new Grid();
            actionRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            actionRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _changeStatusText = UiTheme.MakeText("当前已保存", 12.5, FontWeights.Medium, UiTheme.Sub);
            Grid.SetColumn(_changeStatusText, 0);
            actionRow.Children.Add(_changeStatusText);

            var actionButtons = new WrapPanel();
            var revertBtn = UiTheme.MakeButton("撤销修改", ButtonTone.Secondary, 13, new Thickness(14, 7, 14, 7));
            revertBtn.Margin = new Thickness(0, 0, 8, 0);
            revertBtn.Click += (_, _) => RevertCurrentDraft();
            actionButtons.Children.Add(revertBtn);

            _saveCurrentBtn = UiTheme.MakeButton("保存本组", ButtonTone.PrimaryDark, 13, new Thickness(16, 7, 16, 7));
            _saveCurrentBtn.Click += async (_, _) => await SaveCurrentGroupAsync();
            actionButtons.Children.Add(_saveCurrentBtn);

            _saveAllBtn = UiTheme.MakeButton("保存全部待存组", ButtonTone.PrimaryGold, 13, new Thickness(15, 7, 15, 7));
            _saveAllBtn.Margin = new Thickness(8, 0, 0, 0);
            _saveAllBtn.Visibility = Visibility.Collapsed;
            _saveAllBtn.Click += async (_, _) => await SaveAllDirtyGroupsAsync();
            actionButtons.Children.Add(_saveAllBtn);

            Grid.SetColumn(actionButtons, 1);
            actionRow.Children.Add(actionButtons);
            editorStack.Children.Add(actionRow);

            var editorCard = UiTheme.MakePaperCard(editorStack, new Thickness(20, 6, 20, 18), radius: 17);
            Grid.SetColumn(editorCard, 2);
            ruleGrid.Children.Add(editorCard);
            Children.Add(ruleGrid);

            // 底部六项规划中的自动化功能（保持全部关闭）
            _featuresHost = new StackPanel { Margin = new Thickness(0, 8, 0, 4) };
            var featureExpander = new Expander
            {
                Header = UiTheme.MakeText("自动化功能 · 6 项规划中，全部保持关闭", 14.5, FontWeights.Bold, UiTheme.Ink),
                Content = _featuresHost,
                IsExpanded = false
            };
            var featureCard = UiTheme.MakePaperCard(featureExpander, new Thickness(18, 10, 18, 10), radius: 17);
            featureCard.Margin = new Thickness(0, 18, 0, 0);
            Children.Add(featureCard);

            Loaded += (_, _) =>
            {
                _controller.SettingsUpdated += OnSettingsUpdated;
                _settings = _controller.CachedSettings;
                RenderAll();
            };
            Unloaded += (_, _) =>
            {
                _controller.SettingsUpdated -= OnSettingsUpdated;
            };
            IsVisibleChanged += async (_, _) =>
            {
                if (IsVisible && !_busy)
                {
                    await _controller.RefreshSettingsAsync();
                }
            };
        }

        private void OnSettingsUpdated()
        {
            _settings = _controller.CachedSettings;
            RenderAll();
        }

        private string CurrentTextFor(RuleGroupInfo g)
        {
            return _drafts.TryGetValue(g.Id, out var d) ? d : g.Text;
        }

        private bool IsGroupDirty(RuleGroupInfo g)
        {
            return _drafts.TryGetValue(g.Id, out var d) && !string.Equals(d, g.Text, StringComparison.Ordinal);
        }

        private void RenderAll()
        {
            _groupListPanel.Children.Clear();
            _featuresHost.Children.Clear();

            if (_settings == null || _settings.Groups.Count == 0)
            {
                _editorTitleText.Text = "正在加载工作规则…";
                _editorTextBox.IsEnabled = false;
                return;
            }

            _editorTextBox.IsEnabled = !_busy;
            if (_selectedIndex < 0 || _selectedIndex >= _settings.Groups.Count)
            {
                _selectedIndex = 0;
            }

            for (int i = 0; i < _settings.Groups.Count; i++)
            {
                int idx = i;
                var g = _settings.Groups[i];
                bool active = i == _selectedIndex;
                bool dirty = IsGroupDirty(g);
                bool customized = !string.Equals(g.Text, g.DefaultText, StringComparison.Ordinal);

                var row = new Grid();
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                row.Children.Add(UiTheme.MakeText(g.Title, 13.5, active ? FontWeights.Bold : FontWeights.Medium, UiTheme.Ink, wrap: true));
                string tag = dirty ? "待保存" : (customized ? "已改" : "");
                if (!string.IsNullOrEmpty(tag))
                {
                    var badge = UiTheme.MakeText(tag, 11, FontWeights.SemiBold, UiTheme.Brush(0x7B, 0x4F, 0x18));
                    badge.Margin = new Thickness(6, 0, 0, 0);
                    Grid.SetColumn(badge, 1);
                    row.Children.Add(badge);
                }

                var tabBtn = UiTheme.MakeButton(
                    row,
                    active ? ButtonTone.NavTabActive : ButtonTone.NavTab,
                    13.5,
                    new Thickness(13, 10, 13, 10),
                    11);
                tabBtn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
                tabBtn.Margin = new Thickness(0, 1, 0, 2);
                tabBtn.Click += (_, _) =>
                {
                    _selectedIndex = idx;
                    RenderAll();
                };
                _groupListPanel.Children.Add(tabBtn);
            }

            var currentGroup = _settings.Groups[_selectedIndex];
            _editorTitleText.Text = currentGroup.Title;
            _guardText.Text = "程序保护 · " + currentGroup.Guard;

            string targetEditorText = CurrentTextFor(currentGroup);
            if (!string.Equals(_editorTextBox.Text, targetEditorText, StringComparison.Ordinal))
            {
                _suppressTextEvent = true;
                _editorTextBox.Text = targetEditorText;
                _suppressTextEvent = false;
            }

            UpdateDirtyFooter();

            for (int i = 0; i < _settings.Features.Count; i++)
            {
                var f = _settings.Features[i];
                var body = new StackPanel { Margin = new Thickness(8, 4, 4, 8) };
                body.Children.Add(UiTheme.MakeText("开启后：" + f.On, 12.5, FontWeights.Normal, UiTheme.Note, wrap: true));
                var off = UiTheme.MakeText("关闭时：" + f.Off, 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                off.Margin = new Thickness(0, 3, 0, 3);
                body.Children.Add(off);
                body.Children.Add(UiTheme.MakeText("限制：" + f.Limit, 12, FontWeights.Medium, UiTheme.WarnFg, wrap: true));

                _featuresHost.Children.Add(new Expander
                {
                    Header = UiTheme.MakeText(f.Title + " · 关闭", 13.5, FontWeights.SemiBold, UiTheme.Ink),
                    Content = body,
                    Margin = new Thickness(0, 2, 0, 2)
                });
            }
        }

        private void OnEditorTextChanged()
        {
            if (_suppressTextEvent || _settings == null || _selectedIndex < 0 || _selectedIndex >= _settings.Groups.Count)
                return;

            var g = _settings.Groups[_selectedIndex];
            string text = _editorTextBox.Text ?? "";
            if (string.Equals(text, g.Text, StringComparison.Ordinal))
                _drafts.Remove(g.Id);
            else
                _drafts[g.Id] = text;

            RenderAll();
        }

        private void UpdateDirtyFooter()
        {
            if (_settings == null) return;
            int dirtyCount = _settings.Groups.Count(IsGroupDirty);
            _changeStatusText.Text = dirtyCount > 0 ? dirtyCount + " 组修改待保存" : "当前已保存";
            _saveAllBtn.Visibility = dirtyCount > 1 ? Visibility.Visible : Visibility.Collapsed;
        }

        private void FillCurrentDefault()
        {
            if (_settings == null || _selectedIndex < 0 || _selectedIndex >= _settings.Groups.Count) return;
            var g = _settings.Groups[_selectedIndex];
            _editorTextBox.Text = g.DefaultText;
        }

        private void RevertCurrentDraft()
        {
            if (_settings == null || _selectedIndex < 0 || _selectedIndex >= _settings.Groups.Count) return;
            var g = _settings.Groups[_selectedIndex];
            _drafts.Remove(g.Id);
            RenderAll();
        }

        private async Task SaveCurrentGroupAsync()
        {
            if (_busy || _settings == null || _selectedIndex < 0 || _selectedIndex >= _settings.Groups.Count) return;
            var g = _settings.Groups[_selectedIndex];
            string text = CurrentTextFor(g).Trim();
            if (string.IsNullOrEmpty(text))
            {
                _controller.ReportError("规则内容不能为空，可点击右上角填入默认值。");
                return;
            }

            _busy = true;
            try
            {
                var res = await _controller.Client.SaveRuleGroupAsync(g.Id, text, _settings.Rev, _controller.ShutdownToken);
                if (!res.Ok)
                {
                    _controller.ReportError(res.Error);
                    return;
                }
                _drafts.Remove(g.Id);
                _controller.ClearError();
                _controller.SetNotice("已保存「" + g.Title + "」，后续执行与普通审稿将按新规则运行。");
                await _controller.RefreshSettingsAsync();
            }
            finally
            {
                _busy = false;
                RenderAll();
            }
        }

        private async Task SaveAllDirtyGroupsAsync()
        {
            if (_busy || _settings == null) return;
            var dirtyGroups = _settings.Groups.Where(IsGroupDirty).ToList();
            if (dirtyGroups.Count == 0) return;

            for (int i = 0; i < dirtyGroups.Count; i++)
            {
                if (string.IsNullOrWhiteSpace(CurrentTextFor(dirtyGroups[i])))
                {
                    _selectedIndex = _settings.Groups.IndexOf(dirtyGroups[i]);
                    RenderAll();
                    _controller.ReportError("「" + dirtyGroups[i].Title + "」不能为空。");
                    return;
                }
            }

            _busy = true;
            try
            {
                int rev = _settings.Rev;
                for (int i = 0; i < dirtyGroups.Count; i++)
                {
                    var g = dirtyGroups[i];
                    string text = CurrentTextFor(g).Trim();
                    var res = await _controller.Client.SaveRuleGroupAsync(g.Id, text, rev, _controller.ShutdownToken);
                    if (!res.Ok)
                    {
                        _controller.ReportError(res.Error);
                        await _controller.RefreshSettingsAsync();
                        return;
                    }
                    _drafts.Remove(g.Id);
                    await _controller.RefreshSettingsAsync();
                    if (_controller.CachedSettings != null)
                        rev = _controller.CachedSettings.Rev;
                }
                _controller.ClearError();
                _controller.SetNotice("已保存全部 " + dirtyGroups.Count + " 组规则修改。");
            }
            finally
            {
                _busy = false;
                RenderAll();
            }
        }

        private void ConfirmResetAllRules()
        {
            if (_settings == null) return;
            int rev = _settings.Rev;
            _host.OpenConfirmModal(
                "恢复全部七组基础规则？",
                "七组基础规则都将恢复为出厂默认内容，当前未保存的草稿编辑也会一并清除。",
                "确认恢复默认",
                async () =>
                {
                    var res = await _controller.Client.ResetAllRulesAsync(rev, _controller.ShutdownToken);
                    if (!res.Ok)
                    {
                        _controller.ReportError(res.Error);
                        return;
                    }
                    _drafts.Clear();
                    _controller.ClearError();
                    _controller.SetNotice("七组基础规则已全部恢复默认。");
                    await _controller.RefreshSettingsAsync();
                });
        }
    }
}
