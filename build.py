"""Build a new local preview in a fresh directory. No installer or upload is run."""

import hashlib, pathlib, plistlib, shutil, subprocess, sys, zipfile

P = pathlib.Path
source = P(__file__).resolve().parent
root = P(sys.argv[2]).resolve()


def run(*args):
    subprocess.run(args, check=True, cwd=source)


def core(dest):
    dest.mkdir()
    for name in ("rules.json", "model_profiles.json"):
        shutil.copyfile(source / "core" / name, dest / name)
    for key in (
        "chat_link",
        "setup_flow",
        "workshop",
        "clients",
        "legion",
        "quota",
        "agy_quota",
        "providers",
    ):
        shutil.copyfile(source / "core" / (key + ".py"), dest / (key + ".py"))


def mac():
    testing = "--test" in sys.argv[3:]
    app = root / ("河狸工坊测试.app" if testing else "河狸工坊.app")
    contents = app / "Contents"
    res = contents / "Resources"
    exe = contents / "MacOS" / "河狸工坊"
    exe.parent.mkdir(parents=True)
    run(
        "xcrun",
        "swiftc",
        "-parse-as-library",
        *(["-D", "LEGION_TEST_BUILD"] if testing else []),
        "-module-cache-path",
        root.parent / "modules",
        "-target",
        "arm64-apple-macosx14.0",
        "mac/Mac.swift",
        "-o",
        exe,
    )
    res.mkdir()
    info = dict(
        CFBundleIconFile="AppIcon",
        CFBundleName="河狸工坊",
        CFBundleDisplayName="河狸工坊测试" if testing else "河狸工坊",
        CFBundleIdentifier="org.legionopen.desktop.test" if testing else "org.legionopen.desktop",
        CFBundleShortVersionString="0.1.10",
        CFBundleVersion="11",
        CFBundleExecutable="河狸工坊",
        CFBundlePackageType="APPL",
        NSHighResolutionCapable=True,
        LSMinimumSystemVersion="14.0",
        LSUIElement=True,
    )
    with (contents / "Info.plist").open("wb") as f:
        plistlib.dump(info, f)
    for asset in (
        "Brand.png",
        "AppIcon.icns",
        "Lead.png",
        "Work.png",
        "Review.png",
        "Crew.png",
    ):
        shutil.copy2(source / "assets" / asset, res / asset)
    core(res / "core")
    shutil.copy2(source / "mac/beaver-workshop", res / "legion-open")
    if testing:
        (res / "test-channel").write_text("isolated\n")
    else:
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
        source / "windows/BeaverWorkshop.csproj",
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
    shutil.copy2(source / "windows/beaver-workshop.cmd", root / "legion-open.cmd")
    import json, os

    deps = root / "河狸工坊.deps.json"
    if not deps.is_file():
        raise RuntimeError(f"Missing {deps}")
    data = json.loads(deps.read_text(encoding="utf-8-sig"))
    libraries = data.get("libraries") if isinstance(data, dict) else None
    if not isinstance(libraries, dict):
        raise RuntimeError(f"Invalid libraries in {deps}")
    ng = P(os.getenv("NUGET_PACKAGES") or (P.home() / ".nuget/packages"))
    packs = []
    for pack in (
        "runtimepack.Microsoft.NETCore.App.Runtime.win-x64",
        "runtimepack.Microsoft.WindowsDesktop.App.Runtime.win-x64",
    ):
        versions = [
            k[len(pack) + 1 :]
            for k in libraries
            if isinstance(k, str) and k.startswith(pack + "/")
        ]
        if (
            len(versions) != 1
            or not versions[0]
            or versions[0] in (".", "..")
            or any(c in versions[0] for c in "/\\:")
        ):
            raise RuntimeError(
                f"Expected exact version for {pack} in {deps}, got {versions}"
            )
        name = pack.removeprefix("runtimepack.").lower()
        runtime = ng / name / versions[0].lower()
        if not runtime.is_dir():
            raise RuntimeError(
                f"Missing NuGet runtime pack {runtime} for {pack}/{versions[0]}"
            )
        notices = sorted(
            p
            for p in runtime.iterdir()
            if p.is_file()
            and p.name.upper().startswith(("LICENSE", "THIRD-PARTY-NOTICES"))
        )
        if not notices:
            raise RuntimeError(f"No license notices in {runtime}")
        packs.append((name, notices))
    for name, notices in packs:
        for notice in notices:
            shutil.copy2(notice, root / (name + "-" + notice.name))
    for f in root.glob("*.pdb"):
        f.unlink()


if __name__ == "__main__":
    root.mkdir(parents=True, exist_ok=False)
    {"mac": mac, "windows": windows}[sys.argv[1]]()
    shutil.copy2(source / "GUIDE.md", root / "README.md")
