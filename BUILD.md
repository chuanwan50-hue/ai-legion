# 从源码验证和打包

请在干净的工作目录中构建，仅从构建输出目录生成分发包。

## Mac 0.1.10 验包

将 Mac 构建命令末尾加 `--test` 可生成单独标识的测试应用，测试应用和单独运行的命令行入口各有隔离目录。联调时请为两者指定同一个独立的 `LEGION_HOME`，不要指向日常数据。请在非桌面目录验包，使用临时用户目录和模拟工具。测试包不带日常安装脚本。正式构建不加此参数。同名应用不覆盖。Windows 侧栏与系统确认方式仍沿用 0.1.7。

## 复现这轮检查

在解压出来的源码目录中，用 Python 3.12 运行以下命令。使用临时文件夹和仅监听本机的模拟接口，测试不向厂商发送任务。请勿在含有密钥的真实项目目录里跑外部工具。

```sh
python3.12 -B -m unittest discover -v -s tests
```

- tests/test_desktop_lead.py 以模拟客户端检查桌面主导、命令行切换、两人分工和短测边界。
- tests/test_team.py 检查角色、优先期限、并发、重复工单、待核查、读写和版本限制。
- tests/test_integration.py 启动两个独立核心进程，同时进入本地测试服务，核对回执和一次性确认。Windows 测试需要设 LEGION_TEST_CODEX 指向可识别的 codex.exe。测试本身不会打开它。
- tests/test_providers.py 离线验证接口格式、错误、重定向与凭据库交互。凭据部分为模拟，不触碰个人密钥。

## 生成全新目录

Mac 使用 Apple 芯片机器、命令行开发工具和可迁移的独立 CPython 3.12。此处验证用 uv 管理的独立解释器，不可直接换成依赖宿主动态库的 Python。Windows 目标用 .NET 10 SDK 构建，Python 采用官方 [3.14.5 便携运行环境](https://www.python.org/ftp/python/3.14.5/python-3.14.5-embed-amd64.zip)，脚本会校验其 SHA-256。构建需要访问 NuGet。运行时不依赖开发工具。以下为在 Mac 上执行的命令，目标目录须尚不存在。

```sh
python3.12 -B build.py mac ../out/河狸工坊-Mac
python3.12 -B build.py windows ../out/河狸工坊-Windows ../python-3.14.5-embed-amd64.zip
python3.12 -B pack.py ../out/河狸工坊-Mac ../out/河狸工坊-Mac.zip
python3.12 -B pack.py ../out/河狸工坊-Windows ../out/河狸工坊-Windows.zip
```

新建空白用户目录复测时，设 LEGION_HOME 指到未用过的独立绝对目录。它只隔离本版分工和工单，不隔离第三方客户端的登录。真实模型测试需要另行确认任务与费用。Windows 的双击、托盘、进程调用、系统凭据和退出卸载需要从实际 Windows 环境另行验证。

## 代码入口

河狸工坊的启动脚本源文件为 `mac/beaver-workshop` 和 `windows/beaver-workshop.cmd`。打包时保留已发布的命令名 `legion-open` 和 `legion-open.cmd`，已有项目接入、数据目录和凭据标识无需迁移。

- core/legion.py 接收标准输入中的版本 1 JSON，或处理命令行。配置和工单存于本版 SQLite。调度先 preview，再凭短期 ticket 发单。
- core/clients.py 负责本机工具发现、执行、唤起及主导确认。core/providers.py 处理兼容服务、本地服务与凭据库。core/quota.py 和 core/agy_quota.py 负责可用的额度来源。
- mac/Mac.swift 和 windows/App.cs 负责两端原生界面。勿把外部命令、用户资料、服务商密钥和实测记录放进源码包。

## 图标

两个平台直接使用 assets 目录内的定稿资源。Beavers.png 为原始图，Brand.png 为菜单栏和窗口缩略图，AppIcon.icns 与 AppIcon.ico 分别是 Mac 和 Windows 图标。打包时无需联网，无需其他项目文件。在 Mac 上需要重新导出尺寸时可在单独目录复制原图并运行以下命令，检查后只将三个派生文件复制回 assets。

```sh
mkdir -p ../out/art
cp assets/Beavers.png ../out/art/
swift assets/Icons.swift ../out/art
iconutil -c icns ../out/art/AppIcon.iconset -o ../out/art/AppIcon.icns
```

## 配置与规则

Mac 项目接入在 core/chat_link.py，测试见 tests/test_chat_link.py。共享配置流程在 core/setup_flow.py。core/rules.json 存放公开默认规则与功能说明。两个原生客户端均走版本 1 的本地 JSON 协议。Windows 项目会自动包含 SetupView.cs。构建时从实际发布的依赖文件读取运行包版本，再按版本取许可文本。

tests/test_setup.py 使用隔离用户数据，覆盖草稿、并发确认、停用中断、角色保护、规则和迁移。验证程序包另用随包解释器。若 Mac 编译器在较长的临时路径退出，先在构建工作目录建一个 temp 子目录，再设置 TMPDIR=./temp 运行构建。


## 0.1.7 双端检查

两端共用 `core/model_profiles.json` 的精确型号档案和 `core/workshop.py` 的验收、子项、返工及作者记录。`tests/test_workshop.py` 与 `tests/test_workshop_edges.py` 检查推荐、草稿、改派、并发确认、超时、交权、回退和手动验收。`tests/test_integration.py` 在回环地址使用多个真实核心进程，不接外部账号。若需在解包版复验，把 `LEGION_TEST_BIN` 设为包内 `legion-open` 的绝对路径，运行 `python3.12 -B -m unittest discover -s tests -p test_integration.py`。

接单证据为可选扩展。仅当兼容服务在响应正文之前明确返回 `X-Request-Id` 和 `X-Legion-Accepted-Model` 时记录接单时间。未提供这些字段的入口只记录请求与最终响应，客户端进程启动、模型自述或 HTTP 成功码均不算接单。`takenAt` 是接单时间，`receivedAt` 是收到结果的时间，`assessedAt` 是验收决定的时间。审核来源和正式发布授权需另行核对。

打包时核对 `assets/Lead.png`、`Work.png`、`Review.png`、`Crew.png` 均进入两端资源。内部应用身份和原数据路径保持不变。源码包只包含工程清单内文件，排除本机资料、开发日志、测试数据库和临时构建目录。


Mac 产物为 `河狸工坊.app`，安装目标为 `~/Applications/河狸工坊.app`。Windows 产物为 `河狸工坊.exe`。旧应用名和数据目录不应被安装器移除。`tests/test_lead.py` 以本地替身检查受管主导权限、拒绝发送、返工确认、合稿版本、同文对照和历史记录。运行时不要把用户数据目录、测试原件或调用回执打进包内。离线测试不验证厂商身份、授权额度或真实客户端是否遵守项目指令。


`tests/test_routine_permissions.py` 核对开关默认值、保存与取消、失败保留、主导重绑、限定命令及非主导进程。权限仅通过反重力主导进程的 `--settings` 参数传入。复测须另用隔离库确认实际弹窗，不能把启动参数存在当成客户端已放行。
