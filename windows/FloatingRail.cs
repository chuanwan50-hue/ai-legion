#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;
using Microsoft.Win32;

namespace BeaverWorkshop
{
    internal sealed class RailPrefsData
    {
        public string Edge { get; set; } = "right";
        public double Ratio { get; set; } = 0.5;
        public bool Compact { get; set; } = true;
        public bool Dim { get; set; }
        public bool Quiet { get; set; }
        public bool Topmost { get; set; } = true;
    }

    // 多显示器工作区探测（纯 Win32 P/Invoke，无需引入 WinForms 或改动 csproj）
    internal static class ScreenWorkAreaHelper
    {
        private const uint MONITOR_DEFAULTTONEAREST = 2;

        [StructLayout(LayoutKind.Sequential)]
        private struct POINT
        {
            public int X;
            public int Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct RECT
        {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
        private struct MONITORINFO
        {
            public int cbSize;
            public RECT rcMonitor;
            public RECT rcWork;
            public uint dwFlags;
        }

        [DllImport("user32.dll")]
        private static extern IntPtr MonitorFromPoint(POINT pt, uint dwFlags);

        [DllImport("user32.dll", CharSet = CharSet.Auto)]
        private static extern bool GetMonitorInfo(IntPtr hMonitor, ref MONITORINFO lpmi);

        [DllImport("user32.dll")]
        private static extern bool GetCursorPos(out POINT lpPoint);

        public static Point GetCursorDipPosition(Visual visual)
        {
            try
            {
                if (GetCursorPos(out var pt))
                {
                    var dpi = VisualTreeHelper.GetDpi(visual);
                    double sx = dpi.DpiScaleX > 0 ? dpi.DpiScaleX : 1.0;
                    double sy = dpi.DpiScaleY > 0 ? dpi.DpiScaleY : 1.0;
                    return new Point(pt.X / sx, pt.Y / sy);
                }
            }
            catch
            {
                // 回退
            }
            var wa = SystemParameters.WorkArea;
            return new Point(wa.Right - 40, wa.Top + wa.Height * 0.5);
        }

        public static Rect GetWorkAreaForDipPoint(Visual visual, Point dipPoint)
        {
            try
            {
                var dpi = VisualTreeHelper.GetDpi(visual);
                double sx = dpi.DpiScaleX > 0 ? dpi.DpiScaleX : 1.0;
                double sy = dpi.DpiScaleY > 0 ? dpi.DpiScaleY : 1.0;

                var pt = new POINT
                {
                    X = (int)Math.Round(dipPoint.X * sx),
                    Y = (int)Math.Round(dipPoint.Y * sy)
                };

                IntPtr hMon = MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST);
                if (hMon != IntPtr.Zero)
                {
                    var info = new MONITORINFO { cbSize = Marshal.SizeOf<MONITORINFO>() };
                    if (GetMonitorInfo(hMon, ref info))
                    {
                        double left = info.rcWork.Left / sx;
                        double top = info.rcWork.Top / sy;
                        double width = Math.Max(320, (info.rcWork.Right - info.rcWork.Left) / sx);
                        double height = Math.Max(240, (info.rcWork.Bottom - info.rcWork.Top) / sy);
                        return new Rect(left, top, width, height);
                    }
                }
            }
            catch
            {
                // 回退主显示器工作区
            }

            return SystemParameters.WorkArea;
        }
    }

    // 拖拽时的边缘吸附金线提示窗
    internal sealed class SnapEdgePreviewWindow : Window
    {
        public SnapEdgePreviewWindow()
        {
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ShowInTaskbar = false;
            ShowActivated = false;
            Topmost = true;
            IsHitTestVisible = false;

            Content = new Border
            {
                Background = UiTheme.Brush(0xDA, 0x9F, 0x35),
                CornerRadius = new CornerRadius(3),
                Opacity = 0.9
            };
        }

        public void ShowEdge(Rect workArea, string edge)
        {
            switch (edge)
            {
                case "left":
                    Left = workArea.Left + 2;
                    Top = workArea.Top + 8;
                    Width = 5;
                    Height = Math.Max(60, workArea.Height - 16);
                    break;
                case "top":
                    Left = workArea.Left + 8;
                    Top = workArea.Top + 2;
                    Width = Math.Max(60, workArea.Width - 16);
                    Height = 5;
                    break;
                case "bottom":
                    Left = workArea.Left + 8;
                    Top = workArea.Bottom - 7;
                    Width = Math.Max(60, workArea.Width - 16);
                    Height = 5;
                    break;
                default:
                    Left = workArea.Right - 7;
                    Top = workArea.Top + 8;
                    Width = 5;
                    Height = Math.Max(60, workArea.Height - 16);
                    break;
            }

            if (!IsVisible) Show();
        }
    }

    // ======================== 侧栏展开浮出面板窗 (宽 354 · 相距 9 · V15-V18) ========================

    internal sealed class RailPanelWindow : Window
    {
        private readonly FloatingWindow _ownerRail;
        private readonly LegionController _controller;

        private readonly Border _cardBorder;
        private readonly StackPanel _insideHost;
        private readonly TextBlock _footPinHint;
        private readonly Border _footer;
        private double _availableWidth = 354;

        public RailPanelWindow(FloatingWindow ownerRail, LegionController controller)
        {
            _ownerRail = ownerRail;
            _controller = controller;

            Title = "河狸工坊 · 侧栏面板";
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ShowInTaskbar = false;
            SizeToContent = SizeToContent.WidthAndHeight;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;

            var rootStack = new StackPanel();
            _insideHost = new StackPanel { Margin = new Thickness(18, 17, 18, 14) };

            var innerScroll = new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                MaxHeight = 520,
                Content = _insideHost
            };
            rootStack.Children.Add(innerScroll);

            // 底部固定栏 (.railFoot)
            var footGrid = new Grid();
            footGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            footGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var openMainRow = new StackPanel { Orientation = Orientation.Horizontal };
            openMainRow.Children.Add(UiTheme.MakeText("打开河狸工坊", 12.5, FontWeights.Bold, UiTheme.Brush(0x6D, 0x42, 0x1C)));
            var goIcon = UiTheme.MakeVectorIcon("go", 13, UiTheme.Brush(0x6D, 0x42, 0x1C));
            goIcon.Margin = new Thickness(4, 0, 0, 0);
            openMainRow.Children.Add(goIcon);

            var openMainBtn = UiTheme.MakeButton(openMainRow, ButtonTone.PlainLink, 12.5, new Thickness(6, 4, 8, 4), 10);
            openMainBtn.HorizontalAlignment = HorizontalAlignment.Left;
            openMainBtn.Click += (_, _) =>
            {
                _ownerRail.CloseFlyout();
                _controller.OpenManageWindow();
            };
            Grid.SetColumn(openMainBtn, 0);
            footGrid.Children.Add(openMainBtn);

            _footPinHint = UiTheme.MakeText("点击可固定", 11.5, FontWeights.Normal, UiTheme.Sub);
            Grid.SetColumn(_footPinHint, 1);
            footGrid.Children.Add(_footPinHint);

            _footer = new Border
            {
                Background = UiTheme.Brush(0xF5, 0xED, 0xDD),
                BorderBrush = UiTheme.Brush(0xE3, 0xD6, 0xC2),
                BorderThickness = new Thickness(0, 1, 0, 0),
                CornerRadius = new CornerRadius(0, 0, 19, 19),
                Padding = new Thickness(15, 9, 16, 9),
                Child = footGrid
            };
            rootStack.Children.Add(_footer);

            _cardBorder = new Border
            {
                Width = 354,
                Background = UiTheme.MilkBg,
                BorderBrush = UiTheme.FloatBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(20),
                Margin = new Thickness(8),
                Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(0x30, 0x21, 0x12),
                    BlurRadius = 18,
                    ShadowDepth = 4,
                    Opacity = 0.22
                },
                Child = rootStack
            };

            Content = _cardBorder;

            MouseEnter += (_, _) => _ownerRail.CancelAutoHide();
            MouseLeave += (_, _) => _ownerRail.ScheduleAutoHide();

            PreviewKeyDown += (_, e) =>
            {
                if (e.Key == Key.Escape)
                {
                    e.Handled = true;
                    _ownerRail.CloseFlyout();
                }
            };

            Deactivated += (_, _) =>
            {
                if (!_ownerRail.IsPanelPinned && !_ownerRail.IsMouseOver)
                {
                    _ownerRail.ScheduleAutoHide();
                }
            };

            SizeChanged += (_, _) => _ownerRail.PositionPanelNearDock();
        }

        public void SetMaxPanelDimensions(double maxWidth, double maxHeight)
        {
            _availableWidth = Math.Max(250, maxWidth);
            if (_cardBorder.Child is StackPanel sp && sp.Children[0] is ScrollViewer sv)
            {
                sv.MaxHeight = Math.Max(200, maxHeight - 64);
            }
        }

        public void RenderMode(string mode, bool pinned)
        {
            _footer.Visibility = mode == "settings" ? Visibility.Visible : Visibility.Collapsed;
            _cardBorder.Width = Math.Min(mode.StartsWith("role:", StringComparison.Ordinal) ? 324 : 354, _availableWidth);
            _footPinHint.Text = pinned ? "已固定 · Esc 收起" : "点击可固定";
            _insideHost.Children.Clear();

            if (mode.StartsWith("role:", StringComparison.Ordinal) &&
                int.TryParse(mode.Substring(5), out int roleIdx))
            {
                BuildRoleProfileView(Math.Clamp(roleIdx, 0, 2), pinned);
            }
            else if (mode == "inbox")
            {
                BuildInboxView(pinned);
            }
            else if (mode == "quota")
            {
                BuildQuotaView(pinned);
            }
            else if (mode == "settings")
            {
                BuildSettingsView(pinned);
            }
        }

        private Grid MakeHeader(string title, string subtitle, bool pinned)
        {
            var head = new Grid { Margin = new Thickness(0, 0, 0, 12) };
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var titleCol = new StackPanel();
            titleCol.Children.Add(UiTheme.MakeText(title, 19, FontWeights.Bold, UiTheme.Ink, displayFont: true));
            if (!string.IsNullOrWhiteSpace(subtitle))
            {
                var sub = UiTheme.MakeText(subtitle, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
                sub.Margin = new Thickness(0, 2, 0, 0);
                titleCol.Children.Add(sub);
            }
            Grid.SetColumn(titleCol, 0);
            head.Children.Add(titleCol);

            var tools = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Top };

            var pinBtn = UiTheme.MakeButton(
                UiTheme.MakeVectorIcon("pin", 14, pinned ? UiTheme.Brush(0x60, 0x43, 0x24) : UiTheme.Sub),
                pinned ? ButtonTone.NavTabActive : ButtonTone.PlainMuted,
                12,
                new Thickness(7),
                14);
            pinBtn.Width = 29;
            pinBtn.Height = 29;
            pinBtn.ToolTip = pinned ? "取消固定" : "固定面板";
            pinBtn.Click += (_, _) => _ownerRail.TogglePin();
            tools.Children.Add(pinBtn);

            var closeBtn = UiTheme.MakeButton(
                UiTheme.MakeVectorIcon("close", 13, UiTheme.Sub),
                ButtonTone.PlainMuted,
                12,
                new Thickness(7),
                14);
            closeBtn.Width = 29;
            closeBtn.Height = 29;
            closeBtn.Margin = new Thickness(2, 0, 0, 0);
            closeBtn.ToolTip = "收起面板 (Esc)";
            closeBtn.Click += (_, _) => _ownerRail.CloseFlyout();
            tools.Children.Add(closeBtn);

            Grid.SetColumn(tools, 1);
            head.Children.Add(tools);
            return head;
        }

        // 1. 角色详情卡（匹配 展开.png）
        private void BuildRoleProfileView(int roleIndex, bool pinned)
        {
            var slot = _controller.GetRoleSlot(roleIndex);
            var st = _controller.State;

            _insideHost.Children.Add(MakeHeader(slot.RoleTitle, slot.StatusText, pinned));

            // .whoCard
            var whoGrid = new Grid();
            whoGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            whoGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var coin = UiTheme.MakeRoleMedallion(roleIndex, 43, isLive: slot.IsLive, isAttention: slot.NeedsAttention);
            coin.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(coin, 0);
            whoGrid.Children.Add(coin);

            var whoCopy = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            string nameTitle = slot.DisplayName + (slot.ExtraAcceptedCount > 0 ? " +" + slot.ExtraAcceptedCount : "");
            whoCopy.Children.Add(UiTheme.MakeText(nameTitle, 15.5, FontWeights.Bold, UiTheme.Ink, wrap: true));
            string subLine = slot.BaseMember == null && !slot.IsLive
                ? "点下方开始配置分工"
                : slot.SourceSummary;
            var subTb = UiTheme.MakeText(subLine, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            subTb.Margin = new Thickness(0, 2, 0, 0);
            whoCopy.Children.Add(subTb);
            Grid.SetColumn(whoCopy, 1);
            whoGrid.Children.Add(whoCopy);

            _insideHost.Children.Add(new Border
            {
                Background = UiTheme.ShadeBg,
                CornerRadius = new CornerRadius(13),
                Padding = new Thickness(10, 9, 10, 9),
                Child = whoGrid
            });

            string roleDesc = roleIndex switch
            {
                0 => "定方向、拆单、合并和主导验收",
                1 => "独立完成任务，交回成果",
                _ => "普通审稿、双盲和独立挑刺"
            };
            var descTb = UiTheme.MakeText(roleDesc, 13, FontWeights.Normal, UiTheme.Note, wrap: true);
            descTb.Margin = new Thickness(0, 10, 0, 10);
            _insideHost.Children.Add(descTb);

            // V17: 替补/改派原因横幅
            if (slot.IsTemporarilySwitched && slot.BaseMember != null)
            {
                var notice = new Border
                {
                    Background = UiTheme.Brush(0xFF, 0xF0, 0xCC),
                    CornerRadius = new CornerRadius(10),
                    Padding = new Thickness(11, 8, 11, 8),
                    Margin = new Thickness(0, 0, 0, 11),
                    Child = UiTheme.MakeText(
                        "默认" + slot.RoleTitle + "是 " + slot.BaseMember.Name + "。" + slot.SwitchReason,
                        12, FontWeights.Medium, UiTheme.Ink, wrap: true)
                };
                _insideHost.Children.Add(notice);
            }

            // 操作按钮行 (.railActions)
            if (!st.HasActiveTeam)
            {
                var setupBtn = UiTheme.MakeButton("开始配置", ButtonTone.PrimaryDark, 13, new Thickness(16, 8, 16, 8), 20);
                setupBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
                setupBtn.Click += (_, _) =>
                {
                    _ownerRail.CloseFlyout();
                    _controller.OpenManageWindow(LegionController.PageSetup);
                };
                _insideHost.Children.Add(setupBtn);
            }
            else
            {
                var actionGrid = new Grid();
                actionGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                actionGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(8) });
                actionGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

                var swapBtn = UiTheme.MakeButton("更换" + slot.RoleTitle, ButtonTone.Secondary, 13, new Thickness(10, 8, 10, 8), 20);
                swapBtn.Click += (_, _) =>
                {
                    _ownerRail.CloseFlyout();
                    _controller.OpenSetupRolePicker(roleIndex);
                };
                Grid.SetColumn(swapBtn, 0);
                actionGrid.Children.Add(swapBtn);

                if (roleIndex == 0)
                {
                    Grid.SetColumnSpan(swapBtn, 3);
                }
                else
                {
                    var workBtn = UiTheme.MakeButton(roleIndex == 1 ? "派给它做" : "请它审稿", ButtonTone.PrimaryDark, 13, new Thickness(10, 8, 10, 8), 20);
                    workBtn.IsEnabled = !st.Paused;
                    workBtn.Click += (_, _) =>
                    {
                        _ownerRail.CloseFlyout();
                        _controller.OpenDispatchDialog(roleIndex == 1 ? "work" : "review", slot.DisplayMemberId);
                    };
                    Grid.SetColumn(workBtn, 2);
                    actionGrid.Children.Add(workBtn);
                }
                _insideHost.Children.Add(actionGrid);
            }
        }

        // 2. 任务收件箱视图
        private void BuildInboxView(bool pinned)
        {
            var st = _controller.State;
            int inFlightCount = st.Jobs.Count(j => j.IsInFlight);
            _insideHost.Children.Add(MakeHeader("任务收件箱", st.InboxSummary + (inFlightCount > 0 ? $" · 在途 {inFlightCount}" : ""), pinned));

            var readyProjects = st.Projects.Where(p => p.Ready && !p.IsAccepted).ToList();
            var inboxJobs = st.Jobs
                .Where(j => j.NeedsAssessment || j.IsInFlight || j.NeedsAttention)
                .ToList();

            int shown = 0;
            for (int i = 0; i < readyProjects.Count && shown < 8; i++)
            {
                if (shown > 0) _insideHost.Children.Add(new Border { Height = 1, Background = UiTheme.FloatLine });
                _insideHost.Children.Add(MakeRailProjectItem(readyProjects[i]));
                shown++;
            }
            for (int i = 0; i < inboxJobs.Count && shown < 8; i++)
            {
                if (shown > 0) _insideHost.Children.Add(new Border { Height = 1, Background = UiTheme.FloatLine });
                _insideHost.Children.Add(MakeRailJobItem(inboxJobs[i]));
                shown++;
            }

            if (shown == 0)
            {
                var empty = UiTheme.MakeText("当前没有待验收或在途工单", 13, FontWeights.Normal, UiTheme.Sub);
                empty.Margin = new Thickness(0, 12, 0, 12);
                _insideHost.Children.Add(empty);
            }

            var allBtn = UiTheme.MakeButton("查看全部任务记录 →", ButtonTone.PlainLink, 12.5, new Thickness(4, 8, 8, 4), 10);
            allBtn.HorizontalAlignment = HorizontalAlignment.Left;
            allBtn.Margin = new Thickness(0, 8, 0, 0);
            allBtn.Click += (_, _) =>
            {
                _ownerRail.CloseFlyout();
                _controller.OpenManageWindow(LegionController.PageTasks);
            };
            _insideHost.Children.Add(allBtn);
        }

        // 3. 额度明细视图（严格只读内存缓存 · V18）
        private void BuildQuotaView(bool pinned)
        {
            var st = _controller.State;
            _insideHost.Children.Add(MakeHeader("额度明细", "按来源合并 · 只读本地缓存", pinned));

            if (st.Sources.Count == 0)
            {
                var empty = UiTheme.MakeText("暂无已接入来源", 13, FontWeights.Normal, UiTheme.Sub);
                empty.Margin = new Thickness(0, 10, 0, 10);
                _insideHost.Children.Add(empty);
            }
            else
            {
                for (int i = 0; i < st.Sources.Count; i++)
                {
                    if (i > 0) _insideHost.Children.Add(new Border { Height = 1, Background = UiTheme.FloatLine });
                    var s = st.Sources[i];
                    string q = string.IsNullOrWhiteSpace(s.Quota) ? "余量未知" : s.Quota;
                    bool hasPct = UiTheme.TryParsePercent(q, out double pct);

                    var row = new Grid { Margin = new Thickness(0, 10, 0, 10) };
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

                    var orbit = UiTheme.MakeQuotaOrbit(hasPct ? pct : null, 50);
                    orbit.Margin = new Thickness(0, 0, 12, 0);
                    Grid.SetColumn(orbit, 0);
                    row.Children.Add(orbit);

                    var copy = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
                    copy.Children.Add(UiTheme.MakeText(string.IsNullOrWhiteSpace(s.Name) ? s.Kind : s.Name, 14, FontWeights.Bold, UiTheme.Ink, wrap: true));
                    var sub = UiTheme.MakeText(q + " · 并发上限 " + s.Limit, 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    sub.Margin = new Thickness(0, 2, 0, 0);
                    copy.Children.Add(sub);
                    Grid.SetColumn(copy, 1);
                    row.Children.Add(copy);

                    _insideHost.Children.Add(row);
                }
            }

            var hint = UiTheme.MakeText("同一会员或连接的多个会话共用额度。悬停与展开仅读取已有缓存，不增加查询。", 12, FontWeights.Normal, UiTheme.Sub, wrap: true);
            hint.LineHeight = 18;
            hint.Margin = new Thickness(0, 8, 0, 2);
            _insideHost.Children.Add(hint);
        }

        // 4. 停靠与显示设置视图 (V16)
        private void BuildSettingsView(bool pinned)
        {
            var prefs = _ownerRail.CurrentPrefs;
            _insideHost.Children.Add(MakeHeader("停靠与显示", "", pinned));

            // 四边选择栏 (.edgeTabs)
            var edgeBar = new Border
            {
                Background = UiTheme.TrackBg,
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(4)
            };
            var edgeGrid = new Grid();
            string[] edgeKeys = { "left", "right", "top", "bottom" };
            string[] edgeLabels = { "左侧", "右侧", "顶部", "底部" };

            for (int i = 0; i < 4; i++)
            {
                edgeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                string k = edgeKeys[i];
                bool chosen = string.Equals(prefs.Edge, k, StringComparison.OrdinalIgnoreCase);
                var tab = UiTheme.MakeButton(
                    edgeLabels[i],
                    chosen ? ButtonTone.TrackActiveWhite : ButtonTone.TrackItem,
                    12.5,
                    new Thickness(4, 6, 4, 6),
                    9);
                tab.Margin = new Thickness(1, 0, 1, 0);
                tab.Click += (_, _) => _ownerRail.SetDockEdge(k);
                Grid.SetColumn(tab, i);
                edgeGrid.Children.Add(tab);
            }
            edgeBar.Child = edgeGrid;
            _insideHost.Children.Add(edgeBar);

            var dragTip = UiTheme.MakeText("拖动侧栏上的点状把手，松开即可吸附到最近的屏幕边缘。", 12.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            dragTip.Margin = new Thickness(0, 9, 0, 10);
            _insideHost.Children.Add(dragTip);

            _insideHost.Children.Add(MakeSwitchRow("紧凑显示，隐藏型号", prefs.Compact, next => _ownerRail.SetCompact(next)));
            _insideHost.Children.Add(MakeSwitchRow("空闲时半透明淡化", prefs.Dim, next => _ownerRail.SetDim(next)));
            _insideHost.Children.Add(MakeSwitchRow("减少动画与脉冲提示", prefs.Quiet, next => _ownerRail.SetQuiet(next)));
            _insideHost.Children.Add(MakeSwitchRow("始终置顶于桌面窗口之上", prefs.Topmost, next => _ownerRail.SetTopmostLayer(next)));

            _insideHost.Children.Add(new Border
            {
                Height = 1,
                Background = UiTheme.FloatLine,
                Margin = new Thickness(0, 10, 0, 12)
            });

            var actionRow = new Grid();
            actionRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            actionRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(8) });
            actionRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            bool paused = _controller.State.Paused;
            var pauseBtn = UiTheme.MakeButton(
                paused ? "恢复新派单" : "暂停新派单",
                paused ? ButtonTone.SoftGreen : ButtonTone.Secondary,
                12.5,
                new Thickness(12, 7, 12, 7),
                18);
            pauseBtn.IsEnabled = !_controller.IsPauseBusy;
            pauseBtn.Click += async (_, _) =>
            {
                await _controller.TogglePauseAsync(!_controller.State.Paused);
                RenderMode("settings", _ownerRail.IsPanelPinned);
            };
            Grid.SetColumn(pauseBtn, 0);
            actionRow.Children.Add(pauseBtn);

            var quitBtn = UiTheme.MakeButton("退出程序", ButtonTone.DangerPlain, 12.5, new Thickness(12, 7, 12, 7), 14);
            quitBtn.Click += (_, _) => Application.Current?.Shutdown();
            Grid.SetColumn(quitBtn, 2);
            actionRow.Children.Add(quitBtn);

            _insideHost.Children.Add(actionRow);
        }

        private static Grid MakeSwitchRow(string label, bool initial, Action<bool> onToggled)
        {
            var row = new Grid { Margin = new Thickness(0, 7, 0, 7) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var tb = UiTheme.MakeText(label, 13, FontWeights.Medium, UiTheme.Ink, wrap: true);
            tb.Margin = new Thickness(0, 0, 10, 0);
            Grid.SetColumn(tb, 0);
            row.Children.Add(tb);

            var sw = new PillSwitch(initial);
            sw.Toggled += onToggled;
            Grid.SetColumn(sw, 1);
            row.Children.Add(sw);
            return row;
        }

        private Button MakeRailJobItem(JobInfo job)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var left = new StackPanel { Margin = new Thickness(0, 0, 10, 0) };
            var title = UiTheme.MakeText(job.DisplayHeadline, 13, FontWeights.Bold, UiTheme.Ink);
            title.TextTrimming = TextTrimming.CharacterEllipsis;
            left.Children.Add(title);

            string who = !string.IsNullOrWhiteSpace(job.Name) ? job.Name : job.Model;
            var meta = UiTheme.MakeText(who + " · " + UiTheme.FormatKindLabel(job.Kind), 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
            meta.Margin = new Thickness(0, 2, 0, 0);
            left.Children.Add(meta);

            // 进度按阶段表示，绝不拿时间估算冒充百分比
            if (job.IsInFlight)
            {
                double stagePct = job.EffectivePhase switch
                {
                    "已请求" => 26,
                    "已接单" => 56,
                    _ => 78
                };
                var bar = UiTheme.MakeMeterBar(stagePct, 4);
                bar.Margin = new Thickness(0, 6, 0, 0);
                left.Children.Add(bar);
            }

            Grid.SetColumn(left, 0);
            grid.Children.Add(left);

            string tag = job.NeedsAssessment ? "待验收" : job.EffectivePhase;
            var statusLbl = UiTheme.MakeText(tag, 12, FontWeights.Bold, UiTheme.Brush(0x90, 0x53, 0x23));
            statusLbl.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(statusLbl, 1);
            grid.Children.Add(statusLbl);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 9, 4, 9), 9);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string jid = job.Id;
            btn.Click += (_, _) =>
            {
                _ownerRail.CloseFlyout();
                _controller.OpenJobInspector(jid);
            };
            return btn;
        }

        private Button MakeRailProjectItem(ProjectInfo proj)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var left = new StackPanel { Margin = new Thickness(0, 0, 10, 0) };
            var title = UiTheme.MakeText(string.IsNullOrWhiteSpace(proj.Title) ? "拆单计划 #" + proj.Id : proj.Title, 13, FontWeights.Bold, UiTheme.Ink);
            title.TextTrimming = TextTrimming.CharacterEllipsis;
            left.Children.Add(title);

            var meta = UiTheme.MakeText("拆单计划 · " + proj.Parts.Count + " 项子单", 11.5, FontWeights.Normal, UiTheme.Sub);
            meta.Margin = new Thickness(0, 2, 0, 0);
            left.Children.Add(meta);
            Grid.SetColumn(left, 0);
            grid.Children.Add(left);

            var statusLbl = UiTheme.MakeText(proj.EffectivePhase, 12, FontWeights.Bold, UiTheme.Brush(0x90, 0x53, 0x23));
            statusLbl.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(statusLbl, 1);
            grid.Children.Add(statusLbl);

            var btn = UiTheme.MakeButton(grid, ButtonTone.PlainMuted, 13, new Thickness(4, 9, 4, 9), 9);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            string pid = proj.Id;
            btn.Click += (_, _) =>
            {
                _ownerRail.CloseFlyout();
                _controller.OpenProjectInspector(pid);
            };
            return btn;
        }
    }

    // ======================== V8 独立四边可拖停靠悬浮侧栏 (54×310 / 310×54) ========================

    public sealed class FloatingWindow : Window
    {
        private readonly LegionController _controller;
        private readonly string _railPrefsPath;
        private readonly string _legacyLayerPath;

        private readonly Border _capsuleBorder;
        private readonly StackPanel _capsuleContent;
        private readonly DispatcherTimer _autoHideTimer;

        private RailPanelWindow? _panelWindow;
        private SnapEdgePreviewWindow? _snapPreviewWindow;

        private RailPrefsData _prefs = new RailPrefsData();
        private string _activeMode = "";
        private string _lastCapsuleSig = "";
        private readonly Dictionary<string, Button> _tabButtons = new Dictionary<string, Button>(StringComparer.Ordinal);
        private readonly Dictionary<string, Ellipse> _roleRings = new();
        private bool _isPinned;
        private bool _isDragging;
        private Point _dragPointerOffset;
        private Point? _pressAt;
        private Button? _pressedButton;
        private bool _temporaryFront;
        private readonly DispatcherTimer _outsideClick = new() { Interval = TimeSpan.FromMilliseconds(25) };

        [DllImport("user32.dll")]
        private static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);

        [DllImport("user32.dll")]
        private static extern short GetAsyncKeyState(int key);

        private static void SetRailZOrder(Window window, bool front)
        {
            var hwnd = new WindowInteropHelper(window).Handle;
            if (hwnd == IntPtr.Zero) return;
            const uint noMoveSizeActivate = 0x0002 | 0x0001 | 0x0010;
            // HWND_TOPMOST / HWND_BOTTOM，仅移动层级，不抢焦点。
            SetWindowPos(hwnd, new IntPtr(front ? -1 : 1), 0, 0, 0, 0, noMoveSizeActivate);
        }

        internal RailPrefsData CurrentPrefs => _prefs;
        public bool IsPanelPinned => _isPinned;

        public FloatingWindow(LegionController controller)
        {
            _controller = controller;

            string appData = LegionController.GetAppDataDirectory();
            _railPrefsPath = System.IO.Path.Combine(appData, "rail-v8.json");
            _legacyLayerPath = System.IO.Path.Combine(appData, "window-layer.txt");
            LoadPreferences();

            var appIcon = UiTheme.TryAppImage("AppIcon.ico");
            if (appIcon != null) Icon = appIcon;

            Title = "河狸工坊 · 侧栏";
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            Topmost = _prefs.Topmost;
            WindowStartupLocation = WindowStartupLocation.Manual;
            SizeToContent = SizeToContent.WidthAndHeight;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;

            _capsuleContent = new StackPanel();
            _capsuleBorder = new Border
            {
                Background = UiTheme.RailCapsuleBg,
                BorderBrush = UiTheme.RailBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(26),
                Margin = new Thickness(4),
                Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(0x22, 0x16, 0x0D),
                    BlurRadius = 11,
                    ShadowDepth = 2,
                    Opacity = 0.25
                },
                Child = _capsuleContent
            };
            PreviewMouseLeftButtonDown += OnRailDown;
            PreviewMouseMove += OnRailMove;
            PreviewMouseLeftButtonUp += OnRailUp;
            LostMouseCapture += (_, e) => { if (e.OriginalSource == this) CancelDrag(); };
            _outsideClick.Tick += (_, _) => CheckOutsideClick();
            Deactivated += (_, _) => CheckOutsideClick();
            IsVisibleChanged += (_, _) =>
            {
                if (!IsVisible) { CancelDrag(); EndTemporaryFront(); }
            };
            Content = _capsuleBorder;

            _autoHideTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(260) };
            _autoHideTimer.Tick += (_, _) =>
            {
                _autoHideTimer.Stop();
                if (_isPinned || _isDragging) return;
                bool overDock = IsMouseOver;
                bool overPanel = _panelWindow != null && _panelWindow.IsVisible && _panelWindow.IsMouseOver;
                if (!overDock && !overPanel)
                {
                    CloseFlyout();
                }
            };

            MouseEnter += (_, _) =>
            {
                CancelAutoHide();
                RefreshDimOpacity();
            };
            MouseLeave += (_, _) =>
            {
                ScheduleAutoHide();
                RefreshDimOpacity();
            };

            PreviewKeyDown += (_, e) =>
            {
                if (e.Key == Key.Escape && !string.IsNullOrEmpty(_activeMode))
                {
                    e.Handled = true;
                    CloseFlyout();
                }
            };

            Loaded += (_, _) =>
            {
                RebuildCapsuleAndPanel();
                PlaceDockAtSavedEdge();
                SystemEvents.DisplaySettingsChanged += OnDisplaySettingsChanged;
            };

            DpiChanged += (_, _) => Dispatcher.InvokeAsync(PlaceDockAtSavedEdge);
            SizeChanged += (_, _) =>
            {
                if (!_isDragging && IsLoaded)
                {
                    PlaceDockAtSavedEdge();
                }
            };

            _controller.StateUpdated += OnStateChanged;

            Closed += (_, _) =>
            {
                _outsideClick.Stop();
                SystemEvents.DisplaySettingsChanged -= OnDisplaySettingsChanged;
                _controller.StateUpdated -= OnStateChanged;
                _autoHideTimer.Stop();
                CloseHelperWindows();
                _controller.CheckAllWindowsClosed();
            };
        }

        private void OnDisplaySettingsChanged(object? sender, EventArgs e)
        {
            Dispatcher.InvokeAsync(PlaceDockAtSavedEdge);
        }

        private void CloseHelperWindows()
        {
            try { _panelWindow?.Close(); } catch { }
            _panelWindow = null;
            try { _snapPreviewWindow?.Close(); } catch { }
            _snapPreviewWindow = null;
        }

        private void LoadPreferences()
        {
            var loaded = new RailPrefsData();
            try
            {
                if (File.Exists(_legacyLayerPath))
                {
                    loaded.Topmost = File.ReadAllText(_legacyLayerPath).Trim() != "normal";
                }
                if (File.Exists(_railPrefsPath))
                {
                    var parsed = JsonSerializer.Deserialize<RailPrefsData>(File.ReadAllText(_railPrefsPath));
                    if (parsed != null)
                    {
                        if (parsed.Edge is "left" or "right" or "top" or "bottom")
                            loaded.Edge = parsed.Edge;
                        loaded.Ratio = Math.Clamp(double.IsFinite(parsed.Ratio) ? parsed.Ratio : 0.5, 0.05, 0.95);
                        loaded.Compact = parsed.Compact;
                        loaded.Dim = parsed.Dim;
                        loaded.Quiet = parsed.Quiet;
                        loaded.Topmost = parsed.Topmost;
                    }
                }
            }
            catch
            {
                // 保持默认右侧紧凑停靠
            }
            _prefs = loaded;
        }

        private void SavePreferences()
        {
            try
            {
                string dir = System.IO.Path.GetDirectoryName(_railPrefsPath)!;
                Directory.CreateDirectory(dir);
                File.WriteAllText(_railPrefsPath, JsonSerializer.Serialize(_prefs));
                File.WriteAllText(_legacyLayerPath, _prefs.Topmost ? "pinned" : "normal");
            }
            catch
            {
                // 忽略偏好写入异常
            }
        }

        public void SetDockEdge(string edge)
        {
            if (edge is not ("left" or "right" or "top" or "bottom")) return;
            _prefs.Edge = edge;
            _prefs.Ratio = 0.5;
            SavePreferences();
            RebuildCapsuleAndPanel();
            PlaceDockAtSavedEdge();
        }

        public void SetCompact(bool compact)
        {
            _prefs.Compact = compact;
            SavePreferences();
            RebuildCapsuleAndPanel();
            PlaceDockAtSavedEdge();
        }

        public void SetDim(bool dim)
        {
            _prefs.Dim = dim;
            SavePreferences();
            RefreshDimOpacity();
        }

        public void SetQuiet(bool quiet)
        {
            _prefs.Quiet = quiet;
            SavePreferences();
            RebuildCapsuleAndPanel();
        }

        public void SetTopmostLayer(bool topmost)
        {
            _outsideClick.Stop();
            _temporaryFront = false;
            _prefs.Topmost = topmost;
            Topmost = topmost;
            if (_panelWindow != null) _panelWindow.Topmost = topmost;
            SavePreferences();
        }

        private void RefreshDimOpacity()
        {
            bool shouldDim = _prefs.Dim && string.IsNullOrEmpty(_activeMode) && !IsMouseOver && !_isDragging;
            _capsuleBorder.Opacity = shouldDim ? 0.58 : 1.0;
        }

        private void OnStateChanged()
        {
            RebuildCapsuleAndPanel();
        }

        private bool IsHorizontalEdge => _prefs.Edge is "top" or "bottom";

        // 构建侧栏胶囊（紧凑竖向 54×310，紧凑横向 310×54；展开型号竖向 86×382，横向 445×78）
        private void RebuildCapsuleAndPanel(bool force = false)
        {
            bool horizontal = IsHorizontalEdge;
            bool compact = _prefs.Compact;
            var st = _controller.State;
            var slots = new[] { _controller.GetRoleSlot(0), _controller.GetRoleSlot(1), _controller.GetRoleSlot(2) };

            string sig = horizontal + "|" + compact + "|" + _prefs.Quiet + "|" + st.PendingCount + "|" + st.Paused + "|" +
                         string.Join(";", slots.Select(s => s.DisplayName + ":" + s.ExtraAcceptedCount + ":" + s.StatusText + ":" + s.IsLive + ":" + s.NeedsAttention));

            if (!force && string.Equals(sig, _lastCapsuleSig, StringComparison.Ordinal) && _tabButtons.Count > 0)
            {
                UpdateTabButtonHighlights();
                RefreshDimOpacity();
                if (!string.IsNullOrEmpty(_activeMode) && _panelWindow != null && _panelWindow.IsVisible)
                {
                    _panelWindow.RenderMode(_activeMode, _isPinned);
                    PositionPanelNearDock();
                }
                return;
            }
            _lastCapsuleSig = sig;
            _tabButtons.Clear();
            _roleRings.Clear();

            var workArea = GetCurrentWorkArea();
            if (!horizontal)
            {
                _capsuleBorder.Width = compact ? 54 : 86;
                _capsuleBorder.Height = compact ? 310 : 382;
                _capsuleBorder.Padding = compact ? new Thickness(4, 4, 4, 8) : new Thickness(4, 6, 4, 8);
            }
            else
            {
                _capsuleBorder.Width = compact
                    ? Math.Min(310, Math.Max(250, workArea.Width - 16))
                    : Math.Min(445, Math.Max(310, workArea.Width - 16));
                _capsuleBorder.Height = compact ? 54 : 78;
                _capsuleBorder.Padding = new Thickness(4, 4, 8, 4);
            }

            _capsuleContent.Orientation = horizontal ? Orientation.Horizontal : Orientation.Vertical;
            _capsuleContent.HorizontalAlignment = HorizontalAlignment.Center;
            _capsuleContent.VerticalAlignment = VerticalAlignment.Center;
            _capsuleContent.Children.Clear();

            // 1. 点状拖拽把手 (.grip)
            var grip = BuildGripHandle(horizontal);
            _capsuleContent.Children.Add(grip);

            // 2. 品牌河狸图标 (#railLogo)
            var logoMark = UiTheme.MakeLogoMark(compact ? 32 : 34);
            var logoBtn = MakeRailFlatButton(logoMark, horizontal ? 36 : 38, horizontal ? 38 : 36, picked: false);
            logoBtn.ToolTip = "打开河狸工坊";
            logoBtn.Click += (_, _) =>
            {
                CloseFlyout();
                _controller.OpenManageWindow();
            };
            _capsuleContent.Children.Add(logoBtn);

            // 3. 分隔线 (.railLine)
            _capsuleContent.Children.Add(new Border
            {
                Width = horizontal ? 1 : 32,
                Height = horizontal ? 32 : 1,
                Background = UiTheme.RailDivider,
                Margin = horizontal ? new Thickness(5, 0, 5, 0) : new Thickness(0, 5, 0, 5),
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center
            });

            // 4. 三个岗位圆标：主导、执行、评审 (#railRoles)
            var rolesPanel = new StackPanel
            {
                Orientation = horizontal ? Orientation.Horizontal : Orientation.Vertical,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center
            };

            for (int i = 0; i < 3; i++)
            {
                int roleIdx = i;
                string modeKey = "role:" + i;
                bool picked = _activeMode == modeKey;
                var slot = _controller.GetRoleSlot(i);

                double coinSize = 34;
                var coin = UiTheme.MakeRoleMedallion(
                    i,
                    coinSize,
                    onDarkRail: true,
                    isSelectedOrHovered: picked,
                    isLive: slot.IsLive,
                    isAttention: slot.NeedsAttention);

                UIElement roleContent;
                double btnW;
                double btnH;

                if (compact)
                {
                    roleContent = coin;
                    btnW = 44;
                    btnH = 44;
                }
                else
                {
                    var col = new StackPanel
                    {
                        HorizontalAlignment = HorizontalAlignment.Center,
                        VerticalAlignment = VerticalAlignment.Center
                    };
                    col.Children.Add(coin);
                    string shortName = slot.ShortLabel + (slot.ExtraAcceptedCount > 0 ? " +" + slot.ExtraAcceptedCount : "");
                    var modelLbl = UiTheme.MakeText(shortName, 10.2, FontWeights.SemiBold, UiTheme.RailInk, wrap: true);
                    modelLbl.TextAlignment = TextAlignment.Center;
                    modelLbl.MaxWidth = horizontal ? 82 : 74;
                    modelLbl.MaxHeight = 24;
                    modelLbl.Margin = new Thickness(0, 3, 0, 0);
                    col.Children.Add(modelLbl);

                    roleContent = col;
                    btnW = horizontal ? 86 : 76;
                    btnH = 66;
                }

                var roleBtn = MakeRailFlatButton(roleContent, btnW, btnH, picked);
                System.Windows.Automation.AutomationProperties.SetName(roleBtn, slot.RoleTitle + " · " + slot.FullModelName + " · " + slot.StatusText);
                if (coin.Tag is Ellipse ring) _roleRings[modeKey] = ring;
                AttachRailTabInteraction(roleBtn, modeKey);
                _tabButtons[modeKey] = roleBtn;
                rolesPanel.Children.Add(roleBtn);
            }
            _capsuleContent.Children.Add(rolesPanel);

            // 5. 三个次级入口：收件箱（带待验收角标）、额度、停靠设置
            double iconBtnW = horizontal ? 32 : 42;
            double iconBtnH = horizontal ? 42 : 32;

            // 收件箱
            var inboxHost = new Grid { Width = 28, Height = 26 };
            bool inboxPicked = _activeMode == "inbox";
            inboxHost.Children.Add(UiTheme.MakeVectorIcon("inbox", 18, inboxPicked ? UiTheme.GoldTabBg : UiTheme.RailInk));
            if (st.PendingCount > 0)
            {
                var badgeLbl = UiTheme.MakeText(st.PendingCount.ToString(), 10, FontWeights.Bold, UiTheme.RailBadgeFg);
                badgeLbl.HorizontalAlignment = HorizontalAlignment.Center;
                badgeLbl.VerticalAlignment = VerticalAlignment.Center;
                var badge = new Border
                {
                    MinWidth = 16,
                    Height = 16,
                    CornerRadius = new CornerRadius(8),
                    Background = UiTheme.RailBadgeBg,
                    BorderBrush = UiTheme.Brush(0x34, 0x27, 0x1E),
                    BorderThickness = new Thickness(1.5),
                    Padding = new Thickness(3, 0, 3, 0),
                    HorizontalAlignment = HorizontalAlignment.Right,
                    VerticalAlignment = VerticalAlignment.Top,
                    Margin = new Thickness(0, -3, -4, 0),
                    Child = badgeLbl
                };
                inboxHost.Children.Add(badge);
            }
            var inboxBtn = MakeRailFlatButton(inboxHost, iconBtnW, iconBtnH, inboxPicked);
            inboxBtn.ToolTip = "任务收件箱 · " + st.InboxSummary;
            AttachRailTabInteraction(inboxBtn, "inbox");
            _tabButtons["inbox"] = inboxBtn;
            _capsuleContent.Children.Add(inboxBtn);

            // 额度
            bool quotaPicked = _activeMode == "quota";
            var quotaBtn = MakeRailFlatButton(
                UiTheme.MakeVectorIcon("quota", 18, quotaPicked ? UiTheme.GoldTabBg : UiTheme.RailInk),
                iconBtnW, iconBtnH, quotaPicked);
            quotaBtn.ToolTip = "额度明细";
            AttachRailTabInteraction(quotaBtn, "quota");
            _tabButtons["quota"] = quotaBtn;
            _capsuleContent.Children.Add(quotaBtn);

            // 设置
            bool settingsPicked = _activeMode == "settings";
            var settingsBtn = MakeRailFlatButton(
                UiTheme.MakeVectorIcon("settings", 18, settingsPicked ? UiTheme.GoldTabBg : UiTheme.RailInk),
                iconBtnW, iconBtnH, settingsPicked);
            settingsBtn.ToolTip = "停靠与显示设置";
            AttachRailTabInteraction(settingsBtn, "settings");
            _tabButtons["settings"] = settingsBtn;
            _capsuleContent.Children.Add(settingsBtn);

            RefreshDimOpacity();

            if (!string.IsNullOrEmpty(_activeMode) && _panelWindow != null && _panelWindow.IsVisible)
            {
                _panelWindow.RenderMode(_activeMode, _isPinned);
                PositionPanelNearDock();
            }
        }

        private FrameworkElement BuildGripHandle(bool horizontal)
        {
            var dots = new StackPanel
            {
                Orientation = horizontal ? Orientation.Vertical : Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center
            };
            for (int i = 0; i < 4; i++)
            {
                dots.Children.Add(new Ellipse
                {
                    Width = 3.2,
                    Height = 3.2,
                    Fill = UiTheme.BrushArgb(0xB8, 0xDD, 0xCC, 0xB9),
                    Margin = horizontal ? new Thickness(0, 1.4, 0, 1.4) : new Thickness(1.4, 0, 1.4, 0)
                });
            }

            var gripBox = new Border
            {
                Width = horizontal ? 12 : 40,
                Height = horizontal ? 40 : 12,
                Background = Brushes.Transparent,
                Cursor = Cursors.SizeAll,
                ToolTip = "拖动可停靠屏幕四边",
                Child = dots
            };

            return gripBox;
        }

        private static Button MakeRailFlatButton(UIElement content, double width, double height, bool picked)
        {
            var btn = new Button
            {
                Content = content,
                Width = width,
                Height = height,
                Cursor = Cursors.Hand,
                Background = picked ? UiTheme.RailHoverBg : Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Padding = new Thickness(0)
            };

            var tpl = new ControlTemplate(typeof(Button));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "Bd";
            bd.SetBinding(Border.BackgroundProperty, new System.Windows.Data.Binding("Background")
            {
                RelativeSource = System.Windows.Data.RelativeSource.TemplatedParent
            });
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(Math.Min(width, height) / 2.0));

            var cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BackgroundProperty, UiTheme.RailHoverBg, "Bd"));
            tpl.Triggers.Add(hover);

            btn.Template = tpl;
            return btn;
        }

        private void AttachRailTabInteraction(Button btn, string modeKey)
        {
            btn.MouseEnter += (_, _) =>
            {
                CancelAutoHide();
                if (_isPinned || _pressAt != null || _activeMode == modeKey) return;
                OpenFlyout(modeKey, pin: false);
            };

            btn.Click += (_, _) =>
            {
                if (_isDragging) return;
                if (_isPinned && _activeMode == modeKey)
                {
                    CloseFlyout();
                }
                else
                {
                    OpenFlyout(modeKey, pin: true);
                }
            };
        }

        // ======================== 悬停展开 / 点击固定 / Esc 收起 ========================

        public void CancelAutoHide() => _autoHideTimer.Stop();

        public void ScheduleAutoHide()
        {
            if (_isPinned || _isDragging || string.IsNullOrEmpty(_activeMode)) return;
            _autoHideTimer.Stop();
            _autoHideTimer.Start();
        }

        public void TogglePin()
        {
            if (string.IsNullOrEmpty(_activeMode)) return;
            _isPinned = !_isPinned;
            if (_panelWindow != null && _panelWindow.IsVisible)
            {
                _panelWindow.RenderMode(_activeMode, _isPinned);
                if (_isPinned) _panelWindow.Activate();
            }
        }

        public void OpenFlyout(string modeKey, bool pin)
        {
            CancelAutoHide();
            _activeMode = modeKey;
            _isPinned = pin;

            if (_panelWindow == null)
            {
                _panelWindow = new RailPanelWindow(this, _controller);
                _panelWindow.Deactivated += (_, _) => CheckOutsideClick();
            }

            var workArea = GetCurrentWorkArea();
            double dockW = ActualWidth > 0 ? ActualWidth : _capsuleBorder.Width + 8;
            double dockH = ActualHeight > 0 ? ActualHeight : _capsuleBorder.Height + 8;
            double maxPanelW = IsHorizontalEdge ? workArea.Width - 20 : workArea.Width - dockW - 24;
            double maxPanelH = IsHorizontalEdge ? workArea.Height - dockH - 28 : workArea.Height - 20;
            _panelWindow.SetMaxPanelDimensions(maxPanelW, maxPanelH);

            _panelWindow.Topmost = _prefs.Topmost || _temporaryFront;
            _panelWindow.ShowActivated = pin;
            _panelWindow.RenderMode(_activeMode, _isPinned);
            if (!_panelWindow.IsVisible)
            {
                _panelWindow.Show();
            }
            if (pin)
            {
                _panelWindow.Activate();
            }

            UpdateTabButtonHighlights();
            PositionPanelNearDock();
        }

        public void CloseFlyout()
        {
            CancelAutoHide();
            if (string.IsNullOrEmpty(_activeMode) && (_panelWindow == null || !_panelWindow.IsVisible))
                return;

            _activeMode = "";
            _isPinned = false;
            if (_panelWindow != null && _panelWindow.IsVisible)
            {
                _panelWindow.Hide();
            }
            UpdateTabButtonHighlights();
            RefreshDimOpacity();
        }

        private void UpdateTabButtonHighlights()
        {
            foreach (var kv in _tabButtons)
            {
                if (_roleRings.TryGetValue(kv.Key, out var ring))
                {
                    double opacity = kv.Key == _activeMode ? 1 : 0;
                    if (_prefs.Quiet) ring.Opacity = opacity;
                    else if (ring.Opacity != opacity)
                        ring.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(opacity, TimeSpan.FromMilliseconds(160)));
                }
                kv.Value.Background = string.Equals(kv.Key, _activeMode, StringComparison.Ordinal)
                    ? UiTheme.RailHoverBg
                    : Brushes.Transparent;
            }
        }

        private static Button? RailButton(DependencyObject? node)
        {
            while (node != null)
            {
                if (node is Button button) return button;
                node = node is Visual ? VisualTreeHelper.GetParent(node) : LogicalTreeHelper.GetParent(node);
            }
            return null;
        }

        // ======================== 四边停靠定位与拖拽吸附 (相距 9 · 展开不出屏) ========================

        private Rect GetCurrentWorkArea()
        {
            double cx = double.IsFinite(Left) ? Left + (ActualWidth > 0 ? ActualWidth / 2.0 : 28) : SystemParameters.WorkArea.Right - 40;
            double cy = double.IsFinite(Top) ? Top + (ActualHeight > 0 ? ActualHeight / 2.0 : 155) : SystemParameters.WorkArea.Top + 200;
            return ScreenWorkAreaHelper.GetWorkAreaForDipPoint(this, new Point(cx, cy));
        }

        private void PlaceDockAtSavedEdge()
        {
            if (_isDragging) return;
            UpdateLayout();

            var wa = GetCurrentWorkArea();
            double dw = ActualWidth > 0 ? ActualWidth : (_capsuleBorder.Width + 8);
            double dh = ActualHeight > 0 ? ActualHeight : (_capsuleBorder.Height + 8);
            double ratio = Math.Clamp(_prefs.Ratio, 0.04, 0.96);

            double x;
            double y;
            if (IsHorizontalEdge)
            {
                x = Clamp(wa.Left + wa.Width * ratio - dw / 2.0, wa.Left + 6, wa.Right - dw - 6);
                y = _prefs.Edge == "top" ? wa.Top + 6 : wa.Bottom - dh - 6;
            }
            else
            {
                x = _prefs.Edge == "left" ? wa.Left + 6 : wa.Right - dw - 6;
                y = Clamp(wa.Top + wa.Height * ratio - dh / 2.0, wa.Top + 6, wa.Bottom - dh - 6);
            }

            Left = x;
            Top = y;
            PositionPanelNearDock();
        }

        public void PositionPanelNearDock()
        {
            if (_panelWindow == null || !_panelWindow.IsVisible || string.IsNullOrEmpty(_activeMode))
                return;

            _panelWindow.UpdateLayout();
            var wa = GetCurrentWorkArea();

            double dockW = ActualWidth > 0 ? ActualWidth : (_capsuleBorder.Width + 8);
            double dockH = ActualHeight > 0 ? ActualHeight : (_capsuleBorder.Height + 8);
            double panelW = _panelWindow.ActualWidth > 0 ? _panelWindow.ActualWidth : 370;
            double panelH = _panelWindow.ActualHeight > 0 ? _panelWindow.ActualHeight : 320;

            // 视觉卡片外边距各 8（阴影安全区），使可见纸面与侧栏胶囊边缘精确相距 9 逻辑像素
            const double visualMarginCompensation = 12.0;
            const double desiredGap = 9.0;
            double stepGap = desiredGap - visualMarginCompensation;

            var anchor = new Point(dockW / 2, dockH / 2);
            if (_tabButtons.TryGetValue(_activeMode, out var button) && button.IsLoaded)
                anchor = button.TranslatePoint(new Point(button.ActualWidth / 2, button.ActualHeight / 2), this);
            double px;
            double py;

            if (IsHorizontalEdge)
            {
                px = Clamp(Left + anchor.X - panelW / 2.0, wa.Left + 4, wa.Right - panelW - 4);
                py = _prefs.Edge == "top"
                    ? Clamp(Top + dockH + stepGap, wa.Top + 4, wa.Bottom - panelH - 4)
                    : Clamp(Top - panelH - stepGap, wa.Top + 4, wa.Bottom - panelH - 4);
            }
            else
            {
                px = _prefs.Edge == "left"
                    ? Clamp(Left + dockW + stepGap, wa.Left + 4, wa.Right - panelW - 4)
                    : Clamp(Left - panelW - stepGap, wa.Left + 4, wa.Right - panelW - 4);
                py = Clamp(Top + anchor.Y - panelH / 2.0, wa.Top + 4, wa.Bottom - panelH - 4);
            }

            _panelWindow.Left = px;
            _panelWindow.Top = py;
        }

        private void OnRailDown(object sender, MouseButtonEventArgs e)
        {
            if (_pressAt != null) return;
            var cursor = ScreenWorkAreaHelper.GetCursorDipPosition(this);
            var button = RailButton(e.OriginalSource as DependencyObject);
            if (!CaptureMouse()) return;
            e.Handled = true;
            _pressAt = cursor;
            _pressedButton = button;
            _dragPointerOffset = new Point(cursor.X - Left, cursor.Y - Top);
            CancelAutoHide();
        }

        private void OnRailMove(object sender, MouseEventArgs e)
        {
            if (_pressAt == null) return;
            if (e.LeftButton != MouseButtonState.Pressed) { CancelDrag(); return; }
            e.Handled = true;
            TrackRail(ScreenWorkAreaHelper.GetCursorDipPosition(this));
        }

        private void TrackRail(Point cursor)
        {
            if (_pressAt is not Point start) return;
            if (!_isDragging)
            {
                if ((cursor - start).LengthSquared <= 16) return;
                _isDragging = true;
                _pressedButton = null;
                if (!_isPinned) CloseFlyout();
                else _panelWindow?.Hide();
                _outsideClick.Stop();
                _temporaryFront = !_prefs.Topmost;
                Topmost = true;
                SetRailZOrder(this, true);
                _capsuleBorder.BorderBrush = UiTheme.GoldTabBg;
                _capsuleBorder.BorderThickness = new Thickness(2);
            }
            var wa = ScreenWorkAreaHelper.GetWorkAreaForDipPoint(this, cursor);
            double dw = ActualWidth > 0 ? ActualWidth : (_capsuleBorder.Width + 8);
            double dh = ActualHeight > 0 ? ActualHeight : (_capsuleBorder.Height + 8);
            Left = Clamp(cursor.X - _dragPointerOffset.X, wa.Left + 2, wa.Right - dw - 2);
            Top = Clamp(cursor.Y - _dragPointerOffset.Y, wa.Top + 2, wa.Bottom - dh - 2);
            _snapPreviewWindow ??= new SnapEdgePreviewWindow();
            _snapPreviewWindow.ShowEdge(wa, FindNearestEdge(wa, cursor));
        }

        private void OnRailUp(object sender, MouseButtonEventArgs e)
        {
            if (_pressAt == null) return;
            e.Handled = true;
            var cursor = ScreenWorkAreaHelper.GetCursorDipPosition(this);
            TrackRail(cursor); // 最后一段移动可能只出现在松手事件里。
            var button = _pressedButton;
            bool click = !_isDragging && button is { IsEnabled: true, IsVisible: true }
                && button == RailButton(InputHitTest(e.GetPosition(this)) as DependencyObject);
            EndPress();
            if (click) button!.RaiseEvent(new RoutedEventArgs(Button.ClickEvent, button));
            else if (_isDragging)
            {
                var wa = ScreenWorkAreaHelper.GetWorkAreaForDipPoint(this, cursor);
                _prefs.Edge = FindNearestEdge(wa, cursor);
                _prefs.Ratio = _prefs.Edge is "left" or "right"
                    ? Clamp((cursor.Y - wa.Top) / Math.Max(1, wa.Height), 0.05, 0.95)
                    : Clamp((cursor.X - wa.Left) / Math.Max(1, wa.Width), 0.05, 0.95);
                SavePreferences();
                FinishDrag();
            }
        }

        private void EndPress()
        {
            _pressAt = null;
            _pressedButton = null;
            if (IsMouseCaptured) ReleaseMouseCapture();
        }

        private void CancelDrag()
        {
            if (_pressAt == null) return;
            EndPress();
            if (_isDragging) FinishDrag();
        }

        private void FinishDrag()
        {
            _isDragging = false;
            _capsuleBorder.BorderBrush = UiTheme.RailBorder;
            _capsuleBorder.BorderThickness = new Thickness(1);
            _snapPreviewWindow?.Hide();
            RebuildCapsuleAndPanel();
            PlaceDockAtSavedEdge();
            if (_isPinned && _panelWindow != null && IsVisible)
            {
                _panelWindow.Topmost = Topmost;
                _panelWindow.ShowActivated = false;
                _panelWindow.Show();
                PositionPanelNearDock();
            }
            if (_temporaryFront) _outsideClick.Start();
        }

        // 仅临时前置期间检查鼠标键，不截获其他应用的点击或键盘输入。
        private void CheckOutsideClick()
        {
            if (!_temporaryFront || _pressAt != null || _isDragging) return;
            if (GetAsyncKeyState(1) >= 0 && GetAsyncKeyState(2) >= 0 && GetAsyncKeyState(4) >= 0) return;
            if (IsMouseOver || _panelWindow is { IsVisible: true, IsMouseOver: true }) return;
            EndTemporaryFront();
        }

        private void EndTemporaryFront()
        {
            if (!_temporaryFront) return;
            _temporaryFront = false;
            _outsideClick.Stop();
            Topmost = _prefs.Topmost;
            if (_panelWindow != null) _panelWindow.Topmost = Topmost;
            if (Topmost || !IsVisible) return;
            SetRailZOrder(this, false);
            if (_panelWindow is { IsVisible: true }) SetRailZOrder(_panelWindow, false);
        }

        private static string FindNearestEdge(Rect wa, Point pt)
        {
            double dLeft = Math.Abs(pt.X - wa.Left);
            double dRight = Math.Abs(wa.Right - pt.X);
            double dTop = Math.Abs(pt.Y - wa.Top);
            double dBottom = Math.Abs(wa.Bottom - pt.Y);

            string best = "right";
            double min = dRight;
            if (dLeft < min) { min = dLeft; best = "left"; }
            if (dTop < min) { min = dTop; best = "top"; }
            if (dBottom < min) { best = "bottom"; }
            return best;
        }

        private static double Clamp(double val, double min, double max)
        {
            if (max < min) return min;
            return Math.Max(min, Math.Min(max, val));
        }
    }
}
