#nullable enable
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Data;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

namespace BeaverWorkshop
{
    public enum ButtonTone
    {
        PrimaryDark,
        PrimaryGold,
        PrimaryBlue,
        PrimaryGreen,
        SoftBlue,
        SoftGreen,
        SoftWarn,
        Secondary,
        NavTab,
        NavTabActive,
        FilterPill,
        FilterPillActive,
        PlainLink,
        PlainBlue,
        PlainMuted,
        DangerPlain,
        TrackItem,
        TrackActiveWhite,
        TrackActiveBlue
    }

    public static class UiTheme
    {
        public static readonly FontFamily FontMain =
            new FontFamily("Microsoft YaHei UI, Microsoft YaHei, PingFang SC, Segoe UI");

        public static readonly FontFamily FontDisplay =
            new FontFamily("SimSun, NSimSun, Songti SC, Microsoft YaHei UI");

        // V8 核心纸面与暖棕配色（米白、暖黄、鼠尾草绿、深棕）
        public static readonly SolidColorBrush PageBg = Brush(0xF6, 0xF0, 0xE3);
        public static readonly SolidColorBrush CardBg = Brush(0xFF, 0xFD, 0xF7);
        public static readonly SolidColorBrush TopBarBg = Brush(0xFF, 0xFD, 0xF6);
        public static readonly SolidColorBrush MilkBg = Brush(0xFF, 0xFA, 0xF0);
        public static readonly SolidColorBrush CardBorder = Brush(0xCD, 0xBB, 0x9F);
        public static readonly SolidColorBrush StrongBorder = Brush(0xB1, 0x99, 0x71);
        public static readonly SolidColorBrush MenuBorder = Brush(0xBC, 0x9C, 0x6F);
        public static readonly SolidColorBrush DashedLine = Brush(0xD8, 0xCB, 0xB8);
        public static readonly SolidColorBrush Line = Brush(0xE1, 0xD7, 0xC6);

        public static readonly SolidColorBrush Ink = Brush(0x30, 0x2A, 0x22);
        public static readonly SolidColorBrush DeepBrown = Brush(0x33, 0x29, 0x1F);
        public static readonly SolidColorBrush DeepBrownHover = Brush(0x4C, 0x3C, 0x2D);
        public static readonly SolidColorBrush Sub = Brush(0x67, 0x5E, 0x51);
        public static readonly SolidColorBrush Note = Brush(0x5C, 0x50, 0x41);
        public static readonly SolidColorBrush LinkBrown = Brush(0x79, 0x51, 0x2E);

        // 暖黄与鼠尾草绿主色块
        public static readonly SolidColorBrush GoldCardBg = Brush(0xFF, 0xE3, 0xA2);
        public static readonly SolidColorBrush GoldCardBorder = Brush(0xB5, 0x8F, 0x48);
        public static readonly SolidColorBrush GoldTabBg = Brush(0xFF, 0xDC, 0x8A);
        public static readonly SolidColorBrush GoldSelectBg = Brush(0xFF, 0xE2, 0xA0);
        public static readonly SolidColorBrush GoldHoverBg = Brush(0xFF, 0xF6, 0xDF);
        public static readonly SolidColorBrush GoldSoftCircle = Brush(0xFF, 0xED, 0xC3);

        public static readonly SolidColorBrush SageCardBg = Brush(0xDE, 0xEB, 0xDF);
        public static readonly SolidColorBrush SageCardBorder = Brush(0x91, 0xA6, 0x8F);
        public static readonly SolidColorBrush SageFg = Brush(0x28, 0x60, 0x52);
        public static readonly SolidColorBrush BasisBg = Brush(0xED, 0xF3, 0xE8);
        public static readonly SolidColorBrush BasisFg = Brush(0x2F, 0x5D, 0x41);

        // 三岗圆标与岗位徽章配色
        public static readonly SolidColorBrush LeadCoinBg = Brush(0xFF, 0xDB, 0x8E);
        public static readonly SolidColorBrush LeadCoinRim = Brush(0xD1, 0xA3, 0x54);
        public static readonly SolidColorBrush LeadTagBg = Brush(0xFA, 0xEA, 0xD4);
        public static readonly SolidColorBrush LeadTagFg = Brush(0x84, 0x47, 0x24);

        public static readonly SolidColorBrush WorkCoinBg = Brush(0xCE, 0xE7, 0xD5);
        public static readonly SolidColorBrush WorkCoinRim = Brush(0x80, 0xA8, 0x91);
        public static readonly SolidColorBrush WorkTagBg = Brush(0xE0, 0xEE, 0xE6);
        public static readonly SolidColorBrush WorkTagFg = Brush(0x29, 0x5E, 0x4D);

        public static readonly SolidColorBrush ReviewCoinBg = Brush(0xE5, 0xD7, 0xF3);
        public static readonly SolidColorBrush ReviewCoinRim = Brush(0xAC, 0x8D, 0xC2);
        public static readonly SolidColorBrush ReviewTagBg = Brush(0xEF, 0xE6, 0xF5);
        public static readonly SolidColorBrush ReviewTagFg = Brush(0x73, 0x50, 0x8B);

        // 侧栏深棕胶囊配色
        public static readonly LinearGradientBrush RailCapsuleBg = MakeLinearBrush(
            Color.FromRgb(0x49, 0x39, 0x2D),
            Color.FromRgb(0x30, 0x26, 0x21));
        public static readonly SolidColorBrush RailBorder = Brush(0x5B, 0x48, 0x3A);
        public static readonly SolidColorBrush RailInk = Brush(0xFF, 0xF5, 0xE3);
        public static readonly SolidColorBrush RailDivider = BrushArgb(0x30, 0xFF, 0xF2, 0xD3);
        public static readonly SolidColorBrush RailHoverBg = BrushArgb(0x24, 0xFF, 0xF7, 0xE5);
        public static readonly SolidColorBrush RailLiveDot = Brush(0x86, 0xE3, 0xB7);
        public static readonly SolidColorBrush RailAttentionDot = Brush(0xFF, 0xBB, 0x49);
        public static readonly SolidColorBrush RailBadgeBg = Brush(0xFF, 0xDA, 0x82);
        public static readonly SolidColorBrush RailBadgeFg = Brush(0x38, 0x27, 0x16);

        // 纸面与控件状态色
        public static readonly SolidColorBrush ShadeBg = Brush(0xF5, 0xED, 0xDF);
        public static readonly SolidColorBrush PaperBoxBg = Brush(0xF5, 0xEC, 0xD9);
        public static readonly SolidColorBrush HoverRowBg = Brush(0xFA, 0xF4, 0xE6);
        public static readonly SolidColorBrush InputBg = Brush(0xFF, 0xFC, 0xF5);
        public static readonly SolidColorBrush InputDisabledBg = Brush(0xF4, 0xEF, 0xE5);
        public static readonly SolidColorBrush InputBorder = Brush(0xC9, 0xB1, 0x8F);
        public static readonly SolidColorBrush InputHoverBorder = Brush(0xAC, 0x79, 0x33);

        // 兼容旧命名的辅助画刷（升级为 V8 纸面色系）
        public static readonly SolidColorBrush RoleCardBg = Brush(0xF6, 0xF1, 0xE6);
        public static readonly SolidColorBrush ProtectBg = Brush(0xF6, 0xF1, 0xE6);
        public static readonly SolidColorBrush ProtectFg = Brush(0x66, 0x58, 0x3E);
        public static readonly SolidColorBrush V4Green = Brush(0x28, 0x60, 0x52);
        public static readonly SolidColorBrush V4GreenHover = Brush(0x1E, 0x4D, 0x41);
        public static readonly SolidColorBrush SoftBlueFg = Brush(0x30, 0x5B, 0x76);
        public static readonly SolidColorBrush SoftBlueBg = Brush(0xE3, 0xED, 0xF1);
        public static readonly SolidColorBrush SoftBlueHover = Brush(0xD3, 0xE3, 0xEA);
        public static readonly SolidColorBrush FloatBg = MilkBg;
        public static readonly SolidColorBrush FloatBorder = Brush(0xBC, 0xA0, 0x7A);
        public static readonly SolidColorBrush FloatLine = Brush(0xE2, 0xD7, 0xC5);
        public static readonly SolidColorBrush TableHeadBg = Brush(0xF6, 0xF0, 0xE3);
        public static readonly SolidColorBrush TableHeadFg = Brush(0x67, 0x5E, 0x51);

        public static readonly SolidColorBrush Blue = Brush(0x33, 0x29, 0x1F);
        public static readonly SolidColorBrush BlueHover = Brush(0x4C, 0x3C, 0x2D);
        public static readonly SolidColorBrush BlueSoftBg = Brush(0xFA, 0xF1, 0xDC);
        public static readonly SolidColorBrush BlueSoftBorder = Brush(0xD8, 0xB9, 0x73);

        public static readonly SolidColorBrush TrackBg = Brush(0xF1, 0xE7, 0xD6);
        public static readonly SolidColorBrush MeterTrack = Brush(0xEA, 0xE5, 0xD8);
        public static readonly SolidColorBrush MeterFill = Brush(0x54, 0x87, 0x6E);

        public static readonly SolidColorBrush SwitchOn = Brush(0x46, 0x84, 0x6E);
        public static readonly SolidColorBrush SwitchOff = Brush(0xCF, 0xBF, 0xAA);

        public static readonly SolidColorBrush GreenFg = Brush(0x24, 0x60, 0x44);
        public static readonly SolidColorBrush GreenBg = Brush(0xDF, 0xEE, 0xE1);
        public static readonly SolidColorBrush ReturnedFg = Brush(0x30, 0x5B, 0x76);
        public static readonly SolidColorBrush ReturnedBg = Brush(0xE3, 0xED, 0xF1);
        public static readonly SolidColorBrush BusyFg = Brush(0x74, 0x55, 0x16);
        public static readonly SolidColorBrush BusyBg = Brush(0xFF, 0xF1, 0xC5);
        public static readonly SolidColorBrush WarnFg = Brush(0x96, 0x48, 0x1F);
        public static readonly SolidColorBrush WarnBg = Brush(0xFB, 0xEF, 0xD9);
        public static readonly SolidColorBrush WarnBorder = Brush(0xE2, 0xC3, 0x91);
        public static readonly SolidColorBrush IssueFg = Brush(0x99, 0x41, 0x18);
        public static readonly SolidColorBrush IssueBg = Brush(0xFE, 0xE4, 0xCB);
        public static readonly SolidColorBrush ErrFg = Brush(0xA6, 0x2B, 0x17);
        public static readonly SolidColorBrush ErrBg = Brush(0xFC, 0xEC, 0xE8);
        public static readonly SolidColorBrush ErrBorder = Brush(0xE8, 0xB4, 0xA8);
        public static readonly SolidColorBrush Backdrop = BrushArgb(0x52, 0x2B, 0x20, 0x19);

        private static readonly Dictionary<string, BitmapImage?> ImageCache =
            new Dictionary<string, BitmapImage?>(StringComparer.OrdinalIgnoreCase);

        private static readonly string[] RoleImageFiles = { "Lead.png", "Work.png", "Review.png" };
        public static readonly string[] RoleTitles = { "主导", "执行", "评审" };
        public static readonly string[] RoleKeys = { "lead", "work", "review" };

        public static SolidColorBrush Brush(byte r, byte g, byte b)
        {
            var br = new SolidColorBrush(Color.FromRgb(r, g, b));
            br.Freeze();
            return br;
        }

        public static SolidColorBrush BrushArgb(byte a, byte r, byte g, byte b)
        {
            var br = new SolidColorBrush(Color.FromArgb(a, r, g, b));
            br.Freeze();
            return br;
        }

        private static LinearGradientBrush MakeLinearBrush(Color from, Color to)
        {
            var lg = new LinearGradientBrush(from, to, 135.0);
            lg.Freeze();
            return lg;
        }

        // 安全读取嵌入资源或同目录图片：图片尚未嵌入时返回 null，绝不抛异常，由调用方优雅回退文字
        public static BitmapImage? TryAppImage(string file)
        {
            if (string.IsNullOrWhiteSpace(file)) return null;
            if (ImageCache.TryGetValue(file, out var cached)) return cached;

            BitmapImage? loaded = null;
            try
            {
                var packUri = new Uri("pack://application:,,,/" + file, UriKind.Absolute);
                var streamInfo = Application.GetResourceStream(packUri);
                if (streamInfo != null && streamInfo.Stream != null)
                {
                    using (streamInfo.Stream)
                    {
                        var bmp = new BitmapImage();
                        bmp.BeginInit();
                        bmp.CacheOption = BitmapCacheOption.OnLoad;
                        bmp.StreamSource = streamInfo.Stream;
                        bmp.EndInit();
                        bmp.Freeze();
                        loaded = bmp;
                    }
                }
            }
            catch
            {
                loaded = null;
            }

            if (loaded == null)
            {
                try
                {
                    string localPath = System.IO.Path.Combine(AppContext.BaseDirectory, file);
                    if (File.Exists(localPath))
                    {
                        var bmp = new BitmapImage();
                        bmp.BeginInit();
                        bmp.CacheOption = BitmapCacheOption.OnLoad;
                        bmp.UriSource = new Uri(localPath, UriKind.Absolute);
                        bmp.EndInit();
                        bmp.Freeze();
                        loaded = bmp;
                    }
                }
                catch
                {
                    loaded = null;
                }
            }

            ImageCache[file] = loaded;
            return loaded;
        }

        public static BitmapImage? AppImage(string file) => TryAppImage(file);

        public static FrameworkElement MakeLogoMark(double size)
        {
            var img = TryAppImage("Brand.png");
            if (img != null)
            {
                var mark = new Image
                {
                    Width = size,
                    Height = size,
                    Source = img,
                    Stretch = Stretch.Uniform,
                    VerticalAlignment = VerticalAlignment.Center,
                    HorizontalAlignment = HorizontalAlignment.Center
                };
                RenderOptions.SetBitmapScalingMode(mark, BitmapScalingMode.HighQuality);
                return mark;
            }

            var fallbackText = MakeText("河狸", Math.Max(10, size * 0.34), FontWeights.Bold, Ink);
            fallbackText.HorizontalAlignment = HorizontalAlignment.Center;
            fallbackText.VerticalAlignment = VerticalAlignment.Center;
            return new Border
            {
                Width = size,
                Height = size,
                CornerRadius = new CornerRadius(Math.Max(7, size * 0.26)),
                Background = LeadCoinBg,
                BorderBrush = LeadCoinRim,
                BorderThickness = new Thickness(1),
                VerticalAlignment = VerticalAlignment.Center,
                Child = fallbackText
            };
        }

        // 三岗圆标（有 Lead.png / Work.png / Review.png 时渲染圆形头像，无图时清晰展示角色文字）
        public static FrameworkElement MakeRoleMedallion(
            int roleIndex,
            double diameter = 49,
            bool onDarkRail = false,
            bool isSelectedOrHovered = false,
            bool isLive = false,
            bool isAttention = false)
        {
            int idx = Math.Clamp(roleIndex, 0, 2);
            SolidColorBrush coinBg = idx == 0 ? LeadCoinBg : idx == 1 ? WorkCoinBg : ReviewCoinBg;
            SolidColorBrush coinRim = idx == 0 ? LeadCoinRim : idx == 1 ? WorkCoinRim : ReviewCoinRim;
            SolidColorBrush textFg = idx == 0 ? LeadTagFg : idx == 1 ? WorkTagFg : ReviewTagFg;
            string roleTitle = RoleTitles[idx];
            string file = RoleImageFiles[idx];

            var root = new Grid
            {
                Width = diameter,
                Height = diameter,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center
            };

            if (onDarkRail)
            {
                var ring = new Ellipse
                {
                    Opacity = isSelectedOrHovered ? 1 : 0,
                    Width = diameter + 5,
                    Height = diameter + 5,
                    Margin = new Thickness(-2.5),
                    Stroke = coinBg,
                    StrokeThickness = 2,
                    IsHitTestVisible = false
                };
                root.Tag = ring;
                root.Children.Add(ring);
            }

            var coinBorder = new Border
            {
                Width = diameter,
                Height = diameter,
                CornerRadius = new CornerRadius(diameter / 2.0),
                Background = coinBg,
                BorderBrush = onDarkRail ? Brush(0x38, 0x2B, 0x24) : coinRim,
                BorderThickness = new Thickness(onDarkRail ? 1.5 : 1.0),
                ClipToBounds = true
            };

            var bmp = TryAppImage(file);
            if (bmp != null)
            {
                var image = new Image
                {
                    Source = bmp,
                    Stretch = Stretch.UniformToFill,
                    Width = diameter - 2,
                    Height = diameter - 2,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center
                };
                image.Clip = new EllipseGeometry(
                    new Point((diameter - 2) / 2.0, (diameter - 2) / 2.0),
                    (diameter - 2) / 2.0,
                    (diameter - 2) / 2.0);
                RenderOptions.SetBitmapScalingMode(image, BitmapScalingMode.HighQuality);
                coinBorder.Child = image;
            }
            else
            {
                double fontSize = diameter <= 36 ? 10.5 : (diameter <= 44 ? 12.0 : 13.0);
                var label = MakeText(roleTitle, fontSize, FontWeights.Bold, textFg);
                label.HorizontalAlignment = HorizontalAlignment.Center;
                label.VerticalAlignment = VerticalAlignment.Center;
                coinBorder.Child = label;
            }

            root.Children.Add(coinBorder);

            if (!onDarkRail)
            {
                root.Children.Add(new Ellipse
                {
                    Width = diameter,
                    Height = diameter,
                    Stroke = coinRim,
                    StrokeThickness = 1,
                    IsHitTestVisible = false
                });
            }

            if (isLive || isAttention)
            {
                double dotSize = diameter <= 36 ? 9 : 11;
                var dot = new Border
                {
                    Width = dotSize,
                    Height = dotSize,
                    CornerRadius = new CornerRadius(dotSize / 2.0),
                    Background = isLive ? RailLiveDot : RailAttentionDot,
                    BorderBrush = onDarkRail ? Brush(0x38, 0x2B, 0x24) : CardBg,
                    BorderThickness = new Thickness(2),
                    HorizontalAlignment = HorizontalAlignment.Right,
                    VerticalAlignment = VerticalAlignment.Top,
                    Margin = new Thickness(0, -1, -1, 0),
                    IsHitTestVisible = false
                };
                root.Children.Add(dot);
            }

            return root;
        }

        // 横幅 Crew.png（无图时回退三岗圆标与“河狸工坊 · 三岗协作”文字横幅）
        public static FrameworkElement MakeCrewBanner(double maxWidth = 210)
        {
            var bmp = TryAppImage("Crew.png");
            if (bmp != null)
            {
                var img = new Image
                {
                    Source = bmp,
                    MaxWidth = maxWidth,
                    MaxHeight = 128,
                    Stretch = Stretch.Uniform,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    Margin = new Thickness(0, 0, 0, 6)
                };
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                return img;
            }

            var coins = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 2, 0, 6)
            };
            for (int i = 0; i < 3; i++)
            {
                var c = MakeRoleMedallion(i, 38);
                c.Margin = new Thickness(4, 0, 4, 0);
                coins.Children.Add(c);
            }

            var text = MakeText("河狸工坊 · 主导 / 执行 / 评审", 12, FontWeights.SemiBold, WarnFg);
            text.HorizontalAlignment = HorizontalAlignment.Center;

            var box = new StackPanel
            {
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 2, 0, 8)
            };
            box.Children.Add(coins);
            box.Children.Add(text);
            return box;
        }

        public static Border MakeRoleBadge(int roleIndex, string? suffix = null)
        {
            int idx = Math.Clamp(roleIndex, 0, 2);
            SolidColorBrush bg = idx == 0 ? LeadTagBg : idx == 1 ? WorkTagBg : ReviewTagBg;
            SolidColorBrush fg = idx == 0 ? LeadTagFg : idx == 1 ? WorkTagFg : ReviewTagFg;
            string iconKey = idx == 0 ? "lead" : idx == 1 ? "work" : "review";

            var row = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center
            };
            var icon = MakeVectorIcon(iconKey, 13, fg);
            icon.Margin = new Thickness(0, 0, 4, 0);
            row.Children.Add(icon);
            row.Children.Add(MakeText(RoleTitles[idx] + (string.IsNullOrEmpty(suffix) ? "" : suffix), 12.5, FontWeights.SemiBold, fg));

            return new Border
            {
                Background = bg,
                CornerRadius = new CornerRadius(7),
                Padding = new Thickness(8, 4, 8, 4),
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Left,
                Child = row
            };
        }

        // 轻量纯矢量图标（避免依赖外部字体，高清缩放不糊）
        public static FrameworkElement MakeVectorIcon(string name, double size, Brush stroke)
        {
            string data = name switch
            {
                "lead" => "M 3,13 L 4.5,6 L 8,9.5 L 12,4.5 L 16,9.5 L 19.5,6 L 21,13 Z M 4,16 L 20,16",
                "work" => "M 13,2 L 5,13 L 11.5,13 L 10.5,22 L 19,11 L 12.5,11 Z",
                "review" => "M 12,2.5 L 19,5.5 L 19,11.5 C 19,16.5 15.8,20 12,21.5 C 8.2,20 5,16.5 5,11.5 L 5,5.5 Z M 8.8,12 L 11,14.2 L 15.5,9.5",
                "inbox" => "M 3.5,13 L 6.5,5.5 L 17.5,5.5 L 20.5,13 L 20.5,18.5 L 3.5,18.5 Z M 3.5,13 L 8.5,13 C 8.5,14.8 10,16 12,16 C 14,16 15.5,14.8 15.5,13 L 20.5,13",
                "quota" => "M 12,3 A 9,9 0 1 1 3,12 A 9,9 0 0 1 12,3 Z M 12,3 L 12,12 L 19.5,16.5",
                "settings" => "M 12,8.5 A 3.5,3.5 0 1 1 8.5,12 A 3.5,3.5 0 0 1 12,8.5 Z M 12,2.5 L 13.4,5.2 L 16.4,4.3 L 17.7,5.6 L 16.8,8.6 L 19.5,10 L 19.5,14 L 16.8,15.4 L 17.7,18.4 L 16.4,19.7 L 13.4,18.8 L 12,21.5 L 10.6,18.8 L 7.6,19.7 L 6.3,18.4 L 7.2,15.4 L 4.5,14 L 4.5,10 L 7.2,8.6 L 6.3,5.6 L 7.6,4.3 L 10.6,5.2 Z",
                "pin" => "M 9,3.5 L 15,3.5 L 14,9.5 L 17,12.5 L 7,12.5 L 10,9.5 Z M 12,12.5 L 12,20.5",
                "close" => "M 6,6 L 18,18 M 18,6 L 6,18",
                "book" => "M 4,5.5 C 4,4.5 5,4 6.5,4 L 12,4 L 12,19.5 L 6.5,19.5 C 5,19.5 4,20 4,20.5 Z M 20,5.5 C 20,4.5 19,4 17.5,4 L 12,4 L 12,19.5 L 17.5,19.5 C 19,19.5 20,20 20,20.5 Z",
                "info" => "M 12,3 A 9,9 0 1 1 3,12 A 9,9 0 0 1 12,3 Z M 12,10.5 L 12,16.5 M 12,7.2 L 12.05,7.2",
                "group" => "M 4,6 L 11,6 L 11,11 L 4,11 Z M 13,6 L 20,6 L 20,11 L 13,11 Z M 8.5,14 L 15.5,14 L 15.5,19 L 8.5,19 Z",
                "list" => "M 6,4 L 18,4 L 18,20 L 6,20 Z M 9,8.5 L 15,8.5 M 9,12.5 L 15,12.5 M 9,16.5 L 13,16.5",
                "star" => "M 12,3 L 14.6,8.6 L 20.8,9.4 L 16.2,13.7 L 17.4,19.8 L 12,16.8 L 6.6,19.8 L 7.8,13.7 L 3.2,9.4 L 9.4,8.6 Z",
                _ => "M 5,12 L 19,12 M 13,6 L 19,12 L 13,18"
            };

            var path = new System.Windows.Shapes.Path
            {
                Data = Geometry.Parse(data),
                Stroke = stroke,
                StrokeThickness = 1.8,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round,
                Stretch = Stretch.Uniform,
                Width = size,
                Height = size,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center
            };

            return new Grid
            {
                Width = size,
                Height = size,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center,
                Children = { path }
            };
        }

        public static (SolidColorBrush Bg, SolidColorBrush Fg, string Icon) GetAvatarPalette(string family, string name)
        {
            string key = (family + " " + name).ToLowerInvariant();
            string icon = BuildShortIcon(name, family);
            if (key.Contains("gpt") || key.Contains("openai") || key.Contains("codex") || key.Contains("o1") || key.Contains("o3"))
                return (Brush(0xDE, 0xEE, 0xE2), Brush(0x23, 0x5F, 0x47), icon);
            if (key.Contains("claude") || key.Contains("anthropic"))
                return (Brush(0xEF, 0xE6, 0xF5), Brush(0x73, 0x50, 0x8B), icon);
            if (key.Contains("gemini") || key.Contains("google"))
                return (Brush(0xFF, 0xE8, 0xB3), Brush(0x82, 0x4E, 0x18), icon);
            if (key.Contains("deepseek"))
                return (Brush(0xE3, 0xED, 0xF1), Brush(0x30, 0x5B, 0x76), icon);
            if (key.Contains("qwen") || key.Contains("千问") || key.Contains("通义") || key.Contains("kimi") || key.Contains("glm"))
                return (Brush(0xF6, 0xE9, 0xD5), Brush(0x7C, 0x4A, 0x21), icon);
            return (Brush(0xF3, 0xEB, 0xDA), Brush(0x6D, 0x4C, 0x29), icon);
        }

        private static string BuildShortIcon(string name, string family)
        {
            string src = !string.IsNullOrWhiteSpace(name) ? name.Trim() : family.Trim();
            if (string.IsNullOrEmpty(src)) return "狸";
            char first = src[0];
            return first > 127 ? first.ToString() : char.ToUpperInvariant(first).ToString();
        }

        public static TextBlock MakeText(
            string text,
            double size = 14,
            FontWeight? weight = null,
            Brush? fg = null,
            bool wrap = false,
            bool displayFont = false)
        {
            return new TextBlock
            {
                Text = text,
                FontFamily = displayFont ? FontDisplay : FontMain,
                FontSize = size,
                FontWeight = weight ?? FontWeights.Normal,
                Foreground = fg ?? Ink,
                TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap,
                VerticalAlignment = VerticalAlignment.Center
            };
        }

        public static TextBox MakeTextBox(string initial = "", bool multiline = false, double minHeight = 38)
        {
            var tb = new TextBox
            {
                Text = initial,
                FontFamily = FontMain,
                FontSize = 13.5,
                Foreground = Ink,
                CaretBrush = Ink,
                Background = InputBg,
                BorderBrush = InputBorder,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(11, 8, 11, 8),
                MinHeight = minHeight,
                AcceptsReturn = multiline,
                TextWrapping = multiline ? TextWrapping.Wrap : TextWrapping.NoWrap,
                VerticalContentAlignment = multiline ? VerticalAlignment.Top : VerticalAlignment.Center,
                VerticalScrollBarVisibility = multiline ? ScrollBarVisibility.Auto : ScrollBarVisibility.Hidden
            };

            var tpl = new ControlTemplate(typeof(TextBox));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "Bd";
            bd.SetBinding(Border.BackgroundProperty, new Binding("Background") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderBrushProperty, new Binding("BorderBrush") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderThicknessProperty, new Binding("BorderThickness") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(10));

            var host = new FrameworkElementFactory(typeof(ScrollViewer));
            host.Name = "PART_ContentHost";
            host.SetValue(FrameworkElement.MarginProperty, new Thickness(0));
            bd.AppendChild(host);
            tpl.VisualTree = bd;

            var focusTrigger = new Trigger { Property = UIElement.IsKeyboardFocusWithinProperty, Value = true };
            focusTrigger.Setters.Add(new Setter(Border.BorderBrushProperty, InputHoverBorder, "Bd"));
            focusTrigger.Setters.Add(new Setter(Border.BackgroundProperty, CardBg, "Bd"));
            tpl.Triggers.Add(focusTrigger);

            var disableTrigger = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            disableTrigger.Setters.Add(new Setter(Border.BackgroundProperty, InputDisabledBg, "Bd"));
            disableTrigger.Setters.Add(new Setter(UIElement.OpacityProperty, 0.72));
            tpl.Triggers.Add(disableTrigger);

            tb.Template = tpl;
            return tb;
        }

        public static Border MakePaperCard(UIElement child, Thickness? padding = null, double radius = 17, Brush? bg = null, Brush? border = null)
        {
            return new Border
            {
                Background = bg ?? CardBg,
                BorderBrush = border ?? CardBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(radius),
                Padding = padding ?? new Thickness(20),
                Child = child
            };
        }

        public static Border MakeNoteBanner(string text, string? boldPrefix = null, bool isWarning = false)
        {
            var sp = new StackPanel();
            if (!string.IsNullOrWhiteSpace(boldPrefix))
            {
                var head = MakeText(boldPrefix, 13, FontWeights.SemiBold, isWarning ? WarnFg : Ink, wrap: true);
                head.Margin = new Thickness(0, 0, 0, 2);
                sp.Children.Add(head);
            }
            if (!string.IsNullOrWhiteSpace(text))
            {
                var body = MakeText(text, 12.5, FontWeights.Normal, isWarning ? WarnFg : Note, wrap: true);
                body.LineHeight = 19;
                sp.Children.Add(body);
            }

            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var icon = MakeVectorIcon("info", 15, isWarning ? WarnFg : LinkBrown);
            icon.VerticalAlignment = VerticalAlignment.Top;
            icon.Margin = new Thickness(0, 2, 9, 0);
            Grid.SetColumn(icon, 0);
            Grid.SetColumn(sp, 1);
            grid.Children.Add(icon);
            grid.Children.Add(sp);

            return new Border
            {
                Background = isWarning ? WarnBg : BlueSoftBg,
                BorderBrush = isWarning ? WarnBorder : Line,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(11),
                Padding = new Thickness(12, 10, 12, 10),
                Child = grid
            };
        }

        public static Border MakeStatusPill(string phaseText)
        {
            string label = string.IsNullOrWhiteSpace(phaseText) ? "未知" : phaseText;
            SolidColorBrush bg;
            SolidColorBrush fg;

            if (label is "已验收" or "已核查")
            {
                bg = GreenBg;
                fg = GreenFg;
            }
            else if (IsRunningStatus(label) || label is "已请求" or "已接单" or "执行中" or "待派发" or "待合并")
            {
                bg = BusyBg;
                fg = BusyFg;
            }
            else if (IsPendingResolveStatus(label) || label is "待返工" or "需返工" or "需处理" or "需核对" or "待补做" or "异构未核实" ||
                     label.Contains("败", StringComparison.Ordinal) || label.Contains("错", StringComparison.Ordinal) || label.Contains("取消", StringComparison.Ordinal))
            {
                bg = IssueBg;
                fg = IssueFg;
            }
            else
            {
                bg = ReturnedBg;
                fg = ReturnedFg;
            }

            return new Border
            {
                Background = bg,
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(10, 4, 10, 4),
                VerticalAlignment = VerticalAlignment.Center,
                Child = MakeText(label, 12, FontWeights.SemiBold, fg)
            };
        }

        public static Button MakeButton(
            object content,
            ButtonTone tone = ButtonTone.Secondary,
            double fontSize = 13.5,
            Thickness? padding = null,
            double cornerRadius = 18)
        {
            var btn = new Button
            {
                Content = content,
                FontFamily = FontMain,
                FontSize = fontSize,
                Cursor = Cursors.Hand,
                Padding = padding ?? new Thickness(15, 7, 15, 7)
            };
            ApplyButtonTone(btn, tone, cornerRadius);
            return btn;
        }

        public static void ApplyButtonTone(Button btn, ButtonTone tone, double cornerRadius = 18)
        {
            Brush bg;
            Brush hoverBg;
            Brush fg;
            Brush border;
            Thickness borderThickness = new Thickness(1);
            FontWeight weight = FontWeights.SemiBold;

            switch (tone)
            {
                case ButtonTone.PrimaryDark:
                case ButtonTone.PrimaryBlue:
                    bg = DeepBrown;
                    hoverBg = DeepBrownHover;
                    fg = Brush(0xFF, 0xFD, 0xF8);
                    border = DeepBrown;
                    break;
                case ButtonTone.PrimaryGold:
                    bg = Brush(0xFF, 0xCE, 0x65);
                    hoverBg = Brush(0xF6, 0xC1, 0x50);
                    fg = Ink;
                    border = Brush(0xAD, 0x83, 0x32);
                    break;
                case ButtonTone.PrimaryGreen:
                    bg = V4Green;
                    hoverBg = V4GreenHover;
                    fg = Brushes.White;
                    border = V4Green;
                    break;
                case ButtonTone.SoftGreen:
                    bg = Brush(0xE0, 0xED, 0xDF);
                    hoverBg = Brush(0xD2, 0xE5, 0xD1);
                    fg = Brush(0x24, 0x54, 0x3F);
                    border = Brush(0xA6, 0xC2, 0xA8);
                    break;
                case ButtonTone.SoftBlue:
                    bg = SoftBlueBg;
                    hoverBg = SoftBlueHover;
                    fg = SoftBlueFg;
                    border = Brush(0xBE, 0xD1, 0xDA);
                    break;
                case ButtonTone.SoftWarn:
                    bg = WarnBg;
                    hoverBg = Brush(0xF8, 0xE3, 0xC2);
                    fg = WarnFg;
                    border = WarnBorder;
                    break;
                case ButtonTone.NavTab:
                    bg = Brushes.Transparent;
                    hoverBg = Brush(0xF1, 0xE9, 0xDA);
                    fg = Sub;
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    weight = FontWeights.Medium;
                    cornerRadius = 18;
                    break;
                case ButtonTone.NavTabActive:
                    bg = GoldTabBg;
                    hoverBg = GoldTabBg;
                    fg = Brush(0x38, 0x29, 0x16);
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    weight = FontWeights.Bold;
                    cornerRadius = 18;
                    break;
                case ButtonTone.FilterPill:
                    bg = Brushes.Transparent;
                    hoverBg = Brush(0xF1, 0xE9, 0xDA);
                    fg = Brush(0x70, 0x5B, 0x44);
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    cornerRadius = 18;
                    break;
                case ButtonTone.FilterPillActive:
                    bg = Brush(0x37, 0x2C, 0x22);
                    hoverBg = Brush(0x4A, 0x3B, 0x2E);
                    fg = Brush(0xFF, 0xFD, 0xF8);
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    cornerRadius = 18;
                    break;
                case ButtonTone.PlainLink:
                case ButtonTone.PlainBlue:
                    bg = Brushes.Transparent;
                    hoverBg = Brush(0xF1, 0xE9, 0xDA);
                    fg = LinkBrown;
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    cornerRadius = 10;
                    break;
                case ButtonTone.PlainMuted:
                    bg = Brushes.Transparent;
                    hoverBg = Brush(0xF1, 0xE9, 0xDA);
                    fg = Sub;
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    weight = FontWeights.Medium;
                    cornerRadius = 10;
                    break;
                case ButtonTone.DangerPlain:
                    bg = Brushes.Transparent;
                    hoverBg = ErrBg;
                    fg = WarnFg;
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    cornerRadius = 10;
                    break;
                case ButtonTone.TrackItem:
                    bg = Brushes.Transparent;
                    hoverBg = Brush(0xE8, 0xDC, 0xC6);
                    fg = Ink;
                    border = Brushes.Transparent;
                    borderThickness = new Thickness(0);
                    weight = FontWeights.Medium;
                    cornerRadius = 9;
                    break;
                case ButtonTone.TrackActiveWhite:
                    bg = CardBg;
                    hoverBg = CardBg;
                    fg = Ink;
                    border = Brush(0xCD, 0xBB, 0x9F);
                    cornerRadius = 9;
                    break;
                case ButtonTone.TrackActiveBlue:
                    bg = GoldSelectBg;
                    hoverBg = GoldSelectBg;
                    fg = Ink;
                    border = Brush(0xC6, 0x98, 0x50);
                    cornerRadius = 9;
                    break;
                default:
                    bg = CardBg;
                    hoverBg = Brush(0xFA, 0xF2, 0xDF);
                    fg = Ink;
                    border = Brush(0xBD, 0xA9, 0x85);
                    break;
            }

            btn.Background = bg;
            btn.Foreground = fg;
            btn.BorderBrush = border;
            btn.BorderThickness = borderThickness;
            btn.FontWeight = weight;

            var tpl = new ControlTemplate(typeof(Button));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "Bd";
            bd.SetBinding(Border.BackgroundProperty, new Binding("Background") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderBrushProperty, new Binding("BorderBrush") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderThicknessProperty, new Binding("BorderThickness") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.PaddingProperty, new Binding("Padding") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(cornerRadius));

            var cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetBinding(FrameworkElement.HorizontalAlignmentProperty, new Binding("HorizontalContentAlignment") { RelativeSource = RelativeSource.TemplatedParent });
            cp.SetBinding(FrameworkElement.VerticalAlignmentProperty, new Binding("VerticalContentAlignment") { RelativeSource = RelativeSource.TemplatedParent });
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var hoverTrigger = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hoverTrigger.Setters.Add(new Setter(Border.BackgroundProperty, hoverBg, "Bd"));
            if (tone == ButtonTone.Secondary)
            {
                hoverTrigger.Setters.Add(new Setter(Border.BorderBrushProperty, InputHoverBorder, "Bd"));
            }
            tpl.Triggers.Add(hoverTrigger);

            var focusTrigger = new Trigger { Property = UIElement.IsKeyboardFocusedProperty, Value = true };
            focusTrigger.Setters.Add(new Setter(Border.BorderBrushProperty, InputHoverBorder, "Bd"));
            tpl.Triggers.Add(focusTrigger);

            var disabledTrigger = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            disabledTrigger.Setters.Add(new Setter(UIElement.OpacityProperty, 0.46));
            tpl.Triggers.Add(disabledTrigger);

            btn.HorizontalContentAlignment = HorizontalAlignment.Center;
            btn.VerticalContentAlignment = VerticalAlignment.Center;
            btn.Template = tpl;
        }

        public static bool TryCopyClipboard(string text)
        {
            try
            {
                Clipboard.SetDataObject(text ?? "", true);
                return true;
            }
            catch
            {
                try
                {
                    Clipboard.SetText(text ?? "");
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
                "work" => "执行任务",
                "review" => "普通审稿",
                "critic" => "独立挑刺",
                "blind" => "双盲对照",
                "project" => "拆单计划",
                _ => string.IsNullOrWhiteSpace(kind) ? "执行任务" : kind
            };
        }

        public static string FormatTierLabel(string tier)
        {
            return tier switch
            {
                "light" => "轻活",
                "normal" => "常规",
                "heavy" => "重活",
                _ => tier ?? ""
            };
        }

        public static string FormatPolicyLabel(string policy)
        {
            return string.Equals(policy, "member", StringComparison.OrdinalIgnoreCase)
                ? "优先使用主力会员"
                : "按已测分工推荐";
        }

        public static string FormatTimestamp(double? unixSeconds)
        {
            if (!unixSeconds.HasValue || unixSeconds.Value <= 0) return "";
            try
            {
                var dt = DateTimeOffset.FromUnixTimeSeconds((long)Math.Round(unixSeconds.Value)).ToLocalTime();
                return dt.ToString("MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            }
            catch
            {
                return "";
            }
        }

        public static bool IsRunningStatus(string status)
        {
            if (string.IsNullOrWhiteSpace(status)) return false;
            return status is "已请求" or "已接单" or "执行中" or "运行中" or "取消中" ||
                   status.Contains("运行", StringComparison.Ordinal) ||
                   status.Contains("执行", StringComparison.Ordinal) ||
                   status.Contains("排队", StringComparison.Ordinal) ||
                   status.Contains("进行", StringComparison.Ordinal) ||
                   status.Contains("提交", StringComparison.Ordinal);
        }

        public static bool IsPendingResolveStatus(string status)
        {
            if (string.IsNullOrWhiteSpace(status)) return false;
            return status is "待核查" or "待确认" or "存疑" or "unresolved";
        }

        public static bool TryParsePercent(string quota, out double pct)
        {
            pct = 0;
            if (string.IsNullOrWhiteSpace(quota)) return false;
            string s = quota.Trim();
            int idx = s.IndexOf('%');
            if (idx <= 0) return false;
            int start = idx - 1;
            while (start >= 0 && (char.IsDigit(s[start]) || s[start] == '.'))
            {
                start--;
            }
            string num = s.Substring(start + 1, idx - start - 1).Trim();
            if (double.TryParse(num, NumberStyles.Float, CultureInfo.InvariantCulture, out double v))
            {
                pct = Math.Clamp(v, 0, 100);
                return true;
            }
            return false;
        }

        public static Border MakeMeterBar(double pct, double height = 7)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition
            {
                Width = new GridLength(Math.Max(0, pct), GridUnitType.Star)
            });
            grid.ColumnDefinitions.Add(new ColumnDefinition
            {
                Width = new GridLength(Math.Max(0, 100 - pct), GridUnitType.Star)
            });

            var fill = new Border
            {
                Background = MeterFill,
                CornerRadius = new CornerRadius(height / 2.0)
            };
            Grid.SetColumn(fill, 0);
            grid.Children.Add(fill);

            return new Border
            {
                Height = height,
                CornerRadius = new CornerRadius(height / 2.0),
                Background = MeterTrack,
                Margin = new Thickness(0, 6, 0, 4),
                Child = grid
            };
        }

        // 额度圆环（仅在有可解释百分比时绘制弧线，未知显示 — 且绝不伪造比例）
        public static FrameworkElement MakeQuotaOrbit(double? pct, double size = 50)
        {
            var host = new Grid { Width = size, Height = size, VerticalAlignment = VerticalAlignment.Center };
            double stroke = 4.5;
            double radius = (size - stroke) / 2.0;
            var center = new Point(size / 2.0, size / 2.0);

            host.Children.Add(new Ellipse
            {
                Width = size,
                Height = size,
                Stroke = Brush(0xE9, 0xDF, 0xCE),
                StrokeThickness = stroke,
                Fill = MilkBg
            });

            if (pct.HasValue)
            {
                double clamped = Math.Clamp(pct.Value, 0, 100);
                if (clamped >= 99.9)
                {
                    host.Children.Add(new Ellipse
                    {
                        Width = size,
                        Height = size,
                        Stroke = MeterFill,
                        StrokeThickness = stroke
                    });
                }
                else if (clamped > 0.5)
                {
                    double angleRad = (clamped / 100.0) * 2.0 * Math.PI - Math.PI / 2.0;
                    var startPt = new Point(center.X, center.Y - radius);
                    var endPt = new Point(center.X + radius * Math.Cos(angleRad), center.Y + radius * Math.Sin(angleRad));
                    var fig = new PathFigure { StartPoint = startPt, IsClosed = false };
                    fig.Segments.Add(new ArcSegment
                    {
                        Point = endPt,
                        Size = new Size(radius, radius),
                        IsLargeArc = clamped > 50.0,
                        SweepDirection = SweepDirection.Clockwise
                    });
                    var geo = new PathGeometry();
                    geo.Figures.Add(fig);
                    host.Children.Add(new System.Windows.Shapes.Path
                    {
                        Data = geo,
                        Stroke = MeterFill,
                        StrokeThickness = stroke,
                        StrokeStartLineCap = PenLineCap.Round,
                        StrokeEndLineCap = PenLineCap.Round
                    });
                }
            }

            string labelText = pct.HasValue ? Math.Round(pct.Value).ToString(CultureInfo.InvariantCulture) + "%" : "—";
            var lbl = MakeText(labelText, 11.5, FontWeights.Bold, pct.HasValue ? Ink : Sub);
            lbl.HorizontalAlignment = HorizontalAlignment.Center;
            lbl.VerticalAlignment = VerticalAlignment.Center;
            host.Children.Add(lbl);
            return host;
        }
    }

    // ======================== 胶囊开关 ========================

    public sealed class PillSwitch : Border
    {
        private readonly Border _knob;
        private bool _isOn;

        public event Action<bool>? Toggled;
        public bool IsOn => _isOn;

        public PillSwitch(bool initial = false)
        {
            Width = 36;
            Height = 21;
            CornerRadius = new CornerRadius(10.5);
            Cursor = Cursors.Hand;
            Focusable = true;
            VerticalAlignment = VerticalAlignment.Center;
            HorizontalAlignment = HorizontalAlignment.Center;

            _knob = new Border
            {
                Width = 15,
                Height = 15,
                CornerRadius = new CornerRadius(7.5),
                Background = Brushes.White,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(3, 0, 3, 0)
            };
            Child = _knob;

            SetSilently(initial);

            MouseLeftButtonDown += (_, e) =>
            {
                if (!IsEnabled) return;
                e.Handled = true;
                Focus();
                bool next = !_isOn;
                SetSilently(next);
                Toggled?.Invoke(next);
            };

            KeyDown += (_, e) =>
            {
                if (!IsEnabled) return;
                if (e.Key == Key.Space || e.Key == Key.Enter)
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
            _knob.HorizontalAlignment = on ? HorizontalAlignment.Right : HorizontalAlignment.Left;
        }
    }

    // ======================== V19 实色纸面下拉选择框 ========================
    // 不透明奶油实色底 (#FFFDF7)、细棕边 (#BC9C6F)、浅色悬停 (#F7EFDF)、暖黄选中 (#FFE2A0) + 对勾，支持上下自适应翻转、键鼠触控与禁用态

    public sealed class PaperOption
    {
        public string Key { get; init; } = "";
        public string Text { get; init; } = "";
        public string? Detail { get; init; }
        public object? Payload { get; init; }
        public bool IsDisabled { get; init; }
    }

    public sealed class PaperSelect : Grid
    {
        private static PaperSelect? _activeOpenSelect;

        public static bool CloseActivePopupIfAny()
        {
            if (_activeOpenSelect != null && _activeOpenSelect._popup.IsOpen)
            {
                _activeOpenSelect.CloseDropDown();
                return true;
            }
            return false;
        }

        private readonly Button _triggerBtn;
        private readonly TextBlock _labelText;
        private readonly System.Windows.Shapes.Path _chevron;
        private readonly Popup _popup;
        private readonly ScrollViewer _listScroll;
        private readonly StackPanel _optionsStack;
        private readonly List<PaperOption> _options = new List<PaperOption>();
        private readonly List<Border> _rowBorders = new List<Border>();

        private int _selectedIndex = -1;
        private int _highlightIndex = -1;

        public event Action<int, PaperOption?>? SelectionChanged;

        public IReadOnlyList<PaperOption> Options => _options;
        public int SelectedIndex => _selectedIndex;
        public bool IsDropDownOpen => _popup.IsOpen;
        public PaperOption? SelectedOption =>
            _selectedIndex >= 0 && _selectedIndex < _options.Count ? _options[_selectedIndex] : null;
        public string SelectedKey => SelectedOption?.Key ?? "";

        public PaperSelect(string accessibleName = "选择项", double minWidth = 150)
        {
            MinWidth = minWidth;
            MinHeight = 40;

            var innerGrid = new Grid();
            innerGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            innerGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _labelText = UiTheme.MakeText("请选择", 13.5, FontWeights.Medium, UiTheme.Ink);
            _labelText.TextTrimming = TextTrimming.CharacterEllipsis;
            _labelText.Margin = new Thickness(0, 0, 8, 0);
            Grid.SetColumn(_labelText, 0);
            innerGrid.Children.Add(_labelText);

            _chevron = new System.Windows.Shapes.Path
            {
                Data = Geometry.Parse("M 1,1 L 5.5,5.5 L 10,1"),
                Stroke = UiTheme.Brush(0x75, 0x58, 0x34),
                StrokeThickness = 1.7,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(2, 1, 2, 0)
            };
            Grid.SetColumn(_chevron, 1);
            innerGrid.Children.Add(_chevron);

            _triggerBtn = new Button
            {
                Content = innerGrid,
                MinHeight = 40,
                Padding = new Thickness(12, 8, 12, 8),
                Background = UiTheme.InputBg,
                BorderBrush = UiTheme.InputBorder,
                BorderThickness = new Thickness(1),
                Foreground = UiTheme.Ink,
                Cursor = Cursors.Hand,
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
                VerticalContentAlignment = VerticalAlignment.Center
            };
            AutomationProperties.SetName(_triggerBtn, accessibleName);
            ApplyTriggerTemplate();
            Children.Add(_triggerBtn);

            _optionsStack = new StackPanel();
            _listScroll = new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                MaxHeight = 280,
                Content = _optionsStack
            };

            var popupCard = new Border
            {
                Background = UiTheme.CardBg,
                BorderBrush = UiTheme.MenuBorder,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(5),
                Margin = new Thickness(0, 4, 8, 10),
                Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(0x4A, 0x33, 0x16),
                    BlurRadius = 14,
                    ShadowDepth = 3,
                    Opacity = 0.18
                },
                Child = _listScroll
            };

            _popup = new Popup
            {
                PlacementTarget = _triggerBtn,
                Placement = PlacementMode.Custom,
                CustomPopupPlacementCallback = PlacePopupWithViewportFlip,
                StaysOpen = false,
                AllowsTransparency = true,
                PopupAnimation = PopupAnimation.None,
                Child = popupCard
            };

            _popup.Opened += (_, _) =>
            {
                _activeOpenSelect = this;
                popupCard.Width = Math.Max(220, _triggerBtn.ActualWidth);
                _chevron.Data = Geometry.Parse("M 1,5.5 L 5.5,1 L 10,5.5");
                _triggerBtn.Background = UiTheme.GoldHoverBg;
                _triggerBtn.BorderBrush = UiTheme.InputHoverBorder;
                HighlightRow(_selectedIndex >= 0 ? _selectedIndex : FirstEnabledIndex());
            };

            _popup.Closed += (_, _) =>
            {
                if (ReferenceEquals(_activeOpenSelect, this))
                {
                    _activeOpenSelect = null;
                }
                _chevron.Data = Geometry.Parse("M 1,1 L 5.5,5.5 L 10,1");
                _triggerBtn.Background = IsEnabled ? UiTheme.InputBg : UiTheme.InputDisabledBg;
                _triggerBtn.BorderBrush = UiTheme.InputBorder;
            };

            _triggerBtn.Click += (_, _) =>
            {
                if (!IsEnabled || _options.Count == 0) return;
                if (_popup.IsOpen) CloseDropDown();
                else OpenDropDown();
            };

            _triggerBtn.PreviewKeyDown += OnTriggerKeyDown;
            popupCard.PreviewKeyDown += OnPopupKeyDown;

            IsEnabledChanged += (_, _) =>
            {
                _triggerBtn.IsEnabled = IsEnabled;
                _triggerBtn.Background = IsEnabled ? UiTheme.InputBg : UiTheme.InputDisabledBg;
                if (!IsEnabled && _popup.IsOpen) CloseDropDown();
            };

            Unloaded += (_, _) => CloseDropDown();
        }

        private CustomPopupPlacement[] PlacePopupWithViewportFlip(Size popupSize, Size targetSize, Point offset)
        {
            var below = new CustomPopupPlacement(new Point(0, targetSize.Height + 2), PopupPrimaryAxis.Horizontal);
            var above = new CustomPopupPlacement(new Point(0, -popupSize.Height - 2), PopupPrimaryAxis.Horizontal);
            return new[] { below, above };
        }

        private void ApplyTriggerTemplate()
        {
            var tpl = new ControlTemplate(typeof(Button));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "Bd";
            bd.SetBinding(Border.BackgroundProperty, new Binding("Background") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderBrushProperty, new Binding("BorderBrush") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.BorderThicknessProperty, new Binding("BorderThickness") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetBinding(Border.PaddingProperty, new Binding("Padding") { RelativeSource = RelativeSource.TemplatedParent });
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(11));

            var cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Stretch);
            cp.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var hoverTrigger = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hoverTrigger.Setters.Add(new Setter(Border.BackgroundProperty, UiTheme.GoldHoverBg, "Bd"));
            hoverTrigger.Setters.Add(new Setter(Border.BorderBrushProperty, UiTheme.InputHoverBorder, "Bd"));
            tpl.Triggers.Add(hoverTrigger);

            var focusTrigger = new Trigger { Property = UIElement.IsKeyboardFocusedProperty, Value = true };
            focusTrigger.Setters.Add(new Setter(Border.BorderBrushProperty, UiTheme.InputHoverBorder, "Bd"));
            tpl.Triggers.Add(focusTrigger);

            var disabledTrigger = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            disabledTrigger.Setters.Add(new Setter(Border.BackgroundProperty, UiTheme.InputDisabledBg, "Bd"));
            disabledTrigger.Setters.Add(new Setter(UIElement.OpacityProperty, 0.72));
            tpl.Triggers.Add(disabledTrigger);

            _triggerBtn.Template = tpl;
        }

        public void SetOptions(IEnumerable<PaperOption> items, string? selectKey = null, bool silent = true)
        {
            _options.Clear();
            _options.AddRange(items);

            int nextIdx = -1;
            if (selectKey != null)
            {
                nextIdx = _options.FindIndex(o => string.Equals(o.Key, selectKey, StringComparison.Ordinal));
            }
            if (nextIdx < 0 && _options.Count > 0)
            {
                nextIdx = FirstEnabledIndex();
                if (nextIdx < 0) nextIdx = 0;
            }

            RebuildOptionRows();
            SelectIndexInternal(nextIdx, silent);
        }

        public void SelectByKey(string key, bool silent = true)
        {
            int idx = _options.FindIndex(o => string.Equals(o.Key, key, StringComparison.Ordinal));
            if (idx >= 0) SelectIndexInternal(idx, silent);
        }

        public void SelectIndex(int index, bool silent = true)
        {
            SelectIndexInternal(index, silent);
        }

        public void OpenDropDown()
        {
            if (!IsEnabled || _options.Count == 0) return;
            _popup.IsOpen = true;
        }

        public void CloseDropDown()
        {
            if (_popup.IsOpen) _popup.IsOpen = false;
        }

        private void RebuildOptionRows()
        {
            _optionsStack.Children.Clear();
            _rowBorders.Clear();

            for (int i = 0; i < _options.Count; i++)
            {
                int rowIndex = i;
                var opt = _options[i];

                var rowGrid = new Grid();
                rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                rowGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

                var textStack = new StackPanel();
                var mainText = UiTheme.MakeText(
                    opt.Text,
                    13.5,
                    FontWeights.Medium,
                    opt.IsDisabled ? UiTheme.Sub : UiTheme.Ink,
                    wrap: true);
                textStack.Children.Add(mainText);

                if (!string.IsNullOrWhiteSpace(opt.Detail))
                {
                    var detailText = UiTheme.MakeText(opt.Detail!, 11.5, FontWeights.Normal, UiTheme.Sub, wrap: true);
                    detailText.Margin = new Thickness(0, 2, 0, 0);
                    textStack.Children.Add(detailText);
                }

                Grid.SetColumn(textStack, 0);
                rowGrid.Children.Add(textStack);

                var checkMark = UiTheme.MakeText("✓", 13.5, FontWeights.Bold, UiTheme.Brush(0x69, 0x47, 0x22));
                checkMark.Margin = new Thickness(10, 0, 2, 0);
                checkMark.VerticalAlignment = VerticalAlignment.Center;
                checkMark.Visibility = Visibility.Hidden;
                Grid.SetColumn(checkMark, 1);
                rowGrid.Children.Add(checkMark);

                var rowBorder = new Border
                {
                    CornerRadius = new CornerRadius(9),
                    Padding = new Thickness(11, 8, 10, 8),
                    Background = Brushes.Transparent,
                    Cursor = opt.IsDisabled ? Cursors.Arrow : Cursors.Hand,
                    Opacity = opt.IsDisabled ? 0.52 : 1.0,
                    Tag = checkMark,
                    Child = rowGrid
                };

                rowBorder.MouseEnter += (_, _) =>
                {
                    if (!opt.IsDisabled) HighlightRow(rowIndex, scrollIntoView: false);
                };

                rowBorder.MouseLeftButtonUp += (_, e) =>
                {
                    e.Handled = true;
                    if (!opt.IsDisabled) CommitSelection(rowIndex);
                };

                _rowBorders.Add(rowBorder);
                _optionsStack.Children.Add(rowBorder);
            }
        }

        private void SelectIndexInternal(int index, bool silent)
        {
            if (index < 0 || index >= _options.Count)
            {
                _selectedIndex = -1;
                _labelText.Text = _options.Count == 0 ? "暂无可选项" : "请选择";
                RefreshRowVisuals();
                return;
            }

            bool changed = _selectedIndex != index;
            _selectedIndex = index;
            _labelText.Text = _options[index].Text;
            _triggerBtn.ToolTip = string.IsNullOrWhiteSpace(_options[index].Detail)
                ? _options[index].Text
                : _options[index].Text + "\n" + _options[index].Detail;
            RefreshRowVisuals();

            if (changed && !silent)
            {
                SelectionChanged?.Invoke(_selectedIndex, _options[_selectedIndex]);
            }
        }

        private void CommitSelection(int index)
        {
            if (index < 0 || index >= _options.Count || _options[index].IsDisabled) return;
            CloseDropDown();
            SelectIndexInternal(index, silent: false);
            _triggerBtn.Focus();
        }

        private void HighlightRow(int index, bool scrollIntoView = true)
        {
            if (_options.Count == 0) return;
            _highlightIndex = Math.Clamp(index, 0, _options.Count - 1);
            RefreshRowVisuals();
            if (scrollIntoView && _highlightIndex >= 0 && _highlightIndex < _rowBorders.Count)
            {
                _rowBorders[_highlightIndex].BringIntoView();
            }
        }

        private void RefreshRowVisuals()
        {
            for (int i = 0; i < _rowBorders.Count; i++)
            {
                var bd = _rowBorders[i];
                bool isSelected = i == _selectedIndex;
                bool isHighlighted = _popup.IsOpen && i == _highlightIndex;

                if (isSelected)
                {
                    bd.Background = UiTheme.GoldSelectBg;
                }
                else if (isHighlighted && !_options[i].IsDisabled)
                {
                    bd.Background = UiTheme.Brush(0xF7, 0xEF, 0xDF);
                }
                else
                {
                    bd.Background = Brushes.Transparent;
                }

                if (bd.Tag is TextBlock check)
                {
                    check.Visibility = isSelected ? Visibility.Visible : Visibility.Hidden;
                }
            }
        }

        private int FirstEnabledIndex()
        {
            for (int i = 0; i < _options.Count; i++)
            {
                if (!_options[i].IsDisabled) return i;
            }
            return -1;
        }

        private int MoveEnabledCursor(int start, int delta)
        {
            if (_options.Count == 0) return -1;
            int idx = start;
            for (int step = 0; step < _options.Count; step++)
            {
                idx += delta;
                if (idx < 0 || idx >= _options.Count) break;
                if (!_options[idx].IsDisabled) return idx;
            }
            return Math.Clamp(start, 0, _options.Count - 1);
        }

        private void OnTriggerKeyDown(object sender, KeyEventArgs e)
        {
            if (!IsEnabled || _options.Count == 0) return;

            if (e.Key == Key.Escape && _popup.IsOpen)
            {
                e.Handled = true;
                CloseDropDown();
                return;
            }
            if (e.Key == Key.Tab)
            {
                if (_popup.IsOpen) CloseDropDown();
                return;
            }
            if (e.Key is Key.Down or Key.Up or Key.Home or Key.End or Key.Enter or Key.Space)
            {
                e.Handled = true;
                if (!_popup.IsOpen)
                {
                    OpenDropDown();
                    return;
                }
                HandleOpenPopupNavigation(e.Key);
            }
        }

        private void OnPopupKeyDown(object sender, KeyEventArgs e)
        {
            if (e.Key == Key.Escape)
            {
                e.Handled = true;
                CloseDropDown();
                _triggerBtn.Focus();
                return;
            }
            if (e.Key == Key.Tab)
            {
                CloseDropDown();
                return;
            }
            if (e.Key is Key.Down or Key.Up or Key.Home or Key.End or Key.Enter or Key.Space)
            {
                e.Handled = true;
                HandleOpenPopupNavigation(e.Key);
            }
        }

        private void HandleOpenPopupNavigation(Key key)
        {
            int cur = _highlightIndex >= 0 ? _highlightIndex : Math.Max(0, _selectedIndex);
            switch (key)
            {
                case Key.Down:
                    HighlightRow(MoveEnabledCursor(cur, 1));
                    break;
                case Key.Up:
                    HighlightRow(MoveEnabledCursor(cur, -1));
                    break;
                case Key.Home:
                    HighlightRow(FirstEnabledIndex());
                    break;
                case Key.End:
                    for (int i = _options.Count - 1; i >= 0; i--)
                    {
                        if (!_options[i].IsDisabled) { HighlightRow(i); break; }
                    }
                    break;
                case Key.Enter:
                case Key.Space:
                    if (_highlightIndex >= 0 && _highlightIndex < _options.Count && !_options[_highlightIndex].IsDisabled)
                    {
                        CommitSelection(_highlightIndex);
                    }
                    break;
            }
        }
    }
}
