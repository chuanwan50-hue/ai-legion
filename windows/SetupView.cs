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
    // V8 分工配置页（B1 左右分栏 + 三岗圆标 + 内联候选抽屉 + 实色纸面手选弹窗 + 执行偏好 + 草稿与验证）
    internal sealed class SetupView : Grid
    {
        private static readonly string[] RoleKeys = { "lead", "work", "review" };
        private static readonly string[] RoleTitles = { "主导", "执行", "评审" };
        private static readonly string[] EmptyRoleHints =
        {
            "理解需求，拆单、合并与验收",
            "独立完成分配的任务并交回",
            "普通审稿、双盲对照与独立挑刺"
        };

        private readonly ManageWindow _host;
        private readonly LegionController _controller;

        private readonly Grid _b1Grid;
        private readonly StackPanel _leftAside;
        private readonly StackPanel _rightMain;

        private readonly CheckBox _onlineCheck;
        private readonly Button _autoScanBtn;
        private readonly TextBlock _policySubText;
        private readonly TextBlock _rulesCountText;

        private readonly Border _noticeBanner;
        private readonly TextBlock _noticeText;
        private readonly Border _draftBanner;

        private readonly TextBlock _boardTitleText;
        private readonly Border _statePillBorder;
        private readonly TextBlock _statePillText;
        private readonly Border _basisBar;
        private readonly TextBlock _basisText;
        private readonly StackPanel _rolesHost;
        private readonly StackPanel _footerHost;

        private SettingsData? _settings;
        private PlanData? _plan;
        private string[] _picks = { "", "", "" };
        private bool[] _locks = { false, false, false };
        private string _pendingPolicy = "tested";
        private bool _pendingRoutineOps;
        private int _expandedRole = -1;
        private bool _busy;
        private bool _needsRequote;
        private bool _isCompactWidth;
        private string _lastExternalStateSig = "";

        public SetupView(ManageWindow host, LegionController controller)
        {
            _host = host;
            _controller = controller;
            MaxWidth = 1010;
            HorizontalAlignment = HorizontalAlignment.Stretch;

            _b1Grid = new Grid();
            _b1Grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(290) });
            _b1Grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(20) });
            _b1Grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            _b1Grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            _b1Grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            _leftAside = new StackPanel();
            _rightMain = new StackPanel();

            // -------- 左栏 1：一键配置暖黄卡 --------
            var autoCardStack = new StackPanel();
            var autoTop = new StackPanel { Margin = new Thickness(18, 20, 18, 16) };
            autoTop.Children.Add(UiTheme.MakeText("一键配置", 22, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var autoDesc = UiTheme.MakeText("自动推荐三个角色的分工。先看建议，确认后才测试。", 12.5, FontWeights.Normal, UiTheme.Brush(0x62, 0x4B, 0x2A), wrap: true);
            autoDesc.Margin = new Thickness(0, 6, 0, 16);
            autoTop.Children.Add(autoDesc);

            _autoScanBtn = UiTheme.MakeButton("开始一键配置", ButtonTone.PrimaryDark, 13.5, new Thickness(17, 9, 17, 9), 20);
            _autoScanBtn.HorizontalAlignment = HorizontalAlignment.Left;
            _autoScanBtn.Click += async (_, _) => await GuardAsync(() => ScanAsync("auto", reset: false));
            autoTop.Children.Add(_autoScanBtn);
            autoCardStack.Children.Add(autoTop);

            var localStrip = new StackPanel
            {
                Background = UiTheme.BrushArgb(0xB8, 0xFF, 0xF5, 0xDD),
                Margin = new Thickness(0)
            };
            var localBorder = new Border
            {
                BorderBrush = UiTheme.BrushArgb(0x88, 0xBE, 0xA3, 0x65),
                BorderThickness = new Thickness(0, 1, 0, 0),
                Padding = new Thickness(16, 12, 16, 12),
                Child = localStrip
            };
            _onlineCheck = new CheckBox
            {
                Content = UiTheme.MakeText("同时查询在线名单", 13, FontWeights.SemiBold, UiTheme.Ink, wrap: true),
                Cursor = Cursors.Hand,
                VerticalContentAlignment = VerticalAlignment.Center
            };
            var onlineHint = UiTheme.MakeText("默认只读取本机与已有连接配置", 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            onlineHint.Margin = new Thickness(22, 3, 0, 0);
            _onlineCheck.Checked += (_, _) => onlineHint.Text = "扫描时一并查询反重力与已连接来源在线名单";
            _onlineCheck.Unchecked += (_, _) => onlineHint.Text = "默认只读取本机与已有连接配置";
            localStrip.Children.Add(_onlineCheck);
            localStrip.Children.Add(onlineHint);
            autoCardStack.Children.Add(localBorder);

            var autoBox = new Border
            {
                Background = UiTheme.Brush(0xFF, 0xE4, 0xA5),
                BorderBrush = UiTheme.Brush(0xAE, 0x8C, 0x4D),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(17),
                ClipToBounds = true,
                Margin = new Thickness(0, 0, 0, 14),
                Child = autoCardStack
            };
            _leftAside.Children.Add(autoBox);

            // -------- 左栏 2：手动配置鼠尾草绿卡 --------
            var manualGrid = new Grid();
            manualGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            manualGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            manualGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var manualCoin = UiTheme.MakeRoleMedallion(1, 44);
            manualCoin.Margin = new Thickness(0, 0, 12, 0);
            Grid.SetColumn(manualCoin, 0);
            manualGrid.Children.Add(manualCoin);

            var manualCopy = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            manualCopy.Children.Add(UiTheme.MakeText("手动配置", 19, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var manualSub = UiTheme.MakeText("自己选模型，也能单独换人", 12, FontWeights.Normal, UiTheme.Brush(0x49, 0x5B, 0x46), wrap: true);
            manualSub.Margin = new Thickness(0, 3, 0, 0);
            manualCopy.Children.Add(manualSub);
            Grid.SetColumn(manualCopy, 1);
            manualGrid.Children.Add(manualCopy);

            var manualGo = UiTheme.MakeVectorIcon("go", 16, UiTheme.Ink);
            manualGo.Margin = new Thickness(8, 0, 2, 0);
            Grid.SetColumn(manualGo, 2);
            manualGrid.Children.Add(manualGo);

            var manualBtn = new Button
            {
                Content = manualGrid,
                Padding = new Thickness(15, 16, 15, 16),
                Margin = new Thickness(0, 0, 0, 14),
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
                Cursor = Cursors.Hand
            };
            ApplyCardButtonStyle(manualBtn, UiTheme.SageCardBg, UiTheme.Brush(0xD3, 0xE3, 0xD4), UiTheme.SageCardBorder);
            manualBtn.Click += async (_, _) => await GuardAsync(OpenManualAllRolesModalAsync);
            _leftAside.Children.Add(manualBtn);

            // -------- 左栏 3：执行偏好卡片按钮 --------
            var policyGrid = new Grid();
            policyGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            policyGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var policyCopy = new StackPanel();
            policyCopy.Children.Add(UiTheme.MakeText("执行偏好", 14.5, FontWeights.SemiBold, UiTheme.Ink));
            _policySubText = UiTheme.MakeText("按已测分工推荐", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            _policySubText.Margin = new Thickness(0, 3, 0, 0);
            policyCopy.Children.Add(_policySubText);
            Grid.SetColumn(policyCopy, 0);
            policyGrid.Children.Add(policyCopy);

            var policyGo = UiTheme.MakeVectorIcon("go", 15, UiTheme.Sub);
            Grid.SetColumn(policyGo, 1);
            policyGrid.Children.Add(policyGo);

            var policyBtn = new Button
            {
                Content = policyGrid,
                Padding = new Thickness(17, 13, 17, 13),
                Margin = new Thickness(0, 0, 0, 14),
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
                Cursor = Cursors.Hand
            };
            ApplyCardButtonStyle(policyBtn, UiTheme.CardBg, UiTheme.HoverRowBg, UiTheme.CardBorder);
            policyBtn.Click += (_, _) => OpenPolicyModal();
            _leftAside.Children.Add(policyBtn);

            // -------- 左栏 4：工作规则入口按钮 --------
            var rulesGrid = new Grid();
            rulesGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            rulesGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            rulesGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            rulesGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var bookIcon = UiTheme.MakeVectorIcon("book", 17, UiTheme.Ink);
            bookIcon.Margin = new Thickness(0, 0, 9, 0);
            Grid.SetColumn(bookIcon, 0);
            rulesGrid.Children.Add(bookIcon);

            var rulesLabel = UiTheme.MakeText("工作规则", 14.5, FontWeights.SemiBold, UiTheme.Ink);
            Grid.SetColumn(rulesLabel, 1);
            rulesGrid.Children.Add(rulesLabel);

            _rulesCountText = UiTheme.MakeText("7 组基础规则", 12.5, FontWeights.Normal, UiTheme.Sub);
            _rulesCountText.Margin = new Thickness(8, 0, 6, 0);
            Grid.SetColumn(_rulesCountText, 2);
            rulesGrid.Children.Add(_rulesCountText);

            var rulesGo = UiTheme.MakeVectorIcon("go", 15, UiTheme.Sub);
            Grid.SetColumn(rulesGo, 3);
            rulesGrid.Children.Add(rulesGo);

            var rulesBtn = new Button
            {
                Content = rulesGrid,
                Padding = new Thickness(17, 14, 17, 14),
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
                Cursor = Cursors.Hand
            };
            ApplyCardButtonStyle(rulesBtn, UiTheme.CardBg, UiTheme.HoverRowBg, UiTheme.CardBorder);
            rulesBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageRules);
            _leftAside.Children.Add(rulesBtn);

            // -------- 右栏：提示条 + 草稿条 + 分工主面板 --------
            _noticeText = UiTheme.MakeText("", 13, FontWeights.Medium, UiTheme.WarnFg, wrap: true);
            _noticeBanner = new Border
            {
                Background = UiTheme.WarnBg,
                BorderBrush = UiTheme.WarnBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(14, 10, 14, 10),
                Margin = new Thickness(0, 0, 0, 12),
                Visibility = Visibility.Collapsed,
                Child = _noticeText
            };
            _rightMain.Children.Add(_noticeBanner);

            var draftGrid = new Grid();
            draftGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            draftGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            draftGrid.Children.Add(UiTheme.MakeText("有一份待采用的分工草稿", 13.5, FontWeights.SemiBold, UiTheme.Ink));
            var resumeBtn = UiTheme.MakeButton("继续配置 →", ButtonTone.PlainLink, 13, new Thickness(8, 4, 8, 4));
            resumeBtn.Click += async (_, _) => await GuardAsync(() => ScanAsync("draft", reset: false));
            Grid.SetColumn(resumeBtn, 1);
            draftGrid.Children.Add(resumeBtn);

            _draftBanner = new Border
            {
                Background = UiTheme.TopBarBg,
                BorderBrush = UiTheme.Brush(0xC9, 0xA9, 0x71),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(13),
                Padding = new Thickness(14, 9, 12, 9),
                Margin = new Thickness(0, 0, 0, 14),
                Visibility = Visibility.Collapsed,
                Child = draftGrid
            };
            _rightMain.Children.Add(_draftBanner);

            // 主分工板
            var boardStack = new StackPanel();
            var boardHead = new Grid { MinHeight = 64 };
            boardHead.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            boardHead.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _boardTitleText = UiTheme.MakeText("角色分工", 22, FontWeights.Bold, UiTheme.Ink, displayFont: true);
            Grid.SetColumn(_boardTitleText, 0);
            boardHead.Children.Add(_boardTitleText);

            _statePillText = UiTheme.MakeText("待配置", 12.5, FontWeights.SemiBold, UiTheme.Brush(0x95, 0x59, 0x18));
            _statePillBorder = new Border
            {
                Background = UiTheme.Brush(0xF8, 0xED, 0xD4),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(11, 4, 11, 4),
                VerticalAlignment = VerticalAlignment.Center,
                Child = _statePillText
            };
            Grid.SetColumn(_statePillBorder, 1);
            boardHead.Children.Add(_statePillBorder);

            boardStack.Children.Add(boardHead);
            boardStack.Children.Add(new Border { Height = 1, Background = UiTheme.Line });

            // 推荐依据绿底条 (.basis)
            var basisGrid = new Grid();
            basisGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            basisGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _basisText = UiTheme.MakeText("", 13, FontWeights.SemiBold, UiTheme.BasisFg, wrap: true);
            Grid.SetColumn(_basisText, 0);
            basisGrid.Children.Add(_basisText);

            var explainBtn = UiTheme.MakeButton("查看依据 ›", ButtonTone.PlainLink, 12.5, new Thickness(8, 3, 8, 3));
            explainBtn.Foreground = UiTheme.BasisFg;
            explainBtn.Click += (_, _) => OpenBasisExplainModal();
            Grid.SetColumn(explainBtn, 1);
            basisGrid.Children.Add(explainBtn);

            _basisBar = new Border
            {
                Background = UiTheme.BasisBg,
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(12, 6, 10, 6),
                Margin = new Thickness(0, 12, 0, 4),
                Visibility = Visibility.Collapsed,
                Child = basisGrid
            };
            boardStack.Children.Add(_basisBar);

            _rolesHost = new StackPanel();
            boardStack.Children.Add(_rolesHost);

            boardStack.Children.Add(new Border { Height = 1, Background = UiTheme.Line, Margin = new Thickness(0, 4, 0, 0) });

            _footerHost = new StackPanel { Margin = new Thickness(0, 14, 0, 4) };
            boardStack.Children.Add(_footerHost);

            var boardCard = UiTheme.MakePaperCard(boardStack, new Thickness(22, 4, 22, 16), radius: 17);
            _rightMain.Children.Add(boardCard);

            Grid.SetColumn(_leftAside, 0);
            Grid.SetRow(_leftAside, 0);
            Grid.SetColumn(_rightMain, 2);
            Grid.SetRow(_rightMain, 0);
            _b1Grid.Children.Add(_leftAside);
            _b1Grid.Children.Add(_rightMain);
            Children.Add(_b1Grid);

            SizeChanged += (_, e) => ApplyResponsiveColumns(e.NewSize.Width);

            Loaded += (_, _) =>
            {
                _controller.StateUpdated += OnExternalStateChanged;
                _controller.SettingsUpdated += OnExternalSettingsChanged;
                _controller.PauseMutated += OnPauseMutated;
                _pendingPolicy = CoreClient.NormalizePolicy(_controller.State.Policy);
                _settings = _controller.CachedSettings;
                RenderBoard();
            };

            Unloaded += (_, _) =>
            {
                _controller.StateUpdated -= OnExternalStateChanged;
                _controller.SettingsUpdated -= OnExternalSettingsChanged;
                _controller.PauseMutated -= OnPauseMutated;
            };

            IsVisibleChanged += async (_, _) =>
            {
                if (IsVisible && !_busy)
                {
                    await GuardAsync(ReloadSettingsAsync);
                }
            };
        }

        private void ApplyResponsiveColumns(double width)
        {
            bool compact = width > 0 && width < 740;
            if (compact == _isCompactWidth) return;
            _isCompactWidth = compact;

            if (compact)
            {
                _b1Grid.ColumnDefinitions[0].Width = new GridLength(1, GridUnitType.Star);
                _b1Grid.ColumnDefinitions[1].Width = new GridLength(0);
                _b1Grid.ColumnDefinitions[2].Width = new GridLength(0);
                Grid.SetColumn(_leftAside, 0);
                Grid.SetRow(_leftAside, 0);
                _leftAside.Margin = new Thickness(0, 0, 0, 14);
                Grid.SetColumn(_rightMain, 0);
                Grid.SetRow(_rightMain, 1);
            }
            else
            {
                _b1Grid.ColumnDefinitions[0].Width = new GridLength(290);
                _b1Grid.ColumnDefinitions[1].Width = new GridLength(20);
                _b1Grid.ColumnDefinitions[2].Width = new GridLength(1, GridUnitType.Star);
                Grid.SetColumn(_leftAside, 0);
                Grid.SetRow(_leftAside, 0);
                _leftAside.Margin = new Thickness(0);
                Grid.SetColumn(_rightMain, 2);
                Grid.SetRow(_rightMain, 0);
            }
        }

        private static void ApplyCardButtonStyle(Button btn, Brush bg, Brush hoverBg, Brush border)
        {
            btn.Background = bg;
            btn.BorderBrush = border;
            btn.BorderThickness = new Thickness(1);
            btn.Foreground = UiTheme.Ink;

            var tpl = new ControlTemplate(typeof(Button));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "Bd";
            bd.SetBinding(Border.BackgroundProperty, new BindingHelper("Background").Provide());
            bd.SetBinding(Border.BorderBrushProperty, new BindingHelper("BorderBrush").Provide());
            bd.SetBinding(Border.BorderThicknessProperty, new BindingHelper("BorderThickness").Provide());
            bd.SetBinding(Border.PaddingProperty, new BindingHelper("Padding").Provide());
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(16));

            var cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Stretch);
            cp.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BackgroundProperty, hoverBg, "Bd"));
            tpl.Triggers.Add(hover);

            var disabled = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.5));
            tpl.Triggers.Add(disabled);

            btn.Template = tpl;
        }

        private readonly struct BindingHelper
        {
            private readonly string _path;
            public BindingHelper(string path) => _path = path;
            public System.Windows.Data.Binding Provide() =>
                new System.Windows.Data.Binding(_path) { RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent };
        }

        public async void OpenRolePickerFromExternal(int roleIndex)
        {
            int idx = Math.Clamp(roleIndex, 0, 2);
            await GuardAsync(async () =>
            {
                if (_plan == null)
                {
                    await ScanAsync("manual", reset: false);
                }
                if (_plan != null)
                {
                    _expandedRole = idx;
                    RenderBoard();
                }
            });
        }

        private void OnExternalStateChanged()
        {
            var st = _controller.State;
            string sig = st.Paused + "|" + st.Lead + "|" + st.Prefer + "|" + st.Review + "|" + st.Policy + "|" + st.Basis + "|" + st.Members.Count;
            if (string.Equals(sig, _lastExternalStateSig, StringComparison.Ordinal)) return;
            _lastExternalStateSig = sig;

            if (_plan == null)
            {
                _pendingPolicy = CoreClient.NormalizePolicy(st.Policy);
            }
            RenderBoard();
        }

        private void OnExternalSettingsChanged()
        {
            _settings = _controller.CachedSettings;
            RenderBoard();
        }

        private async void OnPauseMutated()
        {
            if (!_busy)
            {
                await GuardAsync(ReloadSettingsAsync);
            }
        }

        private async Task GuardAsync(Func<Task> body)
        {
            if (_busy) return;
            _busy = true;
            _leftAside.IsEnabled = false;
            _rolesHost.IsEnabled = false;
            _footerHost.IsEnabled = false;
            try
            {
                await body();
            }
            catch (Exception ex)
            {
                SetLocalNotice(ex.Message);
            }
            finally
            {
                _leftAside.IsEnabled = true;
                _rolesHost.IsEnabled = true;
                _footerHost.IsEnabled = true;
                _busy = false;
                RenderBoard();
            }
        }

        private void SetLocalNotice(string msg)
        {
            _noticeText.Text = msg ?? "";
            _noticeBanner.Visibility = string.IsNullOrWhiteSpace(msg) ? Visibility.Collapsed : Visibility.Visible;
        }

        private static T Unwrap<T>(CoreResult<T> result)
        {
            if (!result.Ok || result.Data is null)
                throw new InvalidOperationException(result.Error);
            return result.Data;
        }

        private async Task ReloadSettingsAsync()
        {
            await _controller.RefreshSettingsAsync();
            var current = _controller.CachedSettings;
            if (current != null)
            {
                if (_settings != null && _settings.Rev != current.Rev)
                {
                    _plan = null;
                    _expandedRole = -1;
                    _needsRequote = false;
                }
                _settings = current;
                if (!string.IsNullOrWhiteSpace(current.Notice))
                {
                    SetLocalNotice(current.Notice);
                }
            }
            if (_plan == null)
            {
                _pendingPolicy = CoreClient.NormalizePolicy(_controller.State.Policy);
            }
            RenderBoard();
        }

        private async Task ScanAsync(string mode, bool reset)
        {
            SetLocalNotice("正在读取模型名单与角色资格，不发送模型任务…");
            string policyToUse = _plan != null
                ? _pendingPolicy
                : CoreClient.NormalizePolicy(string.IsNullOrWhiteSpace(_pendingPolicy) ? _controller.State.Policy : _pendingPolicy);

            var created = Unwrap(await _controller.Client.CreatePlanAsync(
                mode,
                _onlineCheck.IsChecked == true,
                reset,
                policyToUse,
                _controller.ShutdownToken));

            ApplyLoadedPlan(created);
            SetLocalNotice("");
            RenderBoard();
        }

        private void ApplyLoadedPlan(PlanData loaded)
        {
            _plan = loaded;
            _pendingRoutineOps = loaded.RoutineOps;
            _picks = loaded.Pick.ToArray();
            _locks = loaded.Locked.ToArray();
            if (!string.IsNullOrWhiteSpace(loaded.Policy))
            {
                _pendingPolicy = CoreClient.NormalizePolicy(loaded.Policy);
            }
            _expandedRole = -1;
            _needsRequote = false;
        }

        private async Task RequoteCurrentPicksAsync()
        {
            if (_plan == null) return;
            if (_picks.Any(string.IsNullOrWhiteSpace))
            {
                _needsRequote = true;
                RenderBoard();
                return;
            }

            SetLocalNotice("正在按所选角色重新核算分工建议…");
            var quoted = Unwrap(await _controller.Client.QuotePlanAsync(
                _plan.Token,
                _picks,
                _locks,
                _pendingPolicy,
                _pendingRoutineOps,
                _controller.ShutdownToken));
            ApplyLoadedPlan(quoted);
            SetLocalNotice("");
            RenderBoard();
        }

        private async Task CommitPlanAsync(bool apply)
        {
            if (_plan == null) return;
            var currentPlan = _plan;
            SetLocalNotice(apply
                ? "正在对需验证的目标发送受限短测试，请勿重复提交…"
                : "正在保存分工草稿（不发送测试，原分工不变）…");

            var commitRes = apply
                ? await _controller.Client.ApplyPlanAsync(currentPlan.Token, _controller.ShutdownToken)
                : await _controller.Client.SavePlanAsync(currentPlan.Token, _controller.ShutdownToken);

            await _controller.RefreshStateAsync(isManual: false);
            await _controller.RefreshSettingsAsync();
            _settings = _controller.CachedSettings;

            if (!commitRes.Ok || commitRes.Data == null)
            {
                // V01: 验证失败时旧配置保留，当前建议允许重新扫描或调整
                _needsRequote = true;
                SetLocalNotice(commitRes.Error);
                RenderBoard();
                return;
            }

            string msg = commitRes.Data;
            _plan = null;
            _expandedRole = -1;
            _needsRequote = false;
            SetLocalNotice("");
            _controller.SetNotice(msg);
            RenderBoard();

            // V01: 验证采用成功后进入工坊概览
            if (apply && _controller.State.HasActiveTeam)
            {
                _host.NavigateToPage(LegionController.PageOverview);
            }
        }

        private void RenderBoard()
        {
            var st = _controller.State;
            string effectivePolicy = _plan != null ? _pendingPolicy : CoreClient.NormalizePolicy(st.Policy);
            _policySubText.Text = UiTheme.FormatPolicyLabel(effectivePolicy);

            if (_settings != null)
            {
                int modifiedRules = _settings.Groups.Count(g => !string.Equals(g.Text, g.DefaultText, StringComparison.Ordinal));
                _rulesCountText.Text = modifiedRules > 0 ? "已修改 " + modifiedRules + " 组" : _settings.Groups.Count + " 组基础规则";
            }

            _autoScanBtn.Content = (st.HasActiveTeam || _plan != null) ? "重新扫描推荐" : "开始一键配置";
            _draftBanner.Visibility = (_settings?.Draft == true && _plan == null) ? Visibility.Visible : Visibility.Collapsed;

            // 状态胶囊与主标题
            if (_plan != null)
            {
                bool anyManual = _locks.Any(x => x);
                _boardTitleText.Text = anyManual ? "自己安排分工" : "建议这样分工";
                SetStatePill("待确认", isGreen: false);
            }
            else if (st.HasActiveTeam)
            {
                _boardTitleText.Text = "当前分工";
                if (st.Paused) SetStatePill("已暂停", isGreen: false);
                else SetStatePill("已启用", isGreen: true);
            }
            else if (_settings?.Draft == true)
            {
                _boardTitleText.Text = "三个角色怎么配？";
                SetStatePill("已存草稿", isGreen: false);
            }
            else
            {
                _boardTitleText.Text = "三个角色怎么配？";
                SetStatePill("待配置", isGreen: false);
            }

            // 推荐依据绿条
            string basisLabel = _plan != null
                ? (!string.IsNullOrWhiteSpace(_plan.Basis)
                    ? _plan.Basis
                    : (_locks.Any(x => x) ? "手动指定分工 · 重扫保留" : "按角色资格与可用来源推荐"))
                : (!string.IsNullOrWhiteSpace(st.Basis)
                    ? st.Basis
                    : (st.HasActiveTeam ? UiTheme.FormatPolicyLabel(st.Policy) + " · 分工已就绪" : ""));

            if (!string.IsNullOrWhiteSpace(basisLabel) && (_plan != null || st.HasActiveTeam))
            {
                _basisText.Text = basisLabel;
                _basisBar.Visibility = Visibility.Visible;
            }
            else
            {
                _basisBar.Visibility = Visibility.Collapsed;
            }

            // 三岗列表
            _rolesHost.Children.Clear();
            for (int i = 0; i < 3; i++)
            {
                if (i > 0)
                {
                    _rolesHost.Children.Add(new Border
                    {
                        Height = 1,
                        Background = UiTheme.DashedLine,
                        Opacity = 0.75
                    });
                }
                _rolesHost.Children.Add(BuildRoleBlock(i));
            }

            // 底部动作区
            BuildFooter();
        }

        private void SetStatePill(string text, bool isGreen)
        {
            _statePillText.Text = text;
            _statePillText.Foreground = isGreen ? UiTheme.Brush(0x22, 0x67, 0x51) : UiTheme.Brush(0x95, 0x59, 0x18);
            _statePillBorder.Background = isGreen ? UiTheme.Brush(0xE3, 0xF0, 0xE6) : UiTheme.Brush(0xF8, 0xED, 0xD4);
        }

        private UIElement BuildRoleBlock(int roleIndex)
        {
            var wrap = new StackPanel();
            var st = _controller.State;

            string modelTitle;
            string detailLine;
            bool isLocked = false;
            bool hasSelection;

            if (_plan != null)
            {
                isLocked = roleIndex < _locks.Length && _locks[roleIndex];
                string pickId = roleIndex < _picks.Length ? _picks[roleIndex] : "";
                var pickedItem = _plan.Items.FirstOrDefault(m => string.Equals(m.Id, pickId, StringComparison.Ordinal));
                hasSelection = pickedItem != null;
                modelTitle = pickedItem != null ? pickedItem.Name : "请手选模型";
                string itemMeta = pickedItem != null
                    ? (pickedItem.Platform + " · " + pickedItem.Source + " · " + pickedItem.Status)
                    : "当前无自动匹配项，请展开选择或添加成员";
                string roleReason = roleIndex < _plan.Reasons.Length ? _plan.Reasons[roleIndex] : "";
                detailLine = string.IsNullOrWhiteSpace(roleReason) ? itemMeta : itemMeta + " · " + roleReason;
            }
            else
            {
                string memberId = roleIndex == 0 ? st.Lead : roleIndex == 1 ? st.Prefer : st.Review;
                var member = st.FindMember(memberId);
                hasSelection = member != null;
                modelTitle = member != null ? member.Name : EmptyRoleHints[roleIndex];
                if (member != null)
                {
                    string src = st.ResolveSourceName(member.Source) + " · " + member.Model;
                    string reason = roleIndex < st.Reasons.Length ? st.Reasons[roleIndex] : "";
                    detailLine = string.IsNullOrWhiteSpace(reason) ? src : src + " · " + reason;
                }
                else
                {
                    detailLine = "尚未指定模型";
                }
            }

            var rowGrid = new Grid { MinHeight = 88, Margin = new Thickness(0, 6, 0, 6) };
            rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(64) });
            rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var coin = UiTheme.MakeRoleMedallion(roleIndex, 49);
            Grid.SetColumn(coin, 0);
            rowGrid.Children.Add(coin);

            var badge = UiTheme.MakeRoleBadge(roleIndex, isLocked ? " · 手动" : null);
            badge.Margin = new Thickness(4, 0, 14, 0);
            Grid.SetColumn(badge, 1);
            rowGrid.Children.Add(badge);

            var copyStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            copyStack.Children.Add(UiTheme.MakeText(
                modelTitle,
                hasSelection ? 16.5 : 15,
                hasSelection ? FontWeights.Bold : FontWeights.SemiBold,
                hasSelection ? UiTheme.Ink : UiTheme.Sub,
                wrap: true));
            var subText = UiTheme.MakeText(detailLine, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            subText.Margin = new Thickness(0, 3, 0, 0);
            copyStack.Children.Add(subText);
            Grid.SetColumn(copyStack, 2);
            rowGrid.Children.Add(copyStack);

            bool isExpanded = _plan != null && _expandedRole == roleIndex;
            string triggerLabel = isExpanded ? "收起 ▲" : (hasSelection ? "换模型 ▼" : "选择模型 ▼");
            var triggerBtn = UiTheme.MakeButton(
                triggerLabel,
                isExpanded ? ButtonTone.PrimaryGold : ButtonTone.Secondary,
                12.5,
                new Thickness(13, 6, 13, 6),
                18);
            triggerBtn.VerticalAlignment = VerticalAlignment.Center;
            int capturedRole = roleIndex;
            triggerBtn.Click += async (_, _) =>
            {
                if (_plan == null)
                {
                    await GuardAsync(async () =>
                    {
                        await ScanAsync("manual", reset: false);
                        if (_plan != null)
                        {
                            _expandedRole = capturedRole;
                            RenderBoard();
                        }
                    });
                }
                else
                {
                    _expandedRole = _expandedRole == capturedRole ? -1 : capturedRole;
                    RenderBoard();
                }
            };
            Grid.SetColumn(triggerBtn, 3);
            rowGrid.Children.Add(triggerBtn);

            wrap.Children.Add(rowGrid);

            if (isExpanded && _plan != null)
            {
                wrap.Children.Add(BuildInlineChoiceDrawer(roleIndex, _plan));
            }

            return wrap;
        }

        private UIElement BuildInlineChoiceDrawer(int roleIndex, PlanData plan)
        {
            var stack = new StackPanel();
            var head = new Grid { Margin = new Thickness(2, 0, 2, 8) };
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            head.Children.Add(UiTheme.MakeText("为" + RoleTitles[roleIndex] + "选择模型", 13.5, FontWeights.Bold, UiTheme.Ink));
            var addLink = UiTheme.MakeButton("＋ 添加成员", ButtonTone.PlainLink, 12.5, new Thickness(8, 2, 8, 2));
            addLink.Click += (_, _) => _host.OpenAddMemberModal();
            Grid.SetColumn(addLink, 1);
            head.Children.Add(addLink);
            stack.Children.Add(head);

            string roleKey = RoleKeys[roleIndex];
            var options = plan.Items.Where(m => m.Selectable && m.Roles.Contains(roleKey)).ToList();

            if (options.Count == 0)
            {
                stack.Children.Add(UiTheme.MakeText("当前没有符合「" + RoleTitles[roleIndex] + "」资格的可选模型，请先添加成员或在成员管理中启用角色。", 12.5, FontWeights.Normal, UiTheme.WarnFg, wrap: true));
            }
            else
            {
                var listPanel = new StackPanel();
                for (int i = 0; i < options.Count; i++)
                {
                    var opt = options[i];
                    bool selected = string.Equals(_picks[roleIndex], opt.Id, StringComparison.Ordinal);

                    var sharedRoles = new List<string>();
                    for (int r = 0; r < 3; r++)
                    {
                        if (r != roleIndex && string.Equals(_picks[r], opt.Id, StringComparison.Ordinal))
                        {
                            sharedRoles.Add(RoleTitles[r]);
                        }
                    }

                    var itemGrid = new Grid();
                    itemGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    itemGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                    var textCol = new StackPanel();
                    textCol.Children.Add(UiTheme.MakeText(opt.Name + " · " + opt.Platform, 13.5, FontWeights.SemiBold, UiTheme.Ink, wrap: true));
                    string meta = opt.Model + " · " + opt.Source + " · " + opt.Status +
                                  (sharedRoles.Count > 0 ? "　·　兼任" + string.Join("、", sharedRoles) : "");
                    var sub = UiTheme.MakeText(meta, 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    sub.Margin = new Thickness(0, 2, 0, 0);
                    textCol.Children.Add(sub);
                    Grid.SetColumn(textCol, 0);
                    itemGrid.Children.Add(textCol);

                    if (selected)
                    {
                        var check = UiTheme.MakeText("✓", 14, FontWeights.Bold, UiTheme.LeadTagFg);
                        check.Margin = new Thickness(10, 0, 2, 0);
                        Grid.SetColumn(check, 1);
                        itemGrid.Children.Add(check);
                    }

                    var optBtn = new Button
                    {
                        Content = itemGrid,
                        Padding = new Thickness(12, 9, 12, 9),
                        Margin = new Thickness(0, 0, 0, 6),
                        HorizontalContentAlignment = HorizontalAlignment.Stretch,
                        Cursor = Cursors.Hand,
                        ToolTip = opt.Detail
                    };
                    ApplyCardButtonStyle(
                        optBtn,
                        selected ? UiTheme.Brush(0xFF, 0xED, 0xBC) : UiTheme.CardBg,
                        UiTheme.Brush(0xFF, 0xF3, 0xD1),
                        selected ? UiTheme.Brush(0xC6, 0x98, 0x50) : UiTheme.Brush(0xD0, 0xBE, 0xA3));

                    string chosenId = opt.Id;
                    int targetSlot = roleIndex;
                    optBtn.Click += async (_, _) =>
                    {
                        _picks[targetSlot] = chosenId;
                        _locks[targetSlot] = true;
                        _expandedRole = -1;
                        await GuardAsync(RequoteCurrentPicksAsync);
                    };
                    listPanel.Children.Add(optBtn);
                }

                var scroll = new ScrollViewer
                {
                    MaxHeight = 230,
                    VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                    HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                    Content = listPanel
                };
                stack.Children.Add(scroll);
            }

            return new Border
            {
                Background = UiTheme.PageBg,
                BorderBrush = UiTheme.Brush(0xE1, 0xD2, 0xB9),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(13),
                Padding = new Thickness(13, 11, 13, 10),
                Margin = new Thickness(0, 0, 0, 12),
                Child = stack
            };
        }

        private void BuildFooter()
        {
            _footerHost.Children.Clear();
            var st = _controller.State;

            if (_plan != null)
            {
                bool complete = true;
                for (int i = 0; i < 3; i++)
                {
                    string roleKey = RoleKeys[i];
                    string pickId = _picks[i];
                    bool ok = !string.IsNullOrEmpty(pickId) &&
                              _plan.Items.Any(m => m.Id == pickId && m.Selectable && m.Roles.Contains(roleKey));
                    if (!ok) complete = false;
                }

                if (_plan.AgyLead)
                {
                    var routine = new CheckBox
                    {
                        Content = "允许主导自动执行工坊日常管理操作",
                        IsChecked = _pendingRoutineOps,
                        FontSize = 13, Foreground = UiTheme.Ink,
                        Margin = new Thickness(0, 0, 0, 5)
                    };
                    routine.Click += async (_, _) =>
                    {
                        _pendingRoutineOps = routine.IsChecked == true;
                        _needsRequote = true;
                        await GuardAsync(RequoteCurrentPicksAsync);
                    };
                    _footerHost.Children.Add(routine);
                    var note = UiTheme.MakeText("仅限工坊新开的反重力会话。读规则、查进度、建计划、登记验收和保存合稿。派单和重发仍需确认。", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    note.Margin = new Thickness(20, 0, 0, 12);
                    _footerHost.Children.Add(note);
                }

                if (!string.IsNullOrWhiteSpace(_plan.Summary))
                {
                    var summaryBox = UiTheme.MakeNoteBanner(_plan.Summary, isWarning: _plan.Summary.Contains("不推荐") || !complete);
                    summaryBox.Margin = new Thickness(0, 0, 0, 12);
                    _footerHost.Children.Add(summaryBox);
                }

                if (!complete)
                {
                    var toRosterBtn = UiTheme.MakeButton("去成员管理添加或启用工具 →", ButtonTone.Secondary, 13, new Thickness(14, 7, 14, 7));
                    toRosterBtn.HorizontalAlignment = HorizontalAlignment.Left;
                    toRosterBtn.Margin = new Thickness(0, 0, 0, 10);
                    toRosterBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageRoster);
                    _footerHost.Children.Add(toRosterBtn);
                }

                var bar = new Grid();
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                var cancelBtn = UiTheme.MakeButton("取消调整", ButtonTone.PlainLink, 13, new Thickness(10, 7, 10, 7));
                cancelBtn.Click += (_, _) =>
                {
                    _plan = null;
                    _expandedRole = -1;
                    _needsRequote = false;
                    SetLocalNotice("");
                    RenderBoard();
                };
                Grid.SetColumn(cancelBtn, 0);
                bar.Children.Add(cancelBtn);

                if (_locks.Any(x => x))
                {
                    var resetAutoBtn = UiTheme.MakeButton("恢复自动推荐", ButtonTone.PlainLink, 13, new Thickness(10, 7, 10, 7));
                    resetAutoBtn.Margin = new Thickness(6, 0, 0, 0);
                    resetAutoBtn.Click += async (_, _) => await GuardAsync(() => ScanAsync("auto", reset: true));
                    Grid.SetColumn(resetAutoBtn, 1);
                    bar.Children.Add(resetAutoBtn);
                }

                var rightActions = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Right };

                if (_needsRequote && complete)
                {
                    var requoteBtn = UiTheme.MakeButton("重新核对建议", ButtonTone.Secondary, 13, new Thickness(14, 8, 14, 8));
                    requoteBtn.Margin = new Thickness(0, 0, 8, 0);
                    requoteBtn.Click += async (_, _) => await GuardAsync(() => ScanAsync("manual", reset: false));
                    rightActions.Children.Add(requoteBtn);
                }

                var saveDraftBtn = UiTheme.MakeButton("只存草稿", ButtonTone.Secondary, 13, new Thickness(15, 8, 15, 8));
                saveDraftBtn.Margin = new Thickness(0, 0, 10, 0);
                saveDraftBtn.IsEnabled = !_needsRequote;
                saveDraftBtn.Click += async (_, _) => await GuardAsync(() => CommitPlanAsync(apply: false));
                rightActions.Children.Add(saveDraftBtn);

                var applyBtn = UiTheme.MakeButton("验证并采用", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
                applyBtn.IsEnabled = complete && !st.Paused && !_needsRequote;
                applyBtn.Click += async (_, _) => await GuardAsync(() => CommitPlanAsync(apply: true));
                rightActions.Children.Add(applyBtn);

                Grid.SetColumn(rightActions, 3);
                bar.Children.Add(rightActions);
                _footerHost.Children.Add(bar);
                return;
            }

            if (st.HasActiveTeam)
            {
                var bar = new Grid();
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                var liveState = UiTheme.MakeText(
                    st.Paused ? "已暂停新派单（原分工保留）" : "当前分工已生效",
                    13,
                    FontWeights.SemiBold,
                    st.Paused ? UiTheme.WarnFg : UiTheme.SageFg);
                Grid.SetColumn(liveState, 0);
                bar.Children.Add(liveState);

                var right = new WrapPanel();
                var adjustBtn = UiTheme.MakeButton("调整分工", ButtonTone.Secondary, 13, new Thickness(15, 7, 15, 7));
                adjustBtn.Margin = new Thickness(0, 0, 10, 0);
                adjustBtn.Click += async (_, _) => await GuardAsync(() => ScanAsync("manual", reset: false));
                right.Children.Add(adjustBtn);

                if (st.Paused)
                {
                    var resumePauseBtn = UiTheme.MakeButton("恢复派单", ButtonTone.PrimaryGreen, 13, new Thickness(16, 7, 16, 7));
                    resumePauseBtn.Click += async (_, _) => await _controller.TogglePauseAsync(false);
                    right.Children.Add(resumePauseBtn);
                }
                else
                {
                    var overviewBtn = UiTheme.MakeButton("返回概览 →", ButtonTone.PrimaryDark, 13, new Thickness(16, 7, 16, 7));
                    overviewBtn.Click += (_, _) => _host.NavigateToPage(LegionController.PageOverview);
                    right.Children.Add(overviewBtn);
                }

                Grid.SetColumn(right, 1);
                bar.Children.Add(right);
                _footerHost.Children.Add(bar);
                return;
            }

            _footerHost.Children.Add(UiTheme.MakeNoteBanner("点左侧「一键配置」先看推荐名单，确认后才会发送短测试；或点「手动配置」直接挑选三个岗位。"));
        }

        // ======================== V19 实色纸面手动三岗配置弹窗 ========================

        private async Task OpenManualAllRolesModalAsync()
        {
            if (_plan == null)
            {
                await ScanAsync("manual", reset: false);
            }
            if (_plan == null) return;

            var currentPlan = _plan;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("手动安排分工", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var tip = UiTheme.MakeText("为三个角色选择模型（菜单使用不透明纸面，确认后由核心统一核算资格与测试项）：", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            tip.Margin = new Thickness(0, 6, 0, 12);
            sp.Children.Add(tip);

            var selects = new PaperSelect[3];
            for (int i = 0; i < 3; i++)
            {
                string roleKey = RoleKeys[i];
                var lbl = UiTheme.MakeText(RoleTitles[i], 13.5, FontWeights.SemiBold, UiTheme.Ink);
                lbl.Margin = new Thickness(0, 8, 0, 5);
                sp.Children.Add(lbl);

                var ps = new PaperSelect(RoleTitles[i] + "模型选择", 360);
                var opts = currentPlan.Items
                    .Where(m => m.Selectable && m.Roles.Contains(roleKey))
                    .Select(m => new PaperOption
                    {
                        Key = m.Id,
                        Text = m.Platform + " · " + m.Name + " · " + m.Source,
                        Detail = m.Model + " · " + m.Status
                    })
                    .ToList();

                ps.SetOptions(opts, _picks[i], silent: true);
                selects[i] = ps;
                sp.Children.Add(ps);
            }

            var footer = new Grid { Margin = new Thickness(0, 20, 0, 0) };
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var cancelBtn = UiTheme.MakeButton("取消", ButtonTone.Secondary, 13.5, new Thickness(16, 8, 16, 8));
            cancelBtn.Margin = new Thickness(0, 0, 10, 0);
            cancelBtn.Click += (_, _) => _host.CloseModal();
            Grid.SetColumn(cancelBtn, 1);
            footer.Children.Add(cancelBtn);

            var okBtn = UiTheme.MakeButton("查看分工建议", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            okBtn.Click += async (_, _) =>
            {
                for (int i = 0; i < 3; i++)
                {
                    string key = selects[i].SelectedKey;
                    if (!string.IsNullOrEmpty(key))
                    {
                        if (!string.Equals(_picks[i], key, StringComparison.Ordinal))
                        {
                            _locks[i] = true;
                        }
                        _picks[i] = key;
                    }
                }
                _host.CloseModal();
                await GuardAsync(RequoteCurrentPicksAsync);
            };
            Grid.SetColumn(okBtn, 2);
            footer.Children.Add(okBtn);
            sp.Children.Add(footer);

            _host.ShowModal(sp);
        }

        // ======================== 执行偏好弹窗 (policy: tested / member) ========================

        public void OpenPolicyModal()
        {
            string current = _plan != null ? _pendingPolicy : CoreClient.NormalizePolicy(_controller.State.Policy);

            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("执行偏好", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            var desc = UiTheme.MakeText("先检查权限与角色资格，再按所选执行偏好推荐普通执行目标。随保存草稿或采用分工一并保存。", 13, FontWeights.Normal, UiTheme.Sub, wrap: true);
            desc.Margin = new Thickness(0, 6, 0, 12);
            sp.Children.Add(desc);

            sp.Children.Add(MakePolicyChoiceButton(
                "member",
                "优先使用主力会员",
                "普通执行优先分配可用主力会员的同家独立会话，按轻、常规、重任务匹配档位。",
                string.Equals(current, "member", StringComparison.OrdinalIgnoreCase)));

            sp.Children.Add(MakePolicyChoiceButton(
                "tested",
                "按已测分工推荐",
                "同一连接下三个精确型号齐备且资格满足时参考实测组合，否则按通用角色资格推荐。",
                !string.Equals(current, "member", StringComparison.OrdinalIgnoreCase)));

            var note = UiTheme.MakeText("手动锁定的角色会保留。双盲与独立挑刺始终排除主导和全部作者家族。", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            note.Margin = new Thickness(0, 10, 0, 16);
            sp.Children.Add(note);

            var closeBtn = UiTheme.MakeButton("返回", ButtonTone.Secondary, 13, new Thickness(16, 8, 16, 8));
            closeBtn.HorizontalAlignment = HorizontalAlignment.Right;
            closeBtn.Click += (_, _) => _host.CloseModal();
            sp.Children.Add(closeBtn);

            _host.ShowModal(sp);
        }

        private Button MakePolicyChoiceButton(string policyKey, string title, string copy, bool selected)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var left = new StackPanel();
            left.Children.Add(UiTheme.MakeText(title, 14.5, FontWeights.Bold, UiTheme.Ink));
            var sub = UiTheme.MakeText(copy, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            sub.Margin = new Thickness(0, 4, 10, 0);
            left.Children.Add(sub);
            Grid.SetColumn(left, 0);
            grid.Children.Add(left);

            var mark = UiTheme.MakeText(selected ? "✓" : "›", 15, FontWeights.Bold, selected ? UiTheme.LeadTagFg : UiTheme.Sub);
            Grid.SetColumn(mark, 1);
            grid.Children.Add(mark);

            var btn = new Button
            {
                Content = grid,
                Padding = new Thickness(14, 12, 14, 12),
                Margin = new Thickness(0, 0, 0, 8),
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
                Cursor = Cursors.Hand
            };
            ApplyCardButtonStyle(
                btn,
                selected ? UiTheme.Brush(0xFF, 0xED, 0xBC) : UiTheme.CardBg,
                UiTheme.Brush(0xFF, 0xF3, 0xD1),
                selected ? UiTheme.Brush(0xC6, 0x98, 0x50) : UiTheme.Brush(0xD0, 0xBE, 0xA3));

            btn.Click += async (_, _) =>
            {
                _pendingPolicy = CoreClient.NormalizePolicy(policyKey);
                _host.CloseModal();
                await GuardAsync(async () =>
                {
                    if (_plan != null && _picks.All(p => !string.IsNullOrEmpty(p)))
                    {
                        await RequoteCurrentPicksAsync();
                    }
                    else
                    {
                        await ScanAsync("auto", reset: false);
                    }
                });
            };
            return btn;
        }

        // ======================== 推荐依据与来源核查弹窗 ========================

        private void OpenBasisExplainModal()
        {
            var st = _controller.State;
            var sp = new StackPanel();
            sp.Children.Add(UiTheme.MakeText("这套分工怎么来的？", 21, FontWeights.Bold, UiTheme.Ink, displayFont: true));

            string overallBasis = _plan != null ? _plan.Basis : st.Basis;
            string[] reasons = _plan != null ? _plan.Reasons : st.Reasons;

            if (!string.IsNullOrWhiteSpace(overallBasis))
            {
                var basisNote = UiTheme.MakeNoteBanner(overallBasis, "整体推荐依据");
                basisNote.Margin = new Thickness(0, 12, 0, 10);
                sp.Children.Add(basisNote);
            }

            var rolesCard = new StackPanel();
            for (int i = 0; i < 3; i++)
            {
                string roleName = RoleTitles[i];
                string modelLabel;
                if (_plan != null)
                {
                    var item = _plan.Items.FirstOrDefault(x => x.Id == _picks[i]);
                    modelLabel = item != null ? (item.Name + " · " + item.Source) : "未选择";
                }
                else
                {
                    string mid = i == 0 ? st.Lead : i == 1 ? st.Prefer : st.Review;
                    var m = st.FindMember(mid);
                    modelLabel = m != null ? (m.Name + " · " + st.ResolveSourceName(m.Source)) : "未配置";
                }

                string reason = i < reasons.Length && !string.IsNullOrWhiteSpace(reasons[i])
                    ? reasons[i]
                    : "按角色资格与当前连接配置选用。";

                var row = new StackPanel { Margin = new Thickness(0, 6, 0, 6) };
                row.Children.Add(UiTheme.MakeText(roleName + "：" + modelLabel, 13.5, FontWeights.Bold, UiTheme.Ink, wrap: true));
                var rText = UiTheme.MakeText(reason, 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                rText.Margin = new Thickness(0, 2, 0, 0);
                row.Children.Add(rText);
                rolesCard.Children.Add(row);
                if (i < 2)
                {
                    rolesCard.Children.Add(new Border { Height = 1, Background = UiTheme.DashedLine, Opacity = 0.7 });
                }
            }
            var box = UiTheme.MakePaperCard(rolesCard, new Thickness(14, 8, 14, 8), radius: 12, bg: UiTheme.PageBg);
            box.Margin = new Thickness(0, 6, 0, 10);
            sp.Children.Add(box);

            if (_plan != null && (_plan.Notes.Count > 0 || _plan.Items.Count > 0))
            {
                var detailStack = new StackPanel { Margin = new Thickness(0, 6, 0, 0) };
                for (int i = 0; i < _plan.Notes.Count; i++)
                {
                    var n = UiTheme.MakeText("• " + _plan.Notes[i], 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    n.Margin = new Thickness(0, 2, 0, 3);
                    detailStack.Children.Add(n);
                }
                foreach (var grp in _plan.Items.GroupBy(m => string.IsNullOrWhiteSpace(m.Platform) ? "来源" : m.Platform))
                {
                    var grpStack = new StackPanel { Margin = new Thickness(6, 4, 0, 6) };
                    foreach (var item in grp)
                    {
                        var line = UiTheme.MakeText(item.Model + " · " + item.Source + " · " + item.Status + "\n" + item.Detail, 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                        line.Margin = new Thickness(0, 3, 0, 4);
                        grpStack.Children.Add(line);
                    }
                    detailStack.Children.Add(new Expander
                    {
                        Header = UiTheme.MakeText(grp.Key + " · " + grp.Count() + " 项", 13, FontWeights.SemiBold, UiTheme.Ink),
                        Content = grpStack,
                        Margin = new Thickness(0, 4, 0, 2)
                    });
                }
                sp.Children.Add(new Expander
                {
                    Header = UiTheme.MakeText("查看扫描来源与验证记录", 13.5, FontWeights.SemiBold, UiTheme.LinkBrown),
                    Content = detailStack,
                    Margin = new Thickness(0, 4, 0, 8)
                });
            }

            var footNote = UiTheme.MakeText("提示：双盲对照和独立挑刺均为按单触发的独立评审步骤，已参与写稿的家族不会担任挑刺方。", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            footNote.Margin = new Thickness(0, 6, 0, 16);
            sp.Children.Add(footNote);

            var okBtn = UiTheme.MakeButton("知道了", ButtonTone.PrimaryDark, 13.5, new Thickness(18, 8, 18, 8));
            okBtn.HorizontalAlignment = HorizontalAlignment.Right;
            okBtn.Click += (_, _) => _host.CloseModal();
            sp.Children.Add(okBtn);

            _host.ShowModal(sp);
        }
    }
}
