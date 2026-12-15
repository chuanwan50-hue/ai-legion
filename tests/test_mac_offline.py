"""Isolated offline verification for macOS install gate, bundle verification, and CoreIPC safeguards.

Never touches real ~/Applications, never modifies system state, never opens a real GUI app,
and never contacts external services.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MAC_SWIFT = REPO_ROOT / "mac" / "Mac.swift"


SWIFT_HARNESS_SOURCE = r'''
import Darwin
import Foundation

struct TestFailure: Error, CustomStringConvertible {
    let message: String
    var description: String { message }
}

func check(_ condition: @autoclosure () -> Bool, _ msg: String, file: String = #fileID, line: Int = #line) throws {
    if !condition() {
        throw TestFailure(message: "[\(file):\(line)] \(msg)")
    }
}

@MainActor
func runAllOfflineTests(fixturesDir: URL, workDir: URL) async throws {
    // 1. Build identity & test isolation checks
    try check(AppBuildIdentity.isTestBuild == true, "Expected LEGION_TEST_BUILD to be enabled")
    try check(AppBuildIdentity.expectedBundleIdentifier == "org.legionopen.desktop.test", "Expected test bundle ID")
    try check(AppBuildIdentity.expectedShortVersion == "0.1.10", "Version must remain 0.1.10")
    try check(AppBuildIdentity.expectedBundleVersion == "11", "Build number must remain 11")

    let realHome = AppBuildIdentity.realUserHomePath()
    let attemptedRealHomeEnv = ["LEGION_TEST_HOME": realHome]
    let safeFallbackTestHome = AppBuildIdentity.isolatedTestHomePath(environment: attemptedRealHomeEnv)
    try check(
        AppBuildIdentity.canonicalComparisonPath(safeFallbackTestHome) != AppBuildIdentity.canonicalComparisonPath(realHome),
        "LEGION_TEST_HOME=<realHome> must be rejected so test build never targets real ~/Applications"
    )

    // 2. Earliest entry real-path gate checks (Desktop / Downloads / Documents / CloudDocs / AppTranslocation / symlinks)
    let home1 = workDir.appendingPathComponent("home_gate", isDirectory: true)
    let fm = FileManager.default
    for sub in ["Desktop", "Downloads", "Documents", "Applications", "DesktopTools", "SafeDir",
                "Library/Mobile Documents/com~apple~CloudDocs/Desktop",
                "var/folders/ab/cd/T/AppTranslocation/UUID-1234/d"] {
        try fm.createDirectory(at: home1.appendingPathComponent(sub, isDirectory: true), withIntermediateDirectories: true)
    }
    let env1 = ["LEGION_TEST_HOME": home1.path]

    // Protected paths without any bundle resources on disk -> proves zero reads of sourceApp/Contents/Resources at startup!
    for rel in [
        "Desktop/河狸工坊.app/Contents/MacOS/河狸工坊",
        "Downloads/河狸工坊.app/Contents/MacOS/河狸工坊",
        "Documents/河狸工坊.app/Contents/MacOS/河狸工坊",
        "Library/Mobile Documents/com~apple~CloudDocs/Desktop/河狸工坊.app/Contents/MacOS/河狸工坊",
        "var/folders/ab/cd/T/AppTranslocation/UUID-1234/d/河狸工坊.app/Contents/MacOS/河狸工坊",
    ] {
        let p = home1.appendingPathComponent(rel).path
        let decision = InstallLocationGate.evaluatePath(rawExecutablePath: p, rawArgv0: p, environment: env1)
        try check(decision.requiresGuide == true, "Expected gate to block protected path: \(rel)")
        try check(decision.initialDestinationStatus == .notInstalled, "Expected .notInstalled for fresh test home")
    }

    // Normal paths must NOT trigger guide
    for rel in [
        "Applications/河狸工坊.app/Contents/MacOS/河狸工坊",
        "DesktopTools/河狸工坊.app/Contents/MacOS/河狸工坊",
        "SafeDir/河狸工坊.app/Contents/MacOS/河狸工坊",
    ] {
        let p = home1.appendingPathComponent(rel).path
        let decision = InstallLocationGate.evaluatePath(rawExecutablePath: p, rawArgv0: p, environment: env1)
        try check(decision.requiresGuide == false, "Expected normal path not to show guide: \(rel)")
    }
    let sysAppDecision = InstallLocationGate.evaluatePath(
        rawExecutablePath: "/Applications/河狸工坊.app/Contents/MacOS/河狸工坊",
        rawArgv0: nil,
        environment: env1
    )
    try check(sysAppDecision.requiresGuide == false, "Expected /Applications path not to show guide")

    // Cannot bypass production gate on real user's Desktop / Downloads / Documents!
    for realSub in ["Desktop", "Downloads", "Documents"] {
        let realProtectedApp = realHome + "/" + realSub + "/河狸工坊.app/Contents/MacOS/河狸工坊"
        let decision = InstallLocationGate.evaluatePath(
            rawExecutablePath: realProtectedApp,
            rawArgv0: realProtectedApp,
            environment: [:]
        )
        try check(decision.requiresGuide == true, "Test build must NEVER bypass real \(realSub) gate")
    }

    // Symlink checks:
    // (a) Symlink inside Desktop pointing to SafeDir
    let validFixture = fixturesDir.appendingPathComponent("valid_source.app", isDirectory: true)
    let safeCopy = home1.appendingPathComponent("SafeDir/河狸工坊.app", isDirectory: true)
    try fm.copyItem(at: validFixture, to: safeCopy)
    let desktopLink = home1.appendingPathComponent("Desktop/快捷方式.app")
    try fm.createSymbolicLink(at: desktopLink, withDestinationURL: safeCopy)
    let dLinkDecision = InstallLocationGate.evaluatePath(
        rawExecutablePath: desktopLink.appendingPathComponent("Contents/MacOS/河狸工坊").path,
        rawArgv0: nil,
        environment: env1
    )
    try check(dLinkDecision.requiresGuide == true, "Symlink located on Desktop must trigger guide")

    // (b) Symlink inside SafeDir pointing into Downloads
    let dlCopy = home1.appendingPathComponent("Downloads/河狸工坊.app", isDirectory: true)
    try fm.copyItem(at: validFixture, to: dlCopy)
    let safeLinkToDl = home1.appendingPathComponent("SafeDir/from_dl.app")
    try fm.createSymbolicLink(at: safeLinkToDl, withDestinationURL: dlCopy)
    let sLinkDecision = InstallLocationGate.evaluatePath(
        rawExecutablePath: safeLinkToDl.appendingPathComponent("Contents/MacOS/河狸工坊").path,
        rawArgv0: nil,
        environment: env1
    )
    try check(sLinkDecision.requiresGuide == true, "Symlink resolving into Downloads must trigger guide")

    // (c) Symlink inside SafeDir pointing into AppTranslocation
    let transCopy = home1.appendingPathComponent("var/folders/ab/cd/T/AppTranslocation/UUID-1234/d/河狸工坊.app", isDirectory: true)
    try fm.copyItem(at: validFixture, to: transCopy)
    let safeLinkToTrans = home1.appendingPathComponent("SafeDir/from_trans.app")
    try fm.createSymbolicLink(at: safeLinkToTrans, withDestinationURL: transCopy)
    let tLinkDecision = InstallLocationGate.evaluatePath(
        rawExecutablePath: safeLinkToTrans.appendingPathComponent("Contents/MacOS/河狸工坊").path,
        rawArgv0: nil,
        environment: env1
    )
    try check(tLinkDecision.requiresGuide == true, "Symlink resolving into AppTranslocation must trigger guide")

    // 3. InstallGuideModel: cancel exits immediately without installing or opening
    var cancelTerminated = false
    var cancelOpened: URL?
    let cancelGate = InstallLocationGate.evaluatePath(
        rawExecutablePath: dlCopy.appendingPathComponent("Contents/MacOS/河狸工坊").path,
        environment: env1
    )
    let cancelModel = InstallGuideModel(
        gate: cancelGate,
        sourceBundlePathOverride: dlCopy.path,
        userHomePath: home1.path,
        openAppHandler: { url in cancelOpened = url },
        terminateHandler: { cancelTerminated = true }
    )
    try check(cancelModel.primaryButtonTitle == "安装并打开", "Uninstalled guide must show 安装并打开")
    cancelModel.cancelAndQuit()
    try check(cancelTerminated == true, "Cancel must trigger terminateHandler")
    try check(cancelOpened == nil, "Cancel must not open any app")
    try check(!fm.fileExists(atPath: cancelGate.targetAppURL.path), "Cancel must not install anything")

    // 4. Safe install & open flow (valid identity + deep strict signature + source==product consistency + atomic move)
    var installedOpened: URL?
    var installTerminated = false
    let installModel = InstallGuideModel(
        gate: cancelGate,
        sourceBundlePathOverride: dlCopy.path,
        userHomePath: home1.path,
        openAppHandler: { url in installedOpened = url },
        terminateHandler: { installTerminated = true }
    )
    await installModel.performPrimaryAction()
    try check(installModel.errorMessage == nil, "Expected clean install, got error: \(installModel.errorMessage ?? "")")
    try check(installedOpened?.path == cancelGate.targetAppURL.path, "Expected newly installed app URL to be opened")
    try check(installTerminated == true, "Expected guide to terminate after opening installed app")

    let srcFP = try BundleInstaller.verifyBundle(at: dlCopy, expectedBundleID: AppBuildIdentity.expectedBundleIdentifier)
    let dstFP = try BundleInstaller.verifyBundle(at: cancelGate.targetAppURL, expectedBundleID: AppBuildIdentity.expectedBundleIdentifier)
    try check(srcFP == dstFP, "Installed bundle fingerprint must match source bundle 100%")
    let leftoverStagings = (try? fm.contentsOfDirectory(atPath: cancelGate.applicationsDirURL.path))?.filter {
        $0.hasPrefix(".legion-install-staging-")
    } ?? []
    try check(leftoverStagings.isEmpty, "No staging directories may remain after successful install")

    // 5. Already installed flow -> "打开已安装版" (must not touch protected source bundle!)
    let ghostProtectedExe = home1.appendingPathComponent("Desktop/不存在的包.app/Contents/MacOS/河狸工坊").path
    let alreadyGate = InstallLocationGate.evaluatePath(rawExecutablePath: ghostProtectedExe, environment: env1)
    try check(alreadyGate.requiresGuide == true, "Expected guide on Desktop")
    try check(alreadyGate.initialDestinationStatus == .installedValid, "Expected .installedValid")
    var reopenedURL: URL?
    var reopenTerminated = false
    let openExistingModel = InstallGuideModel(
        gate: alreadyGate,
        sourceBundlePathOverride: home1.appendingPathComponent("Desktop/不存在的包.app").path,
        userHomePath: home1.path,
        openAppHandler: { url in reopenedURL = url },
        terminateHandler: { reopenTerminated = true }
    )
    try check(openExistingModel.primaryButtonTitle == "打开已安装版", "Already installed guide must show 打开已安装版")
    await openExistingModel.performPrimaryAction()
    try check(openExistingModel.errorMessage == nil, "Opening valid installed app should not error")
    try check(reopenedURL?.path == alreadyGate.targetAppURL.path, "Must open verified installed app")
    try check(reopenTerminated == true, "Must terminate guide after opening installed app")

    // 6. Read-only AppTranslocation + executable symlink install check
    let homeRo = workDir.appendingPathComponent("home_readonly_trans", isDirectory: true)
    let roTransDir = homeRo.appendingPathComponent("var/AppTranslocation/RO-1/d", isDirectory: true)
    try fm.createDirectory(at: roTransDir, withIntermediateDirectories: true)
    try fm.createDirectory(at: homeRo.appendingPathComponent("Desktop", isDirectory: true), withIntermediateDirectories: true)
    let roSource = roTransDir.appendingPathComponent("河狸工坊.app", isDirectory: true)
    try fm.copyItem(at: validFixture, to: roSource)
    _ = Darwin.chmod(roSource.path, 0o555)
    let exeSymlinkOnDesktop = homeRo.appendingPathComponent("Desktop/启动链接")
    try fm.createSymbolicLink(at: exeSymlinkOnDesktop, withDestinationURL: roSource.appendingPathComponent("Contents/MacOS/河狸工坊"))
    let envRo = ["LEGION_TEST_HOME": homeRo.path]
    let roGate = InstallLocationGate.evaluatePath(rawExecutablePath: exeSymlinkOnDesktop.path, environment: envRo)
    try check(roGate.requiresGuide == true, "Symlink to read-only translocated binary must show guide")
    let installedFromRo = try BundleInstaller.installVerifiedBundle(
        from: exeSymlinkOnDesktop,
        to: roGate.applicationsDirURL,
        userHomePath: homeRo.path
    )
    var roInstalledStat = stat()
    try check(Darwin.lstat(installedFromRo.path, &roInstalledStat) == 0, "Installed app from RO translocation must exist")
    try check((roInstalledStat.st_mode & 0o700) == 0o700, "Installed app directory must have owner rwx restored")
    _ = Darwin.chmod(roSource.path, 0o755)

    // 7. Never overwrite & never blindly open: old version, different bundle ID, prod bundle ID, corrupted signature, symlinks
    let conflictFixtures: [(String, URL)] = [
        ("old_version", fixturesDir.appendingPathComponent("old_version.app", isDirectory: true)),
        ("prod_identity", fixturesDir.appendingPathComponent("prod_identity.app", isDirectory: true)),
        ("other_product", fixturesDir.appendingPathComponent("other_product.app", isDirectory: true)),
        ("tampered_bundle", fixturesDir.appendingPathComponent("tampered_bundle.app", isDirectory: true)),
    ]
    for (label, badBundle) in conflictFixtures {
        let h = workDir.appendingPathComponent("home_conflict_\(label)", isDirectory: true)
        let apps = h.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        let dst = apps.appendingPathComponent("河狸工坊.app", isDirectory: true)
        try fm.copyItem(at: badBundle, to: dst)
        let markerPlistBefore = try Data(contentsOf: dst.appendingPathComponent("Contents/Info.plist"))

        let status = BundleInstaller.inspectDestinationStatus(
            targetAppURL: dst,
            applicationsDirURL: apps,
            userHomePath: h.path,
            expectedBundleID: AppBuildIdentity.expectedBundleIdentifier
        )
        if case .conflict = status {
            // Expected
        } else {
            throw TestFailure(message: "Expected .conflict for \(label), got \(status)")
        }

        // Verify open is refused
        var openRejected = false
        do {
            _ = try BundleInstaller.verifyInstalledBeforeOpen(targetAppURL: dst, applicationsDirURL: apps, userHomePath: h.path)
        } catch {
            openRejected = true
        }
        try check(openRejected, "Must refuse to open \(label)")

        // Verify install/overwrite is refused and existing bundle is untouched
        var installRejected = false
        do {
            _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: h.path)
        } catch {
            installRejected = true
        }
        try check(installRejected, "Must refuse to overwrite \(label)")
        let markerPlistAfter = try Data(contentsOf: dst.appendingPathComponent("Contents/Info.plist"))
        try check(markerPlistBefore == markerPlistAfter, "Existing \(label) Info.plist must remain completely untouched")
    }

    // Symlink at destination (pointing to valid app AND dangling symlink) + symlinked Applications folder
    do {
        let hSym = workDir.appendingPathComponent("home_conflict_symlink_dst", isDirectory: true)
        let apps = hSym.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        let dstLink = apps.appendingPathComponent("河狸工坊.app")
        try fm.createSymbolicLink(at: dstLink, withDestinationURL: validFixture)
        let st = BundleInstaller.inspectDestinationStatus(
            targetAppURL: dstLink,
            applicationsDirURL: apps,
            userHomePath: hSym.path,
            expectedBundleID: AppBuildIdentity.expectedBundleIdentifier
        )
        if case .conflict = st {} else { throw TestFailure(message: "Symlink destination must be .conflict") }
        var refusedOpen = false
        do { _ = try BundleInstaller.verifyInstalledBeforeOpen(targetAppURL: dstLink, applicationsDirURL: apps, userHomePath: hSym.path) }
        catch { refusedOpen = true }
        try check(refusedOpen, "Must never open symlink at destination")
        var refusedInstall = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: hSym.path) }
        catch { refusedInstall = true }
        try check(refusedInstall, "Must never overwrite symlink at destination")
        var lst = stat()
        try check(Darwin.lstat(dstLink.path, &lst) == 0 && (lst.st_mode & S_IFMT) == S_IFLNK, "Destination symlink must remain intact")
    }

    do {
        let hDangling = workDir.appendingPathComponent("home_conflict_dangling_dst", isDirectory: true)
        let apps = hDangling.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        let dstLink = apps.appendingPathComponent("河狸工坊.app")
        try fm.createSymbolicLink(atPath: dstLink.path, withDestinationPath: "/nonexistent/nowhere.app")
        var refusedInstall = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: hDangling.path) }
        catch { refusedInstall = true }
        try check(refusedInstall, "Must never overwrite dangling symlink at destination")
    }

    do {
        let hSymApps = workDir.appendingPathComponent("home_conflict_symlink_apps_dir", isDirectory: true)
        let realTarget = workDir.appendingPathComponent("real_elsewhere_apps", isDirectory: true)
        try fm.createDirectory(at: hSymApps, withIntermediateDirectories: true)
        try fm.createDirectory(at: realTarget, withIntermediateDirectories: true)
        let symApps = hSymApps.appendingPathComponent("Applications")
        try fm.createSymbolicLink(at: symApps, withDestinationURL: realTarget)
        var refusedInstall = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: symApps, userHomePath: hSymApps.path) }
        catch { refusedInstall = true }
        try check(refusedInstall, "Must refuse installing through symlinked Applications directory")
        try check(!fm.fileExists(atPath: realTarget.appendingPathComponent("河狸工坊.app").path), "Symlink target must remain empty")
    }

    // 8. Invalid source bundles (tampered signature & escaping internal symlink) & failure recovery hooks
    for badSourceName in ["tampered_bundle.app", "escaping_symlink.app"] {
        let hBadSrc = workDir.appendingPathComponent("home_badsrc_\(badSourceName)", isDirectory: true)
        let apps = hBadSrc.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: hBadSrc, withIntermediateDirectories: true)
        var rejected = false
        do {
            _ = try BundleInstaller.installVerifiedBundle(
                from: fixturesDir.appendingPathComponent(badSourceName, isDirectory: true),
                to: apps,
                userHomePath: hBadSrc.path
            )
        } catch {
            rejected = true
        }
        try check(rejected, "Invalid source \(badSourceName) must be rejected")
        try check(!fm.fileExists(atPath: apps.appendingPathComponent("河狸工坊.app").path), "Destination must not be created for invalid source")
    }

    // Failure recovery A: staged product tampered before move -> aborts, cleans staging, leaves no app
    do {
        let hStageFail = workDir.appendingPathComponent("home_stage_tamper", isDirectory: true)
        let apps = hStageFail.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        BundleInstaller.testBeforeVerifyStagedHook = { stagedURL in
            try Data("corrupted".utf8).write(to: stagedURL.appendingPathComponent("Contents/Resources/legion-open"))
        }
        defer { BundleInstaller.testBeforeVerifyStagedHook = nil }

        var failed = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: hStageFail.path) }
        catch { failed = true }
        try check(failed, "Tampered staged bundle must fail verification")
        let items = try fm.contentsOfDirectory(atPath: apps.path)
        try check(items.isEmpty, "Staging directory must be cleaned up on staging failure, found: \(items)")
    }

    // Failure recovery B: concurrent race places file at dst right before RENAME_EXCL -> pre-existing file untouched, staging cleaned
    do {
        let hRace = workDir.appendingPathComponent("home_rename_excl_race", isDirectory: true)
        let apps = hRace.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        let dst = apps.appendingPathComponent("河狸工坊.app")
        BundleInstaller.testBeforeVerifyStagedHook = { _ in
            try Data("concurrent-winner".utf8).write(to: dst)
        }
        defer { BundleInstaller.testBeforeVerifyStagedHook = nil }

        var raceRejected = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: hRace.path) }
        catch { raceRejected = true }
        try check(raceRejected, "RENAME_EXCL must reject concurrent destination race")
        let preserved = try String(contentsOf: dst, encoding: .utf8)
        try check(preserved == "concurrent-winner", "RENAME_EXCL must preserve concurrent file without overwriting")
        let stagings = (try fm.contentsOfDirectory(atPath: apps.path)).filter { $0.hasPrefix(".legion-install-staging-") }
        try check(stagings.isEmpty, "Staging directory must be cleaned up after RENAME_EXCL collision")
    }

    // Failure recovery C: post-move verification detects corruption -> rolls back our moved inode and cleans staging
    do {
        let hPostFail = workDir.appendingPathComponent("home_post_move_rollback", isDirectory: true)
        let apps = hPostFail.appendingPathComponent("Applications", isDirectory: true)
        try fm.createDirectory(at: apps, withIntermediateDirectories: true)
        BundleInstaller.testAfterMoveBeforeVerifyHook = { movedDstURL in
            try Data("post-move-corrupt".utf8).write(to: movedDstURL.appendingPathComponent("Contents/Resources/legion-open"))
        }
        defer { BundleInstaller.testAfterMoveBeforeVerifyHook = nil }

        var postFailed = false
        do { _ = try BundleInstaller.installVerifiedBundle(from: validFixture, to: apps, userHomePath: hPostFail.path) }
        catch { postFailed = true }
        try check(postFailed, "Post-move corruption must fail")
        let items = try fm.contentsOfDirectory(atPath: apps.path)
        try check(items.isEmpty, "Post-move failure must roll back newly moved bundle and clean staging, found: \(items)")
    }

    // 9. CoreIPC real subprocess test: safe working directory + isolated test LEGION_HOME + LEGION_HOME preservation
    do {
        let hIPC = workDir.appendingPathComponent("home_real_ipc", isDirectory: true)
        let dlDir = hIPC.appendingPathComponent("Downloads", isDirectory: true)
        try fm.createDirectory(at: dlDir, withIntermediateDirectories: true)

        let mockBin = workDir.appendingPathComponent("mock_legion_bin.sh")
        let script = """
        #!/bin/sh
        read -r line
        printf '{"ok":true,"data":{"cwd":"%s","legionHome":"%s"}}\\n' "$(pwd)" "${LEGION_HOME:-}"
        """
        try Data(script.utf8).write(to: mockBin)
        _ = Darwin.chmod(mockBin.path, 0o700)

        let prevCwd = fm.currentDirectoryPath
        defer { _ = fm.changeCurrentDirectoryPath(prevCwd) }
        // Deliberately move current process cwd into a protected Downloads directory!
        try check(fm.changeCurrentDirectoryPath(dlDir.path), "Failed to chdir into test Downloads")

        setenv("LEGION_TEST_HOME", hIPC.path, 1)
        setenv("LEGION_BIN", mockBin.path, 1)
        unsetenv("LEGION_HOME")

        let raw1 = try await CoreIPC.send(["op": "probe_env"])
        let obj1 = (try JSONSerialization.jsonObject(with: raw1)) as? [String: Any] ?? [:]
        let childCwd1 = (obj1["cwd"] as? String) ?? ""
        let childHome1 = (obj1["legionHome"] as? String) ?? ""
        try check(!childCwd1.isEmpty, "Expected child cwd")
        try check(
            !InstallLocationGate.isProtectedOrTranslocatedPath(childCwd1, environment: ["LEGION_TEST_HOME": hIPC.path]),
            "CoreIPC subprocess cwd must NEVER be in protected directory, got: \(childCwd1)"
        )
        try check(
            childHome1.contains("org.legionopen.desktop.test"),
            "Test build without LEGION_HOME must isolate data dir to org.legionopen.desktop.test, got: \(childHome1)"
        )

        // Now set explicit LEGION_HOME and verify it is preserved verbatim ("保留原环境变量 LEGION_HOME")
        let customHome = workDir.appendingPathComponent("custom_legion_home", isDirectory: true)
        setenv("LEGION_HOME", customHome.path, 1)
        let raw2 = try await CoreIPC.send(["op": "probe_env"])
        let obj2 = (try JSONSerialization.jsonObject(with: raw2)) as? [String: Any] ?? [:]
        let childHome2 = (obj2["legionHome"] as? String) ?? ""
        try check(
            AppBuildIdentity.canonicalComparisonPath(childHome2) == AppBuildIdentity.canonicalComparisonPath(customHome.path),
            "Explicit LEGION_HOME must be preserved verbatim, expected \(customHome.path), got \(childHome2)"
        )
        unsetenv("LEGION_HOME")
        unsetenv("LEGION_BIN")
    }

    // 10. Permission denial non-looping, cross-restart persistence, scoped blocking, and manual source quota retry
    do {
        let prefsFile = workDir.appendingPathComponent("prefs_test/org.legionopen.desktop.test.json")
        let prefs = AppPreferences(fileURL: prefsFile)

        var sentPayloads: [[String: Any]] = []
        var denyRefresh = false
        var denyState = false
        var agyBlockedInPython = true

        CoreIPC.testTransport = { body, safeCwd in
            try check(!safeCwd.path.isEmpty, "safeCwd must not be empty")
            sentPayloads.append(body)
            let op = (body["op"] as? String) ?? ""
            if op == "state" {
                if denyState {
                    throw LegionCoreError.permissionDenied("访问权限被拒绝：无法读取状态数据库")
                }
                let stateObj: [String: Any] = [
                    "lead": "m1",
                    "members": [
                        [
                            "id": "m1", "name": "主控", "source": "src_agy",
                            "model": "gemini-4-neon", "family": "gemini",
                            "roles": ["lead"], "caps": ["lead"], "enabled": true, "verified": true
                        ]
                    ],
                    "sources": [
                        // Source 1: Python source-level refreshBlocked + refreshReason + checked
                        [
                            "id": "src_agy",
                            "name": "反重力",
                            "kind": "agy",
                            "endpoint": "/usr/local/bin/agy",
                            "limit": 3,
                            "quota": agyBlockedInPython ? "5h余 75%" : "5h余 92%",
                            "refreshBlocked": agyBlockedInPython,
                            "refreshReason": agyBlockedInPython ? "拒绝访问反重力本地目录" : "",
                            "checked": 1734200000
                        ],
                        // Source 2: Legacy empty/missing refreshBlocked, refreshReason, checked fields ("兼容空字段")
                        [
                            "id": "src_legacy",
                            "name": "OpenAI",
                            "kind": "openai",
                            "endpoint": "https://api.example.com/v1",
                            "limit": 2,
                            "quota": ""
                        ]
                    ]
                ]
                return try JSONSerialization.data(withJSONObject: stateObj)
            }
            if op == "settings" {
                let settingsObj: [String: Any] = [
                    "paused": false,
                    "rev": 1,
                    "active": ["m1", "", ""],
                    "activeNames": ["主控", "", ""],
                    "draft": false,
                    "groups": [],
                    "features": []
                ]
                return try JSONSerialization.data(withJSONObject: settingsObj)
            }
            if op == "refresh" {
                if denyRefresh {
                    throw LegionCoreError.permissionDenied("系统凭据库拒绝读取额度")
                }
                if (body["manual"] as? Bool) == true && (body["id"] as? String) == "src_agy" {
                    agyBlockedInPython = false
                }
                return Data("{}".utf8)
            }
            return Data("{}".utf8)
        }
        defer { CoreIPC.testTransport = nil }

        let store1 = LegionStore(isSelfCheck: false, prefs: prefs)
        await store1.refreshState(isBackgroundPoll: false, manual: false)
        await store1.loadSettings(preserveErrors: true, manual: false)

        // Verify SourceItem decoding with both populated and missing fields
        try check(store1.state.sources.count == 2, "Expected 2 sources")
        let sAgy = store1.state.sources[0]
        let sLegacy = store1.state.sources[1]
        try check(sAgy.refreshBlocked == true, "Expected src_agy refreshBlocked == true")
        try check(sAgy.refreshReason == "拒绝访问反重力本地目录", "Expected src_agy refreshReason")
        try check(sAgy.checked == 1734200000, "Expected src_agy checked timestamp")
        try check(sLegacy.refreshBlocked == false, "Missing refreshBlocked must default to false")
        try check(sLegacy.refreshReason == "", "Missing refreshReason must default to empty string")
        try check(sLegacy.checked == nil, "Missing checked must default to nil")
        try check(sLegacy.quota == "未知", "Empty quota must default to 未知")

        // Background refresh when at least one source is unblocked must send op=refresh WITHOUT manual
        sentPayloads.removeAll()
        await store1.performBackgroundQuotaRefresh()
        try check(sentPayloads.count == 1, "Expected 1 background refresh call")
        try check((sentPayloads[0]["op"] as? String) == "refresh", "Expected op=refresh")
        try check(sentPayloads[0]["manual"] == nil, "Background refresh must NEVER include manual")

        // When ALL sources have refreshBlocked == true, background refresh must NOT loop IPC calls
        store1.state.sources[1].refreshBlocked = true
        sentPayloads.removeAll()
        await store1.performBackgroundQuotaRefresh()
        try check(sentPayloads.isEmpty, "When all sources have refreshBlocked==true, background refresh must not fire")
        store1.state.sources[1].refreshBlocked = false

        // Manual per-source retry must send op=refresh, id=src_agy, manual=true and refresh state
        sentPayloads.removeAll()
        await store1.manualRetrySourceQuota(sourceId: "src_agy")
        try check(sentPayloads.count >= 2, "Expected manual refresh + state reload")
        try check((sentPayloads[0]["op"] as? String) == "refresh", "First call must be op=refresh")
        try check((sentPayloads[0]["id"] as? String) == "src_agy", "Manual source retry must pass id=src_agy")
        try check((sentPayloads[0]["manual"] as? Bool) == true, "Manual source retry must pass manual=true")
        try check(store1.state.sources[0].refreshBlocked == false, "src_agy should unblock after manual retry")
        try check(store1.state.sources[0].quota == "5h余 92%", "src_agy quota should update after manual retry")

        // Mac-side CoreIPC permission denial on "refresh": must stop looping, preserve last updated time, survive restart, and NOT block "state" or "settings"!
        denyRefresh = true
        sentPayloads.removeAll()
        await store1.performBackgroundQuotaRefresh()
        try check(sentPayloads.count == 1, "Initial denied background refresh called once")
        try check(store1.isRefreshQueryBlocked == true, "Refresh query must be marked blocked")
        try check((store1.quotaRefreshError ?? "").contains("系统凭据库拒绝读取额度"), "Must display denial reason")
        try check((store1.quotaRefreshError ?? "").contains("上次更新："), "Must display last updated time")

        // Subsequent background refresh ticks must NOT invoke CoreIPC ("权限拒绝后不循环刷新")
        sentPayloads.removeAll()
        await store1.performBackgroundQuotaRefresh()
        await store1.performBackgroundQuotaRefresh()
        try check(sentPayloads.isEmpty, "Blocked refresh query must NOT loop in background")

        // Other queries ("state", "settings") must NOT be blocked ("仅阻止相应查询，不能因一项阻塞其他操作")
        await store1.refreshState(isBackgroundPoll: true, manual: false)
        await store1.loadSettings(preserveErrors: true, manual: false)
        let opsExecuted = sentPayloads.compactMap { $0["op"] as? String }
        try check(opsExecuted == ["state", "settings"], "Other operations must continue unaffected, got \(opsExecuted)")

        // Simulate App restart with same persisted AppPreferences ("拒绝需跨重启")
        sentPayloads.removeAll()
        let storeRestarted = LegionStore(isSelfCheck: false, prefs: prefs)
        try check(storeRestarted.isRefreshQueryBlocked == true, "Refresh permission block must persist across restart")
        try check((storeRestarted.quotaRefreshError ?? "").contains("系统凭据库拒绝读取额度"), "Reason must persist across restart")
        try check((storeRestarted.quotaRefreshError ?? "").contains("上次更新："), "Last updated time must persist across restart")
        await storeRestarted.refreshState(isBackgroundPoll: false, manual: false)
        await storeRestarted.performBackgroundQuotaRefresh()
        let restartOps = sentPayloads.compactMap { $0["op"] as? String }
        try check(restartOps == ["state"], "Across restart, blocked refresh must still not fire automatically, got \(restartOps)")

        // Now test "state" permission denial -> blocks automatic polling & across restart, while settings works, and manual retry recovers!
        denyState = true
        sentPayloads.removeAll()
        await storeRestarted.refreshState(isBackgroundPoll: true, manual: false)
        try check(storeRestarted.isStateQueryBlocked == true, "State query must block on permission denial")
        try check((storeRestarted.stateError ?? "").contains("无法读取状态数据库"), "State error must show reason")
        try check((storeRestarted.stateError ?? "").contains("上次更新："), "State error must show last updated time")

        sentPayloads.removeAll()
        await storeRestarted.refreshState(isBackgroundPoll: true, manual: false)
        try check(sentPayloads.isEmpty, "Blocked state query must not loop on background poll")

        let storeRestarted2 = LegionStore(isSelfCheck: false, prefs: prefs)
        try check(storeRestarted2.isStateQueryBlocked == true, "State block must persist across restart")
        sentPayloads.removeAll()
        await storeRestarted2.refreshState(isBackgroundPoll: false, manual: false)
        await storeRestarted2.loadSettings(preserveErrors: true, manual: false)
        try check(sentPayloads.compactMap { $0["op"] as? String } == ["settings"], "Blocked state must not block settings across restart")

        // Manual retry on state after permission restored
        denyState = false
        sentPayloads.removeAll()
        await storeRestarted2.refreshState(isBackgroundPoll: false, manual: true)
        try check(sentPayloads.compactMap { $0["op"] as? String } == ["state"], "Manual retry must invoke state query")
        try check(storeRestarted2.isStateQueryBlocked == false, "Successful manual retry must clear state block")
        try check(storeRestarted2.stateError == nil, "Successful manual retry must clear stateError")
    }
    // Exit must persist the pause before AppKit is allowed to quit.
    do {
        let prefs = AppPreferences(fileURL: workDir.appendingPathComponent("pause-test.json"))
        let store = LegionStore(isSelfCheck: false, prefs: prefs)
        var seq: [String] = []
        var mode = "ok"
        CoreIPC.testTransport = { body, _ in
            let op = body["op"] as? String ?? ""
            seq.append(op)
            if op == "pause" {
                try check(body["paused"] as? Bool == true, "Exit tried to resume")
                if mode == "denied" { throw LegionCoreError.permissionDenied("test") }
                return Data("{}".utf8)
            }
            if op == "chat_state" { return Data(#"{"folder":"","message":"","worker":"","code":"","registered":true,"pending":true,"verified":false,"allowed":false}"#.utf8) }
            if op == "chat_off" { return Data("{}".utf8) }
            try check(op == "settings", "Unexpected exit action")
            return Data((mode == "lost" ? "{\"paused\":false}" : "{\"paused\":true}").utf8)
        }
        defer { CoreIPC.testTransport = nil }
        for failure in ["denied", "lost"] {
            mode = failure
            var failed = false
            do { try await store.pauseForQuit() } catch { failed = true }
            try check(failed && !store.isGloballyPaused && !store.isTogglingPause, "Failed pause must cancel quit")
        }
        mode = "ok"; seq.removeAll()
        store.isTogglingPause = true
        let waiting = Task { @MainActor in try await store.pauseForQuit() }
        try await Task.sleep(nanoseconds: 90_000_000)
        try check(seq.isEmpty, "Exit must wait for manual toggle")
        store.isTogglingPause = false
        try await waiting.value
        try check(seq == ["pause", "settings", "chat_state", "chat_off"] && store.isGloballyPaused, "Pause must be read back")
        let reopened = LegionStore(isSelfCheck: false, prefs: prefs)
        await reopened.loadSettings()
        try check(reopened.isGloballyPaused && seq == ["pause", "settings", "chat_state", "chat_off", "settings"], "Restart must never auto-resume")
        let data = Data(#"{"items":[{"id":"bad","roles":["lead"],"selectable":false},{"id":"ok","roles":["lead","work","review"],"selectable":true}]}"#.utf8)
        reopened.activePlan = try JSONDecoder().decode(PlanData.self, from:data)
        reopened.editingPick = ["bad","ok","ok"]
        try check(!reopened.hasCompletePlanPick && reopened.missingRoleTitlesInPlan == ["主导"], "Show the unusable role even if another choice exists")
    }

}

@main
struct OfflineMacTestRunner {
    static func main() async {
        let args = CommandLine.arguments
        guard args.count >= 3 else {
            fputs("Usage: mac_offline_tests <fixturesDir> <workDir>\n", stderr)
            exit(2)
        }
        let fixturesDir = URL(fileURLWithPath: args[1], isDirectory: true)
        let workDir = URL(fileURLWithPath: args[2], isDirectory: true)
        do {
            try await runAllOfflineTests(fixturesDir: fixturesDir, workDir: workDir)
            print("ALL_MAC_OFFLINE_TESTS_PASSED")
        } catch {
            fputs("MAC_OFFLINE_TEST_FAILED: \(error)\n", stderr)
            exit(1)
        }
    }
}
'''


def _build_fixture_bundle(
    dest_app: Path,
    stub_macho: Path,
    *,
    bundle_id: str,
    short_version: str = "0.1.10",
    bundle_version: str = "11",
    sign: bool = True,
    tamper_after_sign: bool = False,
    add_escaping_symlink: bool = False,
) -> None:
    contents = dest_app / "Contents"
    macos = contents / "MacOS"
    res = contents / "Resources"
    core = res / "core"
    macos.mkdir(parents=True, exist_ok=True)
    core.mkdir(parents=True, exist_ok=True)

    exe = macos / "河狸工坊"
    shutil.copy2(stub_macho, exe)
    exe.chmod(0o755)

    info = {
        "CFBundleName": "河狸工坊",
        "CFBundleDisplayName": "河狸工坊",
        "CFBundleIdentifier": bundle_id,
        "CFBundleShortVersionString": short_version,
        "CFBundleVersion": bundle_version,
        "CFBundleExecutable": "河狸工坊",
        "CFBundlePackageType": "APPL",
        "LSMinimumSystemVersion": "14.0",
        "LSUIElement": True,
    }
    with (contents / "Info.plist").open("wb") as f:
        plistlib.dump(info, f)

    entry = res / "legion-open"
    entry.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    entry.chmod(0o755)
    (core / "rules.json").write_text('{"groups":[],"features":[]}\n', encoding="utf-8")

    if add_escaping_symlink:
        (res / "escape_link").symlink_to("../../../../etc/hosts")

    if sign:
        subprocess.run(
            ["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(dest_app)],
            check=True,
            capture_output=True,
            text=True,
        )

    if tamper_after_sign:
        entry.write_text("#!/bin/sh\necho tampered\n", encoding="utf-8")


@unittest.skipUnless(sys.platform == "darwin", "macOS offline verification only")
class MacOfflineInstallAndIPCTests(unittest.TestCase):
    def _prepare_workspace(self) -> Path:
        keep_root = os.environ.get("LEGION_TEST_SCRATCH_DIR", "").strip()
        if keep_root:
            base = Path(keep_root).resolve()
            base.mkdir(parents=True, exist_ok=True)
            run_dir = Path(tempfile.mkdtemp(prefix="run_", dir=str(base)))
            return run_dir
        tmp = tempfile.TemporaryDirectory(prefix="legion_mac_test_")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def _run_tool(self, cmd: list[str], env: dict[str, str]) -> None:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertEqual(
            proc.returncode,
            0,
            f"Command failed ({' '.join(cmd)}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_production_typecheck_and_isolated_offline_suite(self) -> None:
        scratch = self._prepare_workspace()
        compile_env = dict(os.environ)
        # Keep TMPDIR short ASCII (macOS default /var/folders/...) so swiftc/clang module locks never hit path limits on deep UTF-8 folders.
        if len(compile_env.get("TMPDIR", "").encode("utf-8")) > 72:
            compile_env.pop("TMPDIR", None)

        # 1. Production build typecheck (no test flags)
        self._run_tool(
            [
                "xcrun",
                "swiftc",
                "-parse-as-library",
                "-target",
                "arm64-apple-macosx14.0",
                "-typecheck",
                str(MAC_SWIFT),
            ],
            env=compile_env,
        )

        # 2. Build a tiny real Mach-O stub executable for signed .app test fixtures (never launched)
        stub_src = scratch / "stub.c"
        stub_bin = scratch / "stub_macho"
        stub_src.write_text("int main(void) { return 0; }\n", encoding="utf-8")
        self._run_tool(
            ["xcrun", "clang", "-target", "arm64-apple-macosx14.0", str(stub_src), "-o", str(stub_bin)],
            env=compile_env,
        )

        fixtures = scratch / "fixtures"
        fixtures.mkdir(parents=True, exist_ok=True)

        _build_fixture_bundle(
            fixtures / "valid_source.app",
            stub_bin,
            bundle_id="org.legionopen.desktop.test",
            short_version="0.1.10",
            bundle_version="11",
        )
        _build_fixture_bundle(
            fixtures / "old_version.app",
            stub_bin,
            bundle_id="org.legionopen.desktop.test",
            short_version="0.1.6",
            bundle_version="7",
        )
        _build_fixture_bundle(
            fixtures / "prod_identity.app",
            stub_bin,
            bundle_id="org.legionopen.desktop",
            short_version="0.1.10",
            bundle_version="11",
        )
        _build_fixture_bundle(
            fixtures / "other_product.app",
            stub_bin,
            bundle_id="com.example.unrelated",
            short_version="0.1.10",
            bundle_version="11",
        )
        _build_fixture_bundle(
            fixtures / "tampered_bundle.app",
            stub_bin,
            bundle_id="org.legionopen.desktop.test",
            short_version="0.1.10",
            bundle_version="11",
            tamper_after_sign=True,
        )
        _build_fixture_bundle(
            fixtures / "escaping_symlink.app",
            stub_bin,
            bundle_id="org.legionopen.desktop.test",
            short_version="0.1.10",
            bundle_version="11",
            sign=False,
            add_escaping_symlink=True,
        )

        # 3. Compile Mac.swift + offline Swift test harness with -D LEGION_TEST_BUILD -D LEGION_UNIT_TEST_HARNESS
        harness_swift = scratch / "harness.swift"
        harness_bin = scratch / "mac_offline_tests"
        harness_swift.write_text(SWIFT_HARNESS_SOURCE, encoding="utf-8")

        self._run_tool(
            [
                "xcrun",
                "swiftc",
                "-parse-as-library",
                "-D",
                "LEGION_TEST_BUILD",
                "-D",
                "LEGION_UNIT_TEST_HARNESS",
                "-target",
                "arm64-apple-macosx14.0",
                str(MAC_SWIFT),
                str(harness_swift),
                "-o",
                str(harness_bin),
            ],
            env=compile_env,
        )

        # 4. Run isolated headless Swift verification suite
        work_dir = scratch / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        run_env = dict(
            compile_env,
            LEGION_TEST_HOME=str(work_dir / "default_test_home"),
        )
        run_env.pop("LEGION_HOME", None)
        run_env.pop("LEGION_BIN", None)

        proc = subprocess.run(
            [str(harness_bin), str(fixtures), str(work_dir)],
            env=run_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"Swift offline tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("ALL_MAC_OFFLINE_TESTS_PASSED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
