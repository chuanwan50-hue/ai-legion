import AppKit
import Foundation
import SwiftUI

// MARK: - Data Models

struct MemberItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var source: String
    var model: String
    var family: String
    var roles: [String]
    var caps: [String]
    var enabled: Bool
    var verified: Bool

    init(
        id: String,
        name: String,
        source: String,
        model: String,
        family: String,
        roles: [String],
        caps: [String],
        enabled: Bool,
        verified: Bool
    ) {
        self.id = id
        self.name = name
        self.source = source
        self.model = model
        self.family = family
        self.roles = roles
        self.caps = caps
        self.enabled = enabled
        self.verified = verified
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.source = c.flexString(.source)
        self.model = c.flexString(.model)
        self.family = c.flexString(.family)
        self.roles = c.flexStringArray(.roles)
        self.caps = c.flexStringArray(.caps)
        self.enabled = c.flexBool(.enabled, default: false)
        self.verified = c.flexBool(.verified, default: false)
    }
}

struct SourceItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var kind: String
    var endpoint: String
    var limit: Int
    var quota: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.kind = c.flexString(.kind)
        self.endpoint = c.flexString(.endpoint)
        self.limit = c.flexInt(.limit, default: 3)
        let q = c.flexString(.quota)
        self.quota = q.isEmpty ? "未知" : q
    }
}

struct JobItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var status: String
    var answer: String
    var model: String
    var kind: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.status = c.flexString(.status)
        self.answer = c.flexString(.answer)
        self.model = c.flexString(.model)
        self.kind = c.flexString(.kind)
    }
}

struct ToolItem: Identifiable, Equatable, Codable {
    var id: String { kind }
    var kind: String
    var name: String
    var path: String
    var url: String

    init(kind: String, name: String, path: String, url: String) {
        self.kind = kind
        self.name = name
        self.path = path
        self.url = url
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.kind = c.flexString(.kind)
        self.name = c.flexString(.name)
        self.path = c.flexString(.path)
        self.url = c.flexString(.url)
    }

    private enum CodingKeys: String, CodingKey {
        case kind, name, path, url
    }
}

struct LegionState: Equatable, Codable {
    var members: [MemberItem] = []
    var lead: String = ""
    var prefer: String = ""
    var review: String = ""
    var days: Int = 0
    var sources: [SourceItem] = []
    var jobs: [JobItem] = []
    var tools: [ToolItem] = []

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.members = (try? c.decodeIfPresent([MemberItem].self, forKey: .members)) ?? []
        self.lead = c.flexString(.lead)
        self.prefer = c.flexString(.prefer)
        self.review = c.flexString(.review)
        self.days = c.flexInt(.days, default: 0)
        self.sources = (try? c.decodeIfPresent([SourceItem].self, forKey: .sources)) ?? []
        self.jobs = (try? c.decodeIfPresent([JobItem].self, forKey: .jobs)) ?? []
        self.tools = (try? c.decodeIfPresent([ToolItem].self, forKey: .tools)) ?? []
    }
}

struct DiscoverResult: Codable {
    var models: [String]

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.models = c.flexStringArray(.models)
    }
}

struct PreviewTicket: Identifiable, Equatable {
    var id: String { ticket }
    var ticket: String
    var summary: String
    var kind: String
    var requestedMemberName: String
    var promptPreview: String
}

struct InFlightSubmission: Identifiable, Equatable {
    var id: String
    var kind: String
    var promptSnippet: String
    var startedAt: Date
}

extension KeyedDecodingContainer {
    func flexString(_ key: Key) -> String {
        if let s = try? decodeIfPresent(String.self, forKey: key) { return s }
        if let i = try? decodeIfPresent(Int.self, forKey: key) { return String(i) }
        if let d = try? decodeIfPresent(Double.self, forKey: key) { return String(d) }
        return ""
    }

    func flexInt(_ key: Key, default fallback: Int) -> Int {
        if let i = try? decodeIfPresent(Int.self, forKey: key) { return i }
        if let s = try? decodeIfPresent(String.self, forKey: key), let i = Int(s) { return i }
        return fallback
    }

    func flexBool(_ key: Key, default fallback: Bool) -> Bool {
        if let b = try? decodeIfPresent(Bool.self, forKey: key) { return b }
        if let i = try? decodeIfPresent(Int.self, forKey: key) { return i != 0 }
        if let s = try? decodeIfPresent(String.self, forKey: key) {
            return s == "true" || s == "1"
        }
        return fallback
    }

    func flexStringArray(_ key: Key) -> [String] {
        if let arr = try? decodeIfPresent([String].self, forKey: key) { return arr }
        return []
    }
}

// MARK: - Core Subprocess IPC

enum LegionCoreError: LocalizedError {
    case binaryNotFound(String)
    case invalidRequest
    case launchFailed(String)
    case malformedResponse(String)
    case coreRejected(String)

    var errorDescription: String? {
        switch self {
        case .binaryNotFound(let hint):
            return "未找到核心程序 legion-open（\(hint)）。请放入应用包 Resources/legion-open 或通过环境变量 LEGION_BIN 指定可执行路径。"
        case .invalidRequest:
            return "请求参数编码失败，请检查输入内容。"
        case .launchFailed(let msg):
            return "无法启动核心程序：\(msg)"
        case .malformedResponse(let detail):
            return "核心返回格式异常：\(detail)"
        case .coreRejected(let err):
            return err.isEmpty ? "核心未返回具体错误原因。" : err
        }
    }
}

enum CoreIPC {
    static func resolveBinaryPath() throws -> String {
        let fm = FileManager.default
        if let envRaw = ProcessInfo.processInfo.environment["LEGION_BIN"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !envRaw.isEmpty {
            let expanded = (envRaw as NSString).expandingTildeInPath
            let candidate: String
            if expanded.hasPrefix("/") {
                candidate = expanded
            } else {
                candidate = URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent(expanded).path
            }
            if fm.isExecutableFile(atPath: candidate) {
                return candidate
            }
            throw LegionCoreError.binaryNotFound("环境变量 LEGION_BIN 路径不可执行或不存在")
        }

        if let bundled = Bundle.main.url(forResource: "legion-open", withExtension: nil)?.path,
           fm.isExecutableFile(atPath: bundled) {
            return bundled
        }

        let execURL = Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments.first ?? "")
        let execDir = execURL.deletingLastPathComponent()


        let fallbacks = [
            execDir.appendingPathComponent("../Resources/legion-open").standardized.path,
            execDir.appendingPathComponent("Resources/legion-open").standardized.path,
        ]

        for path in fallbacks where fm.isExecutableFile(atPath: path) {
            return path
        }

        throw LegionCoreError.binaryNotFound("未检测到 Resources/legion-open")
    }

    private final class DataBox: @unchecked Sendable {
        var data = Data()
    }

    static func send(_ payload: [String: Any]) async throws -> Data {
        var body = payload
        body["v"] = 1

        guard JSONSerialization.isValidJSONObject(body),
              let rawJSON = try? JSONSerialization.data(withJSONObject: body, options: []) else {
            throw LegionCoreError.invalidRequest
        }
        let inputData: Data = {
            var d = rawJSON
            d.append(0x0A) // Single-line UTF-8 JSON + newline
            return d
        }()

        let binPath = try resolveBinaryPath()

        return try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let proc = Process()
                proc.executableURL = URL(fileURLWithPath: binPath)
                proc.arguments = [] // Never pass user prompts or keys in CLI arguments

                let stdinPipe = Pipe()
                let stdoutPipe = Pipe()
                let stderrPipe = Pipe()
                proc.standardInput = stdinPipe
                proc.standardOutput = stdoutPipe
                proc.standardError = stderrPipe

                do {
                    try proc.run()
                } catch {
                    continuation.resume(throwing: LegionCoreError.launchFailed(error.localizedDescription))
                    return
                }

                // Write JSON line to stdin and close immediately
                let writer = stdinPipe.fileHandleForWriting
                try? writer.write(contentsOf: inputData)
                try? writer.close()

                // Drain stdout and stderr concurrently to avoid pipe buffer deadlocks on large outputs
                let errBox = DataBox()
                let group = DispatchGroup()
                group.enter()
                DispatchQueue.global(qos: .utility).async {
                    errBox.data = stderrPipe.fileHandleForReading.readDataToEndOfFile()
                    group.leave()
                }

                let outData = stdoutPipe.fileHandleForReading.readDataToEndOfFile()
                group.wait()
                let errData = errBox.data
                proc.waitUntilExit()

                guard let jsonLine = extractJSONObjectData(from: outData) else {
                    let errText = String(data: errData, encoding: .utf8)?
                        .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                    let summary = errText.isEmpty ? "退出码 \(proc.terminationStatus)，无 JSON 输出" : String(errText.prefix(240))
                    continuation.resume(throwing: LegionCoreError.malformedResponse(summary))
                    return
                }

                guard let root = (try? JSONSerialization.jsonObject(with: jsonLine, options: [])) as? [String: Any],
                      let ok = root["ok"] as? Bool else {
                    continuation.resume(throwing: LegionCoreError.malformedResponse("缺少 ok 字段"))
                    return
                }

                if ok {
                    let dataObj = root["data"] ?? [String: Any]()
                    if let encoded = try? JSONSerialization.data(withJSONObject: dataObj, options: []) {
                        continuation.resume(returning: encoded)
                    } else {
                        continuation.resume(returning: Data("{}".utf8))
                    }
                } else {
                    let errMsg = (root["error"] as? String) ?? "操作未成功"
                    continuation.resume(throwing: LegionCoreError.coreRejected(errMsg))
                }
            }
        }
    }

    private static func extractJSONObjectData(from raw: Data) -> Data? {
        guard let text = String(data: raw, encoding: .utf8)?
            .trimmingCharacters(in: .whitespacesAndNewlines),
              !text.isEmpty else {
            return nil
        }
        if let direct = text.data(using: .utf8),
           (try? JSONSerialization.jsonObject(with: direct, options: [])) is [String: Any] {
            return direct
        }
        // Fallback: parse first valid JSON object line
        for line in text.split(whereSeparator: \.isNewline) {
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            guard trimmed.hasPrefix("{"), let d = trimmed.data(using: .utf8) else { continue }
            if (try? JSONSerialization.jsonObject(with: d, options: [])) is [String: Any] {
                return d
            }
        }
        return nil
    }
}

// MARK: - Palette & Styling Helpers

enum Theme {
    static let pageBg = Color(red: 0.949, green: 0.961, blue: 0.976)      // #F2F5F9
    static let floatBg = Color(red: 0.969, green: 0.973, blue: 0.980)     // #F7F8FA
    static let cardBg = Color.white
    static let border = Color(red: 0.855, green: 0.882, blue: 0.914)      // #DAE1E9
    static let line = Color(red: 0.894, green: 0.914, blue: 0.933)        // #E4E9EE
    static let trackBg = Color(red: 0.886, green: 0.902, blue: 0.918)     // #E2E6EA
    static let headBg = Color(red: 0.965, green: 0.973, blue: 0.980)      // #F6F8FA
    static let blue = Color(red: 0.078, green: 0.404, blue: 0.808)        // #1467CE
    static let blueSoft = Color(red: 0.886, green: 0.929, blue: 0.996)    // #E2EDFE
    static let textMain = Color(red: 0.090, green: 0.149, blue: 0.231)    // #17263B
    static let textSub = Color(red: 0.369, green: 0.431, blue: 0.510)     // #5E6E82
    static let green = Color(red: 0.129, green: 0.502, blue: 0.388)       // #218063
    static let greenSoft = Color(red: 0.863, green: 0.957, blue: 0.922)
    static let warnText = Color(red: 0.667, green: 0.314, blue: 0.082)    // #AA5015
    static let warnBg = Color(red: 1.000, green: 0.969, blue: 0.933)
    static let warnBorder = Color(red: 0.945, green: 0.824, blue: 0.698)
    static let errText = Color(red: 0.745, green: 0.165, blue: 0.165)
    static let errBg = Color(red: 1.000, green: 0.953, blue: 0.953)
    static let errBorder = Color(red: 0.965, green: 0.769, blue: 0.769)

    static func familyAvatar(family: String, name: String) -> (bg: Color, fg: Color, label: String) {
        let key = (family + " " + name).lowercased()
        if key.contains("claude") || key.contains("anthropic") {
            return (Color(red: 0.988, green: 0.922, blue: 0.882), Color(red: 0.678, green: 0.322, blue: 0.153), "C")
        }
        if key.contains("gpt") || key.contains("openai") || key.contains("codex") || key.contains("o1") || key.contains("o3") {
            return (Color(red: 0.863, green: 0.957, blue: 0.922), Color(red: 0.086, green: 0.471, blue: 0.353), "G")
        }
        if key.contains("gemini") || key.contains("google") {
            return (Color(red: 0.886, green: 0.922, blue: 1.000), Color(red: 0.153, green: 0.353, blue: 0.788), "Gm")
        }
        if key.contains("deepseek") {
            return (Color(red: 0.906, green: 0.918, blue: 1.000), Color(red: 0.275, green: 0.333, blue: 0.745), "D")
        }
        if key.contains("qwen") || key.contains("千问") || key.contains("tongyi") {
            return (Color(red: 0.933, green: 0.910, blue: 0.996), Color(red: 0.412, green: 0.227, blue: 0.741), "Q")
        }
        if key.contains("ollama") || key.contains("local") || key.contains("本地") {
            return (Color(red: 0.976, green: 0.922, blue: 0.812), Color(red: 0.529, green: 0.333, blue: 0.071), "L")
        }
        let seed = name.trimmingCharacters(in: .whitespaces)
        let short = seed.isEmpty ? "AI" : String(seed.prefix(1)).uppercased()
        return (Color(red: 0.898, green: 0.929, blue: 0.976), Color(red: 0.176, green: 0.369, blue: 0.659), short)
    }

    static func parsePercent(_ quota: String) -> Double? {
        let trimmed = quota.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.contains("%") else { return nil }
        let digits = trimmed.replacingOccurrences(of: "%", with: "")
            .trimmingCharacters(in: .whitespaces)
        guard let val = Double(digits), val >= 0 else { return nil }
        return min(max(val / 100.0, 0.0), 1.0)
    }

    static func kindDisplay(_ kind: String) -> String {
        switch kind {
        case "work": return "执行"
        case "review": return "审稿"
        case "critic": return "挑刺"
        case "blind": return "双盲"
        default: return kind.isEmpty ? "任务" : kind
        }
    }
}

// MARK: - Wrapping Flow Layout (macOS 14+)

struct FlowLayout: Layout {
    var hSpacing: CGFloat = 6
    var vSpacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxWidth = proposal.width ?? .infinity
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        var usedWidth: CGFloat = 0

        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > 0 && x + size.width > maxWidth {
                x = 0
                y += rowHeight + vSpacing
                rowHeight = 0
            }
            usedWidth = max(usedWidth, x + size.width)
            rowHeight = max(rowHeight, size.height)
            x += size.width + hSpacing
        }
        return CGSize(width: proposal.width ?? usedWidth, height: subviews.isEmpty ? 0 : y + rowHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX
        var y = bounds.minY
        var rowHeight: CGFloat = 0

        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > bounds.minX && x + size.width > bounds.maxX {
                x = bounds.minX
                y += rowHeight + vSpacing
                rowHeight = 0
            }
            subview.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
            rowHeight = max(rowHeight, size.height)
            x += size.width + hSpacing
        }
    }
}

// MARK: - Pending Confirmations

struct PendingMemberConfirm: Identifiable {
    enum ActionKind {
        case remove
        case disableLead
        case removeLeadRole
    }

    let id = UUID()
    let member: MemberItem
    let action: ActionKind

    var title: String {
        switch action {
        case .remove:
            return "移除成员「\(member.name)」？"
        case .disableLead:
            return "停用当前主导「\(member.name)」？"
        case .removeLeadRole:
            return "取消「\(member.name)」的主导资格？"
        }
    }

    var message: String {
        var parts: [String] = []
        if action == .disableLead || action == .removeLeadRole {
            parts.append("当前全局主导将退出，请在悬浮窗或管理页重新选定一位主导。选好前将暂停新派单。")
        }
        if action == .remove {
            if !parts.isEmpty {
                parts.append("只从军团名单移除，保留本机原软件与账号。")
            } else {
                parts.append("只从军团名单移除，保留本机原软件与账号。若该成员是当前主导，移除后需重新选择全局主导。")
            }
        }
        parts.append("已开始的工单会继续收尾。")
        return parts.joined(separator: "")
    }

    var confirmLabel: String {
        switch action {
        case .remove: return "确认移除"
        case .disableLead: return "确认停用"
        case .removeLeadRole: return "确认取消资格"
        }
    }
}

// MARK: - Main Store (@MainActor)

@MainActor
final class LegionStore: ObservableObject {
    @Published var state = LegionState()
    @Published var hasLoadedOnce = false
    @Published var stateError: String?
    @Published var actionError: String?
    @Published var noticeMessage: String?

    // Floating window UI state
    @Published var isFloatingCollapsed = false

    // Manager dialogs & sheets
    @Published var showAddSheet = false
    @Published var pendingMemberConfirm: PendingMemberConfirm?
    @Published var renamingMember: MemberItem?
    @Published var renameText: String = ""
    let addForm = AddMemberFormModel()

    // Job row UI state keyed by stable job.id (survives 6s refreshes without @State macro)
    @Published var collapsedJobIds: Set<String> = []
    @Published var copiedJobId: String?
    @Published var completedRunAnswers: [String: String] = [:]

    // Dispatch order ("发一单") persistent draft state — never overwritten by 6s state polling
    @Published var draftKind: String = "work"
    @Published var draftMember: String = ""
    @Published var draftAuthor: String = "unknown"
    @Published var draftCustomAuthor: String = ""
    @Published var draftPrompt: String = ""
    @Published var isPreviewing: Bool = false
    @Published var pendingPreview: PreviewTicket?
    @Published var inFlightSubmissions: [InFlightSubmission] = []

    var onOpenManagerRequested: (() -> Void)?
    var onFloatingCollapseToggled: ((Bool) -> Void)?

    private var pollTimer: Timer?
    private var isPollingState = false
    private var needsFollowUpRefresh = false
    private var didAutoOpenEmptyRoster = false
    private let isSelfCheck: Bool

    init(isSelfCheck: Bool) {
        self.isSelfCheck = isSelfCheck
    }

    func start() {
        Task {
            await refreshState(isBackgroundPoll: false)
        }
        pollTimer?.invalidate()
        let timer = Timer(timeInterval: 6.0, repeats: true) { [weak self] _ in
            guard let self else { return }
            Task { @MainActor in
                await self.refreshState(isBackgroundPoll: true)
                if !self.isSelfCheck && !self.state.sources.isEmpty { _ = try? await CoreIPC.send(["op":"refresh"]) }
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        pollTimer = timer
    }

    func stop() {
        pollTimer?.invalidate()
        pollTimer = nil
    }

    func openManagerWindow(preselectToolKind: String? = nil) {
        if let kind = preselectToolKind {
            openAddSheet(initialKind: kind)
        }
        onOpenManagerRequested?()
    }

    func openAddSheet(initialKind: String? = nil) {
        addForm.prepare(initialKind: initialKind, state: state)
        showAddSheet = true
    }

    func closeAddSheet() {
        addForm.wipeSecrets()
        showAddSheet = false
    }

    func toggleFloatingCollapsed() {
        isFloatingCollapsed.toggle()
        onFloatingCollapseToggled?(isFloatingCollapsed)
    }

    // MARK: State Polling

    func refreshState(isBackgroundPoll: Bool = false) async {
        if isPollingState {
            if !isBackgroundPoll {
                needsFollowUpRefresh = true
            }
            return
        }
        isPollingState = true
        defer {
            isPollingState = false
            if needsFollowUpRefresh {
                needsFollowUpRefresh = false
                Task { @MainActor in
                    await self.refreshState(isBackgroundPoll: false)
                }
            }
        }

        do {
            let raw = try await CoreIPC.send(["op": "state"])
            let decoded = try JSONDecoder().decode(LegionState.self, from: raw)
            if self.state != decoded {
                self.state = decoded
            }
            if !self.draftMember.isEmpty,
               !decoded.members.contains(where: { $0.id == self.draftMember && $0.enabled }) {
                self.draftMember = ""
            }
            if self.stateError != nil {
                self.stateError = nil
            }
            self.hasLoadedOnce = true

            // First-time empty roster automatically opens independent Manager Window
            if !didAutoOpenEmptyRoster {
                didAutoOpenEmptyRoster = true
                if decoded.members.isEmpty && !isSelfCheck {
                    onOpenManagerRequested?()
                }
            }
        } catch {
            self.stateError = error.localizedDescription
            self.hasLoadedOnce = true
            if !didAutoOpenEmptyRoster {
                didAutoOpenEmptyRoster = true
                if state.members.isEmpty && !isSelfCheck {
                    onOpenManagerRequested?()
                }
            }
        }
    }

    // MARK: Derived Helpers

    var leadCandidates: [MemberItem] {
        state.members.filter { $0.enabled && $0.roles.contains("lead") && $0.caps.contains("lead") }
    }

    var workCandidates: [MemberItem] {
        state.members.filter { $0.enabled && $0.roles.contains("work") && $0.caps.contains("work") }
    }

    var reviewCandidates: [MemberItem] {
        state.members.filter { $0.enabled && $0.roles.contains("review") && $0.caps.contains("review") }
    }

    var currentLeadMember: MemberItem? {
        guard !state.lead.isEmpty else { return nil }
        return state.members.first(where: { $0.id == state.lead })
    }

    var runningJobsCount: Int {
        let coreRunning = state.jobs.filter { Self.isJobRunning($0.status) }.count
        return max(coreRunning, inFlightSubmissions.count)
    }

    var pendingResolveJobsCount: Int {
        state.jobs.filter { Self.isJobPendingResolve($0.status) }.count
    }

    var knownAuthorFamilies: [String] {
        var seen = Set<String>()
        var result: [String] = []
        for item in state.members.map(\.family) + ["Claude", "GPT", "Gemini", "DeepSeek", "Qwen"] {
            let trimmed = item.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, trimmed != "未知", trimmed.lowercased() != "unknown" else { continue }
            if seen.insert(trimmed).inserted {
                result.append(trimmed)
            }
        }
        return result
    }

    func sourceDisplayName(for sourceIDOrName: String) -> String {
        if let found = state.sources.first(where: { $0.id == sourceIDOrName || $0.name == sourceIDOrName }) {
            return found.name.isEmpty ? found.kind : found.name
        }
        return sourceIDOrName.isEmpty ? "未知来源" : sourceIDOrName
    }

    static func isJobRunning(_ status: String) -> Bool {
        let s = status.lowercased()
        return s.contains("运行") || s.contains("执行") || s.contains("排队") || s.contains("等待") || s.contains("处理") || s == "running" || s == "queued"
    }

    static func isJobPendingResolve(_ status: String) -> Bool {
        let s = status.lowercased()
        return s.contains("核查") || s.contains("待确认") || s.contains("存疑") || s == "unresolved"
    }

    // MARK: Mutations

    func selectRole(role: String, memberId: String, days: Int? = nil) {
        let targetDays = days ?? state.days
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "select",
                    "role": role,
                    "id": memberId,
                    "days": targetDays
                ])
                actionError = nil
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestToggleMemberRole(_ member: MemberItem, role: String) {
        guard member.caps.contains(role) else { return }
        let hasRole = member.roles.contains(role)
        if role == "lead" && hasRole && member.id == state.lead {
            pendingMemberConfirm = PendingMemberConfirm(member: member, action: .removeLeadRole)
            return
        }
        performToggleMemberRole(member, role: role)
    }

    func performToggleMemberRole(_ member: MemberItem, role: String) {
        var roleSet = Set(member.roles)
        if roleSet.contains(role) {
            roleSet.remove(role)
        } else {
            roleSet.insert(role)
        }
        let canonical = ["lead", "work", "review"].filter { roleSet.contains($0) && member.caps.contains($0) }
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "edit",
                    "id": member.id,
                    "roles": canonical
                ])
                actionError = nil
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestToggleMemberEnabled(_ member: MemberItem) {
        if member.enabled && member.id == state.lead {
            pendingMemberConfirm = PendingMemberConfirm(member: member, action: .disableLead)
            return
        }
        performSetMemberEnabled(member, enabled: !member.enabled)
    }

    func performSetMemberEnabled(_ member: MemberItem, enabled: Bool) {
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "edit",
                    "id": member.id,
                    "enabled": enabled
                ])
                actionError = nil
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestRemoveMember(_ member: MemberItem) {
        pendingMemberConfirm = PendingMemberConfirm(member: member, action: .remove)
    }

    func executePendingConfirm(_ confirm: PendingMemberConfirm) {
        pendingMemberConfirm = nil
        switch confirm.action {
        case .remove:
            Task {
                do {
                    _ = try await CoreIPC.send([
                        "op": "remove",
                        "id": confirm.member.id
                    ])
                    actionError = nil
                    noticeMessage = "已移除成员「\(confirm.member.name)」。"
                    await refreshState()
                } catch {
                    actionError = error.localizedDescription
                }
            }
        case .disableLead:
            performSetMemberEnabled(confirm.member, enabled: false)
        case .removeLeadRole:
            performToggleMemberRole(confirm.member, role: "lead")
        }
    }

    func submitRename() {
        guard let target = renamingMember else { return }
        let trimmed = renameText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            renamingMember = nil
            return
        }
        renamingMember = nil
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "edit",
                    "id": target.id,
                    "name": trimmed
                ])
                actionError = nil
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func updateSourceLimit(sourceId: String, newLimit: Int) {
        let clamped = max(1, min(64, newLimit))
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "limit",
                    "id": sourceId,
                    "limit": clamped
                ])
                actionError = nil
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    // MARK: Discover & Add Member

    func discoverModelsNew(kind: String, endpoint: String, key: String) async throws -> [String] {
        let raw = try await CoreIPC.send([
            "op": "discover",
            "kind": kind,
            "endpoint": endpoint,
            "key": key
        ])
        return try JSONDecoder().decode(DiscoverResult.self, from: raw).models
    }

    func discoverModelsExisting(sourceId: String) async throws -> [String] {
        let raw = try await CoreIPC.send([
            "op": "discover",
            "source": sourceId
        ])
        return try JSONDecoder().decode(DiscoverResult.self, from: raw).models
    }

    func addMemberNewConnection(
        kind: String,
        name: String,
        endpoint: String,
        model: String,
        key: String,
        limit: Int
    ) async throws {
        _ = try await CoreIPC.send([
            "op": "add",
            "kind": kind,
            "name": name,
            "endpoint": endpoint,
            "model": model,
            "key": key,
            "limit": max(1, limit)
        ])
        actionError = nil
        noticeMessage = "已添加「\(name)」（默认停用）。请在分工总表勾选角色并打开「启用」开关。"
        await refreshState()
    }

    func addMemberExistingSource(
        sourceId: String,
        name: String,
        model: String
    ) async throws {
        _ = try await CoreIPC.send([
            "op": "add",
            "source": sourceId,
            "name": name,
            "model": model
        ])
        actionError = nil
        noticeMessage = "已添加「\(name)」（默认停用）。请在分工总表勾选角色并打开「启用」开关。"
        await refreshState()
    }

    // MARK: Dispatch Order (Preview -> Confirm -> Async Multi-Order Run / Cancel / Resolve)

    func previewOrder() {
        let promptText = draftPrompt.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !promptText.isEmpty, !isPreviewing else { return }

        let chosenKind = draftKind
        let chosenMember = draftMember
        let chosenAuthor: String = {
            if draftAuthor == "__custom__" {
                let c = draftCustomAuthor.trimmingCharacters(in: .whitespacesAndNewlines)
                return c.isEmpty ? "unknown" : c
            }
            return draftAuthor
        }()
        let memberDisplay: String = {
            if chosenMember.isEmpty { return "智能分配" }
            if let m = state.members.first(where: { $0.id == chosenMember }) {
                return "\(m.name)（请求模型：\(m.model.isEmpty ? "默认" : m.model)）"
            }
            return chosenMember
        }()

        isPreviewing = true
        actionError = nil

        Task {
            defer { isPreviewing = false }
            do {
                let raw = try await CoreIPC.send([
                    "op": "preview",
                    "kind": chosenKind,
                    "prompt": promptText,
                    "member": chosenMember,
                    "author": chosenAuthor
                ])
                guard let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any] else {
                    throw LegionCoreError.malformedResponse("预览结果无法解析")
                }
                let ticket = (obj["ticket"] as? String) ?? ""
                let summary = (obj["summary"] as? String) ?? ""
                guard !ticket.isEmpty else {
                    throw LegionCoreError.malformedResponse("核心未返回有效预览凭据 ticket")
                }
                self.pendingPreview = PreviewTicket(
                    ticket: ticket,
                    summary: summary.isEmpty ? "核心未提供附加摘要，请核对无误后确认执行。" : summary,
                    kind: chosenKind,
                    requestedMemberName: memberDisplay,
                    promptPreview: String(promptText.prefix(120))
                )
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func confirmAndRunOrder(_ preview: PreviewTicket) {
        pendingPreview = nil
        // Clear composer prompt immediately so user can submit another order asynchronously in the same window
        draftPrompt = ""

        let flight = InFlightSubmission(
            id: preview.ticket,
            kind: preview.kind,
            promptSnippet: preview.promptPreview,
            startedAt: Date()
        )
        inFlightSubmissions.append(flight)

        // Trigger a quick state poll shortly after run launches so core's "运行中" job entry shows up right away
        Task {
            try? await Task.sleep(nanoseconds: 450_000_000)
            await refreshState()
        }

        // Detached async run (may take several minutes; does not block UI or further submissions)
        Task {
            defer {
                inFlightSubmissions.removeAll(where: { $0.id == preview.ticket })
            }
            do {
                let raw = try await CoreIPC.send([
                    "op": "run",
                    "ticket": preview.ticket
                ])
                if let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any] {
                    let jobId = (obj["id"] as? String) ?? ""
                    let ans = (obj["answer"] as? String) ?? ""
                    if !jobId.isEmpty && !ans.isEmpty {
                        completedRunAnswers[jobId] = ans
                    }
                    noticeMessage = jobId.isEmpty ? "工单已完成执行。" : "工单 #\(jobId) 已完成执行，可在下方历史查看或复制结果。"
                }
                await refreshState()
            } catch {
                actionError = "工单执行返回错误：\(error.localizedDescription)"
                await refreshState()
            }
        }
    }

    func cancelJob(_ jobId: String) {
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "cancel",
                    "id": jobId
                ])
                actionError = nil
                noticeMessage = "已发送取消指令（#\(jobId)）。"
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func resolveJob(_ jobId: String) {
        Task {
            do {
                _ = try await CoreIPC.send([
                    "op": "resolve",
                    "id": jobId
                ])
                actionError = nil
                noticeMessage = "已核查工单 #\(jobId)。"
                await refreshState()
            } catch {
                actionError = error.localizedDescription
            }
        }
    }
}

// MARK: - Shared UI Components

struct BrandMarkView: View {
    var size: CGFloat = 26

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
                .fill(Theme.blue)
                .frame(width: size, height: size)
            Path { path in
                let w = size
                let h = size
                path.move(to: CGPoint(x: w * 0.23, y: h * 0.46))
                path.addLine(to: CGPoint(x: w * 0.50, y: h * 0.25))
                path.addLine(to: CGPoint(x: w * 0.77, y: h * 0.46))

                path.move(to: CGPoint(x: w * 0.23, y: h * 0.72))
                path.addLine(to: CGPoint(x: w * 0.50, y: h * 0.51))
                path.addLine(to: CGPoint(x: w * 0.77, y: h * 0.72))
            }
            .stroke(Color.white, style: StrokeStyle(lineWidth: max(1.6, size * 0.085), lineCap: .round, lineJoin: .round))
            .frame(width: size, height: size)
        }
    }
}

struct PillSwitchView: View {
    var isOn: Bool
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack(alignment: isOn ? .trailing : .leading) {
                Capsule(style: .continuous)
                    .fill(isOn ? Theme.green : Color(red: 0.808, green: 0.835, blue: 0.875))
                    .frame(width: 34, height: 20)
                Circle()
                    .fill(Color.white)
                    .frame(width: 14, height: 14)
                    .padding(.horizontal, 3)
            }
            .animation(.easeInOut(duration: 0.14), value: isOn)
        }
        .buttonStyle(.plain)
    }
}

struct RoleCheckCell: View {
    var supported: Bool
    var checked: Bool
    var label: String
    var action: () -> Void

    var body: some View {
        if supported {
            Button(action: action) {
                ZStack {
                    RoundedRectangle(cornerRadius: 5, style: .continuous)
                        .fill(checked ? Theme.blue : Color.white)
                        .frame(width: 19, height: 19)
                        .overlay(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .stroke(checked ? Theme.blue : Color(red: 0.75, green: 0.80, blue: 0.86), lineWidth: 1.4)
                        )
                    if checked {
                        Image(systemName: "checkmark")
                            .font(.system(size: 11, weight: .bold))
                            .foregroundStyle(Color.white)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 28)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(label)
        } else {
            Text("—")
                .font(.system(size: 14, weight: .medium))
                .foregroundStyle(Theme.textSub.opacity(0.65))
                .frame(maxWidth: .infinity, minHeight: 28)
                .help("该成员不支持此角色")
        }
    }
}

// MARK: - Floating Window View (320pt wide, collapsible, always-on-top)

struct FloatingWidgetView: View {
    @ObservedObject var store: LegionStore

    private let dayOptions: [(label: String, value: Int)] = [
        ("长期", 0),
        ("1 天", 1),
        ("3 天", 3),
        ("7 天", 7)
    ]

    var body: some View {
        VStack(spacing: 0) {
            headerBar

            if !store.isFloatingCollapsed {
                Divider().overlay(Theme.line)

                ScrollView(.vertical, showsIndicators: true) {
                    VStack(alignment: .leading, spacing: 0) {
                        alertsSection
                        leadSection
                        Divider().overlay(Theme.line)
                        preferSection
                        Divider().overlay(Theme.line)
                        quotaSection
                        Divider().overlay(Theme.line)
                        statusAndActionSection
                    }
                    .padding(.horizontal, 14)
                }
            }
        }
        .frame(width: 320, height: store.isFloatingCollapsed ? 50 : 480, alignment: .top)
        .background(Theme.floatBg)
        .foregroundStyle(Theme.textMain)
    }

    private var headerBar: some View {
        HStack(spacing: 8) {
            BrandMarkView(size: 21)
            Text(store.isFloatingCollapsed ? "军团" : "AI 军团 · 开源版")
                .font(.system(size: 14, weight: .bold))

            statusDot

            if store.isFloatingCollapsed {
                Text(collapsedSummaryText)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                    .lineLimit(1)
            }

            Spacer(minLength: 4)

            if store.isFloatingCollapsed {
                Button("管理") {
                    store.openManagerWindow()
                }
                .buttonStyle(.plain)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(Theme.blue)
            }

            Button {
                store.toggleFloatingCollapsed()
            } label: {
                HStack(spacing: 3) {
                    Text(store.isFloatingCollapsed ? "展开" : "收起")
                    Image(systemName: store.isFloatingCollapsed ? "chevron.down" : "chevron.up")
                        .font(.system(size: 10, weight: .semibold))
                }
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(Theme.textSub)
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(
                    RoundedRectangle(cornerRadius: 6, style: .continuous)
                        .fill(Color.white.opacity(0.85))
                        .overlay(
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .stroke(Theme.border, lineWidth: 1)
                        )
                )
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 14)
        .frame(height: 50)
    }

    private var statusDot: some View {
        Circle()
            .fill(
                store.stateError != nil ? Theme.errText :
                (store.runningJobsCount > 0 ? Theme.blue :
                (store.state.lead.isEmpty ? Theme.warnText : Theme.green))
            )
            .frame(width: 7, height: 7)
    }

    private var collapsedSummaryText: String {
        if store.runningJobsCount > 0 {
            return "运行中 \(store.runningJobsCount)"
        }
        if let lead = store.currentLeadMember {
            return lead.name
        }
        return store.state.members.isEmpty ? "待加成员" : "未选主导"
    }

    @ViewBuilder
    private var alertsSection: some View {
        if let err = store.stateError ?? store.actionError {
            VStack(alignment: .leading, spacing: 6) {
                Text(err)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.errText)
                    .fixedSize(horizontal: false, vertical: true)
                HStack {
                    Button("重试同步") {
                        store.actionError = nil
                        Task { await store.refreshState() }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Theme.blue)

                    Spacer()

                    if store.actionError != nil {
                        Button("关闭") { store.actionError = nil }
                            .buttonStyle(.plain)
                            .font(.system(size: 11))
                            .foregroundStyle(Theme.textSub)
                    }
                }
            }
            .padding(10)
            .background(
                RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .fill(Theme.errBg)
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
            )
            .padding(.top, 10)
        } else if store.hasLoadedOnce && store.state.members.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text("暂无成员：请打开军团管理添加第一个工具或模型。")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(Theme.warnText)
                Button("＋ 添加第一个成员") {
                    store.openManagerWindow()
                    store.openAddSheet()
                }
                .buttonStyle(.plain)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(Theme.blue)
            }
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
            .padding(.top, 10)
        } else if store.hasLoadedOnce && store.state.lead.isEmpty {
            Text("未选全局主导：当前已暂停新派单，请在下方选定一位主导。")
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(Theme.warnText)
                .padding(9)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .fill(Theme.warnBg)
                        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
                )
                .padding(.top, 10)
        }
    }

    private var leadSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("全局主导者")
                    .font(.system(size: 13, weight: .semibold))
                Spacer()
                Text("选主导可能唤起客户端")
                    .font(.system(size: 11))
                    .foregroundStyle(Theme.textSub)
            }

            if store.leadCandidates.isEmpty {
                Text("暂无可用主导（请在管理页启用并勾选主导）")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                    .padding(.vertical, 4)
            } else {
                FlowLayout(hSpacing: 4, vSpacing: 4) {
                    ForEach(store.leadCandidates) { m in
                        let selected = (store.state.lead == m.id)
                        Button {
                            store.selectRole(role: "lead", memberId: m.id)
                        } label: {
                            Text(m.name)
                                .font(.system(size: 12, weight: selected ? .semibold : .regular))
                                .foregroundStyle(selected ? Color.white : Theme.textMain)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(
                                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                                        .fill(selected ? Theme.blue : Color.clear)
                                )
                        }
                        .buttonStyle(.plain)
                    }

                    let paused = store.state.lead.isEmpty
                    Button {
                        store.selectRole(role: "lead", memberId: "")
                    } label: {
                        Text("暂停")
                            .font(.system(size: 12, weight: paused ? .semibold : .regular))
                            .foregroundStyle(paused ? Theme.warnText : Theme.textSub)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 5)
                            .background(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .fill(paused ? Color.white : Color.clear)
                            )
                    }
                    .buttonStyle(.plain)
                }
                .padding(4)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .fill(Theme.trackBg)
                )
            }
        }
        .padding(.vertical, 12)
    }

    private var preferSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("优先执行")
                    .font(.system(size: 13, weight: .semibold))
                Spacer()
                Menu {
                    ForEach(dayOptions, id: \.value) { opt in
                        Button {
                            store.selectRole(role: "prefer", memberId: store.state.prefer, days: opt.value)
                        } label: {
                            if store.state.days == opt.value {
                                Text("✓ \(opt.label)")
                            } else {
                                Text(opt.label)
                            }
                        }
                    }
                } label: {
                    HStack(spacing: 3) {
                        Text(dayLabel(store.state.days))
                            .font(.system(size: 12, weight: .medium))
                        Image(systemName: "chevron.up.chevron.down")
                            .font(.system(size: 9))
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(Color.white)
                            .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    )
                }
                .menuStyle(.borderlessButton)
                .fixedSize()
            }

            if store.workCandidates.isEmpty {
                Text("暂无可执行成员")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                    .padding(.vertical, 4)
            } else {
                FlowLayout(hSpacing: 4, vSpacing: 4) {
                    let isSmart = store.state.prefer.isEmpty
                    Button {
                        store.selectRole(role: "prefer", memberId: "", days: store.state.days)
                    } label: {
                        Text("智能")
                            .font(.system(size: 12, weight: isSmart ? .semibold : .regular))
                            .foregroundStyle(isSmart ? Theme.blue : Theme.textMain)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .fill(isSmart ? Color.white : Color.clear)
                                    .shadow(color: .black.opacity(isSmart ? 0.06 : 0), radius: 2, y: 1)
                            )
                    }
                    .buttonStyle(.plain)

                    ForEach(store.workCandidates) { m in
                        let selected = (store.state.prefer == m.id)
                        Button {
                            store.selectRole(role: "prefer", memberId: m.id, days: store.state.days)
                        } label: {
                            Text(m.name)
                                .font(.system(size: 12, weight: selected ? .semibold : .regular))
                                .foregroundStyle(selected ? Theme.blue : Theme.textMain)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(
                                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                                        .fill(selected ? Color.white : Color.clear)
                                        .shadow(color: .black.opacity(selected ? 0.06 : 0), radius: 2, y: 1)
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(4)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .fill(Theme.trackBg)
                )
            }
        }
        .padding(.vertical, 12)
    }

    private var quotaSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("来源额度")
                    .font(.system(size: 13, weight: .semibold))
                Spacer()
                Text("按来源显示")
                    .font(.system(size: 11))
                    .foregroundStyle(Theme.textSub)
            }

            if store.state.sources.isEmpty {
                Text("暂无来源")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            } else {
                VStack(spacing: 9) {
                    ForEach(store.state.sources) { src in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(src.name.isEmpty ? src.kind : src.name)
                                    .font(.system(size: 12))
                                    .foregroundStyle(Theme.textSub)
                                    .lineLimit(1)
                                Spacer()
                                Text("并发\(src.limit)")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Theme.textSub.opacity(0.8))
                                Text(src.quota)
                                    .font(.system(size: 12, weight: .semibold))
                                    .foregroundStyle(Theme.textMain)
                            }
                            if let pct = Theme.parsePercent(src.quota) {
                                GeometryReader { geo in
                                    ZStack(alignment: .leading) {
                                        Capsule().fill(Color(red: 0.863, green: 0.890, blue: 0.933))
                                        Capsule()
                                            .fill(Theme.blue)
                                            .frame(width: max(4, geo.size.width * pct))
                                    }
                                }
                                .frame(height: 5)
                            }
                        }
                    }
                }
            }
        }
        .padding(.vertical, 12)
    }

    private var statusAndActionSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Text(floatingTaskSummary)
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(store.runningJobsCount > 0 ? Theme.blue : Theme.textSub)
                Spacer()
                if store.pendingResolveJobsCount > 0 {
                    Text("待核查 \(store.pendingResolveJobsCount)")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.warnText)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(Theme.warnBg))
                }
            }

            Button {
                store.openManagerWindow()
            } label: {
                HStack {
                    Spacer()
                    Text("打开军团管理")
                        .font(.system(size: 13, weight: .semibold))
                    Spacer()
                }
                .padding(.vertical, 8)
                .foregroundStyle(Color.white)
                .background(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(Theme.blue)
                )
            }
            .buttonStyle(.plain)
        }
        .padding(.vertical, 12)
    }

    private var floatingTaskSummary: String {
        if store.runningJobsCount > 0 {
            return "任务运行中 · \(store.runningJobsCount) 单执行中"
        }
        if store.state.lead.isEmpty {
            return "新派单已暂停（未选主导）"
        }
        if store.workCandidates.isEmpty {
            return "暂无启用执行者"
        }
        return "空闲 · \(store.workCandidates.count) 位可执行（共 \(store.state.jobs.count) 条记录）"
    }

    private func dayLabel(_ days: Int) -> String {
        switch days {
        case 0: return "长期"
        case 1: return "1 天"
        case 3: return "3 天"
        case 7: return "7 天"
        default: return "\(days) 天"
        }
    }
}

// MARK: - Independent Manager Window View (A 总表 + 来源并发 + 发一单 + 历史)

struct ManagerWindowView: View {
    @ObservedObject var store: LegionStore

    var body: some View {
        VStack(spacing: 0) {
            topHeaderBar
            Divider().overlay(Theme.line)

            ScrollView(.vertical, showsIndicators: true) {
                VStack(alignment: .leading, spacing: 20) {
                    statusBanners
                    rosterTableCard
                    sourcesAndToolsCard
                    dispatchAndHistorySection
                }
                .padding(24)
                .frame(maxWidth: 1160)
                .frame(maxWidth: .infinity)
            }
        }
        .background(Theme.pageBg)
        .foregroundStyle(Theme.textMain)
        .sheet(isPresented: $store.showAddSheet, onDismiss: {
            store.addForm.wipeSecrets()
        }) {
            AddMemberSheetView(store: store, form: store.addForm)
        }
        .sheet(item: $store.pendingPreview) { preview in
            PreviewConfirmSheetView(
                preview: preview,
                onCancel: { store.pendingPreview = nil },
                onConfirm: { store.confirmAndRunOrder(preview) }
            )
        }
        .sheet(item: $store.pendingMemberConfirm) { confirm in
            MemberConfirmSheetView(
                confirm: confirm,
                onCancel: { store.pendingMemberConfirm = nil },
                onConfirm: { store.executePendingConfirm(confirm) }
            )
        }
        .sheet(item: $store.renamingMember) { member in
            RenameMemberSheetView(
                memberName: member.name,
                text: $store.renameText,
                onCancel: { store.renamingMember = nil },
                onSave: { store.submitRename() }
            )
        }
    }

    // MARK: Header

    private var topHeaderBar: some View {
        HStack(spacing: 12) {
            BrandMarkView(size: 28)
            Text("AI 军团")
                .font(.system(size: 17, weight: .bold))
            Text("开源版　/　军团管理")
                .font(.system(size: 13))
                .foregroundStyle(Theme.textSub)

            Spacer()

            if store.runningJobsCount > 0 {
                HStack(spacing: 6) {
                    ProgressView().controlSize(.small)
                    Text("运行中 \(store.runningJobsCount) 单")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Capsule().fill(Theme.blueSoft))
            }

            Text("每 6 秒自动刷新")
                .font(.system(size: 12))
                .foregroundStyle(Theme.textSub)

            Button {
                Task { await store.refreshState() }
            } label: {
                Text("刷新状态")
                    .font(.system(size: 13, weight: .medium))
                    .padding(.horizontal, 12)
                    .padding(.vertical, 6)
                    .background(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(Color.white)
                            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    )
            }
            .buttonStyle(.plain)

            Button {
                store.openAddSheet()
            } label: {
                Text("＋ 添加成员")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .background(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(Theme.blue)
                    )
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 24)
        .frame(height: 62)
        .background(Color.white)
    }

    // MARK: Banners

    @ViewBuilder
    private var statusBanners: some View {
        if let err = store.stateError ?? store.actionError {
            HStack(spacing: 12) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundStyle(Theme.errText)
                Text(err)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.errText)
                    .textSelection(.enabled)
                Spacer()
                Button("重试") {
                    store.actionError = nil
                    Task { await store.refreshState() }
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.blue)

                if store.actionError != nil {
                    Button("关闭") {
                        store.actionError = nil
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                }
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.errBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
            )
        }

        if let note = store.noticeMessage {
            HStack(spacing: 10) {
                Image(systemName: "checkmark.circle.fill")
                    .foregroundStyle(Theme.green)
                Text(note)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textMain)
                Spacer()
                Button("知道了") {
                    store.noticeMessage = nil
                }
                .buttonStyle(.plain)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(Theme.blue)
            }
            .padding(12)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.greenSoft)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.green.opacity(0.3), lineWidth: 1))
            )
        }

        if store.hasLoadedOnce && !store.state.members.isEmpty && store.state.lead.isEmpty {
            HStack(spacing: 12) {
                Image(systemName: "pause.circle.fill")
                    .font(.system(size: 18))
                    .foregroundStyle(Theme.warnText)
                VStack(alignment: .leading, spacing: 3) {
                    Text("尚未选择全局主导者 · 新派单已暂停")
                        .font(.system(size: 13, weight: .bold))
                        .foregroundStyle(Theme.warnText)
                    Text(
                        store.leadCandidates.isEmpty
                        ? "请先在下方总表中为具备主导能力的成员勾选「主导」并打开「启用」开关，再选定全局主导。"
                        : "请在悬浮窗或右侧快捷按钮选定一位全局主导（切换主导可能会唤起对应客户端）。"
                    )
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.warnText.opacity(0.9))
                }
                Spacer()
                if !store.leadCandidates.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(store.leadCandidates.prefix(3)) { candidate in
                            Button("选「\(candidate.name)」为主导") {
                                store.selectRole(role: "lead", memberId: candidate.id)
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(Color.white)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(Theme.blue))
                        }
                    }
                }
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        }
    }

    // MARK: Card 1 - A 总表

    private var rosterTableCard: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 5) {
                    Text("军团分工总表")
                        .font(.system(size: 21, weight: .bold))
                    Text("先勾选分工并启用成员，再选一位主导。切换主导只打开客户端，聊天模型请在客户端内确认。")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub)
                }
                Spacer()
            }

            if store.state.members.isEmpty {
                emptyRosterOnboardingView
            } else {
                VStack(spacing: 0) {
                    // Table Header
                    HStack(spacing: 0) {
                        Text("成员 / 来源与请求模型")
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.leading, 12)
                        Text("主导").frame(width: 68)
                        Text("执行").frame(width: 68)
                        Text("审稿").frame(width: 68)
                        Text("启用").frame(width: 72)
                        Text("操作").frame(width: 72)
                    }
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Theme.textSub)
                    .frame(height: 38)
                    .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(Theme.headBg))

                    // Table Rows (stable IDs prevent scroll jump)
                    ForEach(store.state.members) { member in
                        MemberTableRowView(store: store, member: member)
                        Divider().overlay(Theme.line)
                    }
                }

                Text("灰色横线 — 表示该成员不支持此角色。新增成员默认停用。停用会保留分工，点 × 仅从军团移除，不改动原软件。")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            }

            Divider().overlay(Theme.line)

            // Footer: Global Lead / Prefer / Reviewer bar matching sample.html
            HStack(spacing: 18) {
                HStack(spacing: 8) {
                    Text("全局主导")
                        .font(.system(size: 13, weight: .semibold))
                    Menu {
                        Button("暂停主导（不派新单）") {
                            store.selectRole(role: "lead", memberId: "")
                        }
                        if !store.leadCandidates.isEmpty {
                            Divider()
                            ForEach(store.leadCandidates) { m in
                                Button {
                                    store.selectRole(role: "lead", memberId: m.id)
                                } label: {
                                    Text(store.state.lead == m.id ? "✓ \(m.name)" : m.name)
                                }
                            }
                        }
                    } label: {
                        menuPillLabel(
                            text: store.currentLeadMember?.name ?? "未选择（已暂停）",
                            highlightWarn: store.state.lead.isEmpty
                        )
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                }

                HStack(spacing: 8) {
                    Text("审稿人")
                        .font(.system(size: 13, weight: .semibold))
                    Menu {
                        Button {
                            store.selectRole(role: "review", memberId: "")
                        } label: {
                            Text(store.state.review.isEmpty ? "✓ 智能分配" : "智能分配")
                        }
                        if !store.reviewCandidates.isEmpty {
                            Divider()
                            ForEach(store.reviewCandidates) { m in
                                let sameFamilyAsLead = (
                                    store.currentLeadMember != nil &&
                                    !m.family.isEmpty &&
                                    m.family == store.currentLeadMember?.family
                                )
                                let suffix = sameFamilyAsLead ? "（与主导同家族）" : ""
                                Button {
                                    store.selectRole(role: "review", memberId: m.id)
                                } label: {
                                    Text((store.state.review == m.id ? "✓ " : "") + m.name + suffix)
                                }
                            }
                        }
                    } label: {
                        let currentReviewerName = store.state.review.isEmpty
                            ? "智能分配"
                            : (store.state.members.first(where: { $0.id == store.state.review })?.name ?? "智能分配")
                        menuPillLabel(text: currentReviewerName, highlightWarn: false)
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                }

                Spacer()

                Text(reviewerRuleNote)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            }
        }
        .padding(24)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Theme.cardBg)
                .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.border, lineWidth: 1))
                .shadow(color: Color.black.opacity(0.03), radius: 10, y: 4)
        )
    }

    private var emptyRosterOnboardingView: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Image(systemName: "person.badge.plus")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(Theme.blue)
                VStack(alignment: .leading, spacing: 2) {
                    Text("欢迎使用 AI 军团 · 三步添加第一个成员")
                        .font(.system(size: 16, weight: .bold))
                    Text("当前名单为空，系统已自动为您打开管理窗口。")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub)
                }
            }

            VStack(alignment: .leading, spacing: 8) {
                onboardingStepRow(num: "1", text: "选择下方的本机工具，或添加兼容接口、Ollama 本地服务。")
                onboardingStepRow(num: "2", text: "新加入的成员默认处于「停用」状态：在总表勾选它要承担的「主导 / 执行 / 审稿」，并打开右侧「启用」开关。")
                onboardingStepRow(num: "3", text: "在悬浮窗或底部「全局主导」栏选定一位主导者，即可在下方「发一单」提交任务。")
            }
            .padding(.vertical, 4)

            HStack(spacing: 10) {
                Button {
                    store.openAddSheet()
                } label: {
                    Text("＋ 添加第一个成员")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 9)
                        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.blue))
                }
                .buttonStyle(.plain)

                let discoveredTools = store.state.tools.filter { !$0.path.isEmpty }
                ForEach(discoveredTools.prefix(4)) { tool in
                    Button {
                        store.openAddSheet(initialKind: tool.kind)
                    } label: {
                        Text("接入 \(tool.name)")
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(Theme.blue)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .fill(Color.white)
                                    .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.blue.opacity(0.35), lineWidth: 1))
                            )
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(20)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(Color(red: 0.957, green: 0.973, blue: 0.996))
                .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(Theme.blue.opacity(0.22), lineWidth: 1))
        )
    }

    private func onboardingStepRow(num: String, text: String) -> some View {
        HStack(alignment: .top, spacing: 9) {
            Text(num)
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(Color.white)
                .frame(width: 19, height: 19)
                .background(Circle().fill(Theme.blue))
            Text(text)
                .font(.system(size: 13))
                .foregroundStyle(Theme.textMain)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var reviewerRuleNote: String {
        if store.state.lead.isEmpty {
            return "已暂停派单，请先选择全局主导。"
        }
        if store.reviewCandidates.isEmpty {
            return "当前暂无已启用的审稿成员。"
        }
        return "双盲和挑刺会自动排除主导与作者所属的模型家族。"
    }

    private func menuPillLabel(text: String, highlightWarn: Bool) -> some View {
        HStack(spacing: 5) {
            Text(text)
                .font(.system(size: 13, weight: .medium))
                .foregroundStyle(highlightWarn ? Theme.warnText : Theme.textMain)
            Image(systemName: "chevron.up.chevron.down")
                .font(.system(size: 10))
                .foregroundStyle(Theme.textSub)
        }
        .padding(.horizontal, 11)
        .padding(.vertical, 6)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(highlightWarn ? Theme.warnBg : Color.white)
                .overlay(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .stroke(highlightWarn ? Theme.warnBorder : Theme.border, lineWidth: 1)
                )
        )
    }

    // MARK: Card 2 - Sources (Concurrency Limit & Quota) & Tools Detection

    @ViewBuilder
    private var sourcesAndToolsCard: some View {
        if !store.state.sources.isEmpty || !store.state.tools.isEmpty {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text("连接来源与本机工具")
                        .font(.system(size: 16, weight: .bold))
                    Spacer()
                    Text("可调整各来源并发上限。未安装工具仅提供官网参考，不自动下载安装")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                }

                if !store.state.sources.isEmpty {
                    VStack(spacing: 8) {
                        ForEach(store.state.sources) { src in
                            HStack(spacing: 12) {
                                VStack(alignment: .leading, spacing: 2) {
                                    HStack(spacing: 6) {
                                        Text(src.name.isEmpty ? src.kind : src.name)
                                            .font(.system(size: 13, weight: .semibold))
                                        Text(src.kind)
                                            .font(.system(size: 11))
                                            .foregroundStyle(Theme.textSub)
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 1)
                                            .background(Capsule().fill(Theme.headBg))
                                    }
                                    if !src.endpoint.isEmpty {
                                        Text(src.endpoint)
                                            .font(.system(size: 11))
                                            .foregroundStyle(Theme.textSub)
                                            .lineLimit(1)
                                            .truncationMode(.middle)
                                    }
                                }

                                Spacer()

                                Text("额度：\(src.quota)")
                                    .font(.system(size: 12, weight: .medium))
                                    .foregroundStyle(Theme.textSub)

                                HStack(spacing: 6) {
                                    Text("并发上限")
                                        .font(.system(size: 12))
                                        .foregroundStyle(Theme.textSub)
                                    Button {
                                        store.updateSourceLimit(sourceId: src.id, newLimit: src.limit - 1)
                                    } label: {
                                        Text("−")
                                            .frame(width: 22, height: 22)
                                            .background(RoundedRectangle(cornerRadius: 5).fill(Color.white))
                                            .overlay(RoundedRectangle(cornerRadius: 5).stroke(Theme.border, lineWidth: 1))
                                    }
                                    .buttonStyle(.plain)
                                    .disabled(src.limit <= 1)

                                    Text("\(src.limit)")
                                        .font(.system(size: 13, weight: .semibold))
                                        .frame(minWidth: 20)

                                    Button {
                                        store.updateSourceLimit(sourceId: src.id, newLimit: src.limit + 1)
                                    } label: {
                                        Text("＋")
                                            .frame(width: 22, height: 22)
                                            .background(RoundedRectangle(cornerRadius: 5).fill(Color.white))
                                            .overlay(RoundedRectangle(cornerRadius: 5).stroke(Theme.border, lineWidth: 1))
                                    }
                                    .buttonStyle(.plain)
                                }

                                Button("复用加模型") {
                                    store.openAddSheet(initialKind: "__reuse__:\(src.id)")
                                }
                                .buttonStyle(.plain)
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundStyle(Theme.blue)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 9)
                            .background(
                                RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    .fill(Theme.headBg)
                            )
                        }
                    }
                }

                if !store.state.tools.isEmpty {
                    FlowLayout(hSpacing: 8, vSpacing: 8) {
                        ForEach(store.state.tools) { tool in
                            let found = !tool.path.isEmpty
                            HStack(spacing: 6) {
                                Circle()
                                    .fill(found ? Theme.green : Color.gray.opacity(0.45))
                                    .frame(width: 7, height: 7)
                                Text(tool.name.isEmpty ? tool.kind : tool.name)
                                    .font(.system(size: 12, weight: .medium))
                                Text(found ? "已发现" : "未发现")
                                    .font(.system(size: 11))
                                    .foregroundStyle(found ? Theme.green : Theme.textSub)

                                if found {
                                    Button("接入") {
                                        store.openAddSheet(initialKind: tool.kind)
                                    }
                                    .buttonStyle(.plain)
                                    .font(.system(size: 11, weight: .semibold))
                                    .foregroundStyle(Theme.blue)
                                } else {
                                    Button("手填接入") {
                                        store.openAddSheet(initialKind: tool.kind)
                                    }
                                    .buttonStyle(.plain)
                                    .font(.system(size: 11, weight: .medium))
                                    .foregroundStyle(Theme.blue)

                                    if !tool.url.isEmpty, let url = URL(string: tool.url) {
                                        Button("官网") {
                                            NSWorkspace.shared.open(url)
                                        }
                                        .buttonStyle(.plain)
                                        .font(.system(size: 11, weight: .semibold))
                                        .foregroundStyle(Theme.blue)
                                        .help(tool.url)
                                    }
                                }
                            }
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .fill(Color.white)
                                    .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.line, lineWidth: 1))
                            )
                        }
                    }
                }
            }
            .padding(20)
            .background(
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.border, lineWidth: 1))
            )
        }
    }

    // MARK: Card 3 - Dispatch ("发一单") & Job History

    private var dispatchAndHistorySection: some View {
        VStack(alignment: .leading, spacing: 20) {
            dispatchComposerCard
            jobHistoryCard
        }
    }

    private var dispatchComposerCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("发一单")
                        .font(.system(size: 18, weight: .bold))
                    Text("支持同一窗口连续异步提交多张工单。先预览核对请求模型与可能产生的费用，二次确认后才正式运行。")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                }
                Spacer()
                if !store.inFlightSubmissions.isEmpty {
                    Text("后台提交运行中：\(store.inFlightSubmissions.count) 单")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Theme.blueSoft))
                }
            }

            HStack(spacing: 14) {
                VStack(alignment: .leading, spacing: 5) {
                    Text("任务类型")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                    Picker("任务类型", selection: $store.draftKind) {
                        Text("执行任务 (work)").tag("work")
                        Text("常规审稿 (review)").tag("review")
                        Text("异构挑刺 (critic)").tag("critic")
                        Text("异构双盲 (blind)").tag("blind")
                    }
                    .labelsHidden()
                    .frame(width: 175)
                }

                VStack(alignment: .leading, spacing: 5) {
                    Text("点名接单成员（显示为请求模型）")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                    Picker("点名成员", selection: $store.draftMember) {
                        Text("智能分配（按当前规则）").tag("")
                        ForEach(store.state.members.filter(\.enabled)) { m in
                            let verifyTag = m.verified ? "有回执" : "未试用"
                            let modelText = m.model.isEmpty ? "默认" : m.model
                            Text("\(m.name) · 请求模型：\(modelText)（\(verifyTag)）").tag(m.id)
                        }
                    }
                    .labelsHidden()
                    .frame(minWidth: 260, maxWidth: 360)
                }

                VStack(alignment: .leading, spacing: 5) {
                    Text("原稿作者家族")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                    HStack(spacing: 6) {
                        Picker("作者家族", selection: $store.draftAuthor) {
                            Text("人工撰写 (human)").tag("human")
                            Text("未知 / 不限 (unknown)").tag("unknown")
                            ForEach(store.knownAuthorFamilies, id: \.self) { fam in
                                Text("\(fam) 家族").tag(fam)
                            }
                            Text("自定义家族…").tag("__custom__")
                        }
                        .labelsHidden()
                        .frame(width: 175)

                        if store.draftAuthor == "__custom__" {
                            TextField("输入家族名", text: $store.draftCustomAuthor)
                                .textFieldStyle(.roundedBorder)
                                .frame(width: 110)
                        }
                    }
                }

                Spacer()
            }

            Text("请在下一步确认请求模型、来源和费用。以服务端实际调用为准。")
                .font(.system(size: 12))
                .foregroundStyle(Theme.textSub)

            ZStack(alignment: .topLeading) {
                TextEditor(text: $store.draftPrompt)
                    .font(.system(size: 13.5))
                    .scrollContentBackground(.hidden)
                    .padding(8)
                    .frame(minHeight: 115, maxHeight: 220)
                    .background(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(Color.white)
                            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    )
                if store.draftPrompt.isEmpty {
                    Text("请输入要执行的任务说明、待审稿件或双盲问题…（后台刷新不会清空此处输入）")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub.opacity(0.65))
                        .padding(.horizontal, 14)
                        .padding(.vertical, 16)
                        .allowsHitTesting(false)
                }
            }

            HStack {
                if !store.draftPrompt.isEmpty {
                    Button("清空文本") {
                        store.draftPrompt = ""
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textSub)
                }

                Spacer()

                Button {
                    store.previewOrder()
                } label: {
                    HStack(spacing: 6) {
                        if store.isPreviewing {
                            ProgressView().controlSize(.small)
                        }
                        Text(store.isPreviewing ? "正在获取预览…" : "预览并核对请求模型与费用")
                            .font(.system(size: 13.5, weight: .semibold))
                    }
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 9)
                    .background(
                        RoundedRectangle(cornerRadius: 9, style: .continuous)
                            .fill(canPreviewOrder ? Theme.blue : Color.gray.opacity(0.45))
                    )
                }
                .buttonStyle(.plain)
                .disabled(!canPreviewOrder)
            }
        }
        .padding(22)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Theme.cardBg)
                .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.border, lineWidth: 1))
        )
    }

    private var canPreviewOrder: Bool {
        !store.isPreviewing && !store.draftPrompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var jobHistoryCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("工单与结果历史")
                    .font(.system(size: 18, weight: .bold))
                Text("共 \(store.state.jobs.count) 条")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(Theme.textSub)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(Theme.headBg))
                Spacer()
                Text("结果支持一键复制。运行中可取消，待核查可确认处理")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            }

            if !store.inFlightSubmissions.isEmpty {
                VStack(spacing: 8) {
                    ForEach(store.inFlightSubmissions) { item in
                        HStack(spacing: 10) {
                            ProgressView().controlSize(.small)
                            Text("已确认派单（\(Theme.kindDisplay(item.kind))）：\(item.promptSnippet)")
                                .font(.system(size: 12.5))
                                .lineLimit(1)
                            Spacer()
                            Text("异步执行中…")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundStyle(Theme.blue)
                        }
                        .padding(10)
                        .background(
                            RoundedRectangle(cornerRadius: 9, style: .continuous)
                                .fill(Theme.blueSoft.opacity(0.6))
                        )
                    }
                }
            }

            if store.state.jobs.isEmpty && store.inFlightSubmissions.isEmpty {
                Text("暂无工单记录。在上方填写任务并预览确认后，实时进度和输出结果将保存在这里。")
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textSub)
                    .padding(.vertical, 12)
            } else {
                VStack(spacing: 10) {
                    ForEach(store.state.jobs) { job in
                        JobHistoryRowView(store: store, job: job)
                    }
                }
            }
        }
        .padding(22)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Theme.cardBg)
                .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.border, lineWidth: 1))
        )
    }
}

// MARK: - A 总表 Row View

struct MemberTableRowView: View {
    @ObservedObject var store: LegionStore
    let member: MemberItem

    var body: some View {
        let avatar = Theme.familyAvatar(family: member.family, name: member.name)
        let isLead = (store.state.lead == member.id)

        HStack(spacing: 0) {
            HStack(spacing: 12) {
                ZStack {
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(avatar.bg)
                        .frame(width: 34, height: 34)
                    Text(avatar.label)
                        .font(.system(size: 13, weight: .bold))
                        .foregroundStyle(avatar.fg)
                }

                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 6) {
                        Text(member.name)
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(Theme.textMain)
                        if isLead {
                            Text("当前主导")
                                .font(.system(size: 10.5, weight: .semibold))
                                .foregroundStyle(Color.white)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 1.5)
                                .background(Capsule().fill(Theme.blue))
                        }
                        if !member.family.isEmpty {
                            Text(member.family)
                                .font(.system(size: 11))
                                .foregroundStyle(Theme.textSub)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 1)
                                .background(Capsule().fill(Theme.headBg))
                        }
                        if !member.enabled {
                            Text("已停用")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundStyle(Theme.textSub)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 1)
                                .background(Capsule().fill(Theme.trackBg))
                        }
                    }

                    HStack(spacing: 6) {
                        Text(store.sourceDisplayName(for: member.source))
                            .font(.system(size: 12))
                            .foregroundStyle(Theme.textSub)
                        Text("·")
                            .foregroundStyle(Theme.textSub)
                        Text("请求模型：\(member.model.isEmpty ? "默认" : member.model)")
                            .font(.system(size: 12))
                            .foregroundStyle(Theme.textSub)
                        Text(member.verified ? "有回执" : "未试用")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(member.verified ? Theme.green : Theme.warnText)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(
                                Capsule().fill(member.verified ? Theme.greenSoft : Theme.warnBg)
                            )
                    }
                }
            }
            .opacity(member.enabled ? 1.0 : 0.62)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.leading, 10)

            RoleCheckCell(
                supported: member.caps.contains("lead"),
                checked: member.roles.contains("lead"),
                label: "\(member.name)主导"
            ) {
                store.requestToggleMemberRole(member, role: "lead")
            }
            .frame(width: 68)

            RoleCheckCell(
                supported: member.caps.contains("work"),
                checked: member.roles.contains("work"),
                label: "\(member.name)执行"
            ) {
                store.requestToggleMemberRole(member, role: "work")
            }
            .frame(width: 68)

            RoleCheckCell(
                supported: member.caps.contains("review"),
                checked: member.roles.contains("review"),
                label: "\(member.name)审稿"
            ) {
                store.requestToggleMemberRole(member, role: "review")
            }
            .frame(width: 68)

            HStack {
                Spacer()
                PillSwitchView(isOn: member.enabled) {
                    store.requestToggleMemberEnabled(member)
                }
                Spacer()
            }
            .frame(width: 72)

            HStack(spacing: 8) {
                Button {
                    store.renameText = member.name
                    store.renamingMember = member
                } label: {
                    Image(systemName: "pencil")
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.textSub)
                }
                .buttonStyle(.plain)
                .help("修改名称")

                Button {
                    store.requestRemoveMember(member)
                } label: {
                    Text("×")
                        .font(.system(size: 19, weight: .regular))
                        .foregroundStyle(Theme.textSub)
                }
                .buttonStyle(.plain)
                .help("从军团移除")
            }
            .frame(width: 72)
        }
        .frame(minHeight: 64)
    }
}

// MARK: - Job History Row View

struct JobHistoryRowView: View {
    @ObservedObject var store: LegionStore
    let job: JobItem

    private var isExpanded: Bool {
        !store.collapsedJobIds.contains(job.id)
    }

    private var copiedToast: Bool {
        store.copiedJobId == job.id
    }

    private var effectiveAnswer: String {
        if !job.answer.isEmpty { return job.answer }
        return store.completedRunAnswers[job.id] ?? ""
    }

    var body: some View {
        let running = LegionStore.isJobRunning(job.status)
        let pendingResolve = LegionStore.isJobPendingResolve(job.status)
        let answerText = effectiveAnswer

        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text(job.name.isEmpty ? "工单 #\(job.id)" : "\(job.name)（#\(job.id)）")
                    .font(.system(size: 13.5, weight: .bold))

                if !job.kind.isEmpty {
                    Text(Theme.kindDisplay(job.kind))
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(Theme.blueSoft))
                }

                if !job.model.isEmpty {
                    Text("模型记录：\(job.model)")
                        .font(.system(size: 11.5))
                        .foregroundStyle(Theme.textSub)
                }

                Spacer()

                statusBadge(running: running, pendingResolve: pendingResolve)

                if running {
                    Button("取消") {
                        store.cancelJob(job.id)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Theme.errText)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(Theme.errBg)
                            .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                    )
                }

                if pendingResolve {
                    Button("核查确认") {
                        store.resolveJob(job.id)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Theme.warnText)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(Theme.warnBg)
                            .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
                    )
                }

                if !answerText.isEmpty {
                    Button {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(answerText, forType: .string)
                        let currentId = job.id
                        store.copiedJobId = currentId
                        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
                            if store.copiedJobId == currentId {
                                store.copiedJobId = nil
                            }
                        }
                    } label: {
                        Text(copiedToast ? "✓ 已复制" : "复制结果")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(copiedToast ? Theme.green : Theme.blue)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(
                                RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    .fill(Color.white)
                                    .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).stroke(Theme.border, lineWidth: 1))
                            )
                    }
                    .buttonStyle(.plain)

                    Button(isExpanded ? "收起" : "展开") {
                        if store.collapsedJobIds.contains(job.id) {
                            store.collapsedJobIds.remove(job.id)
                        } else {
                            store.collapsedJobIds.insert(job.id)
                        }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                }
            }

            if !answerText.isEmpty && isExpanded {
                Text(answerText)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textMain)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(11)
                    .background(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(Color.white)
                            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.line, lineWidth: 1))
                    )
            }
        }
        .padding(13)
        .background(
            RoundedRectangle(cornerRadius: 11, style: .continuous)
                .fill(Theme.headBg)
                .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.line, lineWidth: 1))
        )
    }

    private func statusBadge(running: Bool, pendingResolve: Bool) -> some View {
        let fg: Color = running ? Theme.blue : (pendingResolve ? Theme.warnText : (job.status.contains("败") || job.status.contains("错") ? Theme.errText : Theme.green))
        let bg: Color = running ? Theme.blueSoft : (pendingResolve ? Theme.warnBg : (job.status.contains("败") || job.status.contains("错") ? Theme.errBg : Theme.greenSoft))
        return Text(job.status.isEmpty ? "未知状态" : job.status)
            .font(.system(size: 11.5, weight: .semibold))
            .foregroundStyle(fg)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(bg))
    }
}

// MARK: - Secondary Preview Confirmation Sheet

struct PreviewConfirmSheetView: View {
    let preview: PreviewTicket
    let onCancel: () -> Void
    let onConfirm: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Image(systemName: "shield.lefthalf.filled.badge.checkmark")
                    .font(.system(size: 20))
                    .foregroundStyle(Theme.blue)
                Text("派单二次确认 · 核对请求模型与费用")
                    .font(.system(size: 17, weight: .bold))
                Spacer()
            }

            VStack(alignment: .leading, spacing: 6) {
                Text("任务类型：\(Theme.kindDisplay(preview.kind))　·　您的请求：\(preview.requestedMemberName)")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.textSub)
                Text("请仔细核对下方核心返回的请求模型与可能产生的接口/套餐计费提示，确认无误后再启动执行：")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.warnText)
            }

            ScrollView(.vertical, showsIndicators: true) {
                Text(preview.summary)
                    .font(.system(size: 13.5))
                    .foregroundStyle(Theme.textMain)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(14)
            }
            .frame(minHeight: 120, maxHeight: 240)
            .background(
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(Theme.headBg)
                    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Theme.border, lineWidth: 1))
            )

            HStack {
                Button("取消返回修改") {
                    onCancel()
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .medium))
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .background(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(Color.white)
                        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )

                Spacer()

                Button {
                    onConfirm()
                } label: {
                    Text("确认请求模型与费用，立即派单")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 8)
                        .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(Theme.blue))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(24)
        .frame(width: 520)
        .background(Color.white)
        .foregroundStyle(Theme.textMain)
    }
}

// MARK: - Member Remove / Lead Disable Confirmation Sheet

struct MemberConfirmSheetView: View {
    let confirm: PendingMemberConfirm
    let onCancel: () -> Void
    let onConfirm: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(confirm.title)
                .font(.system(size: 17, weight: .bold))

            Text(confirm.message)
                .font(.system(size: 13.5))
                .foregroundStyle(Theme.textSub)
                .fixedSize(horizontal: false, vertical: true)

            HStack {
                Button("取消") {
                    onCancel()
                }
                .buttonStyle(.plain)
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(Color.white)
                        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )

                Spacer()

                Button {
                    onConfirm()
                } label: {
                    Text(confirm.confirmLabel)
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 7)
                        .background(
                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                .fill(confirm.action == .remove ? Theme.errText : Theme.blue)
                        )
                }
                .buttonStyle(.plain)
            }
        }
        .padding(24)
        .frame(width: 430)
        .background(Color.white)
        .foregroundStyle(Theme.textMain)
    }
}

// MARK: - Rename Member Sheet

struct RenameMemberSheetView: View {
    let memberName: String
    @Binding var text: String
    let onCancel: () -> Void
    let onSave: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("修改成员名称")
                .font(.system(size: 16, weight: .bold))
            Text("原名称：\(memberName)")
                .font(.system(size: 12.5))
                .foregroundStyle(Theme.textSub)
            TextField("输入新显示名", text: $text)
                .textFieldStyle(.roundedBorder)
                .onSubmit { onSave() }
            HStack {
                Button("取消", action: onCancel)
                    .buttonStyle(.plain)
                    .foregroundStyle(Theme.textSub)
                Spacer()
                Button {
                    onSave()
                } label: {
                    Text("保存")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 7)
                        .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(Theme.blue))
                }
                .buttonStyle(.plain)
                .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(22)
        .frame(width: 360)
        .background(Color.white)
        .foregroundStyle(Theme.textMain)
    }
}

// MARK: - Add Member Sheet (New Connection & Reuse Existing Source, Zero Key Persistence)

@MainActor
final class AddMemberFormModel: ObservableObject {
    struct KindOption: Identifiable {
        var id: String { kind }
        var kind: String
        var title: String
        var path: String
        var url: String
        var isTool: Bool
    }

    @Published var reuseExistingSource: Bool = false
    @Published var selectedSourceId: String = ""
    @Published var selectedKind: String = "openai"
    @Published var endpoint: String = ""
    @Published var transientKey: String = "" // Transient RAM only, never persisted, wiped on close/submit
    @Published var model: String = ""
    @Published var memberName: String = ""
    @Published var limit: Int = 3

    @Published var discoveredModels: [String] = []
    @Published var isDiscovering: Bool = false
    @Published var isSubmitting: Bool = false
    @Published var localError: String?

    func wipeSecrets() {
        transientKey = ""
    }

    func buildKindOptions(from state: LegionState) -> [KindOption] {
        var list: [KindOption] = state.tools.map { t in
            let status = t.path.isEmpty ? "（本机未发现，可手填路径）" : "（本机已发现）"
            return KindOption(
                kind: t.kind,
                title: "\(t.name.isEmpty ? t.kind : t.name) \(status)",
                path: t.path,
                url: t.url,
                isTool: true
            )
        }
        if !list.contains(where: { $0.kind == "openai" }) {
            list.append(KindOption(kind: "openai", title: "OpenAI 兼容接口 (openai · 填到 /v1)", path: "", url: "", isTool: false))
        }
        if !list.contains(where: { $0.kind == "ollama" }) {
            list.append(KindOption(kind: "ollama", title: "Ollama 本地模型 (ollama)", path: "http://127.0.0.1:11434", url: "", isTool: false))
        }
        return list
    }

    func prepare(initialKind: String?, state: LegionState) {
        transientKey = ""
        model = ""
        memberName = ""
        limit = 3
        discoveredModels = []
        isDiscovering = false
        isSubmitting = false
        localError = nil

        if let initTag = initialKind, initTag.hasPrefix("__reuse__:") {
            let sid = String(initTag.dropFirst("__reuse__:".count))
            reuseExistingSource = true
            selectedSourceId = sid
            return
        }

        reuseExistingSource = false
        selectedSourceId = state.sources.first?.id ?? ""

        let options = buildKindOptions(from: state)
        if let initKind = initialKind, options.contains(where: { $0.kind == initKind }) {
            selectedKind = initKind
        } else if let firstDiscovered = state.tools.first(where: { !$0.path.isEmpty }) {
            selectedKind = firstDiscovered.kind
        } else if let firstOpt = options.first {
            selectedKind = firstOpt.kind
        } else {
            selectedKind = "openai"
        }
        applyDefaultsForKind(selectedKind, state: state)
    }

    func applyDefaultsForKind(_ kind: String, state: LegionState) {
        discoveredModels = []
        transientKey = ""
        model = ""
        memberName = ""
        endpoint = ""
        localError = nil
        if kind == "ollama" {
            endpoint = "http://127.0.0.1:11434"
        } else if kind == "openai" {
            if !endpoint.hasPrefix("http") {
                endpoint = ""
            }
        } else if let tool = state.tools.first(where: { $0.kind == kind }) {
            endpoint = tool.path

        }
    }
}

struct AddMemberSheetView: View {
    @ObservedObject var store: LegionStore
    @ObservedObject var form: AddMemberFormModel

    private var kindOptions: [AddMemberFormModel.KindOption] {
        form.buildKindOptions(from: store.state)
    }

    private var activeKindOption: AddMemberFormModel.KindOption? {
        kindOptions.first(where: { $0.kind == form.selectedKind })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("添加军团成员")
                    .font(.system(size: 18, weight: .bold))
                Spacer()
                Button("关闭") {
                    store.closeAddSheet()
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.blue)
            }

            if !store.state.sources.isEmpty {
                HStack(spacing: 4) {
                    modeTabButton(title: "新增工具或接口连接", active: !form.reuseExistingSource) {
                        form.reuseExistingSource = false
                        form.discoveredModels = []
                        form.localError = nil
                    }
                    modeTabButton(title: "复用已有连接加模型", active: form.reuseExistingSource) {
                        form.reuseExistingSource = true
                        if form.selectedSourceId.isEmpty {
                            form.selectedSourceId = store.state.sources.first?.id ?? ""
                        }
                        form.discoveredModels = []
                        form.localError = nil
                    }
                }
                .padding(4)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.trackBg))
            }

            ScrollView(.vertical, showsIndicators: true) {
                VStack(alignment: .leading, spacing: 14) {
                    if form.reuseExistingSource {
                        reuseSourceForm
                    } else {
                        newConnectionForm
                    }

                    modelAndNameSection

                    if let err = form.localError {
                        Text(err)
                            .font(.system(size: 12.5, weight: .medium))
                            .foregroundStyle(Theme.errText)
                            .padding(10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .fill(Theme.errBg)
                                    .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                            )
                    }

                    Text("添加后需手动启用。接口密钥交给系统凭据库保存。")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(.vertical, 2)
            }

            HStack {
                Button("取消") {
                    store.closeAddSheet()
                }
                .buttonStyle(.plain)
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(Color.white)
                        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )

                Spacer()

                Button {
                    submitAdd()
                } label: {
                    HStack(spacing: 6) {
                        if form.isSubmitting {
                            ProgressView().controlSize(.small)
                        }
                        Text(form.isSubmitting ? "正在添加…" : "确认添加成员（默认停用）")
                            .font(.system(size: 13.5, weight: .semibold))
                    }
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .background(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(canSubmit ? Theme.blue : Color.gray.opacity(0.45))
                    )
                }
                .buttonStyle(.plain)
                .disabled(!canSubmit)
            }
        }
        .padding(24)
        .frame(width: 540, height: 560)
        .background(Color.white)
        .foregroundStyle(Theme.textMain)
        .onDisappear {
            form.wipeSecrets()
        }
    }

    private var reuseSourceForm: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("选择已有连接来源")
                .font(.system(size: 12.5, weight: .semibold))
            Picker("已有来源", selection: $form.selectedSourceId) {
                if !store.state.sources.contains(where: { $0.id == form.selectedSourceId }) {
                    Text("请选择已有来源").tag(form.selectedSourceId)
                }
                ForEach(store.state.sources) { src in
                    Text("\(src.name.isEmpty ? src.kind : src.name)（\(src.kind) · \(src.endpoint)）")
                        .tag(src.id)
                }
            }
            .labelsHidden()
            .onChange(of: form.selectedSourceId) { _, _ in
                form.discoveredModels = []
            }
        }
    }

    private var newConnectionForm: some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 5) {
                Text("接入类型")
                    .font(.system(size: 12.5, weight: .semibold))
                Picker("接入类型", selection: $form.selectedKind) {
                    ForEach(kindOptions) { opt in
                        Text(opt.title).tag(opt.kind)
                    }
                }
                .labelsHidden()
                .onChange(of: form.selectedKind) { _, newKind in
                    form.applyDefaultsForKind(newKind, state: store.state)
                }

                if let opt = activeKindOption, opt.isTool, opt.path.isEmpty, !opt.url.isEmpty {
                    HStack(spacing: 8) {
                        Text("本机尚未检测到该工具，可手填可执行文件路径，或前往官网自行安装：")
                            .font(.system(size: 11.5))
                            .foregroundStyle(Theme.warnText)
                        if let u = URL(string: opt.url) {
                            Button("打开官网") {
                                NSWorkspace.shared.open(u)
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(Theme.blue)
                        }
                    }
                }

                if form.selectedKind == "openai" {
                    Text("提示：兼容接口地址请填到 /v1（例如 https://api.example.com/v1）")
                        .font(.system(size: 12, weight: .medium))
                        .foregroundStyle(Theme.blue)
                } else if form.selectedKind == "ollama" {
                    Text("提示：Ollama 默认本地服务地址为 http://127.0.0.1:11434")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                }
            }

            VStack(alignment: .leading, spacing: 5) {
                Text(form.selectedKind == "openai" || form.selectedKind == "ollama" ? "接口地址 (endpoint)" : "程序绝对路径或接口地址 (endpoint)")
                    .font(.system(size: 12.5, weight: .semibold))
                HStack(spacing: 8) {
                    TextField(
                        form.selectedKind == "openai" ? "https://api.example.com/v1" :
                        (form.selectedKind == "ollama" ? "http://127.0.0.1:11434" : "/usr/local/bin/..."),
                        text: $form.endpoint
                    )
                    .textFieldStyle(.roundedBorder)
                    .onChange(of: form.endpoint) { _, _ in form.wipeSecrets(); form.discoveredModels = [] }

                    if form.selectedKind != "openai" && form.selectedKind != "ollama" {
                        Button("选择文件…") {
                            pickExecutableFile()
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: .medium))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .fill(Theme.headBg)
                                .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).stroke(Theme.border, lineWidth: 1))
                        )
                    }
                }
            }

            VStack(alignment: .leading, spacing: 5) {
                Text("访问密钥（选填，不落盘）")
                    .font(.system(size: 12.5, weight: .semibold))
                SecureField("需要密钥时填写，本机免密工具可留空", text: $form.transientKey)
                    .textFieldStyle(.roundedBorder)
            }

            HStack {
                Text("来源并发上限：\(form.limit)")
                    .font(.system(size: 12.5, weight: .semibold))
                Stepper("", value: $form.limit, in: 1...32)
                    .labelsHidden()
                Spacer()
            }
        }
    }

    private var modelAndNameSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("请求模型名称（可探测后点选，也可直接手填原名）")
                    .font(.system(size: 12.5, weight: .semibold))
                Spacer()
                Button {
                    runDiscover()
                } label: {
                    HStack(spacing: 4) {
                        if form.isDiscovering {
                            ProgressView().controlSize(.small)
                        }
                        Text(form.isDiscovering ? "探测中…" : "获取模型列表")
                            .font(.system(size: 12, weight: .semibold))
                    }
                    .foregroundStyle(Theme.blue)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(Theme.blueSoft)
                    )
                }
                .buttonStyle(.plain)
                .disabled(form.isDiscovering)
            }

            TextField("请填工具内的模型原名，也可以从列表中选", text: $form.model)
                .textFieldStyle(.roundedBorder)
                .onChange(of: form.model) { oldModel, newModel in
                    if form.memberName.isEmpty || form.memberName == oldModel {
                        form.memberName = newModel
                    }
                }

            if !form.discoveredModels.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("点选已探测模型（共 \(form.discoveredModels.count) 个）：")
                        .font(.system(size: 11.5))
                        .foregroundStyle(Theme.textSub)
                    FlowLayout(hSpacing: 6, vSpacing: 6) {
                        ForEach(form.discoveredModels, id: \.self) { m in
                            let picked = (form.model == m)
                            Button {
                                form.model = m
                                if form.memberName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                                    form.memberName = m
                                }
                            } label: {
                                Text(m)
                                    .font(.system(size: 12, weight: picked ? .semibold : .regular))
                                    .foregroundStyle(picked ? Color.white : Theme.textMain)
                                    .padding(.horizontal, 9)
                                    .padding(.vertical, 4)
                                    .background(
                                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                                            .fill(picked ? Theme.blue : Theme.headBg)
                                    )
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }

            VStack(alignment: .leading, spacing: 5) {
                Text("成员显示名称")
                    .font(.system(size: 12.5, weight: .semibold))
                TextField("在总表和悬浮窗显示的名字", text: $form.memberName)
                    .textFieldStyle(.roundedBorder)
            }
        }
    }

    private var canSubmit: Bool {
        if form.isSubmitting { return false }

        let cleanModel = form.model.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanEndpoint = form.endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        if form.reuseExistingSource {
            return store.state.sources.contains(where: { $0.id == form.selectedSourceId }) && !cleanModel.isEmpty
        } else if form.selectedKind == "openai" || form.selectedKind == "ollama" {
            return !cleanEndpoint.isEmpty && !cleanModel.isEmpty
        } else {
            return !form.selectedKind.isEmpty && !cleanEndpoint.isEmpty && !cleanModel.isEmpty
        }
    }

    private func modeTabButton(title: String, active: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 12.5, weight: active ? .semibold : .regular))
                .foregroundStyle(active ? Theme.blue : Theme.textSub)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
                .background(
                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                        .fill(active ? Color.white : Color.clear)
                )
        }
        .buttonStyle(.plain)
    }

    private func pickExecutableFile() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.prompt = "选择可执行文件"
        if panel.runModal() == .OK, let url = panel.url {
            form.endpoint = url.path
        }
    }

    private func runDiscover() {
        form.isDiscovering = true
        form.localError = nil
        let keySnapshot = form.transientKey
        let kindSnapshot = form.selectedKind
        let endpointSnapshot = form.endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        let sourceSnapshot = form.selectedSourceId
        let reuse = form.reuseExistingSource

        Task {
            defer { form.isDiscovering = false }
            do {
                let models: [String]
                if reuse {
                    models = try await store.discoverModelsExisting(sourceId: sourceSnapshot)
                } else {
                    models = try await store.discoverModelsNew(
                        kind: kindSnapshot,
                        endpoint: endpointSnapshot,
                        key: keySnapshot
                    )
                }
                guard form.endpoint.trimmingCharacters(in: .whitespacesAndNewlines) == endpointSnapshot, form.selectedKind == kindSnapshot, form.reuseExistingSource == reuse, form.selectedSourceId == sourceSnapshot else { return }
                form.discoveredModels = models
                if let first = models.first, form.model.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    form.model = first
                    if form.memberName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                        form.memberName = first
                    }
                }
                if models.isEmpty {
                    form.localError = "未探测到预设模型列表，您可以直接在上方输入框手填模型原名。"
                }
            } catch {
                form.localError = error.localizedDescription
            }
        }
    }

    private func submitAdd() {
        form.isSubmitting = true
        form.localError = nil

        let cleanModel = form.model.trimmingCharacters(in: .whitespacesAndNewlines)
        let fallbackName = cleanModel.isEmpty ? (activeKindOption?.title.components(separatedBy: " ").first ?? form.selectedKind) : cleanModel
        let cleanName = form.memberName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? fallbackName
            : form.memberName.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanEndpoint = form.endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        let keySnapshot = form.transientKey
        let limitSnapshot = form.limit
        let reuse = form.reuseExistingSource
        let sourceSnapshot = form.selectedSourceId
        let kindSnapshot = form.selectedKind

        Task {
            defer { form.isSubmitting = false }
            do {
                if reuse {
                    try await store.addMemberExistingSource(
                        sourceId: sourceSnapshot,
                        name: cleanName,
                        model: cleanModel
                    )
                } else {
                    try await store.addMemberNewConnection(
                        kind: kindSnapshot,
                        name: cleanName,
                        endpoint: cleanEndpoint,
                        model: cleanModel,
                        key: keySnapshot,
                        limit: limitSnapshot
                    )
                }
                store.closeAddSheet()
            } catch {
                form.localError = error.localizedDescription
            }
        }
    }
}

// MARK: - AppKit Windows & Application Delegate

final class FloatingOverlayWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let isSelfCheck: Bool
    private let store: LegionStore

    private(set) var floatingWindow: FloatingOverlayWindow?
    private(set) var managerWindow: NSWindow?

    private let expandedFloatingHeight: CGFloat = 480
    private let collapsedFloatingHeight: CGFloat = 50

    override init() {
        self.isSelfCheck = CommandLine.arguments.contains("--self-check")
        self.store = LegionStore(isSelfCheck: self.isSelfCheck)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMainMenu()
        setupFloatingWindow()

        store.onOpenManagerRequested = { [weak self] in
            self?.showManagerWindow()
        }
        store.onFloatingCollapseToggled = { [weak self] collapsed in
            self?.resizeFloatingWindow(collapsed: collapsed)
        }

        if isSelfCheck {
            showManagerWindow()
            floatingWindow?.orderFrontRegardless()
            managerWindow?.orderFrontRegardless()
            NSApp.activate()

            DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) { [weak self] in
                let fNum = self?.floatingWindow?.windowNumber ?? -1
                let mNum = self?.managerWindow?.windowNumber ?? -1
                let output = "\(fNum) \(mNum)\n"
                if let data = output.data(using: .utf8) {
                    try? FileHandle.standardOutput.write(contentsOf: data)
                }
                fflush(stdout)

                DispatchQueue.main.asyncAfter(deadline: .now() + 12.0) {
                    fflush(stdout)
                    exit(0)
                }
            }
        } else {
            NSApp.activate()
        }

        store.start()
    }

    func applicationWillTerminate(_ notification: Notification) {
        store.stop()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        floatingWindow?.makeKeyAndOrderFront(nil)
        if !flag {
            showManagerWindow()
        }
        return true
    }

    // MARK: Window Builders

    private func setupFloatingWindow() {
        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let width: CGFloat = 320
        let height: CGFloat = expandedFloatingHeight
        let originX = max(screenFrame.minX + 24, screenFrame.maxX - width - 28)
        let originY = max(screenFrame.minY + 40, screenFrame.maxY - height - 36)

        let win = FloatingOverlayWindow(
            contentRect: NSRect(x: originX, y: originY, width: width, height: height),
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        win.title = "AI 军团开源版"
        win.isOpaque = false
        win.titleVisibility = .hidden
        win.titlebarAppearsTransparent = true
        win.standardWindowButton(.closeButton)?.isHidden = true
        win.standardWindowButton(.miniaturizeButton)?.isHidden = true
        win.standardWindowButton(.zoomButton)?.isHidden = true
        win.level = .floating
        win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        win.isMovableByWindowBackground = true
        win.isReleasedWhenClosed = false
        win.backgroundColor = .clear
        win.hasShadow = true

        let hosting = NSHostingView(rootView: FloatingWidgetView(store: store))
        hosting.sizingOptions = []
        hosting.frame = NSRect(x: 0, y: 0, width: width, height: height)
        hosting.autoresizingMask = [.width, .height]
        win.contentView = hosting

        win.makeKeyAndOrderFront(nil)
        self.floatingWindow = win
    }

    private func resizeFloatingWindow(collapsed: Bool) {
        guard let win = floatingWindow else { return }
        let targetHeight = collapsed ? collapsedFloatingHeight : expandedFloatingHeight
        var frame = win.frame
        let topY = frame.maxY
        frame.size.width = 320
        frame.size.height = targetHeight
        frame.origin.y = topY - targetHeight
        win.setFrame(frame, display: true, animate: true)
    }

    func showManagerWindow() {
        if let existing = managerWindow {
            existing.makeKeyAndOrderFront(nil)
            NSApp.activate()
            return
        }

        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let width = min(1060, max(820, screenFrame.width * 0.76))
        let height = min(780, max(580, screenFrame.height * 0.82))
        let originX = screenFrame.minX + (screenFrame.width - width) * 0.45
        let originY = screenFrame.minY + (screenFrame.height - height) * 0.52

        let win = NSWindow(
            contentRect: NSRect(x: originX, y: originY, width: width, height: height),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        win.title = "AI 军团 · 军团管理"
        win.minSize = NSSize(width: 780, height: 540)
        win.isReleasedWhenClosed = false
        win.backgroundColor = NSColor(calibratedRed: 0.949, green: 0.961, blue: 0.976, alpha: 1.0)

        let hosting = NSHostingView(rootView: ManagerWindowView(store: store))
        hosting.sizingOptions = []
        hosting.frame = NSRect(x: 0, y: 0, width: width, height: height)
        hosting.autoresizingMask = [.width, .height]
        win.contentView = hosting

        win.makeKeyAndOrderFront(nil)
        NSApp.activate()
        self.managerWindow = win
    }

    // MARK: Standard macOS Main Menu (enables ⌘C / ⌘V / ⌘A / ⌘Z / ⌘Q)

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // App Menu
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "打开军团管理", action: #selector(menuOpenManager), keyEquivalent: "m")
        appMenu.addItem(withTitle: "显示悬浮窗", action: #selector(menuShowFloating), keyEquivalent: "l")
        appMenu.addItem(withTitle: "立即刷新状态", action: #selector(menuRefresh), keyEquivalent: "r")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 AI 军团", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        // Edit Menu (essential for native TextField / SecureField / TextEditor shortcuts)
        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        NSApp.mainMenu = mainMenu
    }

    @objc private func menuOpenManager() {
        showManagerWindow()
    }

    @objc private func menuShowFloating() {
        floatingWindow?.makeKeyAndOrderFront(nil)
        NSApp.activate()
    }

    @objc private func menuRefresh() {
        Task { await store.refreshState() }
    }
}

// MARK: - Library-Mode Entry Point (swiftc -parse-as-library)

@main
struct LegionMacMain {
    @MainActor private static var retainedDelegate: AppDelegate?

    static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.appearance = NSAppearance(named: .aqua)
        let delegate = AppDelegate()
        retainedDelegate = delegate
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
