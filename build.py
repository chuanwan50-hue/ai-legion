"""Build a new local preview in a fresh directory. No installer or upload is run."""

import hashlib, pathlib, plistlib, shutil, subprocess, sys, zipfile

P = pathlib.Path
source = P(__file__).resolve().parent
root = P(sys.argv[2]).resolve()


def run(*args):
    subprocess.run(args, check=True)


def core(dest):
    dest.mkdir()
    for key in ("clients", "legion", "quota", "agy_quota", "providers"):
        shutil.copyfile(source / "core" / (key + ".py"), dest / (key + ".py"))


def mac():
    app = root / "LegionOpen.app"
    contents = app / "Contents"
    res = contents / "Resources"
    exe = contents / "MacOS" / "LegionOpen"
    exe.parent.mkdir(parents=True)
    run(
        "xcrun",
        "swiftc",
        "-parse-as-library",
        "-module-cache-path",
        root.parent / "modules",
        "-target",
        "arm64-apple-macosx14.0",
        source / "mac/Mac.swift",
        "-o",
        exe,
    )
    res.mkdir()
    info = dict(
        CFBundleName="LegionOpen",
        CFBundleDisplayName="AI 军团开源版",
        CFBundleIdentifier="org.legionopen.desktop",
        CFBundleShortVersionString="0.1.0",
        CFBundleVersion="1",
        CFBundleExecutable="LegionOpen",
        CFBundlePackageType="APPL",
        NSHighResolutionCapable=True,
        LSMinimumSystemVersion="14.0",
        LSUIElement=True,
    )
    with (contents / "Info.plist").open("wb") as f:
        plistlib.dump(info, f)
    core(res / "core")
    shutil.copy2(source / "mac/legion-open", res)
    shutil.copy2(source / "mac/install.command", root)
    prefix = P(sys.base_prefix)
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("use standalone Python 3.12 arm64")
    rt = res / "runtime"
    (rt / "bin").mkdir(parents=True)
    shutil.copy2(prefix / "bin/python3.12", rt / "bin")
    shutil.copytree(
        prefix / "lib/python3.12",
        rt / "lib/python3.12",
        ignore=shutil.ignore_patterns(
            "__pycache__",
            "*.pyc",
            "site-packages",
            "test",
            "idlelib",
            "tkinter",
            "ensurepip",
            "turtledemo",
            "_tkinter*",
            "config-*",
            "lib2to3",
        ),
    )
    for config in (rt / "lib/python3.12").glob("_sysconfigdata*.py"):
        config.write_text(
            config.read_text()
            .replace(str(prefix), "/opt/python")
            .replace(str(P.home()), "/opt/local")
        )
    run("codesign", "--force", "--deep", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)


def windows():
    payload = P(sys.argv[3])
    if (
        hashlib.sha256(payload.read_bytes()).hexdigest()
        != "ba6bd811c4eedb19195cf275770ef127e893d63701e24152606e2cb76f6d876a"
    ):
        raise RuntimeError("Use official CPython 3.14.5 embeddable amd64 zip")
    run(
        "dotnet",
        "publish",
        source / "windows/LegionOpen.csproj",
        "-c",
        "Release",
        "--artifacts-path",
        root.parent / "dotnet",
        "-o",
        root,
    )
    core(root / "core")
    with zipfile.ZipFile(payload) as z:
        z.extractall(root / "runtime")
    shutil.copy2(source / "windows/legion-open.cmd", root)
    import os

    ng = P(os.getenv("NUGET_PACKAGES", str(P.home() / ".nuget/packages")))
    for name in [
        "microsoft.netcore.app.runtime.win-x64",
        "microsoft.windowsdesktop.app.runtime.win-x64",
    ]:
        runtime = sorted(
            (ng / name).glob("10.0.*"), key=lambda x: tuple(map(int, x.name.split(".")))
        )[-1]
        for notice in runtime.iterdir():
            if notice.name.upper().startswith(("LICENSE", "THIRD-PARTY-NOTICES")):
                shutil.copy2(notice, root / (name + "-" + notice.name))
    for f in root.glob("*.pdb"):
        f.unlink()


if __name__ == "__main__":
    root.mkdir(parents=True, exist_ok=False)
    {"mac": mac, "windows": windows}[sys.argv[1]]()
    shutil.copy2(source / "README.md", root / "README.md")
