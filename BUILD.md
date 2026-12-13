# 从源码验证和打包

请在干净的工作目录中构建，仅从构建输出目录生成分发包。

## 复现这轮检查

在解压出来的源码目录中，用 Python 3.12 运行以下命令。使用临时文件夹和仅监听本机的模拟接口，测试不向厂商发送任务。请勿在含有密钥的真实项目目录里跑外部工具。

```sh
python3.12 -B -m unittest discover -v -s tests
```

- tests/test_team.py 检查角色、优先期限、并发、重复工单、待核查、读写和版本限制。
- tests/test_integration.py 启动两个独立核心进程，同时进入本地测试服务，核对回执和一次性确认。Windows 测试需要设 LEGION_TEST_CODEX 指向可识别的 codex.exe。测试本身不会打开它。
- tests/test_providers.py 离线验证接口格式、错误、重定向与凭据库交互。凭据部分为模拟，不触碰个人密钥。

## 生成全新目录

Mac 使用 Apple 芯片机器、命令行开发工具和可迁移的独立 CPython 3.12。此处验证用 uv 管理的独立解释器，不可直接换成依赖宿主动态库的 Python。Windows 目标用 .NET 10 SDK 构建，Python 采用官方 [3.14.5 便携运行环境](https://www.python.org/ftp/python/3.14.5/python-3.14.5-embed-amd64.zip)，脚本会校验其 SHA-256。构建需要访问 NuGet。运行时不依赖开发工具。以下为在 Mac 上执行的命令，目标目录须尚不存在。

```sh
python3.12 -B build.py mac ../out/LegionOpen-Mac
python3.12 -B build.py windows ../out/LegionOpen-Windows ../python-3.14.5-embed-amd64.zip
python3.12 -B pack.py ../out/LegionOpen-Mac ../out/LegionOpen-Mac.zip
python3.12 -B pack.py ../out/LegionOpen-Windows ../out/LegionOpen-Windows.zip
```

新建空白用户目录复测时，设 LEGION_HOME 指到未用过的独立绝对目录。它只隔离本版分工和工单，不隔离第三方客户端的登录。真实模型测试需要另行确认任务与费用。Windows 的双击、托盘、进程调用、系统凭据和退出卸载需要从实际 Windows 环境另行验证。

## 代码入口
- core/legion.py 接收标准输入中的版本 1 JSON，或处理命令行。配置和工单存于本版 SQLite。调度先 preview，再凭短期 ticket 发单。
- core/clients.py 负责本机工具发现、执行、唤起及主导确认。core/providers.py 处理兼容服务、本地服务与凭据库。core/quota.py 和 core/agy_quota.py 负责可用的额度来源。
- mac/Mac.swift 和 windows/App.cs 负责两端原生界面。勿把外部命令、用户资料、服务商密钥和实测记录放进源码包。
