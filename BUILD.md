# 从源码构建（Mac、Windows 0.1.17）

桌面壳在 `源码/mac` 和 `源码/windows`，共用 `源码/panel.html`、`源码/core` 与 `源码/assets`。Mac 的离线实操还用到 `原窗套件`。旧版实现和配套构建脚本可从 [0.1.10 的历史提交](https://github.com/chuanwan50-hue/beaver-workshop/tree/81ced8f01dfc4b56679a0134eee03ebe880eb1ae) 取回。

仓库不存编译好的第三方运行时。下面的构建方法复用0.1.14 发布包内的依赖，不复制旧工坊主程序或工坊数据。在新的可写源码目录中操作，避免复用已有构建产物。

## Mac

使用 Apple 芯片、Python 3.12 和 Swift 6.4。下载并核对 0.1.14 Mac 包，解压到独立目录。将环境变量指向 app 内的 Resources，须含 runtime/bin/python3.12 和 原窗套件/宿主/bin/opencode（1.19.6）。

```sh
export BEAVER_DEPS="/path/to/河狸工坊.app/Contents/Resources"
python3.12 -B 构建Mac.py
codesign --verify --strict --deep 构建/Mac/河狸工坊.app
构建/Mac/河狸工坊.app/Contents/MacOS/BeaverWorkshop --self-test --bot-test
```

构建脚本使用本机临时签名。用 `python3.12 -B 验证/test_mac_startup.py` 验证错误回执和只读数据。用 `--check-startup` 检查安装后的真实首页，会按正常启动逻辑打开或创建当前用户的数据，不要与 `--self-test` 合用。自测在应用旁的自测数据目录运行。离线实操的 OpenCode 许可随原窗套件提供，Python 许可在 runtime 内。

## Windows x64

可用 Python 3.12 运行 `python3.12 -B -m unittest 验证/test_windows_discovery.py` 验证入口选择。跨平台模拟不代表 Windows 真机验收。

安装 .NET 10 SDK 和 Python 3.12。将 0.1.14 Windows 压缩包解开，环境变量指向含 runtime、WebView2 及相关许可的目录。首次构建需能取得工程文件指定的软件包。PowerShell 示例

```powershell
$env:BEAVER_WIN_DEPS = "D:\BeaverWorkshop"
dotnet restore 源码/windows/Beaver.csproj -r win-x64
py -3.12 -B build_windows.py
```

生成目录为 构建/Windows。运行需要 WebView2；可先在独立目录双击 Windows本机自检.cmd。正式附件通过 macOS 的 .NET 离线交叉构建生成，未做 Windows 真机验收。

## 离线测试

在仓库根目录运行。以下示例适用 macOS，测试只使用虚构配置、独立临时目录和本机回环接口，不需要登录。

```sh
export PYTHONPATH="$PWD/源码/core"
python3.12 -B tests/test_detector.py
python3.12 -B tests/test_onboard.py
python3.12 -B tests/衔接.py
mkdir -p 验证/iso_home 验证/iso_tmp 验证/iso_data
HOME="$PWD/验证/iso_home" TMPDIR="$PWD/验证/iso_tmp" LEGION_HOME="$PWD/验证/iso_data" python3.12 -B 验证/test_beaver_diag.py
python3.12 -B 验证/test_credential_ref.py
```

新增回归可在同一隔离环境中逐项运行。构建所用页面为已内联的 源码/panel.html，扩展片段在 BEAVER_EXTRAS 标记之后。

    python3.12 -B 验证/test_cross_turn.py
    python3.12 -B 验证/test_wait_policy.py
    python3.12 -B 验证/test_channel_book.py
    python3.12 -B 验证/test_video_jobs.py
    python3.12 -B 验证/test_native_hosts.py

新增验证可在根目录运行 `python3.12 -B -m unittest 验证/test_open_lead.py`，用合成回合分别核对两种主导、选人、查件与撤权。
