#nullable enable
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace BeaverWorkshop
{
    // ======================== 河狸工坊 V8 主窗口（五页顶栏导航 + 纸面弹窗层） ========================

    public sealed class ManageWindow : Window
    {
        private readonly LegionController _controller;

        private readonly Button[] _navButtons = new Button[5];
        private readonly Button _pauseTopBtn;
        private readonly Border _pauseDot;
        private readonly TextBlock _pauseLabel;
        private readonly Button _refreshTopBtn;

        private readonly Border _errorBar;
        private readonly TextBlock _errorBarText;
        private readonly Border _noticeBar;
        private readonly TextBlock _noticeBarText;

        private readonly ScrollViewer _pageScroll;
        private readonly ContentControl _pageHost;

        private readonly OverviewView _overviewView;
        private readonly SetupView _setupView;
        private readonly RosterView _rosterView;
        private readonly TasksView _tasksView;
        private readonly RulesView _rulesView;

        private readonly Grid _modalOverlay;
        private readonly Border _modalCardHost;
        private Action? _onModalCloseCleanup;

        private int _currentPage;

        public ManageWindow(LegionController controller, int initialPage = LegionController.PageOverview)
        {
            _controller = controller;

            var appIcon = UiTheme.TryAppImage("AppIcon.ico");
            if (appIcon != null) Icon = appIcon;

            Title = "河狸工坊";
            Width = 970;
            Height = 710;
            MinWidth = 680;
            MinHeight = 520;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = UiTheme.PageBg;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;

            var rootOverlayGrid = new Grid();
            var mainDock = new DockPanel { LastChildFill = true };

            // 顶部导航栏
            var topBar = BuildTopNavigationBar(out _pauseTopBtn, out _pauseDot, out _pauseLabel, out _refreshTopBtn);
            DockPanel.SetDock(topBar, Dock.Top);
            mainDock.Children.Add(topBar);

            // 主内容滚动容器（顶部反馈条 + 当前页视图）
            var outerStack = new StackPanel
            {
                MaxWidth = 1010,
                Margin = new Thickness(18, 14, 18, 20)
            };

            // 错误横幅
            var errGrid = new Grid();
            errGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            errGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _errorBarText = UiTheme.MakeText("", 13, FontWeights.Medium, UiTheme.ErrFg, wrap: true);
            Grid.SetColumn(_errorBarText, 0);
            errGrid.Children.Add(_errorBarText);
            var dismissErrBtn = UiTheme.MakeButton("知道了", ButtonTone.DangerPlain, 12.5, new Thickness(8, 3, 8, 3));
            dismissErrBtn.Click += (_, _) => _controller.ClearError();
            Grid.SetColumn(dismissErrBtn, 1);
            errGrid.Children.Add(dismissErrBtn);

            _errorBar = new Border
            {
                Background = UiTheme.ErrBg,
                BorderBrush = UiTheme.ErrBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(15, 10, 13, 10),
                Margin = new Thickness(0, 0, 0, 14),
                Visibility = Visibility.Collapsed,
                Child = errGrid
            };
            outerStack.Children.Add(_errorBar);

            // 提示横幅
            var noticeGrid = new Grid();
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _noticeBarText = UiTheme.MakeText("", 13, FontWeights.Medium, UiTheme.Ink, wrap: true);
            Grid.SetColumn(_noticeBarText, 0);
            noticeGrid.Children.Add(_noticeBarText);
            var dismissNoticeBtn = UiTheme.MakeButton("关闭", ButtonTone.PlainMuted, 12, new Thickness(8, 2, 8, 2));
            dismissNoticeBtn.Click += (_, _) => _controller.SetNotice("");
            Grid.SetColumn(dismissNoticeBtn, 1);
            noticeGrid.Children.Add(dismissNoticeBtn);

            _noticeBar = new Border
            {
                Background = UiTheme.BlueSoftBg,
                BorderBrush = UiTheme.BlueSoftBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(15, 9, 13, 9),
                Margin = new Thickness(0, 0, 0, 14),
                Visibility = Visibility.Collapsed,
                Child = noticeGrid
            };
            outerStack.Children.Add(_noticeBar);

            _overviewView = new OverviewView(this, _controller);
            _setupView = new SetupView(this, _controller);
            _rosterView = new RosterView(this, _controller);
            _tasksView = new TasksView(this, _controller);
            _rulesView = new RulesView(this, _controller);

            _pageHost = new ContentControl { Focusable = false };
            outerStack.Children.Add(_pageHost);

            _pageScroll = new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                Content = outerStack
            };
            mainDock.Children.Add(_pageScroll);
            rootOverlayGrid.Children.Add(mainDock);

            // V8 奶油纸面模态弹窗覆盖层
            _modalCardHost = new Border
            {
                Width = 520,
                MaxWidth = 560,
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.MenuBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(20),
                Padding = new Thickness(24),
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(20)
            };

            var modalScroll = new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                Content = _modalCardHost
            };

            _modalOverlay = new Grid
            {
                Background = UiTheme.Backdrop,
                Visibility = Visibility.Collapsed
            };
            _modalOverlay.MouseLeftButtonDown += (_, e) =>
            {
                if (ReferenceEquals(e.OriginalSource, _modalOverlay))
                {
                    CloseModal();
                }
            };
            _modalOverlay.Children.Add(modalScroll);
            rootOverlayGrid.Children.Add(_modalOverlay);

            Content = rootOverlayGrid;

            PreviewKeyDown += (_, e) =>
            {
                if (e.Key == Key.Escape)
                {
                    if (PaperSelect.CloseActivePopupIfAny())
                    {
                        e.Handled = true;
                        return;
                    }
                    if (_modalOverlay.Visibility == Visibility.Visible)
                    {
                        e.Handled = true;
                        CloseModal();
                    }
                }
            };

            _controller.StateUpdated += SyncTopHeader;
            _controller.BannerUpdated += RenderBanners;
            Closed += (_, _) =>
            {
                CloseModal();
                _controller.StateUpdated -= SyncTopHeader;
                _controller.BannerUpdated -= RenderBanners;
            };

            NavigateToPage(initialPage);
            SyncTopHeader();
            RenderBanners();
        }

        private Border BuildTopNavigationBar(
            out Button pauseBtn,
            out Border pauseDot,
            out TextBlock pauseLabel,
            out Button refreshBtn)
        {
            var barGrid = new Grid
            {
                MaxWidth = 1040,
                MinHeight = 62,
                Margin = new Thickness(12, 4, 12, 4)
            };
            barGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            barGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            barGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            // 左侧品牌：Brand.png + 河狸工坊
            var brandStack = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center
            };
            brandStack.Children.Add(UiTheme.MakeLogoMark(36));
            var brandText = UiTheme.MakeText("河狸工坊", 18.5, FontWeights.Bold, UiTheme.Ink);
            brandText.Margin = new Thickness(9, 0, 4, 0);
            brandStack.Children.Add(brandText);

            var brandBtn = UiTheme.MakeButton(brandStack, ButtonTone.PlainMuted, 14, new Thickness(6, 4, 10, 4), 12);
            brandBtn.Margin = new Thickness(0, 0, 10, 0);
            brandBtn.ToolTip = "回到首页";
            brandBtn.Click += (_, _) =>
            {
                NavigateToPage(_controller.State.HasActiveTeam ? LegionController.PageOverview : LegionController.PageSetup);
            };
            Grid.SetColumn(brandBtn, 0);
            barGrid.Children.Add(brandBtn);

            // 中部五页胶囊标签：工坊概览 / 分工配置 / 成员管理 / 任务记录 / 工作规则
            var tabsWrap = new WrapPanel
            {
                VerticalAlignment = VerticalAlignment.Center
            };
            for (int i = 0; i < 5; i++)
            {
                int pageIdx = i;
                var tabBtn = UiTheme.MakeButton(
                    LegionController.PageTitles[i],
                    ButtonTone.NavTab,
                    13.5,
                    new Thickness(13, 8, 13, 8),
                    18);
                tabBtn.Margin = new Thickness(1, 2, 1, 2);
                tabBtn.Click += (_, _) => NavigateToPage(pageIdx);
                _navButtons[i] = tabBtn;
                tabsWrap.Children.Add(tabBtn);
            }
            Grid.SetColumn(tabsWrap, 1);
            barGrid.Children.Add(tabsWrap);

            // 右侧操作：暂停派单 · 侧栏 · 刷新 · ＋ 添加成员
            var rightWrap = new WrapPanel
            {
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Right
            };

            pauseDot = new Border
            {
                Width = 7,
                Height = 7,
                CornerRadius = new CornerRadius(3.5),
                Background = UiTheme.SageFg,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 6, 0)
            };
            pauseLabel = UiTheme.MakeText("暂停派单", 12.5, FontWeights.SemiBold, UiTheme.Ink);
            var pauseInner = new StackPanel { Orientation = Orientation.Horizontal, Children = { pauseDot, pauseLabel } };
            pauseBtn = UiTheme.MakeButton(pauseInner, ButtonTone.PlainMuted, 12.5, new Thickness(11, 6, 11, 6), 18);
            pauseBtn.Margin = new Thickness(0, 0, 6, 0);
            pauseBtn.Click += (_, _) => ConfirmTogglePause();
            rightWrap.Children.Add(pauseBtn);

            var railBtn = UiTheme.MakeButton("侧栏", ButtonTone.Secondary, 12.5, new Thickness(11, 6, 11, 6), 18);
            railBtn.Margin = new Thickness(0, 0, 6, 0);
            railBtn.ToolTip = "显示或激活桌面悬浮侧栏";
            railBtn.Click += (_, _) => _controller.ShowFloatingWindow();
            rightWrap.Children.Add(railBtn);

            var localRefreshBtn = UiTheme.MakeButton("刷新", ButtonTone.Secondary, 12.5, new Thickness(12, 6, 12, 6), 18);
            localRefreshBtn.Margin = new Thickness(0, 0, 8, 0);
            localRefreshBtn.Click += async (_, _) =>
            {
                localRefreshBtn.IsEnabled = false;
                localRefreshBtn.Content = "刷新中…";
                try
                {
                    await _controller.RefreshStateAsync(isManual: true);
                    await _controller.RefreshSettingsAsync();
                }
                finally
                {
                    localRefreshBtn.Content = "刷新";
                    localRefreshBtn.IsEnabled = true;
                }
            };
            refreshBtn = localRefreshBtn;
            rightWrap.Children.Add(refreshBtn);

            var addMemberBtn = UiTheme.MakeButton("＋ 添加成员", ButtonTone.PrimaryDark, 12.5, new Thickness(14, 7, 14, 7), 18);
            addMemberBtn.Click += (_, _) => OpenAddMemberModal();
            rightWrap.Children.Add(addMemberBtn);

            Grid.SetColumn(rightWrap, 2);
            barGrid.Children.Add(rightWrap);

            return new Border
            {
                Background = UiTheme.TopBarBg,
                BorderBrush = UiTheme.CardBorder,
                BorderThickness = new Thickness(0, 0, 0, 1),
                Child = barGrid
            };
        }

        public void NavigateToPage(int pageIndex)
        {
            CloseModal();
            _currentPage = Math.Clamp(pageIndex, 0, 4);
            Title = "河狸工坊 · " + LegionController.PageTitles[_currentPage];

            for (int i = 0; i < _navButtons.Length; i++)
            {
                UiTheme.ApplyButtonTone(_navButtons[i], i == _currentPage ? ButtonTone.NavTabActive : ButtonTone.NavTab, 18);
            }

            _pageHost.Content = _currentPage switch
            {
                LegionController.PageOverview => _overviewView,
                LegionController.PageSetup => _setupView,
                LegionController.PageRoster => _rosterView,
                LegionController.PageTasks => _tasksView,
                _ => _rulesView
            };

            _pageScroll.ScrollToTop();

            if (_currentPage == LegionController.PageOverview) _overviewView.Render();
            else if (_currentPage == LegionController.PageRoster) _rosterView.Render();
            else if (_currentPage == LegionController.PageTasks) _tasksView.Render();
        }

        public void FocusSetupRole(int roleIndex)
        {
            NavigateToPage(LegionController.PageSetup);
            _setupView.OpenRolePickerFromExternal(roleIndex);
        }

        public void OpenSetupPolicyModal()
        {
            NavigateToPage(LegionController.PageSetup);
            _setupView.OpenPolicyModal();
        }

        public void SelectTasksFilter(int filterIndex)
        {
            NavigateToPage(LegionController.PageTasks);
            _tasksView.SetFilter(filterIndex);
        }

        public void OpenDispatchModal(
            string kind = "work",
            string memberId = "",
            string initialPrompt = "",
            IReadOnlyList<string>? fromJobs = null,
            string initialAuthor = "")
        {
            NavigateToPage(LegionController.PageTasks);
            _tasksView.OpenDispatchModal(kind, memberId, initialPrompt, fromJobs, initialAuthor);
        }

        public void InspectJobById(string jobId)
        {
            NavigateToPage(LegionController.PageTasks);
            _tasksView.OpenJobDetailModal(jobId);
        }

        public void InspectProjectById(string projectId)
        {
            NavigateToPage(LegionController.PageTasks);
            _tasksView.OpenProjectDetailModal(projectId);
        }

        private void SyncTopHeader()
        {
            bool paused = _controller.State.Paused;
            _pauseTopBtn.IsEnabled = !_controller.IsPauseBusy;
            _pauseLabel.Text = paused ? "恢复派单" : "暂停派单";
            _pauseDot.Background = paused ? UiTheme.Brush(0xC2, 0x7B, 0x2D) : UiTheme.SageFg;
            UiTheme.ApplyButtonTone(_pauseTopBtn, paused ? ButtonTone.SoftGreen : ButtonTone.PlainMuted, 18);
        }

        private void RenderBanners()
        {
            if (!string.IsNullOrWhiteSpace(_controller.LastError))
            {
                _errorBarText.Text = _controller.LastError;
                _errorBar.Visibility = Visibility.Visible;
            }
            else
            {
                _errorBar.Visibility = Visibility.Collapsed;
            }

            if (!string.IsNullOrWhiteSpace(_controller.NoticeMessage))
            {
                _noticeBarText.Text = _controller.NoticeMessage;
                _noticeBar.Visibility = Visibility.Visible;
            }
            else
            {
                _noticeBar.Visibility = Visibility.Collapsed;
            }
        }

        public void ConfirmTogglePause()
        {
            bool paused = _controller.State.Paused;
            OpenConfirmModal(
                paused ? "恢复新派单？" : "暂停新派单？",
                paused
                    ? "恢复后，当前已启用的分工可以继续接收新派单。"
                    : "暂停后不再发出新任务，现有分工与已经在途的请求将继续保留。",
                paused ? "确认恢复" : "确认暂停",
                async () => { await _controller.TogglePauseAsync(!paused); });
        }

        // ======================== 模态层通用入口 ========================

        public void ShowModal(UIElement content, Action? cleanup = null)
        {
            CloseModal();
            _onModalCloseCleanup = cleanup;
            _modalCardHost.Child = content;
            _modalOverlay.Visibility = Visibility.Visible;
        }

        public void CloseModal()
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
            _modalOverlay.Visibility = Visibility.Collapsed;
        }

        public void OpenConfirmModal(string title, string message, string confirmLabel, Func<Task> onConfirm)
        {
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText(title, 20, FontWeights.Bold, UiTheme.Ink, wrap: true, displayFont: true));

            var body = UiTheme.MakeText(message, 13.5, FontWeights.Normal, UiTheme.Note, wrap: true);
            body.LineHeight = 22;
            body.Margin = new Thickness(0, 10, 0, 20);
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

            ShowModal(sp);
        }

        // ======================== 额度明细弹窗（与侧栏共用 State.Sources 缓存 · V18） ========================

        public void OpenQuotaDetailsModal()
        {
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("额度明细", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var sub = UiTheme.MakeText("按已连接来源合并显示，同一会员/连接的多个会话共用额度。仅读取本地缓存，未知不画伪造比例。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 6, 0, 14);
            sp.Children.Add(sub);

            if (st.Sources.Count == 0)
            {
                sp.Children.Add(UiTheme.MakeNoteBanner("当前尚未接入来源，添加成员后可在此查看来源额度。"));
            }
            else
            {
                var listStack = new StackPanel();
                for (int i = 0; i < st.Sources.Count; i++)
                {
                    var s = st.Sources[i];
                    string q = string.IsNullOrWhiteSpace(s.Quota) ? "未知" : s.Quota;
                    bool hasPct = UiTheme.TryParsePercent(q, out double pct);

                    var row = new Grid { Margin = new Thickness(0, 8, 0, 8) };
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

                    var orbit = UiTheme.MakeQuotaOrbit(hasPct ? pct : null, 50);
                    orbit.Margin = new Thickness(0, 0, 14, 0);
                    Grid.SetColumn(orbit, 0);
                    row.Children.Add(orbit);

                    var copy = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
                    copy.Children.Add(UiTheme.MakeText(string.IsNullOrWhiteSpace(s.Name) ? s.Kind : s.Name, 14.5, FontWeights.Bold, UiTheme.Ink, wrap: true));
                    var detail = UiTheme.MakeText("剩余额度：" + q + " · 并发上限 " + s.Limit, 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    detail.Margin = new Thickness(0, 3, 0, 0);
                    copy.Children.Add(detail);
                    Grid.SetColumn(copy, 1);
                    row.Children.Add(copy);

                    listStack.Children.Add(row);
                    if (i + 1 < st.Sources.Count)
                    {
                        listStack.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.7 });
                    }
                }
                sp.Children.Add(UiTheme.MakePaperCard(listStack, new Thickness(14, 6, 14, 6), radius: 13, bg: UiTheme.PageBg));
            }

            var actions = MakeModalFooterButtons("关闭", "查看成员与来源", out var closeBtn, out var rosterBtn);
            actions.Margin = new Thickness(0, 18, 0, 0);
            closeBtn.Click += (_, _) => CloseModal();
            rosterBtn.Click += (_, _) =>
            {
                CloseModal();
                NavigateToPage(LegionController.PageRoster);
            };
            sp.Children.Add(actions);

            ShowModal(sp);
        }

        // ======================== 修改成员名称弹窗 ========================

        internal void OpenRenameMemberModal(MemberInfo member)
        {
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("修改成员显示名", 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));

            var nameBox = UiTheme.MakeTextBox(member.Name);
            nameBox.Margin = new Thickness(0, 14, 0, 14);
            sp.Children.Add(nameBox);

            var errText = UiTheme.MakeText("", 12.5, FontWeights.SemiBold, UiTheme.ErrFg, wrap: true);
            errText.Margin = new Thickness(0, 0, 0, 10);
            errText.Visibility = Visibility.Collapsed;
            sp.Children.Add(errText);

            var actions = MakeModalFooterButtons("取消", "保存", out var cancelBtn, out var okBtn);
            cancelBtn.Click += (_, _) => CloseModal();
            okBtn.Click += async (_, _) =>
            {
                string newName = (nameBox.Text ?? "").Trim();
                if (string.IsNullOrEmpty(newName))
                {
                    errText.Text = "成员名称不能为空。";
                    errText.Visibility = Visibility.Visible;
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
                    errText.Visibility = Visibility.Visible;
                }
            };
            sp.Children.Add(actions);

            ShowModal(sp);
        }

        // ======================== 添加成员 / 连接工具弹窗（保留全部能力，菜单统一为实色纸面） ========================

        private sealed class AddKindOption
        {
            public string Kind { get; init; } = "";
            public string DisplayName { get; init; } = "";
            public ToolInfo? Tool { get; init; }
        }

        public void OpenAddMemberModal()
        {
            var st = _controller.State;
            var sp = new StackPanel();

            var topRow = new Grid();
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            topRow.Children.Add(UiTheme.MakeText("连接工具 / 添加成员", 20, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var closeTopBtn = UiTheme.MakeButton("×", ButtonTone.PlainMuted, 17, new Thickness(9, 2, 9, 4));
            Grid.SetColumn(closeTopBtn, 1);
            topRow.Children.Add(closeTopBtn);
            sp.Children.Add(topRow);

            var intro = UiTheme.MakeText(
                "支持本机客户端工具、兼容 OpenAI 接口（填到 /v1）及本地 Ollama，也可复用已接入来源添加更多型号。新增成员默认停用，密钥仅单次传给核心且关闭即擦除。",
                12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            intro.Margin = new Thickness(0, 6, 0, 14);
            sp.Children.Add(intro);

            bool hasExistingSources = st.Sources.Count > 0;
            bool reuseMode = false;

            var modeBar = new Border
            {
                Background = UiTheme.TrackBg,
                CornerRadius = new CornerRadius(11),
                Padding = new Thickness(4),
                Margin = new Thickness(0, 0, 0, 12)
            };
            var modeGrid = new Grid();
            modeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            modeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var tabNewBtn = UiTheme.MakeButton("新建连接并添加成员", ButtonTone.TrackActiveWhite, 13, new Thickness(10, 7, 10, 7), 9);
            var tabReuseBtn = UiTheme.MakeButton(
                hasExistingSources ? "复用已有来源 (" + st.Sources.Count + ")" : "复用已有来源（暂无）",
                ButtonTone.TrackItem, 13, new Thickness(10, 7, 10, 7), 9);
            tabReuseBtn.IsEnabled = hasExistingSources;

            Grid.SetColumn(tabNewBtn, 0);
            Grid.SetColumn(tabReuseBtn, 1);
            modeGrid.Children.Add(tabNewBtn);
            modeGrid.Children.Add(tabReuseBtn);
            modeBar.Child = modeGrid;
            sp.Children.Add(modeBar);

            // 新建连接区
            var newConnPanel = new StackPanel();
            var kindSelect = new PaperSelect("连接类型", 320);
            var kindOptions = new List<PaperOption>();
            ToolInfo? openaiTool = null;
            ToolInfo? ollamaTool = null;
            string? defaultKindKey = null;

            for (int i = 0; i < st.Tools.Count; i++)
            {
                var tool = st.Tools[i];
                if (string.Equals(tool.Kind, "openai", StringComparison.OrdinalIgnoreCase)) { openaiTool = tool; continue; }
                if (string.Equals(tool.Kind, "ollama", StringComparison.OrdinalIgnoreCase)) { ollamaTool = tool; continue; }
                bool found = !string.IsNullOrWhiteSpace(tool.Path);
                if (found && defaultKindKey == null) defaultKindKey = tool.Kind;
                string disp = string.IsNullOrWhiteSpace(tool.Name) ? tool.Kind : tool.Name;
                kindOptions.Add(new PaperOption
                {
                    Key = tool.Kind,
                    Text = disp + " (" + tool.Kind + ") · " + (found ? "本机已发现" : "本机未发现"),
                    Detail = found ? tool.Path : "未自动发现，可手填程序路径",
                    Payload = new AddKindOption { Kind = tool.Kind, DisplayName = disp, Tool = tool }
                });
            }

            kindOptions.Add(new PaperOption
            {
                Key = "openai",
                Text = "OpenAI 兼容接口 (openai · 地址填到 /v1)",
                Payload = new AddKindOption { Kind = "openai", DisplayName = openaiTool?.Name ?? "兼容 API", Tool = openaiTool }
            });
            kindOptions.Add(new PaperOption
            {
                Key = "ollama",
                Text = "Ollama 本地模型服务 (ollama)",
                Payload = new AddKindOption { Kind = "ollama", DisplayName = ollamaTool?.Name ?? "Ollama", Tool = ollamaTool }
            });

            kindSelect.SetOptions(kindOptions, defaultKindKey ?? (kindOptions.Count > 0 ? kindOptions[0].Key : null), silent: true);
            newConnPanel.Children.Add(MakeFieldLabel("连接类型"));
            newConnPanel.Children.Add(kindSelect);

            var toolHintBorder = new Border
            {
                Background = UiTheme.PageBg,
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(11, 8, 11, 8),
                Margin = new Thickness(0, 8, 0, 4),
                Visibility = Visibility.Collapsed
            };
            var toolHintStack = new StackPanel();
            var toolHintText = UiTheme.MakeText("", 12, FontWeights.Normal, UiTheme.Note, wrap: true);
            toolHintStack.Children.Add(toolHintText);
            var toolUrlRow = new WrapPanel { Margin = new Thickness(0, 6, 0, 0) };
            toolHintStack.Children.Add(toolUrlRow);
            toolHintBorder.Child = toolHintStack;
            newConnPanel.Children.Add(toolHintBorder);

            var endpointLabel = MakeFieldLabel("工具绝对路径或接口地址");
            newConnPanel.Children.Add(endpointLabel);
            var endpointBox = UiTheme.MakeTextBox();
            newConnPanel.Children.Add(endpointBox);

            newConnPanel.Children.Add(MakeFieldLabel("接口密钥（可选，不落盘保存，关闭即擦除）"));
            var keyPasswordBox = new PasswordBox
            {
                FontFamily = UiTheme.FontMain,
                FontSize = 13.5,
                Foreground = UiTheme.Ink,
                Background = UiTheme.InputBg,
                BorderBrush = UiTheme.InputBorder,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 7, 10, 7),
                MinHeight = 38,
                VerticalContentAlignment = VerticalAlignment.Center
            };
            newConnPanel.Children.Add(keyPasswordBox);

            // 复用已有来源区
            var reusePanel = new StackPanel { Visibility = Visibility.Collapsed };
            reusePanel.Children.Add(MakeFieldLabel("选择已接入来源"));
            var sourceSelect = new PaperSelect("已接入来源", 320);
            var srcOptions = st.Sources.Select(s => new PaperOption
            {
                Key = s.Id,
                Text = string.IsNullOrWhiteSpace(s.Name) ? s.Kind : s.Name,
                Detail = string.IsNullOrWhiteSpace(s.Endpoint) ? s.Kind : s.Endpoint,
                Payload = s
            }).ToList();
            sourceSelect.SetOptions(srcOptions, srcOptions.Count > 0 ? srcOptions[0].Key : null, silent: true);
            reusePanel.Children.Add(sourceSelect);

            sp.Children.Add(newConnPanel);
            sp.Children.Add(reusePanel);

            // 共用：请求模型（手填 TextBox + 探测后实色纸面选择器）
            sp.Children.Add(MakeFieldLabel("请求模型原名（可直接手填，也可点右侧探测后从列表选择）"));
            var modelGrid = new Grid();
            modelGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            modelGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var modelBox = UiTheme.MakeTextBox("", multiline: false, minHeight: 38);
            Grid.SetColumn(modelBox, 0);
            modelGrid.Children.Add(modelBox);

            var discoverBtn = UiTheme.MakeButton("探测模型", ButtonTone.Secondary, 13, new Thickness(14, 8, 14, 8));
            discoverBtn.Margin = new Thickness(8, 0, 0, 0);
            Grid.SetColumn(discoverBtn, 1);
            modelGrid.Children.Add(discoverBtn);
            sp.Children.Add(modelGrid);

            var discoveredSelectHost = new StackPanel { Visibility = Visibility.Collapsed, Margin = new Thickness(0, 6, 0, 0) };
            var discoveredSelect = new PaperSelect("已探测到的模型列表", 320);
            discoveredSelect.SelectionChanged += (_, opt) =>
            {
                if (opt != null && !string.IsNullOrEmpty(opt.Key))
                {
                    modelBox.Text = opt.Key;
                }
            };
            discoveredSelectHost.Children.Add(discoveredSelect);
            sp.Children.Add(discoveredSelectHost);

            var nameLimitGrid = new Grid();
            nameLimitGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            nameLimitGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var namePanel = new StackPanel();
            namePanel.Children.Add(MakeFieldLabel("成员显示昵称（留空则同模型名）"));
            var nameBox = UiTheme.MakeTextBox();
            namePanel.Children.Add(nameBox);
            Grid.SetColumn(namePanel, 0);
            nameLimitGrid.Children.Add(namePanel);

            var limitPanel = new StackPanel { Margin = new Thickness(12, 0, 0, 0), Width = 110 };
            limitPanel.Children.Add(MakeFieldLabel("并发上限"));
            var limitSelect = new PaperSelect("并发上限", 96);
            int[] limits = { 1, 2, 3, 4, 5, 8, 10, 15 };
            limitSelect.SetOptions(limits.Select(v => new PaperOption
            {
                Key = v.ToString(CultureInfo.InvariantCulture),
                Text = v.ToString(CultureInfo.InvariantCulture)
            }), "3", silent: true);
            limitPanel.Children.Add(limitSelect);
            Grid.SetColumn(limitPanel, 1);
            nameLimitGrid.Children.Add(limitPanel);
            sp.Children.Add(nameLimitGrid);

            var modalMsgText = UiTheme.MakeText("", 12.5, FontWeights.Medium, UiTheme.ErrFg, wrap: true);
            modalMsgText.Margin = new Thickness(0, 12, 0, 0);
            modalMsgText.Visibility = Visibility.Collapsed;
            sp.Children.Add(modalMsgText);

            var footer = MakeModalFooterButtons("取消", "添加成员（默认停用）", out var cancelBtn, out var submitBtn);
            footer.Margin = new Thickness(0, 18, 0, 0);
            sp.Children.Add(footer);

            void UpdateModeUi()
            {
                UiTheme.ApplyButtonTone(tabNewBtn, reuseMode ? ButtonTone.TrackItem : ButtonTone.TrackActiveWhite, 9);
                UiTheme.ApplyButtonTone(tabReuseBtn, reuseMode ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem, 9);
                newConnPanel.Visibility = reuseMode ? Visibility.Collapsed : Visibility.Visible;
                reusePanel.Visibility = reuseMode ? Visibility.Visible : Visibility.Collapsed;
                limitPanel.Visibility = reuseMode ? Visibility.Collapsed : Visibility.Visible;
                modalMsgText.Visibility = Visibility.Collapsed;
            }

            endpointBox.TextChanged += (_, _) =>
            {
                keyPasswordBox.Clear();
                discoveredSelectHost.Visibility = Visibility.Collapsed;
                modelBox.Text = "";
                nameBox.Text = "";
            };

            void AppendWebsiteButtons(ToolInfo? tool)
            {
                if (tool == null || string.IsNullOrWhiteSpace(tool.Url)) return;
                string url = tool.Url.Trim();
                var copyUrlBtn = UiTheme.MakeButton("复制官网地址", ButtonTone.Secondary, 12, new Thickness(10, 4, 10, 4));
                copyUrlBtn.Margin = new Thickness(0, 0, 8, 0);
                copyUrlBtn.Click += (_, _) =>
                {
                    if (UiTheme.TryCopyClipboard(url))
                    {
                        modalMsgText.Foreground = UiTheme.GreenFg;
                        modalMsgText.Text = "已复制官网地址：" + url;
                        modalMsgText.Visibility = Visibility.Visible;
                    }
                };
                toolUrlRow.Children.Add(copyUrlBtn);

                if (Uri.TryCreate(url, UriKind.Absolute, out var uri) &&
                    (string.Equals(uri.Scheme, "https", StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(uri.Scheme, "http", StringComparison.OrdinalIgnoreCase)))
                {
                    var openUrlBtn = UiTheme.MakeButton("打开官网", ButtonTone.PlainLink, 12, new Thickness(8, 4, 8, 4));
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
                            modalMsgText.Visibility = Visibility.Visible;
                        }
                    };
                    toolUrlRow.Children.Add(openUrlBtn);
                }
            }

            void ApplyKindDefaults()
            {
                if (kindSelect.SelectedOption?.Payload is not AddKindOption opt) return;
                toolUrlRow.Children.Clear();
                if (opt.Kind == "openai")
                {
                    endpointLabel.Text = "兼容接口地址（请填到 /v1，例如 https://api.example.com/v1）";
                    endpointBox.Text = "";
                    toolHintText.Text = "提示：兼容 OpenAI 接口请填写到 /v1 结尾，并输入对应接口密钥。";
                    AppendWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = Visibility.Visible;
                }
                else if (opt.Kind == "ollama")
                {
                    endpointLabel.Text = "Ollama 服务地址（默认 http://127.0.0.1:11434）";
                    endpointBox.Text = opt.Tool != null && opt.Tool.Path.StartsWith("http", StringComparison.OrdinalIgnoreCase)
                        ? opt.Tool.Path
                        : "http://127.0.0.1:11434";
                    toolHintText.Text = "默认连接本机 11434 端口，无密码可留空密钥，点「探测模型」即可读取本机列表。";
                    AppendWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = Visibility.Visible;
                }
                else if (opt.Tool != null)
                {
                    bool found = !string.IsNullOrWhiteSpace(opt.Tool.Path);
                    endpointLabel.Text = "工具可执行文件绝对路径";
                    endpointBox.Text = found ? opt.Tool.Path : "";
                    toolHintText.Text = found
                        ? "已自动填入本机检测到的程序位置，如需更换可手改。"
                        : "本机未自动发现「" + opt.DisplayName + "」（不会自动下载安装）。若已安装请手填绝对路径：";
                    AppendWebsiteButtons(opt.Tool);
                    toolHintBorder.Visibility = Visibility.Visible;
                }
            }

            tabNewBtn.Click += (_, _) => { reuseMode = false; UpdateModeUi(); };
            tabReuseBtn.Click += (_, _) => { reuseMode = true; UpdateModeUi(); };
            kindSelect.SelectionChanged += (_, _) => ApplyKindDefaults();
            ApplyKindDefaults();

            discoverBtn.Click += async (_, _) =>
            {
                modalMsgText.Visibility = Visibility.Collapsed;
                discoverBtn.IsEnabled = false;
                discoverBtn.Content = "探测中…";

                CoreResult<List<string>> discRes;
                try
                {
                    if (reuseMode)
                    {
                        if (string.IsNullOrEmpty(sourceSelect.SelectedKey))
                        {
                            modalMsgText.Foreground = UiTheme.ErrFg;
                            modalMsgText.Text = "请先选择要复用的来源。";
                            modalMsgText.Visibility = Visibility.Visible;
                            return;
                        }
                        discRes = await _controller.Client.DiscoverBySourceAsync(sourceSelect.SelectedKey, _controller.ShutdownToken);
                    }
                    else
                    {
                        if (kindSelect.SelectedOption?.Payload is not AddKindOption opt) return;
                        discRes = await _controller.Client.DiscoverByConnectionAsync(
                            opt.Kind,
                            (endpointBox.Text ?? "").Trim(),
                            keyPasswordBox.Password ?? "",
                            _controller.ShutdownToken);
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
                    modalMsgText.Visibility = Visibility.Visible;
                    return;
                }

                _ = _controller.RefreshStateAsync(isManual: false);

                if (discRes.Data.Count > 0)
                {
                    var modelOpts = discRes.Data.Select(m => new PaperOption { Key = m, Text = m }).ToList();
                    discoveredSelect.SetOptions(modelOpts, modelOpts[0].Key, silent: true);
                    discoveredSelectHost.Visibility = Visibility.Visible;
                    if (string.IsNullOrWhiteSpace(modelBox.Text))
                        modelBox.Text = modelOpts[0].Key;

                    modalMsgText.Foreground = UiTheme.GreenFg;
                    modalMsgText.Text = "已探测到 " + discRes.Data.Count + " 个模型，可在下方纸面菜单切换或自行修改。";
                }
                else
                {
                    discoveredSelectHost.Visibility = Visibility.Collapsed;
                    modalMsgText.Foreground = UiTheme.WarnFg;
                    modalMsgText.Text = "未返回模型名单，请直接手填请求模型原名。";
                }
                modalMsgText.Visibility = Visibility.Visible;
            };

            submitBtn.Click += async (_, _) =>
            {
                modalMsgText.Visibility = Visibility.Collapsed;
                string model = (modelBox.Text ?? "").Trim();
                string memberName = (nameBox.Text ?? "").Trim();

                if (string.IsNullOrEmpty(model))
                {
                    modalMsgText.Foreground = UiTheme.ErrFg;
                    modalMsgText.Text = "请填写或探测选择请求模型原名。";
                    modalMsgText.Visibility = Visibility.Visible;
                    return;
                }
                if (string.IsNullOrEmpty(memberName)) memberName = model;

                submitBtn.IsEnabled = false;
                cancelBtn.IsEnabled = false;

                CoreResult<bool> addRes;
                try
                {
                    if (reuseMode)
                    {
                        if (string.IsNullOrEmpty(sourceSelect.SelectedKey))
                        {
                            modalMsgText.Foreground = UiTheme.ErrFg;
                            modalMsgText.Text = "请选择已有来源。";
                            modalMsgText.Visibility = Visibility.Visible;
                            return;
                        }
                        addRes = await _controller.Client.AddExistingSourceMemberAsync(
                            sourceSelect.SelectedKey, memberName, model, _controller.ShutdownToken);
                    }
                    else
                    {
                        if (kindSelect.SelectedOption?.Payload is not AddKindOption opt) return;
                        int lim = int.TryParse(limitSelect.SelectedKey, NumberStyles.Integer, CultureInfo.InvariantCulture, out int lv) ? lv : 3;
                        addRes = await _controller.Client.AddNewConnectionMemberAsync(
                            opt.Kind,
                            memberName,
                            (endpointBox.Text ?? "").Trim(),
                            model,
                            keyPasswordBox.Password ?? "",
                            lim,
                            _controller.ShutdownToken);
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
                    modalMsgText.Visibility = Visibility.Visible;
                    return;
                }

                keyPasswordBox.Clear();
                CloseModal();
                _controller.ClearError();
                _controller.SetNotice("已添加成员「" + memberName + "」（默认停用，可在成员管理中启用，或在分工配置中直接选用）。");
                await _controller.RefreshStateAsync(isManual: true);
                await _controller.RefreshSettingsAsync();
            };

            closeTopBtn.Click += (_, _) => CloseModal();
            cancelBtn.Click += (_, _) => CloseModal();

            ShowModal(sp, cleanup: () => keyPasswordBox.Clear());
        }

        private static TextBlock MakeFieldLabel(string text)
        {
            var tb = UiTheme.MakeText(text, 12.5, FontWeights.SemiBold, UiTheme.Note, wrap: true);
            tb.Margin = new Thickness(0, 10, 0, 5);
            return tb;
        }

        private static Grid MakeModalFooterButtons(
            string cancelLabel,
            string okLabel,
            out Button cancelBtn,
            out Button okBtn)
        {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            cancelBtn = UiTheme.MakeButton(cancelLabel, ButtonTone.Secondary, 13.5, new Thickness(16, 8, 16, 8));
            cancelBtn.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(cancelBtn, 1);
            g.Children.Add(cancelBtn);

            okBtn = UiTheme.MakeButton(okLabel, ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            Grid.SetColumn(okBtn, 2);
            g.Children.Add(okBtn);
            return g;
        }
    }
}
