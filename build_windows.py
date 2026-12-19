"""Build win-x64 using the runtime and notice files of the matching release."""
from pathlib import Path
import os, shutil, subprocess

src = Path("源码")
base = Path(os.environ["BEAVER_WIN_DEPS"]).resolve()
out = Path("构建/Windows")
out.mkdir(parents=True, exist_ok=False)
subprocess.run(["dotnet", "publish", "--no-restore", "-p:UseSharedCompilation=false", src / "windows/Beaver.csproj", "-c", "Release",
                "-r", "win-x64", "--self-contained", "true", "-o", out.resolve(),
                "-p:DebugType=None", "-p:DebugSymbols=false"], check=True)
for p in (src / "panel.html", src / "bot-quick.html", Path("Windows本机自检.cmd"), Path("win_self_check.py")):
    shutil.copy2(p, out)
for name in ("Brand.png", "Lead.png", "Work.png", "Review.png", "Bot.png", "AppIcon.ico"):
    shutil.copy2(src / "assets" / name, out)
for p in (src / "core", base / "runtime"):
    shutil.copytree(p, out / p.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
for p in base.iterdir():
    if p.is_file() and p.name.lower().startswith(("microsoft.", "webview2-")) and any(
        word in p.name.upper() for word in ("LICENSE", "NOTICE")
    ):
        shutil.copy2(p, out)
for item in ("BeaverWorkshop.exe", "WebView2Loader.dll", "runtime/python.exe", "runtime/LICENSE.txt",
             "WebView2-LICENSE.txt", "WebView2-NOTICE.txt"):
    if not (out / item).is_file():
        raise SystemExit("缺少 " + item)
