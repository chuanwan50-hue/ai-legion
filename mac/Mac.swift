import AppKit
import CryptoKit
import Darwin
import Foundation
import Security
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
    var hasReply = false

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
        self.hasReply = c.flexBool(.hasReply, default: self.verified)
    }
}

struct SourceItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var kind: String
    var endpoint: String
    var limit: Int
    var quota: String
    var refreshBlocked: Bool = false
    var refreshReason: String = ""
    var checked: TimeInterval? = nil

    init(
        id: String,
        name: String,
        kind: String,
        endpoint: String,
        limit: Int,
        quota: String,
        refreshBlocked: Bool = false,
        refreshReason: String = "",
        checked: TimeInterval? = nil
    ) {
        self.id = id
        self.name = name
        self.kind = kind
        self.endpoint = endpoint
        self.limit = limit
        self.quota = quota.isEmpty ? "未知" : quota
        self.refreshBlocked = refreshBlocked
        self.refreshReason = refreshReason
        self.checked = checked
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.kind = c.flexString(.kind)
        self.endpoint = c.flexString(.endpoint)
        self.limit = c.flexInt(.limit, default: 3)
        let q = c.flexString(.quota)
        self.quota = q.isEmpty ? "未知" : q
        self.refreshBlocked = c.flexBool(.refreshBlocked, default: false)
        self.refreshReason = c.flexString(.refreshReason)
        self.checked = c.flexOptionalDouble(.checked)
    }
}

struct JobItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var member: String = ""
    var lead: String = ""
    var leadModel: String = ""
    var author: String = ""
    var source: String = ""
    var status: String
    var phase: String = ""
    var served: String
    var answer: String
    var model: String
    var kind: String
    var evidence: String = ""
    var project: String = ""
    var part: String = ""
    var retryOf: String = ""
    var takenAt: TimeInterval?
    var assessedAt: TimeInterval?
    var receiptId: String = ""
    var receipt = ""
    var savePending = false
    var replacedBy = ""
    var receivedAt: TimeInterval?
    var start: TimeInterval?
    var end: TimeInterval?
    var reason: String = ""
    var tier: String = ""
    var prompt: String = ""
    var leadDraft: String = ""
    var fromJobs: [String] = []

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.member = c.flexString(.member)
        self.lead = c.flexString(.lead)
        self.leadModel = c.flexString(.leadModel)
        self.author = c.flexString(.author)
        self.source = c.flexString(.source)
        self.status = c.flexString(.status)
        self.phase = c.flexString(.phase)
        self.served = c.flexString(.served)
        self.answer = c.flexString(.answer)
        self.model = c.flexString(.model)
        self.kind = c.flexString(.kind)
        self.evidence = c.flexString(.evidence)
        self.project = c.flexString(.project)
        self.part = c.flexString(.part)
        self.retryOf = c.flexString(.retryOf)
        self.takenAt = c.flexOptionalDouble(.takenAt)
        self.assessedAt = c.flexOptionalDouble(.assessedAt)
        self.receiptId = c.flexString(.receiptId)
        self.receipt = c.flexString(.receipt)
        self.savePending = (try? c.decode(Bool.self, forKey: .savePending)) ?? false
        self.replacedBy = c.flexString(.replacedBy)
        self.receivedAt = c.flexOptionalDouble(.receivedAt)
        self.start = c.flexOptionalDouble(.start)
        self.end = c.flexOptionalDouble(.end)
        self.reason = c.flexString(.reason)
        self.tier = c.flexString(.tier)
        self.prompt = c.flexString(.prompt)
        self.leadDraft = c.flexString(.leadDraft)
        self.fromJobs = c.flexStringArray(.fromJobs)
    }

    var effectivePhase: String {
        let p = phase.trimmingCharacters(in: .whitespacesAndNewlines)
        if !p.isEmpty { return p }
        let s = status.trimmingCharacters(in: .whitespacesAndNewlines)
        let lower = s.lowercased()
        if ["运行中", "running", "queued"].contains(lower) {
            return takenAt != nil ? "已接单" : "已请求"
        }
        if s == "取消中" { return "取消中" }
        if ["待核查", "待确认", "存疑", "unresolved"].contains(lower) { return "待核查" }
        if s == "已核查" { return "已核查" }
        if s == "已完成" || s == "异构未核实" {
            return evidence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "待验收" : "已验收"
        }
        return s.isEmpty ? "未知状态" : s
    }

    /// Strict V17 / JSON v1 invariant: never pretend acceptance without core evidence.
    var hasAcceptanceEvidence: Bool {
        takenAt != nil || phase == "已接单" || phase == "执行中"
    }

    var isInFlight: Bool {
        let lower = status.lowercased()
        let p = phase.trimmingCharacters(in: .whitespacesAndNewlines)
        if !p.isEmpty {
            return ["已请求", "已接单", "执行中", "运行中", "取消中"].contains(p)
        }
        return ["运行中", "取消中", "running", "queued"].contains(lower)
    }

    var isAwaitingAssessment: Bool {
        let ep = effectivePhase
        return ep == "待验收" || ep == "已交回"
    }

    var needsLeadDecision: Bool { effectivePhase == "待主导处理" }
    var canReassign: Bool { status == "已核查" || effectivePhase == "已终止" }

    var isAwaitingRework: Bool {
        let ep = effectivePhase
        return ep == "待返工" || ep == "需返工"
    }

    var isAccepted: Bool {
        effectivePhase == "已验收"
    }

    var isPendingResolve: Bool {
        let ep = effectivePhase.lowercased()
        let st = status.lowercased()
        return ["待核查", "待确认", "存疑", "unresolved"].contains(ep) ||
            ["待核查", "待确认", "存疑", "unresolved"].contains(st)
    }

    var needsAttention: Bool {
        if isInFlight || isAccepted || isAwaitingAssessment { return false }
        if isAwaitingRework || isPendingResolve { return true }
        let ep = effectivePhase
        if ["需处理", "待补做", "需核对", "待主导处理"].contains(ep) { return true }
        return status.contains("败") || status.contains("错") || status.contains("失效") || status.contains("停")
    }
}

struct ProjectPartItem: Identifiable, Equatable, Codable {
    var id: String
    var title: String
    var prompt: String
    var phase: String
    var job: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.title = c.flexString(.title)
        self.prompt = c.flexString(.prompt)
        self.phase = c.flexString(.phase)
        self.job = c.flexString(.job)
    }
}

struct ProjectItem: Identifiable, Equatable, Codable {
    var id: String
    var title: String
    var parts: [ProjectPartItem]
    var ready: Bool
    var phase: String
    var deliverable: String
    var mergeKey: String
    var evidence: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.title = c.flexString(.title)
        self.parts = (try? c.decodeIfPresent([ProjectPartItem].self, forKey: .parts)) ?? []
        self.ready = c.flexBool(.ready, default: false)
        self.deliverable = c.flexString(.deliverable)
        self.mergeKey = c.flexString(.mergeKey)
        self.phase = c.flexString(.phase)
        self.evidence = c.flexString(.evidence)
    }

    var effectivePhase: String {
        let p = phase.trimmingCharacters(in: .whitespacesAndNewlines)
        if !p.isEmpty { return p }
        if !evidence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return "已验收" }
        if ready { return "待合并" }
        if parts.isEmpty { return "待派发" }
        let partPhases = parts.map(\.phase)
        if partPhases.contains(where: { ["待返工", "需返工", "待核查", "需处理"].contains($0) }) { return "需处理" }
        if partPhases.contains(where: { ["已请求", "已接单", "执行中", "运行中"].contains($0) }) { return "进行中" }
        if partPhases.contains(where: { ["待验收", "已交回"].contains($0) }) { return "待验收" }
        return "待派发"
    }

    var isAccepted: Bool {
        effectivePhase == "已验收"
    }
}

struct CreateProjectResult: Codable {
    var id: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
    }
}

struct DraftProjectPart: Identifiable, Equatable {
    let id = UUID()
    var title: String = ""
    var prompt: String = ""
}

struct AssessJobContext: Identifiable, Equatable {
    var placeholder: String {
        switch decision {
        case "rework": return "需补的具体缺口"
        case "stop": return "终止原因及核对依据"
        case "approve": return "补核依据和检查范围"
        default: return "验收依据和检查范围"
        }
    }
    var confirmTitle: String {
        switch decision {
        case "rework": return "记录缺口"
        case "stop": return "确认终止"
        case "approve": return "确认补核通过"
        default: return "确认通过"
        }
    }
    var resultMessage: String {
        switch decision {
        case "rework": return "已保存缺口，请在任务记录查看下一步。"
        case "stop": return "本单已终止，原记录保留。"
        default: return "已记录主导验收依据。"
        }
    }
    var id: String { "\(jobId)-\(decision)" }
    var jobId: String
    var decision: String
    var evidence: String = ""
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
    var until: TimeInterval = 0
    var paused: Bool = false
    var leadMode: String = ""
    var leadEpoch: Int = 0
    var rev: Int = 0
    var policy: String = ""
    var basis: String = ""
    var reasons: [String] = ["", "", ""]
    var pendingCount: Int? = nil
    var attentionCount: Int? = nil
    var projects: [ProjectItem] = []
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
        self.until = (try? c.decode(Double.self, forKey: .until)) ?? 0
        self.paused = c.flexBool(.paused, default: false)
        self.leadMode = c.flexString(.leadMode)
        self.leadEpoch = c.flexInt(.leadEpoch, default: 0)
        self.rev = c.flexInt(.rev, default: 0)
        self.policy = c.flexString(.policy)
        self.basis = c.flexString(.basis)
        let rawReasons = c.flexStringArray(.reasons)
        self.reasons = rawReasons.isEmpty ? ["", "", ""] : SettingsData.padThreeStrings(rawReasons)
        self.pendingCount = c.flexOptionalInt(.pendingCount)
        self.attentionCount = c.flexOptionalInt(.attentionCount)
        self.projects = (try? c.decodeIfPresent([ProjectItem].self, forKey: .projects)) ?? []
        self.sources = (try? c.decodeIfPresent([SourceItem].self, forKey: .sources)) ?? []
        self.jobs = (try? c.decodeIfPresent([JobItem].self, forKey: .jobs)) ?? []
        self.tools = (try? c.decodeIfPresent([ToolItem].self, forKey: .tools)) ?? []
    }
}

enum ManagerTab: String, CaseIterable, Identifiable {
    case overview
    case setup
    case roster
    case tasks
    case rules

    var id: String { rawValue }

    var title: String {
        switch self {
        case .overview: return "工坊概览"
        case .setup: return "分工配置"
        case .roster: return "成员管理"
        case .tasks: return "任务记录"
        case .rules: return "工作规则"
        }
    }
}

enum TaskFilter: String, CaseIterable, Identifiable {
    case all = "全部"
    case running = "进行中"
    case pending = "待验收"
    case attention = "需处理"
    case accepted = "已验收"

    var id: String { rawValue }
}

enum SidebarEdge: String, CaseIterable, Identifiable {
    case left
    case right
    case top
    case bottom

    var id: String { rawValue }

    var isHorizontal: Bool {
        self == .top || self == .bottom
    }

    var title: String {
        switch self {
        case .left: return "左侧"
        case .right: return "右侧"
        case .top: return "顶部"
        case .bottom: return "底部"
        }
    }
}

enum SidebarPanelMode: Equatable {
    case role(Int)
    case inbox
    case quota
    case settings

    var tagKey: String {
        switch self {
        case .role(let idx): return "role:\(idx)"
        case .inbox: return "inbox"
        case .quota: return "quota"
        case .settings: return "settings"
        }
    }
}

struct RoleLiveSnapshot: Equatable {
    var roleIndex: Int
    var roleTitle: String
    var baseMember: MemberItem?
    var displayedMember: MemberItem?
    var acceptedMembers: [MemberItem]
    var inFlightJobs: [JobItem]
    var relatedJobs: [JobItem]
    var statusText: String
    var isWorking: Bool
    var needsAttention: Bool
    var temporaryReason: String
}

struct RuleGroupItem: Identifiable, Equatable, Codable {
    var id: String
    var title: String
    var text: String
    var defaultText: String
    var guardText: String

    private enum CodingKeys: String, CodingKey {
        case id, title, text
        case defaultText = "default"
        case guardText = "guard"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let rawId = c.flexString(.id)
        let rawTitle = c.flexString(.title)
        self.id = rawId.isEmpty ? rawTitle : rawId
        self.title = rawTitle
        self.text = c.flexString(.text)
        self.defaultText = c.flexString(.defaultText)
        self.guardText = c.flexString(.guardText)
    }

    static func normalizeRuleLines(_ raw: String) -> String {
        raw.split(whereSeparator: \.isNewline)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
            .joined(separator: "\n")
    }

    var isModifiedFromDefault: Bool {
        Self.normalizeRuleLines(text) != Self.normalizeRuleLines(defaultText)
    }

    var bulletLines: [String] {
        text.split(whereSeparator: \.isNewline)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }
}

struct AutomationFeatureItem: Equatable, Codable {
    var title: String
    var on: String
    var off: String
    var limit: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.title = c.flexString(.title)
        self.on = c.flexString(.on)
        self.off = c.flexString(.off)
        self.limit = c.flexString(.limit)
    }
}

struct SettingsData: Equatable, Codable {
    var paused: Bool = false
    var rev: Int = 0
    var active: [String] = ["", "", ""]
    var activeNames: [String] = ["", "", ""]
    var draft: Bool = false
    var groups: [RuleGroupItem] = []
    var features: [AutomationFeatureItem] = []
    var notice: String = ""

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.paused = c.flexBool(.paused, default: false)
        self.rev = c.flexInt(.rev, default: 0)
        self.active = Self.padThreeStrings(c.flexStringArray(.active))
        self.activeNames = Self.padThreeStrings(c.flexStringArray(.activeNames))
        self.draft = c.flexBool(.draft, default: false)
        self.groups = (try? c.decodeIfPresent([RuleGroupItem].self, forKey: .groups)) ?? []
        self.features = (try? c.decodeIfPresent([AutomationFeatureItem].self, forKey: .features)) ?? []
        self.notice = c.flexString(.notice)
    }

    static func padThreeStrings(_ raw: [String]) -> [String] {
        var res = Array(raw.prefix(3))
        while res.count < 3 { res.append("") }
        return res
    }

    var hasActiveAssignment: Bool {
        active.contains { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty } ||
        activeNames.contains { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }
}

struct PlanCandidateItem: Identifiable, Equatable, Codable {
    var id: String
    var name: String
    var model: String
    var platform: String
    var source: String
    var detail: String
    var status: String
    var roles: [String]
    var selectable: Bool

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = c.flexString(.id)
        self.name = c.flexString(.name)
        self.model = c.flexString(.model)
        self.platform = c.flexString(.platform)
        self.source = c.flexString(.source)
        self.detail = c.flexString(.detail)
        self.status = c.flexString(.status)
        self.roles = c.flexStringArray(.roles)
        self.selectable = c.flexBool(.selectable, default: false)
    }
}

struct PlanData: Equatable, Codable {
    static let roleKeys = ["lead", "work", "review"]
    static let roleTitles = ["主导", "执行", "评审"]
    static let roleDescriptions = ["理解需求，安排分工", "按要求完成任务", "检查结果，找出问题"]

    var token: String = ""
    var items: [PlanCandidateItem] = []
    var desktopLead = false
    var agyLead = false
    var routineOps = false
    var pick: [String] = ["", "", ""]
    var locked: [Bool] = [false, false, false]
    var notes: [String] = []
    var summary: String = ""
    var basis: String = ""
    var reasons: [String] = ["", "", ""]
    var policy: String = ""

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.token = c.flexString(.token)
        self.items = (try? c.decodeIfPresent([PlanCandidateItem].self, forKey: .items)) ?? []
        self.desktopLead = c.flexBool(.desktopLead, default: false)
        self.agyLead = c.flexBool(.agyLead, default: false)
        self.routineOps = c.flexBool(.routineOps, default: false)
        self.pick = SettingsData.padThreeStrings(c.flexStringArray(.pick))
        let rawLocks = c.flexBoolArray(.locked)
        var locks = Array(rawLocks.prefix(3))
        while locks.count < 3 { locks.append(false) }
        self.locked = locks
        self.notes = c.flexStringArray(.notes)
        self.summary = c.flexString(.summary)
        self.basis = c.flexString(.basis)
        let rawReasons = c.flexStringArray(.reasons)
        self.reasons = rawReasons.isEmpty ? ["", "", ""] : SettingsData.padThreeStrings(rawReasons)
        self.policy = c.flexString(.policy)
    }
}

struct PlanActionResult: Codable {
    var message: String

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.message = c.flexString(.message)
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
    var sealedLeadDraft: String = ""
    var isRetry: Bool = false
    var projectTitle: String = ""
    var partTitle: String = ""
    var returnToJobId: String = ""
    var returnToProjectId: String = ""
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

    func flexBoolArray(_ key: Key) -> [Bool] {
        if let arr = try? decodeIfPresent([Bool].self, forKey: key) { return arr }
        if let ints = try? decodeIfPresent([Int].self, forKey: key) { return ints.map { $0 != 0 } }
        return []
    }

    func flexOptionalDouble(_ key: Key) -> Double? {
        if let d = try? decodeIfPresent(Double.self, forKey: key), d > 0 { return d }
        if let i = try? decodeIfPresent(Int.self, forKey: key), i > 0 { return Double(i) }
        if let s = try? decodeIfPresent(String.self, forKey: key), let d = Double(s), d > 0 { return d }
        return nil
    }

    func flexOptionalInt(_ key: Key) -> Int? {
        if let i = try? decodeIfPresent(Int.self, forKey: key) { return i }
        if let s = try? decodeIfPresent(String.self, forKey: key), let i = Int(s) { return i }
        return nil
    }
}

// MARK: - Build Identity, Preferences Isolation, Early Install Gate & Safe Installer

enum AppBuildIdentity {
    static let appDisplayName = "河狸工坊"
    static let appBundleName = "河狸工坊.app"
    static let expectedShortVersion = "0.1.10"
    static let expectedBundleVersion = "11"

    #if LEGION_TEST_BUILD
    static let isTestBuild = true
    static let expectedBundleIdentifier = "org.legionopen.desktop.test"
    #else
    static let isTestBuild = false
    static let expectedBundleIdentifier = "org.legionopen.desktop"
    #endif

    static func lexicalNormalizePath(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        let isAbs = trimmed.hasPrefix("/")
        var stack: [String] = []
        for part in trimmed.split(separator: "/", omittingEmptySubsequences: true) {
            let s = String(part)
            if s == "." { continue }
            if s == ".." {
                if !stack.isEmpty && stack.last != ".." {
                    stack.removeLast()
                } else if !isAbs {
                    stack.append("..")
                }
                continue
            }
            stack.append(s)
        }
        if isAbs {
            return "/" + stack.joined(separator: "/")
        }
        return stack.isEmpty ? "." : stack.joined(separator: "/")
    }

    static func canonicalComparisonPath(_ raw: String) -> String {
        var norm = lexicalNormalizePath(raw)
        if norm.hasPrefix("/System/Volumes/Data/") {
            norm = String(norm.dropFirst("/System/Volumes/Data".count))
        }
        if norm == "/var" || norm.hasPrefix("/var/") {
            norm = "/private" + norm
        } else if norm == "/tmp" || norm.hasPrefix("/tmp/") {
            norm = "/private" + norm
        }
        return norm
    }

    static func isPath(_ candidate: String, insideRoot root: String) -> Bool {
        let c = canonicalComparisonPath(candidate)
        let r = canonicalComparisonPath(root)
        guard !c.isEmpty, !r.isEmpty, r != "/" else { return false }
        return c == r || c.hasPrefix(r + "/")
    }

    static func realUserHomePath() -> String {
        if let pw = getpwuid(getuid()), let dir = pw.pointee.pw_dir {
            let s = lexicalNormalizePath(String(cString: dir))
            if s.hasPrefix("/") && s != "/" {
                return s
            }
        }
        return lexicalNormalizePath(FileManager.default.homeDirectoryForCurrentUser.path)
    }

    #if LEGION_TEST_BUILD
    static func isolatedTestHomePath(environment: [String: String] = ProcessInfo.processInfo.environment) -> String {
        let realHome = realUserHomePath()
        if let raw = environment["LEGION_TEST_HOME"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           raw.hasPrefix("/") {
            let norm = lexicalNormalizePath(raw)
            // Test builds must never target real user home or real ~/Applications.
            if !norm.isEmpty && norm != "/" && canonicalComparisonPath(norm) != canonicalComparisonPath(realHome) {
                return norm
            }
        }
        return lexicalNormalizePath(realHome + "/Library/Application Support/org.legionopen.desktop.test/TestHome")
    }
    #endif

    static func targetApplicationsDirectoryURL(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        #if LEGION_TEST_BUILD
        let home = isolatedTestHomePath(environment: environment)
        return URL(fileURLWithPath: home + "/Applications", isDirectory: true)
        #else
        return URL(fileURLWithPath: realUserHomePath() + "/Applications", isDirectory: true)
        #endif
    }

    static func targetInstalledAppURL(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        targetApplicationsDirectoryURL(environment: environment).appendingPathComponent(appBundleName, isDirectory: true)
    }

    static func effectiveDataHomeURL(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        if let raw = environment["LEGION_HOME"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !raw.isEmpty {
            let expanded = (raw as NSString).expandingTildeInPath
            let path = expanded.hasPrefix("/")
                ? lexicalNormalizePath(expanded)
                : lexicalNormalizePath(FileManager.default.currentDirectoryPath + "/" + expanded)
            return URL(fileURLWithPath: path, isDirectory: true)
        }
        #if LEGION_TEST_BUILD
        let base = isolatedTestHomePath(environment: environment)
        return URL(fileURLWithPath: base + "/Library/Application Support/org.legionopen.desktop.test/LegionOpen", isDirectory: true)
        #else
        return URL(fileURLWithPath: realUserHomePath() + "/Library/Application Support/LegionOpen", isDirectory: true)
        #endif
    }
}

final class AppPreferences: @unchecked Sendable {
    static var shared: AppPreferences {
        #if LEGION_TEST_BUILD
        return AppPreferences(testHomePath: AppBuildIdentity.isolatedTestHomePath())
        #else
        return productionShared
        #endif
    }

    private static let productionShared = AppPreferences(userDefaults: .standard)

    private let backingDefaults: UserDefaults?
    private let fileURL: URL?
    private let lock = NSLock()

    init(userDefaults: UserDefaults) {
        self.backingDefaults = userDefaults
        self.fileURL = nil
    }

    init(testHomePath: String) {
        self.backingDefaults = nil
        let dir = URL(fileURLWithPath: testHomePath + "/Library/Preferences", isDirectory: true)
        self.fileURL = dir.appendingPathComponent("org.legionopen.desktop.test.json", isDirectory: false)
    }

    init(fileURL: URL) {
        self.backingDefaults = nil
        self.fileURL = fileURL
    }

    private func readDictLocked() -> [String: Any] {
        guard let fileURL,
              let data = try? Data(contentsOf: fileURL),
              let obj = (try? JSONSerialization.jsonObject(with: data, options: [])) as? [String: Any] else {
            return [:]
        }
        return obj
    }

    private func writeDictLocked(_ dict: [String: Any]) {
        guard let fileURL else { return }
        let dir = fileURL.deletingLastPathComponent()
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if let data = try? JSONSerialization.data(withJSONObject: dict, options: [.sortedKeys]) {
            try? data.write(to: fileURL, options: .atomic)
        }
    }

    func object(forKey key: String) -> Any? {
        if let backingDefaults {
            return backingDefaults.object(forKey: key)
        }
        lock.lock()
        defer { lock.unlock() }
        return readDictLocked()[key]
    }

    func string(forKey key: String) -> String? {
        if let backingDefaults {
            return backingDefaults.string(forKey: key)
        }
        return object(forKey: key) as? String
    }

    func set(_ value: Any?, forKey key: String) {
        if let backingDefaults {
            if let value {
                backingDefaults.set(value, forKey: key)
            } else {
                backingDefaults.removeObject(forKey: key)
            }
            return
        }
        lock.lock()
        defer { lock.unlock() }
        var dict = readDictLocked()
        if let value {
            dict[key] = value
        } else {
            dict.removeValue(forKey: key)
        }
        writeDictLocked(dict)
    }
}

enum DestinationInstallStatus: Equatable {
    case notInstalled
    case installedValid
    case conflict(String)
}

struct StartupGateDecision: Equatable {
    var requiresGuide: Bool
    var detectedPath: String
    var reasonSummary: String
    var targetAppURL: URL
    var applicationsDirURL: URL
    var initialDestinationStatus: DestinationInstallStatus
}

enum InstallLocationGate {
    static func currentProcessExecutablePath() -> String {
        var size: UInt32 = 0
        _ = _NSGetExecutablePath(nil, &size)
        if size > 0 {
            var buf = [CChar](repeating: 0, count: Int(size) + 1)
            if _NSGetExecutablePath(&buf, &size) == 0 {
                let path = String(cString: buf)
                if !path.isEmpty { return path }
            }
        }
        return CommandLine.arguments.first ?? ""
    }

    static func deriveEnclosingAppBundlePath(from executableOrBundlePath: String) -> String? {
        let norm = AppBuildIdentity.lexicalNormalizePath(executableOrBundlePath)
        guard !norm.isEmpty else { return nil }
        if norm.lowercased().hasSuffix(".app") {
            return norm
        }
        let parts = norm.split(separator: "/", omittingEmptySubsequences: true).map(String.init)
        let prefix = norm.hasPrefix("/") ? "/" : ""
        for idx in parts.indices.reversed() {
            if parts[idx].lowercased().hasSuffix(".app") {
                return prefix + parts[0...idx].joined(separator: "/")
            }
        }
        return nil
    }

    static func darwinRealpath(_ path: String) -> String? {
        guard !path.isEmpty else { return nil }
        guard let cPtr = Darwin.realpath(path, nil) else { return nil }
        defer { free(cPtr) }
        return String(cString: cPtr)
    }

    /// Reads top-level symlink target (e.g. ~/Downloads -> /Volumes/Data/Downloads) via readlink on the link entry itself, without opening the directory.
    private static func readTopLevelSymlinkTargetIfLink(_ path: String) -> String? {
        var st = stat()
        guard Darwin.lstat(path, &st) == 0, (st.st_mode & S_IFMT) == S_IFLNK else { return nil }
        var buf = [CChar](repeating: 0, count: Int(PATH_MAX) + 1)
        let len = Darwin.readlink(path, &buf, Int(PATH_MAX))
        guard len > 0 else { return nil }
        let raw = String(decoding: buf.prefix(len).map { UInt8(bitPattern: $0) }, as: UTF8.self)
        if raw.hasPrefix("/") {
            return AppBuildIdentity.lexicalNormalizePath(raw)
        }
        let parent = URL(fileURLWithPath: path).deletingLastPathComponent().path
        return AppBuildIdentity.lexicalNormalizePath(parent + "/" + raw)
    }

    static func protectedRoots(forHomes homes: [String]) -> [String] {
        var roots: [String] = []
        var seen = Set<String>()
        func add(_ raw: String) {
            let norm = AppBuildIdentity.lexicalNormalizePath(raw)
            guard !norm.isEmpty, norm != "/" else { return }
            let key = AppBuildIdentity.canonicalComparisonPath(norm)
            if seen.insert(key).inserted {
                roots.append(norm)
            }
            if let target = readTopLevelSymlinkTargetIfLink(norm) {
                let tKey = AppBuildIdentity.canonicalComparisonPath(target)
                if seen.insert(tKey).inserted {
                    roots.append(target)
                }
            }
        }
        for home in homes where !home.isEmpty && home != "/" {
            let h = AppBuildIdentity.lexicalNormalizePath(home)
            for sub in ["Desktop", "Downloads", "Documents"] {
                add(h + "/" + sub)
                add(h + "/Library/Mobile Documents/com~apple~CloudDocs/" + sub)
            }
        }
        return roots
    }

    static func hasAppTranslocationSegment(_ path: String) -> Bool {
        let norm = AppBuildIdentity.lexicalNormalizePath(path)
        return norm.split(separator: "/").contains { $0 == "AppTranslocation" }
    }

    static func classifySinglePath(_ path: String, protectedRoots roots: [String]) -> String? {
        guard !path.isEmpty else { return nil }
        if hasAppTranslocationSegment(path) {
            return "系统隔离转移目录（AppTranslocation）"
        }
        for root in roots {
            if AppBuildIdentity.isPath(path, insideRoot: root) {
                let base = URL(fileURLWithPath: root).lastPathComponent
                switch base {
                case "Desktop": return "桌面（Desktop）"
                case "Downloads": return "下载（Downloads）"
                case "Documents": return "文稿（Documents）"
                default: return "受保护文件夹（\(base)）"
                }
            }
        }
        return nil
    }

    private static func applicableHomes(
        forCandidatePaths candidates: [String],
        environment: [String: String]
    ) -> [String] {
        let realHome = AppBuildIdentity.realUserHomePath()
        #if LEGION_TEST_BUILD
        let testHome = AppBuildIdentity.isolatedTestHomePath(environment: environment)
        let allInsideTestHome = !candidates.isEmpty && candidates.allSatisfy {
            AppBuildIdentity.isPath($0, insideRoot: testHome)
        }
        if allInsideTestHome {
            return [testHome]
        }
        return [testHome, realHome]
        #else
        var homes = [realHome]
        let fmHome = AppBuildIdentity.lexicalNormalizePath(FileManager.default.homeDirectoryForCurrentUser.path)
        if AppBuildIdentity.canonicalComparisonPath(fmHome) != AppBuildIdentity.canonicalComparisonPath(realHome) {
            homes.append(fmHome)
        }
        return homes
        #endif
    }

    static func isProtectedOrTranslocatedPath(
        _ rawPath: String,
        environment: [String: String] = ProcessInfo.processInfo.environment
    ) -> Bool {
        evaluatePath(
            rawExecutablePath: rawPath,
            rawArgv0: nil,
            environment: environment,
            inspectDestination: false
        ).requiresGuide
    }

    /// Evaluates startup path BEFORE starting any background work, sidebar, instance check, or CoreIPC.
    /// Does NOT access bundle resources or run scripts inside protected directories.
    static func evaluatePath(
        rawExecutablePath: String,
        rawArgv0: String? = nil,
        environment: [String: String] = ProcessInfo.processInfo.environment,
        inspectDestination: Bool = true
    ) -> StartupGateDecision {
        var rawCandidates: [String] = []
        for item in [rawExecutablePath, rawArgv0 ?? ""] {
            let trimmed = item.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { continue }
            let absPath: String
            if trimmed.hasPrefix("/") {
                absPath = AppBuildIdentity.lexicalNormalizePath(trimmed)
            } else {
                absPath = AppBuildIdentity.lexicalNormalizePath(FileManager.default.currentDirectoryPath + "/" + trimmed)
            }
            if !rawCandidates.contains(absPath) {
                rawCandidates.append(absPath)
            }
            if let bundlePath = deriveEnclosingAppBundlePath(from: absPath),
               !rawCandidates.contains(bundlePath) {
                rawCandidates.append(bundlePath)
            }
        }

        let initialHomes = applicableHomes(forCandidatePaths: rawCandidates, environment: environment)
        let initialRoots = protectedRoots(forHomes: initialHomes)
        let appsDir = AppBuildIdentity.targetApplicationsDirectoryURL(environment: environment)
        let dstApp = AppBuildIdentity.targetInstalledAppURL(environment: environment)

        // Step 1: Lexical check first so running directly inside Desktop/Downloads/Documents never touches protected files at startup.
        for candidate in rawCandidates {
            if let hit = classifySinglePath(candidate, protectedRoots: initialRoots) {
                let displayPath = deriveEnclosingAppBundlePath(from: candidate) ?? candidate
                let dstStatus = inspectDestination
                    ? BundleInstaller.inspectDestinationStatus(
                        targetAppURL: dstApp,
                        applicationsDirURL: appsDir,
                        userHomePath: initialHomes.first ?? AppBuildIdentity.realUserHomePath(),
                        expectedBundleID: AppBuildIdentity.expectedBundleIdentifier
                    )
                    : .notInstalled
                return StartupGateDecision(
                    requiresGuide: true,
                    detectedPath: displayPath,
                    reasonSummary: hit,
                    targetAppURL: dstApp,
                    applicationsDirURL: appsDir,
                    initialDestinationStatus: dstStatus
                )
            }
        }

        // Step 2: Resolve symlinks (realpath) when lexical path is outside protected dirs, catching symlinks pointing INTO Desktop/Downloads/Documents/AppTranslocation.
        var resolvedCandidates: [String] = []
        for candidate in rawCandidates {
            if let rp = darwinRealpath(candidate) {
                let norm = AppBuildIdentity.lexicalNormalizePath(rp)
                if !resolvedCandidates.contains(norm) {
                    resolvedCandidates.append(norm)
                }
                if let bundlePath = deriveEnclosingAppBundlePath(from: norm),
                   !resolvedCandidates.contains(bundlePath) {
                    resolvedCandidates.append(bundlePath)
                }
            }
        }

        let resolvedHomes = applicableHomes(forCandidatePaths: resolvedCandidates.isEmpty ? rawCandidates : resolvedCandidates, environment: environment)
        let resolvedRoots = protectedRoots(forHomes: resolvedHomes)
        for resolved in resolvedCandidates {
            if let hit = classifySinglePath(resolved, protectedRoots: resolvedRoots) {
                let displayPath = deriveEnclosingAppBundlePath(from: resolved) ?? resolved
                let dstStatus = inspectDestination
                    ? BundleInstaller.inspectDestinationStatus(
                        targetAppURL: dstApp,
                        applicationsDirURL: appsDir,
                        userHomePath: resolvedHomes.first ?? AppBuildIdentity.realUserHomePath(),
                        expectedBundleID: AppBuildIdentity.expectedBundleIdentifier
                    )
                    : .notInstalled
                return StartupGateDecision(
                    requiresGuide: true,
                    detectedPath: displayPath,
                    reasonSummary: hit + "（经软链接解析）",
                    targetAppURL: dstApp,
                    applicationsDirURL: appsDir,
                    initialDestinationStatus: dstStatus
                )
            }
        }

        let fallbackPath = rawCandidates.first ?? ""
        return StartupGateDecision(
            requiresGuide: false,
            detectedPath: deriveEnclosingAppBundlePath(from: fallbackPath) ?? fallbackPath,
            reasonSummary: "",
            targetAppURL: dstApp,
            applicationsDirURL: appsDir,
            initialDestinationStatus: .notInstalled
        )
    }

    static func evaluateStartup(environment: [String: String] = ProcessInfo.processInfo.environment) -> StartupGateDecision {
        evaluatePath(
            rawExecutablePath: currentProcessExecutablePath(),
            rawArgv0: CommandLine.arguments.first,
            environment: environment,
            inspectDestination: true
        )
    }
}

enum BundleInstallError: LocalizedError, Equatable {
    case sourceNotAppBundle(String)
    case destinationConflict(String)
    case verificationFailed(String)
    case stagingFailed(String)
    case consistencyMismatch(String)
    case moveFailed(String)
    case openFailed(String)

    var errorDescription: String? {
        switch self {
        case .sourceNotAppBundle(let msg),
             .destinationConflict(let msg),
             .verificationFailed(let msg),
             .stagingFailed(let msg),
             .consistencyMismatch(let msg),
             .moveFailed(let msg),
             .openFailed(let msg):
            return msg
        }
    }
}

struct BundleFingerprint: Equatable {
    var bundleID: String
    var shortVersion: String
    var bundleVersion: String
    var executableName: String
    var signingID: String
    var teamID: String?
    var cdhash: Data
    var executableSHA256: String
    var treeManifestSHA256: String
}

enum BundleInstaller {
    #if LEGION_TEST_BUILD
    nonisolated(unsafe) static var testBeforeVerifyStagedHook: ((URL) throws -> Void)?
    nonisolated(unsafe) static var testAfterMoveBeforeVerifyHook: ((URL) throws -> Void)?
    #endif

    static func hasSymlinkBetween(ancestorPath: String, targetPath: String) -> Bool {
        let anc = AppBuildIdentity.lexicalNormalizePath(ancestorPath)
        let tgt = AppBuildIdentity.lexicalNormalizePath(targetPath)
        guard !anc.isEmpty, !tgt.isEmpty else { return true }
        var st = stat()
        if Darwin.lstat(anc, &st) == 0 && (st.st_mode & S_IFMT) == S_IFLNK {
            return true
        }
        guard tgt == anc || tgt.hasPrefix(anc + "/") else {
            return Darwin.lstat(tgt, &st) == 0 && (st.st_mode & S_IFMT) == S_IFLNK
        }
        if tgt == anc { return false }
        let suffix = tgt.dropFirst(anc.count + 1)
        var cur = anc
        for comp in suffix.split(separator: "/") {
            cur += "/" + comp
            var cst = stat()
            if Darwin.lstat(cur, &cst) == 0 && (cst.st_mode & S_IFMT) == S_IFLNK {
                return true
            }
        }
        return false
    }

    static func sha256Hex(of fileURL: URL) throws -> String {
        let data = try Data(contentsOf: fileURL, options: .mappedIfSafe)
        return SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    /// Walks bundle tree without following symlinks; rejects escaping symlinks and hashes structure + critical files.
    static func computeTreeManifestAndCheckSymlinks(at appURL: URL) throws -> String {
        let rootPath = AppBuildIdentity.lexicalNormalizePath(appURL.path)
        var rootStat = stat()
        guard Darwin.lstat(rootPath, &rootStat) == 0,
              (rootStat.st_mode & S_IFMT) == S_IFDIR else {
            throw BundleInstallError.verificationFailed("应用包目录不存在或不是普通文件夹。")
        }

        var entries: [String] = []
        func walk(dirPath: String, relPrefix: String) throws {
            guard let dp = Darwin.opendir(dirPath) else {
                throw BundleInstallError.verificationFailed("无法读取应用包目录内容（权限受限或已损坏）。")
            }
            defer { Darwin.closedir(dp) }
            var names: [String] = []
            while let ent = Darwin.readdir(dp) {
                let name = withUnsafePointer(to: ent.pointee.d_name) { ptr in
                    ptr.withMemoryRebound(to: CChar.self, capacity: Int(ent.pointee.d_namlen) + 1) {
                        String(cString: $0)
                    }
                }
                if name == "." || name == ".." || name == ".DS_Store" { continue }
                names.append(name)
            }
            names.sort()
            for name in names {
                let full = dirPath + "/" + name
                let rel = relPrefix.isEmpty ? name : (relPrefix + "/" + name)
                var st = stat()
                guard Darwin.lstat(full, &st) == 0 else {
                    throw BundleInstallError.verificationFailed("无法校验包内条目：\(rel)")
                }
                let ftype = st.st_mode & S_IFMT
                if ftype == S_IFLNK {
                    var buf = [CChar](repeating: 0, count: Int(PATH_MAX) + 1)
                    let len = Darwin.readlink(full, &buf, Int(PATH_MAX))
                    guard len > 0 else {
                        throw BundleInstallError.verificationFailed("包内软链接损坏：\(rel)")
                    }
                    let linkTarget = String(decoding: buf.prefix(len).map { UInt8(bitPattern: $0) }, as: UTF8.self)
                    let resolvedLex = linkTarget.hasPrefix("/")
                        ? AppBuildIdentity.lexicalNormalizePath(linkTarget)
                        : AppBuildIdentity.lexicalNormalizePath(dirPath + "/" + linkTarget)
                    guard AppBuildIdentity.isPath(resolvedLex, insideRoot: rootPath) else {
                        throw BundleInstallError.verificationFailed("包内包含越界软链接：\(rel)")
                    }
                    entries.append("L|\(rel)|\(linkTarget)")
                } else if ftype == S_IFDIR {
                    entries.append("D|\(rel)")
                    try walk(dirPath: full, relPrefix: rel)
                } else if ftype == S_IFREG {
                    let isExec = (st.st_mode & 0o111) != 0 ? "1" : "0"
                    var line = "F|\(rel)|\(st.st_size)|\(isExec)"
                    if rel == "Contents/Info.plist"
                        || rel == "Contents/Resources/legion-open"
                        || (rel.hasPrefix("Contents/Resources/core/") && (rel.hasSuffix(".py") || rel.hasSuffix(".json"))) {
                        let digest = try sha256Hex(of: URL(fileURLWithPath: full))
                        line += "|\(digest)"
                    }
                    entries.append(line)
                } else {
                    throw BundleInstallError.verificationFailed("包内包含异常特殊文件：\(rel)")
                }
            }
        }

        try walk(dirPath: rootPath, relPrefix: "")
        let joined = entries.joined(separator: "\n")
        return SHA256.hash(data: Data(joined.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    static func verifyBundle(
        at appURL: URL,
        expectedBundleID: String,
        expectedShortVersion: String = AppBuildIdentity.expectedShortVersion,
        expectedBundleVersion: String = AppBuildIdentity.expectedBundleVersion,
        requireVersionMatch: Bool = true
    ) throws -> BundleFingerprint {
        let path = AppBuildIdentity.lexicalNormalizePath(appURL.path)
        var st = stat()
        guard Darwin.lstat(path, &st) == 0 else {
            throw BundleInstallError.verificationFailed("未找到应用包：\(path)")
        }
        if (st.st_mode & S_IFMT) == S_IFLNK {
            throw BundleInstallError.destinationConflict("检测到软链接（\(path)），绝不覆盖或自动打开软链接。")
        }
        guard (st.st_mode & S_IFMT) == S_IFDIR, appURL.pathExtension.lowercased() == "app" else {
            throw BundleInstallError.destinationConflict("目标不是有效的应用包目录（\(path)）。")
        }

        let contentsPath = path + "/Contents"
        let plistPath = contentsPath + "/Info.plist"
        var cStat = stat()
        var pStat = stat()
        guard Darwin.lstat(contentsPath, &cStat) == 0, (cStat.st_mode & S_IFMT) == S_IFDIR,
              Darwin.lstat(plistPath, &pStat) == 0, (pStat.st_mode & S_IFMT) == S_IFREG else {
            throw BundleInstallError.verificationFailed("应用包结构不完整或 Info.plist 异常。")
        }

        guard let plistData = try? Data(contentsOf: URL(fileURLWithPath: plistPath)),
              let info = (try? PropertyListSerialization.propertyList(from: plistData, options: [], format: nil)) as? [String: Any] else {
            throw BundleInstallError.verificationFailed("无法解析应用包 Info.plist。")
        }

        let bundleID = (info["CFBundleIdentifier"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard bundleID == expectedBundleID else {
            let shown = bundleID.isEmpty ? "无标识" : bundleID
            throw BundleInstallError.destinationConflict("应用标识不匹配（检测到 \(shown)，预期 \(expectedBundleID)）。")
        }

        let pkgType = (info["CFBundlePackageType"] as? String) ?? "APPL"
        guard pkgType == "APPL" else {
            throw BundleInstallError.verificationFailed("应用包类型无效（\(pkgType)）。")
        }

        let shortVer = (info["CFBundleShortVersionString"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let buildVer = (info["CFBundleVersion"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if requireVersionMatch {
            guard shortVer == expectedShortVersion && buildVer == expectedBundleVersion else {
                let verDesc = shortVer.isEmpty ? "未知版本" : "\(shortVer) (\(buildVer))"
                throw BundleInstallError.destinationConflict(
                    "目标位置已存在同名旧包或不同版本（\(verDesc)），为防覆盖或误开，请先退出并将其移到别处。"
                )
            }
        }

        let exeName = (info["CFBundleExecutable"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !exeName.isEmpty, !exeName.contains("/"), exeName != ".", exeName != ".." else {
            throw BundleInstallError.verificationFailed("应用包主程序配置无效。")
        }

        let macosDir = contentsPath + "/MacOS"
        let exePath = macosDir + "/" + exeName
        var mStat = stat()
        var eStat = stat()
        guard Darwin.lstat(macosDir, &mStat) == 0, (mStat.st_mode & S_IFMT) == S_IFDIR,
              Darwin.lstat(exePath, &eStat) == 0, (eStat.st_mode & S_IFMT) == S_IFREG,
              FileManager.default.isExecutableFile(atPath: exePath) else {
            throw BundleInstallError.verificationFailed("应用包主程序缺失或不可执行。")
        }

        let treeManifest = try computeTreeManifestAndCheckSymlinks(at: URL(fileURLWithPath: path, isDirectory: true))
        let exeDigest = try sha256Hex(of: URL(fileURLWithPath: exePath))

        // Native Security.framework static code signature strict & deep validation (no external script / subprocess).
        var staticCode: SecStaticCode?
        let createStatus = SecStaticCodeCreateWithPath(URL(fileURLWithPath: path, isDirectory: true) as CFURL, SecCSFlags(), &staticCode)
        guard createStatus == errSecSuccess, let code = staticCode else {
            throw BundleInstallError.verificationFailed("无法读取应用代码签名（状态码 \(createStatus)）。")
        }

        let checkFlags = SecCSFlags(rawValue: UInt32(kSecCSCheckAllArchitectures | kSecCSCheckNestedCode | kSecCSStrictValidate))
        var secErr: Unmanaged<CFError>?
        let validStatus = SecStaticCodeCheckValidityWithErrors(code, checkFlags, nil, &secErr)
        if let secErr { secErr.release() }
        guard validStatus == errSecSuccess else {
            throw BundleInstallError.verificationFailed("应用签名校验未通过或文件已损坏（状态码 \(validStatus)）。")
        }

        var signInfoRef: CFDictionary?
        let infoStatus = SecCodeCopySigningInformation(code, SecCSFlags(rawValue: UInt32(kSecCSSigningInformation)), &signInfoRef)
        guard infoStatus == errSecSuccess, let signInfo = signInfoRef as? [String: Any] else {
            throw BundleInstallError.verificationFailed("无法读取签名元数据（状态码 \(infoStatus)）。")
        }

        let signingID = (signInfo[kSecCodeInfoIdentifier as String] as? String) ?? ""
        guard signingID == expectedBundleID else {
            throw BundleInstallError.verificationFailed("签名内嵌标识不匹配（检测到 \(signingID)）。")
        }

        let teamID = signInfo[kSecCodeInfoTeamIdentifier as String] as? String
        guard let cdhash = signInfo[kSecCodeInfoUnique as String] as? Data, !cdhash.isEmpty else {
            throw BundleInstallError.verificationFailed("签名缺少唯一摘要（CDHash）。")
        }

        return BundleFingerprint(
            bundleID: bundleID,
            shortVersion: shortVer,
            bundleVersion: buildVer,
            executableName: exeName,
            signingID: signingID,
            teamID: teamID,
            cdhash: cdhash,
            executableSHA256: exeDigest,
            treeManifestSHA256: treeManifest
        )
    }

    static func inspectDestinationStatus(
        targetAppURL: URL,
        applicationsDirURL: URL,
        userHomePath: String,
        expectedBundleID: String
    ) -> DestinationInstallStatus {
        let appsPath = AppBuildIdentity.lexicalNormalizePath(applicationsDirURL.path)
        if hasSymlinkBetween(ancestorPath: userHomePath, targetPath: appsPath) {
            return .conflict("个人 Applications 路径包含软链接（\(appsPath)），为防误写已阻止自动安装或打开。")
        }
        var appsStat = stat()
        if Darwin.lstat(appsPath, &appsStat) == 0 && (appsStat.st_mode & S_IFMT) != S_IFDIR {
            return .conflict("个人 Applications 路径不是文件夹（\(appsPath)），请先手动检查。")
        }

        let dstPath = AppBuildIdentity.lexicalNormalizePath(targetAppURL.path)
        var dstStat = stat()
        if Darwin.lstat(dstPath, &dstStat) != 0 {
            if errno == ENOENT {
                return .notInstalled
            }
            return .conflict("无法检查目标位置（\(dstPath)）：错误码 \(errno)。")
        }

        if (dstStat.st_mode & S_IFMT) == S_IFLNK {
            return .conflict("目标位置已存在软链接（\(dstPath)），绝不覆盖或自动打开。请先手动移走该软链接。")
        }
        if (dstStat.st_mode & S_IFMT) != S_IFDIR {
            return .conflict("目标位置已存在同名非应用文件（\(dstPath)），绝不覆盖。请先将其移到别处。")
        }

        do {
            _ = try verifyBundle(at: targetAppURL, expectedBundleID: expectedBundleID, requireVersionMatch: true)
            return .installedValid
        } catch {
            return .conflict(error.localizedDescription)
        }
    }

    private static func makeStagingWritableForCleanup(at rootURL: URL) {
        let fm = FileManager.default
        if let enumerator = fm.enumerator(at: rootURL, includingPropertiesForKeys: [.isDirectoryKey], options: []) {
            for case let url as URL in enumerator {
                var st = stat()
                if Darwin.lstat(url.path, &st) == 0 && (st.st_mode & S_IFMT) == S_IFDIR {
                    _ = Darwin.chmod(url.path, mode_t(st.st_mode | 0o700))
                }
            }
        }
        var rst = stat()
        if Darwin.lstat(rootURL.path, &rst) == 0 && (rst.st_mode & S_IFMT) == S_IFDIR {
            _ = Darwin.chmod(rootURL.path, mode_t(rst.st_mode | 0o700))
        }
    }

    private static func cleanupStagingDirectory(_ stagingURL: URL, inside applicationsDirURL: URL) {
        let stagePath = AppBuildIdentity.lexicalNormalizePath(stagingURL.path)
        let appsPath = AppBuildIdentity.lexicalNormalizePath(applicationsDirURL.path)
        guard stagePath.hasPrefix(appsPath + "/.legion-install-staging-") else { return }
        var st = stat()
        guard Darwin.lstat(stagePath, &st) == 0, (st.st_mode & S_IFMT) == S_IFDIR else { return }
        do {
            try FileManager.default.removeItem(atPath: stagePath)
        } catch {
            makeStagingWritableForCleanup(at: URL(fileURLWithPath: stagePath, isDirectory: true))
            try? FileManager.default.removeItem(atPath: stagePath)
        }
    }

    /// Validates source & destination, stages on same volume, verifies source == product, atomically moves with RENAME_EXCL, and recovers cleanly on any failure.
    static func installVerifiedBundle(
        from rawSourceBundleURL: URL,
        to applicationsDirURL: URL,
        userHomePath: String,
        expectedBundleID: String = AppBuildIdentity.expectedBundleIdentifier
    ) throws -> URL {
        let appsPath = AppBuildIdentity.lexicalNormalizePath(applicationsDirURL.path)
        let dstURL = applicationsDirURL.appendingPathComponent(AppBuildIdentity.appBundleName, isDirectory: true)
        let dstPath = AppBuildIdentity.lexicalNormalizePath(dstURL.path)

        guard !hasSymlinkBetween(ancestorPath: userHomePath, targetPath: appsPath) else {
            throw BundleInstallError.destinationConflict("目标 Applications 路径包含软链接（\(appsPath)），已拒绝安装。")
        }

        // Resolve source bundle path (in case user launched via a symlink on Desktop/Downloads).
        let rawResolved = InstallLocationGate.darwinRealpath(rawSourceBundleURL.path)
            ?? AppBuildIdentity.lexicalNormalizePath(rawSourceBundleURL.path)
        let resolvedSourcePath = InstallLocationGate.deriveEnclosingAppBundlePath(from: rawResolved) ?? rawResolved
        guard resolvedSourcePath.lowercased().hasSuffix(".app") else {
            throw BundleInstallError.sourceNotAppBundle("当前运行程序不是完整的应用包（.app），无法自动安装。")
        }
        guard AppBuildIdentity.canonicalComparisonPath(resolvedSourcePath) != AppBuildIdentity.canonicalComparisonPath(dstPath) else {
            throw BundleInstallError.destinationConflict("来源与目标位置相同，无需重复安装。")
        }

        // Reject immediately if anything (including a broken symlink) already exists at destination.
        var preDstStat = stat()
        if Darwin.lstat(dstPath, &preDstStat) == 0 {
            throw BundleInstallError.destinationConflict("目标位置已存在同名对象（\(dstPath)），绝不覆盖。请先移走原有对象。")
        }

        // Validate source bundle identity, strict deep code signature, and compute fingerprint.
        let sourceURL = URL(fileURLWithPath: resolvedSourcePath, isDirectory: true)
        let sourceFingerprint = try verifyBundle(at: sourceURL, expectedBundleID: expectedBundleID, requireVersionMatch: true)

        // Ensure ~/Applications exists as a real user-owned directory.
        var createdAppsDir = false
        var appsStat = stat()
        if Darwin.lstat(appsPath, &appsStat) != 0 {
            guard errno == ENOENT else {
                throw BundleInstallError.stagingFailed("无法访问个人 Applications 目录（错误码 \(errno)）。")
            }
            try FileManager.default.createDirectory(
                at: URL(fileURLWithPath: appsPath, isDirectory: true),
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o755]
            )
            createdAppsDir = true
        }
        guard Darwin.lstat(appsPath, &appsStat) == 0,
              (appsStat.st_mode & S_IFMT) == S_IFDIR,
              appsStat.st_uid == getuid() else {
            throw BundleInstallError.stagingFailed("个人 Applications 目录不是当前用户拥有的普通文件夹。")
        }

        let stagingName = ".legion-install-staging-\(UUID().uuidString)"
        let stagingURL = URL(fileURLWithPath: appsPath + "/" + stagingName, isDirectory: true)
        guard Darwin.mkdir(stagingURL.path, 0o700) == 0 else {
            if createdAppsDir { _ = Darwin.rmdir(appsPath) }
            throw BundleInstallError.stagingFailed("无法创建安全暂存目录（错误码 \(errno)）。")
        }

        var movedToDestination = false
        var stagedInode: ino_t = 0
        var stagedDev: dev_t = 0

        do {
            var stageDirStat = stat()
            guard Darwin.lstat(stagingURL.path, &stageDirStat) == 0,
                  (stageDirStat.st_mode & S_IFMT) == S_IFDIR,
                  stageDirStat.st_uid == getuid() else {
                throw BundleInstallError.stagingFailed("安全暂存目录状态异常。")
            }
            guard stageDirStat.st_dev == appsStat.st_dev else {
                throw BundleInstallError.stagingFailed("暂存目录与目标 Applications 不在同一磁盘卷，已取消移动。")
            }

            let stagedAppURL = stagingURL.appendingPathComponent(AppBuildIdentity.appBundleName, isDirectory: true)
            try FileManager.default.copyItem(at: sourceURL, to: stagedAppURL)
            makeStagingWritableForCleanup(at: stagedAppURL)

            #if LEGION_TEST_BUILD
            if let hook = testBeforeVerifyStagedHook {
                try hook(stagedAppURL)
            }
            #endif

            let stagedFingerprint = try verifyBundle(at: stagedAppURL, expectedBundleID: expectedBundleID, requireVersionMatch: true)
            guard stagedFingerprint == sourceFingerprint else {
                throw BundleInstallError.consistencyMismatch("暂存产物与来源应用不一致（签名摘要或文件清单不匹配），已中止安装。")
            }

            var stagedAppStat = stat()
            guard Darwin.lstat(stagedAppURL.path, &stagedAppStat) == 0,
                  (stagedAppStat.st_mode & S_IFMT) == S_IFDIR,
                  stagedAppStat.st_dev == appsStat.st_dev else {
                throw BundleInstallError.stagingFailed("暂存应用包校验异常或跨卷。")
            }
            stagedInode = stagedAppStat.st_ino
            stagedDev = stagedAppStat.st_dev

            // Kernel-enforced same-volume non-overwriting atomic move.
            if renamex_np(stagedAppURL.path, dstPath, UInt32(RENAME_EXCL)) != 0 {
                let errCode = errno
                if errCode == EEXIST {
                    throw BundleInstallError.destinationConflict("目标位置已存在同名对象，已阻止覆盖。")
                }
                if errCode == EXDEV {
                    throw BundleInstallError.moveFailed("暂存与目标不在同一磁盘卷（EXDEV），已阻止移动。")
                }
                throw BundleInstallError.moveFailed("原子移动失败（错误码 \(errCode)）。")
            }
            movedToDestination = true

            #if LEGION_TEST_BUILD
            if let hook = testAfterMoveBeforeVerifyHook {
                try hook(dstURL)
            }
            #endif

            var finalStat = stat()
            guard Darwin.lstat(dstPath, &finalStat) == 0,
                  (finalStat.st_mode & S_IFMT) == S_IFDIR,
                  finalStat.st_ino == stagedInode,
                  finalStat.st_dev == stagedDev else {
                throw BundleInstallError.consistencyMismatch("安装后目标对象标识变化，校验未通过。")
            }

            let finalFingerprint = try verifyBundle(at: dstURL, expectedBundleID: expectedBundleID, requireVersionMatch: true)
            guard finalFingerprint == sourceFingerprint else {
                throw BundleInstallError.consistencyMismatch("安装后产物与来源不一致，已回滚清理。")
            }

            _ = Darwin.rmdir(stagingURL.path)
            cleanupStagingDirectory(stagingURL, inside: applicationsDirURL)
            return dstURL
        } catch {
            // Failure recovery: never touch pre-existing files; only roll back our own newly-moved inode if post-move verification failed.
            if movedToDestination && stagedInode != 0 {
                var curStat = stat()
                if Darwin.lstat(dstPath, &curStat) == 0,
                   (curStat.st_mode & S_IFMT) == S_IFDIR,
                   curStat.st_ino == stagedInode,
                   curStat.st_dev == stagedDev {
                    let rollbackPath = stagingURL.appendingPathComponent("rollback.app").path
                    _ = renamex_np(dstPath, rollbackPath, UInt32(RENAME_EXCL))
                }
            }
            cleanupStagingDirectory(stagingURL, inside: applicationsDirURL)
            if createdAppsDir {
                _ = Darwin.rmdir(appsPath)
            }
            throw error
        }
    }

    static func verifyInstalledBeforeOpen(
        targetAppURL: URL,
        applicationsDirURL: URL,
        userHomePath: String,
        expectedBundleID: String = AppBuildIdentity.expectedBundleIdentifier
    ) throws -> URL {
        let status = inspectDestinationStatus(
            targetAppURL: targetAppURL,
            applicationsDirURL: applicationsDirURL,
            userHomePath: userHomePath,
            expectedBundleID: expectedBundleID
        )
        switch status {
        case .installedValid:
            return targetAppURL
        case .notInstalled:
            throw BundleInstallError.openFailed("未找到已安装版本，请先安装。")
        case .conflict(let reason):
            throw BundleInstallError.destinationConflict(reason)
        }
    }
}

// MARK: - Persistent Query-Scoped Permission Denial Registry

struct QueryPermissionBlockRecord: Codable, Equatable {
    var blocked: Bool
    var reason: String
    var blockedAt: TimeInterval
    var lastUpdatedAt: TimeInterval?
}

final class QueryPermissionBlockStore {
    private let prefs: AppPreferences
    private let blocksKey = "ipc.queryBlocks.v1"
    private let updatedKey = "ipc.queryUpdated.v1"

    init(prefs: AppPreferences = .shared) {
        self.prefs = prefs
    }

    private func loadBlocksMap() -> [String: QueryPermissionBlockRecord] {
        guard let jsonText = prefs.string(forKey: blocksKey),
              let data = jsonText.data(using: .utf8),
              let decoded = try? JSONDecoder().decode([String: QueryPermissionBlockRecord].self, from: data) else {
            return [:]
        }
        return decoded
    }

    private func saveBlocksMap(_ map: [String: QueryPermissionBlockRecord]) {
        if map.isEmpty {
            prefs.set(nil, forKey: blocksKey)
            return
        }
        if let data = try? JSONEncoder().encode(map),
           let text = String(data: data, encoding: .utf8) {
            prefs.set(text, forKey: blocksKey)
        }
    }

    private func loadUpdatedMap() -> [String: TimeInterval] {
        guard let jsonText = prefs.string(forKey: updatedKey),
              let data = jsonText.data(using: .utf8),
              let decoded = try? JSONDecoder().decode([String: TimeInterval].self, from: data) else {
            return [:]
        }
        return decoded
    }

    private func saveUpdatedMap(_ map: [String: TimeInterval]) {
        if let data = try? JSONEncoder().encode(map),
           let text = String(data: data, encoding: .utf8) {
            prefs.set(text, forKey: updatedKey)
        }
    }

    func lastUpdatedAt(for query: String) -> TimeInterval? {
        if let ts = loadUpdatedMap()[query], ts > 0 { return ts }
        return loadBlocksMap()[query]?.lastUpdatedAt
    }

    func blockRecord(for query: String) -> QueryPermissionBlockRecord? {
        guard let rec = loadBlocksMap()[query], rec.blocked else { return nil }
        return rec
    }

    func isBlocked(_ query: String) -> Bool {
        blockRecord(for: query) != nil
    }

    func recordSuccess(for query: String, at timestamp: TimeInterval = Date().timeIntervalSince1970) {
        var updated = loadUpdatedMap()
        updated[query] = timestamp
        saveUpdatedMap(updated)

        var blocks = loadBlocksMap()
        if blocks.removeValue(forKey: query) != nil {
            saveBlocksMap(blocks)
        }
    }

    @discardableResult
    func recordPermissionDenied(
        for query: String,
        reason: String,
        at timestamp: TimeInterval = Date().timeIntervalSince1970
    ) -> QueryPermissionBlockRecord {
        let prevUpdated = lastUpdatedAt(for: query)
        let cleanReason = reason.trimmingCharacters(in: .whitespacesAndNewlines)
        let rec = QueryPermissionBlockRecord(
            blocked: true,
            reason: cleanReason.isEmpty ? "访问权限被拒绝" : cleanReason,
            blockedAt: timestamp,
            lastUpdatedAt: prevUpdated
        )
        var blocks = loadBlocksMap()
        blocks[query] = rec
        saveBlocksMap(blocks)
        return rec
    }

    static func formatBlockedDisplay(reason: String, lastUpdatedAt: TimeInterval?) -> String {
        let clean = reason.trimmingCharacters(in: .whitespacesAndNewlines)
        let base = clean.isEmpty ? "权限被拒绝" : clean
        let timePart: String
        if let ts = lastUpdatedAt, ts > 0 {
            timePart = "上次更新：\(Theme.formatTimestamp(ts))"
        } else {
            timePart = "上次更新：暂无记录"
        }
        return "\(base)（已暂停自动刷新 · \(timePart)）"
    }
}

// MARK: - Core Subprocess IPC

enum LegionCoreError: LocalizedError {
    case binaryNotFound(String)
    case invalidRequest
    case launchFailed(String)
    case malformedResponse(String)
    case coreRejected(String)
    case permissionDenied(String)

    var isPermissionDenied: Bool {
        if case .permissionDenied = self { return true }
        return false
    }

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
        case .permissionDenied(let err):
            return err.isEmpty ? "访问权限被拒绝。" : err
        }
    }

    static func isPermissionDeniedError(_ error: Error) -> Bool {
        if let coreErr = error as? LegionCoreError, coreErr.isPermissionDenied {
            return true
        }
        let nsErr = error as NSError
        if isPermissionNSError(nsErr) {
            return true
        }
        return isPermissionDeniedMessage(error.localizedDescription)
    }

    static func isPermissionNSError(_ nsErr: NSError) -> Bool {
        if nsErr.domain == NSPOSIXErrorDomain && (nsErr.code == Int(EACCES) || nsErr.code == Int(EPERM)) {
            return true
        }
        if nsErr.domain == NSCocoaErrorDomain && (nsErr.code == NSFileReadNoPermissionError || nsErr.code == NSFileWriteNoPermissionError) {
            return true
        }
        if let under = nsErr.userInfo[NSUnderlyingErrorKey] as? NSError, isPermissionNSError(under) {
            return true
        }
        return isPermissionDeniedMessage(nsErr.localizedDescription)
    }

    static func isPermissionDeniedMessage(_ raw: String) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return false }
        if trimmed.contains("重定向") || trimmed.contains("日常管理权限选项无效") || trimmed.contains("没有授权，本单未发送") {
            return false
        }
        let lower = trimmed.lowercased()
        let asciiTokens = [
            "operation not permitted",
            "permission denied",
            "permissionerror",
            "eacces",
            "eperm",
            "errsecauthfailed",
            "user interaction is not allowed",
        ]
        if asciiTokens.contains(where: { lower.contains($0) }) {
            return true
        }
        let cnTokens = [
            "系统凭据库拒绝",
            "权限被拒",
            "权限拒绝",
            "拒绝访问",
            "访问被拒",
            "没有访问权限",
            "无访问权限",
            "无权限",
            "权限受限",
            "文件权限",
        ]
        return cnTokens.contains(where: { trimmed.contains($0) })
    }
}

enum CoreIPC {
    // A manual confirmation from an earlier launch is never transferable.
    private static let panelSession = UUID().uuidString
    #if LEGION_TEST_BUILD
    nonisolated(unsafe) static var testTransport: (([String: Any], URL) async throws -> Data)?
    #endif

    static func safeWorkingDirectoryURL(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        let fm = FileManager.default
        let dataHome = AppBuildIdentity.effectiveDataHomeURL(environment: environment)
        if !InstallLocationGate.isProtectedOrTranslocatedPath(dataHome.path, environment: environment) {
            var st = stat()
            if Darwin.lstat(dataHome.path, &st) != 0 && errno == ENOENT {
                try? fm.createDirectory(at: dataHome, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            }
            if Darwin.lstat(dataHome.path, &st) == 0,
               (st.st_mode & S_IFMT) == S_IFDIR,
               fm.isExecutableFile(atPath: dataHome.path) {
                return dataHome
            }
        }

        let tmpDir = fm.temporaryDirectory
        if !InstallLocationGate.isProtectedOrTranslocatedPath(tmpDir.path, environment: environment) {
            var tst = stat()
            if Darwin.lstat(tmpDir.path, &tst) == 0,
               ((tst.st_mode & S_IFMT) == S_IFDIR || (tst.st_mode & S_IFMT) == S_IFLNK),
               fm.isExecutableFile(atPath: tmpDir.path) {
                return tmpDir
            }
        }
        return URL(fileURLWithPath: "/", isDirectory: true)
    }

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
            var st = stat()
            if Darwin.lstat(candidate, &st) == 0 {
                throw LegionCoreError.permissionDenied("核心程序缺少执行或读取权限：\(candidate)")
            }
            throw LegionCoreError.binaryNotFound("环境变量 LEGION_BIN 路径不可执行或不存在")
        }

        if let bundled = Bundle.main.url(forResource: "legion-open", withExtension: nil)?.path {
            if fm.isExecutableFile(atPath: bundled) {
                return bundled
            }
            var st = stat()
            if Darwin.lstat(bundled, &st) == 0 {
                throw LegionCoreError.permissionDenied("核心程序缺少执行或读取权限：\(bundled)")
            }
        }

        let execURL = Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments.first ?? "")
        let execDir = execURL.deletingLastPathComponent()


        let fallbacks = [
            execDir.appendingPathComponent("../Resources/legion-open").standardized.path,
            execDir.appendingPathComponent("Resources/legion-open").standardized.path,
        ]

        for path in fallbacks {
            if fm.isExecutableFile(atPath: path) {
                return path
            }
            var st = stat()
            if Darwin.lstat(path, &st) == 0 {
                throw LegionCoreError.permissionDenied("核心程序缺少执行或读取权限：\(path)")
            }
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

        let envSnapshot = ProcessInfo.processInfo.environment
        let safeCwd = safeWorkingDirectoryURL(environment: envSnapshot)

        #if LEGION_TEST_BUILD
        if let transport = testTransport {
            return try await transport(body, safeCwd)
        }
        #endif

        let binPath = try resolveBinaryPath()

        return try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let proc = Process()
                proc.executableURL = URL(fileURLWithPath: binPath)
                proc.arguments = [] // Never pass user prompts or keys in CLI arguments
                proc.currentDirectoryURL = safeCwd
                var childEnv = envSnapshot
                childEnv["LEGION_PANEL_SESSION"] = panelSession
                childEnv["LEGION_HOME"] = AppBuildIdentity.effectiveDataHomeURL(environment: envSnapshot).path
                proc.environment = childEnv

                let stdinPipe = Pipe()
                let stdoutPipe = Pipe()
                let stderrPipe = Pipe()
                proc.standardInput = stdinPipe
                proc.standardOutput = stdoutPipe
                proc.standardError = stderrPipe

                do {
                    try proc.run()
                } catch {
                    if LegionCoreError.isPermissionDeniedError(error) {
                        continuation.resume(throwing: LegionCoreError.permissionDenied("无法启动核心程序（权限被拒绝）：\(error.localizedDescription)"))
                    } else {
                        continuation.resume(throwing: LegionCoreError.launchFailed(error.localizedDescription))
                    }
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
                    if LegionCoreError.isPermissionDeniedMessage(errText) {
                        continuation.resume(throwing: LegionCoreError.permissionDenied(summary))
                    } else {
                        continuation.resume(throwing: LegionCoreError.malformedResponse(summary))
                    }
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
                    let flaggedDenied = (root["permissionDenied"] as? Bool == true) || (root["refreshBlocked"] as? Bool == true)
                    if flaggedDenied || LegionCoreError.isPermissionDeniedMessage(errMsg) {
                        continuation.resume(throwing: LegionCoreError.permissionDenied(errMsg))
                    } else {
                        continuation.resume(throwing: LegionCoreError.coreRejected(errMsg))
                    }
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
    static func rgb(_ r: Int, _ g: Int, _ b: Int, _ a: Double = 1.0) -> Color {
        Color(.sRGB, red: Double(r) / 255.0, green: Double(g) / 255.0, blue: Double(b) / 255.0, opacity: a)
    }

    // V8 Warm Cream & Espresso Palette
    static let pageBg = rgb(0xF6, 0xF0, 0xE3)          // #F6F0E3 warm cream canvas
    static let barBg = rgb(0xFF, 0xFD, 0xF6)           // #FFFDF6 top bar
    static let cardBg = rgb(0xFF, 0xFD, 0xF7)          // #FFFDF7 paper card
    static let inputBg = rgb(0xFF, 0xFC, 0xF5)         // #FFFCF5 input & select surface
    static let headBg = rgb(0xF1, 0xEB, 0xDE)          // #F1EBDE subtle warm shade
    static let border = rgb(0xCD, 0xBB, 0x9F)          // #CDBB9F card border
    static let line = rgb(0xE1, 0xD7, 0xC6)            // #E1D7C6 solid divider
    static let dashedLine = rgb(0xDA, 0xCB, 0xB5)      // #DACBB5 dashed divider
    static let trackBg = rgb(0xE6, 0xDD, 0xD0)         // #E6DDD0 switch / badge track

    static let textMain = rgb(0x30, 0x2A, 0x22)        // #302A22 deep espresso ink
    static let textSub = rgb(0x67, 0x5E, 0x51)         // #675E51 muted warm brown
    static let espresso = rgb(0x35, 0x29, 0x1F)        // #35291F primary dark pill button
    static let pillBorder = rgb(0x49, 0x3A, 0x29)      // #493A29 crisp secondary pill rim

    // Warm chestnut accent (aliased as `blue` for legacy references)
    static let accent = rgb(0x75, 0x43, 0x29)          // #754329 chestnut brown
    static let blue = rgb(0x75, 0x43, 0x29)
    static let blueSoft = rgb(0xF9, 0xEA, 0xD2)        // #F9EAD2 warm amber soft tint

    // Navigation & Hero Surfaces
    static let tabGold = rgb(0xFF, 0xDC, 0x8A)         // #FFDC8A active tab pill
    static let tabGoldInk = rgb(0x38, 0x29, 0x16)      // #382916 active tab text
    static let tabHover = rgb(0xF1, 0xE9, 0xDA)        // #F1E9DA tab hover
    static let heroGoldBg = rgb(0xFF, 0xE3, 0xA2)      // #FFE3A2 hero & auto-setup card
    static let heroGoldCircle = rgb(0xFF, 0xED, 0xC3)  // #FFEDC3 hero decorative circle
    static let heroGoldBorder = rgb(0xB5, 0x8F, 0x48)  // #B58F48 hero border
    static let heroPausedBg = rgb(0xED, 0xE3, 0xCB)    // #EDE3CB paused hero card
    static let customSageBg = rgb(0xDE, 0xEB, 0xDF)    // #DEEBDF manual-setup sage card
    static let customSageBorder = rgb(0x91, 0xA6, 0x8F)// #91A68F manual-setup border
    static let basisBg = rgb(0xED, 0xF3, 0xE8)         // #EDF3E8 recommendation basis bar
    static let basisFg = rgb(0x2F, 0x5D, 0x41)         // #2F5D41 basis green ink

    // Semantic Accents
    static let green = rgb(0x28, 0x60, 0x52)           // #286052 sage/forest green
    static let greenSoft = rgb(0xE3, 0xF0, 0xE6)       // #E3F0E6 soft sage fill
    static let purple = rgb(0x73, 0x50, 0x8B)          // #73508B reviewer purple
    static let purpleSoft = rgb(0xEF, 0xE6, 0xF5)      // #EFE6F5 soft lavender fill

    static let warnText = rgb(0x96, 0x48, 0x1F)        // #96481F amber-brown warning
    static let warnBg = rgb(0xFB, 0xEF, 0xD9)          // #FBEFD9 warm note background
    static let warnBorder = rgb(0xDF, 0xC0, 0x94)      // #DFC094 warm note border

    static let errText = rgb(0x99, 0x3B, 0x1F)         // #993B1F terracotta error ink
    static let errBg = rgb(0xFD, 0xE8, 0xDF)           // #FDE8DF soft error surface
    static let errBorder = rgb(0xE5, 0xB2, 0xA3)       // #E5B2A3 error border

    // Job Phase / Status Tag Tokens
    static let statusReturnedFg = rgb(0x30, 0x5B, 0x76)
    static let statusReturnedBg = rgb(0xE3, 0xED, 0xF1)
    static let statusBusyFg = rgb(0x74, 0x55, 0x16)
    static let statusBusyBg = rgb(0xFF, 0xF1, 0xC5)
    static let statusOkFg = rgb(0x24, 0x60, 0x44)
    static let statusOkBg = rgb(0xDF, 0xEE, 0xE1)
    static let statusIssueFg = rgb(0x99, 0x41, 0x18)
    static let statusIssueBg = rgb(0xFE, 0xE4, 0xCB)

    // Paper Select (V19 Solid Cream Dropdown)
    static let selectBg = rgb(0xFF, 0xFC, 0xF5)        // #FFFCF5
    static let selectBorder = rgb(0xC9, 0xB1, 0x8F)    // #C9B18F
    static let selectHoverBg = rgb(0xFF, 0xF6, 0xDF)   // #FFF6DF
    static let selectActiveBorder = rgb(0xAC, 0x79, 0x33) // #AC7933
    static let selectFocusRing = rgb(0xF9, 0xE3, 0xB4) // #F9E3B4
    static let selectDisabledBg = rgb(0xF4, 0xEF, 0xE5)// #F4EFE5
    static let selectChevron = rgb(0x75, 0x58, 0x34)   // #755834
    static let menuPaperBg = rgb(0xFF, 0xFD, 0xF7)     // #FFFDF7 100% opaque cream
    static let menuPaperBorder = rgb(0xBC, 0x9C, 0x6F) // #BC9C6F fine brown border
    static let menuHoverRow = rgb(0xF7, 0xEF, 0xDF)    // #F7EFDF hover/focus row
    static let menuSelectedRow = rgb(0xFF, 0xE2, 0xA0) // #FFE2A0 warm yellow selected
    static let menuSelectedInk = rgb(0x43, 0x2F, 0x14) // #432F14
    static let menuCheckInk = rgb(0x69, 0x47, 0x22)    // #694722 checkmark

    // Floating Compact Sidebar Tokens
    static let railGradTop = rgb(0x49, 0x39, 0x2D)     // #49392D
    static let railGradBottom = rgb(0x30, 0x26, 0x21)  // #302621
    static let railInk = rgb(0xFF, 0xF5, 0xE3)         // #FFF5E3
    static let railGold = rgb(0xFF, 0xDA, 0x82)        // #FFDA82
    static let railPanelMilk = rgb(0xFF, 0xFA, 0xF0)   // #FFFAF0
    static let railPanelBorder = rgb(0xBC, 0xA0, 0x7A) // #BCA07A
    static let railFootBg = rgb(0xF5, 0xED, 0xDD)      // #F5EDDD

    static func rolePalette(_ index: Int) -> (coin: Color, rim: Color, badgeBg: Color, badgeFg: Color, deepInk: Color, symbol: String) {
        switch index {
        case 0:
            return (rgb(0xFF, 0xDB, 0x8E), rgb(0xD1, 0xA3, 0x54), rgb(0xF9, 0xE9, 0xCE), rgb(0x87, 0x46, 0x26), rgb(0x55, 0x39, 0x22), "crown.fill")
        case 1:
            return (rgb(0xCE, 0xE7, 0xD5), rgb(0x80, 0xA8, 0x91), rgb(0xE1, 0xEE, 0xE5), rgb(0x28, 0x5E, 0x49), rgb(0x1E, 0x4A, 0x3A), "bolt.fill")
        default:
            return (rgb(0xE5, 0xD7, 0xF3), rgb(0xAC, 0x8D, 0xC2), rgb(0xEF, 0xE6, 0xF5), rgb(0x73, 0x50, 0x8B), rgb(0x4A, 0x30, 0x61), "checkmark.shield.fill")
        }
    }

    static func phaseColors(_ phase: String) -> (fg: Color, bg: Color) {
        if phase == "已验收" || phase == "已核查" {
            return (statusOkFg, statusOkBg)
        }
        if ["待验收", "已交回", "待合并"].contains(phase) {
            return (statusReturnedFg, statusReturnedBg)
        }
        if ["已请求", "已接单", "执行中", "运行中", "取消中", "进行中", "待派发"].contains(phase) {
            return (statusBusyFg, statusBusyBg)
        }
        return (statusIssueFg, statusIssueBg)
    }

    static func familyAvatar(family: String, name: String) -> (bg: Color, fg: Color, label: String) {
        let key = (family + " " + name).lowercased()
        if key.contains("claude") || key.contains("anthropic") {
            return (rgb(0xF9, 0xE8, 0xDA), rgb(0x8C, 0x43, 0x1E), "C")
        }
        if key.contains("gpt") || key.contains("openai") || key.contains("codex") || key.contains("o1") || key.contains("o3") {
            return (rgb(0xDF, 0xF0, 0xE5), rgb(0x22, 0x5E, 0x47), "G")
        }
        if key.contains("gemini") || key.contains("google") {
            return (rgb(0xFF, 0xEC, 0xBF), rgb(0x7A, 0x4E, 0x14), "Gm")
        }
        if key.contains("deepseek") {
            return (rgb(0xE7, 0xEC, 0xF7), rgb(0x2F, 0x46, 0x7A), "D")
        }
        if key.contains("kimi") || key.contains("moonshot") {
            return (rgb(0xE4, 0xF1, 0xEE), rgb(0x25, 0x5D, 0x57), "K")
        }
        if key.contains("glm") || key.contains("zhipu") || key.contains("智谱") {
            return (rgb(0xED, 0xE4, 0xF5), rgb(0x5E, 0x3D, 0x7E), "Z")
        }
        if key.contains("qwen") || key.contains("千问") || key.contains("tongyi") {
            return (rgb(0xF0, 0xE6, 0xF7), rgb(0x63, 0x3B, 0x85), "Q")
        }
        if key.contains("ollama") || key.contains("local") || key.contains("本地") {
            return (rgb(0xF7, 0xEB, 0xD2), rgb(0x6E, 0x47, 0x16), "L")
        }
        let seed = name.trimmingCharacters(in: .whitespaces)
        let short = seed.isEmpty ? "AI" : String(seed.prefix(1)).uppercased()
        return (rgb(0xF1, 0xE8, 0xD8), rgb(0x5B, 0x44, 0x2A), short)
    }

    static func parsePercent(_ quota: String) -> Double? {
        let values = quota.split(separator: "%", omittingEmptySubsequences: false).dropLast().compactMap { part -> Double? in
            let digits = part.reversed().prefix { $0.isNumber || $0 == "." }
            return Double(String(digits.reversed()))
        }
        guard let value = values.min(), (0...100).contains(value) else { return nil }
        return value / 100
    }

    static func kindDisplay(_ kind: String) -> String {
        switch kind {
        case "work": return "执行任务"
        case "review": return "普通审稿"
        case "critic": return "独立挑刺"
        case "blind": return "双盲对照"
        default: return kind.isEmpty ? "任务" : kind
        }
    }

    static func tierDisplay(_ tier: String) -> String {
        switch tier {
        case "light": return "轻活"
        case "heavy": return "重活"
        case "normal", "": return "常规"
        default: return tier
        }
    }

    static func formatTimestamp(_ ts: TimeInterval?) -> String {
        guard let ts, ts > 0 else { return "" }
        let date = Date(timeIntervalSince1970: ts)
        let fmt = DateFormatter()
        if Calendar.current.isDateInToday(date) {
            fmt.dateFormat = "HH:mm:ss"
        } else {
            fmt.dateFormat = "MM-dd HH:mm"
        }
        return fmt.string(from: date)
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
        case disableMember
        case removeRole(String)
    }

    let id = UUID()
    let member: MemberItem
    let action: ActionKind
    var occupiedRoles: [String] = []
    var inDraftOrPlan: Bool = false
    var runningJobCount: Int = 0

    var isRemoveAction: Bool {
        if case .remove = action { return true }
        return false
    }

    var title: String {
        switch action {
        case .remove:
            return "移除成员「\(member.name)」？"
        case .disableMember:
            return "停用成员「\(member.name)」？"
        case .removeRole(let role):
            let rTitle = role == "lead" ? "主导" : (role == "work" ? "执行" : "评审")
            return "取消「\(member.name)」的\(rTitle)资格？"
        }
    }

    var message: String {
        var parts: [String] = []
        if runningJobCount > 0 {
            parts.append("该成员当前有 \(runningJobCount) 项进行中的工单。")
        }
        if !occupiedRoles.isEmpty {
            parts.append("该成员正担任「\(occupiedRoles.joined(separator: "、"))」岗位，变更后需重新核对或调整分工。")
            if occupiedRoles.contains("主导") {
                parts.append("当前全局主导将退出，重选主导前将暂停新派单。")
            }
        }
        if inDraftOrPlan {
            parts.append("当前分工草稿或待确认方案中引用了该成员。")
        }
        if isRemoveAction {
            parts.append("只从工坊名单移除，保留本机原软件与账号。")
        }
        parts.append("已发出的工单会继续收尾。")
        return parts.joined(separator: "")
    }

    var confirmLabel: String {
        switch action {
        case .remove: return "确认移除"
        case .disableMember: return "确认停用"
        case .removeRole: return "确认取消资格"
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
    @Published var quotaRefreshError: String?
    @Published var isStateQueryBlocked = false
    @Published var isSettingsQueryBlocked = false
    @Published var isRefreshQueryBlocked = false
    @Published var stateLastUpdatedAt: TimeInterval?
    @Published var settingsLastUpdatedAt: TimeInterval?
    @Published var refreshLastUpdatedAt: TimeInterval?
    @Published var retryingSourceIds: Set<String> = []
    @Published var isRetryingAllQuota = false

    // Floating sidebar UI state (persisted in UserDefaults)
    @Published var isFloatingCollapsed = true
    @Published var railEdge: SidebarEdge = .right
    @Published var railRatio: CGFloat = 0.5
    @Published var railCompact: Bool = true
    @Published var railDimWhenIdle: Bool = false
    @Published var railReduceMotion: Bool = false
    @Published var railPanelMode: SidebarPanelMode? = nil
    @Published var railPanelPinned: Bool = false
    @Published var railIsHovered: Bool = false
    @Published var railDetailIsHovered: Bool = false

    // Manager dialogs & sheets
    @Published var showAddSheet = false
    @Published var pendingMemberConfirm: PendingMemberConfirm?
    @Published var renamingMember: MemberItem?
    @Published var renameText: String = ""
    @Published var inspectingRoleIndex: Int?
    @Published var showBasisExplainSheet = false
    @Published var showPolicySheet = false
    @Published var showQuotaSheet = false
    @Published var detailJobId: String?
    @Published var detailProjectId: String?
    private var assessmentEpoch = 0
    private var projectEpoch = 0
    private var projectRev = 0
    private var mergeKey = ""
    private var assessmentRev = 0
    private var assessmentReceipt = ""
    @Published var assessingJobContext: AssessJobContext?
    @Published var isSubmittingAssess = false
    @Published var acceptingProjectId: String?
    @Published var acceptProjectEvidence: String = ""
    @Published var acceptProjectText = ""
    @Published var compareWork = false
    @Published var replaceJob = ""
    @Published var isSubmittingAcceptProject = false
    let addForm = AddMemberFormModel()

    // Job row UI state keyed by stable job.id (survives 6s refreshes)

    // Dispatch order & Manual Project persistent draft state — never overwritten by 6s state polling
    @Published var isComposerExpanded: Bool = false
    @Published var draftComposerMode: String = "single" // "single" or "project"
    @Published var planWorker = ""
    @Published var planTier = "normal"
    @Published var memberActionsId = ""
    @Published var selectedTerm = 0
    @Published var draftKind: String = "work" {
        didSet { if oldValue != draftKind { compareWork = false; replaceJob = "" } }
    }
    @Published var draftMember: String = "" { didSet { if oldValue != draftMember { compareWork = false } } }
    @Published var draftTier: String = "normal" // "light", "normal", "heavy"
    @Published var draftAuthor: String = "unknown"
    @Published var draftSelectedAuthors: Set<String> = []
    @Published var draftCustomAuthor: String = ""
    @Published var draftLeadDraft: String = ""
    @Published var draftFromJobs: [String] = []
    @Published var draftPrompt: String = ""
    @Published var projectDraftTitle: String = ""
    @Published var projectDraftParts: [DraftProjectPart] = [DraftProjectPart(), DraftProjectPart()]
    @Published var isCreatingProject: Bool = false
    @Published var partDispatchMember: String = ""
    @Published var partDispatchTier: String = "normal"
    @Published var taskFilter: TaskFilter = .all
    @Published var isPreviewing: Bool = false
    @Published var pendingPreview: PreviewTicket?
    @Published var jobActions: Set<String> = []
    @Published var inFlightSubmissions: [InFlightSubmission] = []

    // Manager navigation & Setup / Rules state (op=settings read on enter & post-write, never polled)
    @Published var managerTab: ManagerTab = .setup
    @Published var settings: SettingsData?
    @Published var hasLoadedSettings = false
    @Published var isLoadingSettings = false
    @Published var settingsError: String?
    @Published var isTogglingPause = false

    // Plan / Quote / Save / Apply state
    @Published var queryOnline: Bool = false // Default false (local only), never checked by default
    @Published var activePlan: PlanData?
    @Published var latestPlanToken: String = ""
    @Published var activePlanMode: String = "auto"
    @Published var editingPolicy: String = ""
    @Published var editingRoutineOps = false
    @Published var isPlanExpanded: Bool = false
    @Published var isEditingPlan: Bool = false
    @Published var editingPick: [String] = ["", "", ""]
    @Published var editingLocked: [Bool] = [false, false, false]
    @Published var isLoadingPlan: Bool = false
    @Published var isQuoting: Bool = false
    @Published var isQuoteDirty: Bool = false
    @Published var isSavingPlan: Bool = false
    @Published var isApplyingPlan: Bool = false
    @Published var planError: String?
    @Published var planMessage: String?
    @Published var isPlanNotesExpanded: Bool = false
    @Published var isPlanDetailsExpanded: Bool = false
    @Published var isPausedRolesExpanded: Bool = false
    @Published var expandedSetupRoleDrawer: Int? = nil

    // Work rules & automation state
    @Published var selectedRuleIndex: Int = 0
    @Published var isRulesExpanded: Bool = false
    @Published var isBaseRulesExpanded: Bool = true
    @Published var isAutomationExpanded: Bool = false
    @Published var expandedRuleGroupIds: Set<String> = []
    @Published var editingRuleGroupId: String?
    @Published var ruleDrafts: [String: String] = [:]
    @Published var savingRuleGroupId: String?
    @Published var showResetAllRulesConfirm: Bool = false
    @Published var isResettingAllRules: Bool = false
    @Published var ruleError: String?
    @Published var ruleMessage: String?
    @Published var expandedFeatureIndices: Set<Int> = []

    private var needsFollowUpQuote = false

    var onOpenManagerRequested: (() -> Void)?
    weak var panel: FloatingOverlayWindow?
    var onRailLayoutChanged: (() -> Void)?
    @Published var temporaryFront = false
    @Published var pinPanel = true

    private var pollTimer: Timer?
    private var railHideWorkItem: DispatchWorkItem?
    private var isPollingState = false
    private var needsFollowUpRefresh = false
    private var didAutoOpenEmptyRoster = false
    private var didResolveInitialTab = false
    private let isSelfCheck: Bool
    let prefs: AppPreferences
    let queryBlockStore: QueryPermissionBlockStore

    init(isSelfCheck: Bool, prefs: AppPreferences = .shared) {
        self.isSelfCheck = isSelfCheck
        self.prefs = prefs
        self.queryBlockStore = QueryPermissionBlockStore(prefs: prefs)
        loadRailPreferences(prefs: prefs)
        syncQueryBlockPublishedStates(applyPersistedErrors: true)
    }

    func syncQueryBlockPublishedStates(applyPersistedErrors: Bool = false) {
        stateLastUpdatedAt = queryBlockStore.lastUpdatedAt(for: "state")
        settingsLastUpdatedAt = queryBlockStore.lastUpdatedAt(for: "settings")
        refreshLastUpdatedAt = queryBlockStore.lastUpdatedAt(for: "refresh")

        if let sBlock = queryBlockStore.blockRecord(for: "state") {
            isStateQueryBlocked = true
            if applyPersistedErrors || stateError == nil {
                stateError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: sBlock.reason,
                    lastUpdatedAt: sBlock.lastUpdatedAt
                )
            }
        } else {
            isStateQueryBlocked = false
        }

        if let cfgBlock = queryBlockStore.blockRecord(for: "settings") {
            isSettingsQueryBlocked = true
            if applyPersistedErrors || settingsError == nil {
                settingsError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: cfgBlock.reason,
                    lastUpdatedAt: cfgBlock.lastUpdatedAt
                )
            }
        } else {
            isSettingsQueryBlocked = false
        }

        if let rBlock = queryBlockStore.blockRecord(for: "refresh") {
            isRefreshQueryBlocked = true
            if applyPersistedErrors || quotaRefreshError == nil {
                quotaRefreshError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: rBlock.reason,
                    lastUpdatedAt: rBlock.lastUpdatedAt
                )
            }
        } else {
            isRefreshQueryBlocked = false
        }
    }

    func loadRailPreferences(prefs: AppPreferences? = nil) {
        let storePrefs = prefs ?? self.prefs
        if let rawEdge = storePrefs.string(forKey: "rail.edge"), let e = SidebarEdge(rawValue: rawEdge) {
            railEdge = e
        }
        if let savedRatio = storePrefs.object(forKey: "rail.ratio") as? Double {
            railRatio = CGFloat(min(1.0, max(0.0, savedRatio)))
        }
        if let savedCompact = storePrefs.object(forKey: "rail.compact") as? Bool {
            railCompact = savedCompact
        }
        if let savedDim = storePrefs.object(forKey: "rail.dim") as? Bool {
            railDimWhenIdle = savedDim
        }
        if let savedQuiet = storePrefs.object(forKey: "rail.quiet") as? Bool {
            railReduceMotion = savedQuiet
        }
    }

    func saveRailPreferences(prefs: AppPreferences? = nil) {
        let storePrefs = prefs ?? self.prefs
        storePrefs.set(railEdge.rawValue, forKey: "rail.edge")
        storePrefs.set(Double(railRatio), forKey: "rail.ratio")
        storePrefs.set(railCompact, forKey: "rail.compact")
        storePrefs.set(railDimWhenIdle, forKey: "rail.dim")
        storePrefs.set(railReduceMotion, forKey: "rail.quiet")
    }

    func start() {
        LeadConfirmCenter.shared.start()
        Task {
            async let stateLoad: Void = refreshState(isBackgroundPoll: false, manual: false)
            async let settingsLoad: Void = loadSettings(preserveErrors: true, manual: false)
            _ = await (stateLoad, settingsLoad)
            resolveInitialTabIfNeeded()
        }
        pollTimer?.invalidate()
        let timer = Timer(timeInterval: 6.0, repeats: true) { [weak self] _ in
            guard let self else { return }
            Task { @MainActor in
                await self.refreshState(isBackgroundPoll: true, manual: false)
                await self.performBackgroundQuotaRefresh()
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        pollTimer = timer
    }

    func performBackgroundQuotaRefresh() async {
        guard !isSelfCheck, !isGloballyPaused, !state.sources.isEmpty else { return }
        if let rec = queryBlockStore.blockRecord(for: "refresh") {
            isRefreshQueryBlocked = true
            quotaRefreshError = QueryPermissionBlockStore.formatBlockedDisplay(
                reason: rec.reason,
                lastUpdatedAt: rec.lastUpdatedAt
            )
            return
        }
        // Only send background refresh when at least one source is not blocked; never pass manual in background.
        guard state.sources.contains(where: { !$0.refreshBlocked }) else { return }
        do {
            _ = try await CoreIPC.send(["op": "refresh"])
            queryBlockStore.recordSuccess(for: "refresh")
            if isRefreshQueryBlocked {
                quotaRefreshError = nil
            }
            syncQueryBlockPublishedStates()
        } catch {
            if LegionCoreError.isPermissionDeniedError(error) {
                let rec = queryBlockStore.recordPermissionDenied(for: "refresh", reason: error.localizedDescription)
                quotaRefreshError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: rec.reason,
                    lastUpdatedAt: rec.lastUpdatedAt
                )
                syncQueryBlockPublishedStates()
            }
        }
    }

    func manualRetryAllQuotaRefresh() async {
        guard !isRetryingAllQuota else { return }
        isRetryingAllQuota = true
        defer { isRetryingAllQuota = false }

        do {
            _ = try await CoreIPC.send(["op": "refresh"])
            queryBlockStore.recordSuccess(for: "refresh")
            quotaRefreshError = nil
            syncQueryBlockPublishedStates()
            await refreshState(isBackgroundPoll: false, manual: false)
        } catch {
            if LegionCoreError.isPermissionDeniedError(error) {
                let rec = queryBlockStore.recordPermissionDenied(for: "refresh", reason: error.localizedDescription)
                quotaRefreshError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: rec.reason,
                    lastUpdatedAt: rec.lastUpdatedAt
                )
                syncQueryBlockPublishedStates()
            } else {
                quotaRefreshError = error.localizedDescription
            }
        }
    }

    func manualRetrySourceQuota(sourceId: String) async {
        let cleanId = sourceId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanId.isEmpty, !retryingSourceIds.contains(cleanId) else { return }
        retryingSourceIds.insert(cleanId)
        defer { retryingSourceIds.remove(cleanId) }

        do {
            let raw = try await CoreIPC.send(["op": "refresh", "id": cleanId, "manual": true])
            queryBlockStore.recordSuccess(for: "refresh")
            quotaRefreshError = nil
            syncQueryBlockPublishedStates()
            if let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any],
               obj["sources"] != nil,
               let decoded = try? JSONDecoder().decode(LegionState.self, from: raw) {
                if self.state != decoded {
                    self.state = decoded
                }
            }
            await refreshState(isBackgroundPoll: false, manual: false)
        } catch {
            quotaRefreshError = error.localizedDescription
            await refreshState(isBackgroundPoll: false, manual: false)
        }
    }

    private func resolveInitialTabIfNeeded() {
        guard !didResolveInitialTab, hasLoadedOnce else { return }
        didResolveInitialTab = true
        if isTeamConfigured {
            managerTab = .overview
        } else {
            managerTab = .setup
        }
    }

    func stop() {
        pollTimer?.invalidate()
        pollTimer = nil
        railHideWorkItem?.cancel()
        railHideWorkItem = nil
    }

    func openManagerWindow(preselectToolKind: String? = nil, targetTab: ManagerTab? = nil) {
        if let tab = targetTab {
            switchManagerTab(tab)
        }
        if let kind = preselectToolKind {
            openAddSheet(initialKind: kind)
        }
        onOpenManagerRequested?()
    }

    func switchManagerTab(_ tab: ManagerTab) {
        let changed = (managerTab != tab)
        managerTab = tab
        if (tab == .setup || tab == .rules || tab == .overview) && (changed || !hasLoadedSettings) {
            Task { await loadSettings(preserveErrors: true) }
        }
    }

    func enterSetupArea() {
        if !hasLoadedSettings || managerTab == .setup || managerTab == .rules {
            Task { await loadSettings(preserveErrors: true) }
        }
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
        if railPanelMode != nil {
            closeRailPanel()
        } else {
            showRailPanel(.inbox, pinned: true)
        }
    }

    func showRailPanel(_ mode: SidebarPanelMode, pinned: Bool) {
        railHideWorkItem?.cancel()
        railHideWorkItem = nil
        railPanelMode = mode
        railPanelPinned = pinned
        isFloatingCollapsed = false
        onRailLayoutChanged?()
    }

    func closeRailPanel() {
        railHideWorkItem?.cancel()
        railHideWorkItem = nil
        guard railPanelMode != nil || railPanelPinned else { return }
        railPanelMode = nil
        railPanelPinned = false
        isFloatingCollapsed = true
        onRailLayoutChanged?()
    }

    func scheduleRailAutoHideIfUnpinned() {
        railHideWorkItem?.cancel()
        guard !railPanelPinned, railPanelMode != nil else { return }
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            if !self.railPanelPinned && !self.railIsHovered && !self.railDetailIsHovered {
                self.closeRailPanel()
            }
        }
        railHideWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.26, execute: work)
    }

    // MARK: State Polling

    func refreshState(isBackgroundPoll: Bool = false, manual: Bool = false) async {
        if !manual, let rec = queryBlockStore.blockRecord(for: "state") {
            self.isStateQueryBlocked = true
            self.stateError = QueryPermissionBlockStore.formatBlockedDisplay(
                reason: rec.reason,
                lastUpdatedAt: rec.lastUpdatedAt
            )
            self.hasLoadedOnce = true
            if !didAutoOpenEmptyRoster {
                didAutoOpenEmptyRoster = true
                if state.members.isEmpty && !isSelfCheck {
                    onOpenManagerRequested?()
                }
            }
            return
        }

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
                if !queryBlockStore.isBlocked("state") {
                    Task { @MainActor in
                        await self.refreshState(isBackgroundPoll: false, manual: false)
                    }
                }
            }
        }

        do {
            let raw = try await CoreIPC.send(["op": "state", "localView": true])
            let decoded = try JSONDecoder().decode(LegionState.self, from: raw)
            queryBlockStore.recordSuccess(for: "state")
            syncQueryBlockPublishedStates()
            if self.state != decoded {
                self.state = decoded
            }
            if activePlan == nil && !decoded.policy.isEmpty {
                self.editingPolicy = decoded.policy
            }
            if self.settings != nil && self.settings?.paused != decoded.paused {
                self.settings?.paused = decoded.paused
            }
            self.validateSelection()
            if self.stateError != nil {
                self.stateError = nil
            }
            let firstLoad = !self.hasLoadedOnce
            self.hasLoadedOnce = true
            if firstLoad {
                resolveInitialTabIfNeeded()
            }

            if !didAutoOpenEmptyRoster {
                didAutoOpenEmptyRoster = true
                if decoded.members.isEmpty && !isSelfCheck {
                    onOpenManagerRequested?()
                }
            }
        } catch {
            if LegionCoreError.isPermissionDeniedError(error) {
                let rec = queryBlockStore.recordPermissionDenied(for: "state", reason: error.localizedDescription)
                self.stateError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: rec.reason,
                    lastUpdatedAt: rec.lastUpdatedAt
                )
                syncQueryBlockPublishedStates()
            } else {
                self.stateError = error.localizedDescription
            }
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

    var isTeamConfigured: Bool {
        !state.lead.isEmpty && state.members.contains(where: { $0.id == state.lead && $0.enabled })
    }

    var isGloballyPaused: Bool {
        settings?.paused ?? state.paused
    }

    var effectivePolicy: String {
        if activePlan != nil {
            if !editingPolicy.isEmpty { return editingPolicy }
            if let p = activePlan?.policy, !p.isEmpty { return p }
        }
        if !state.policy.isEmpty { return state.policy }
        if !editingPolicy.isEmpty { return editingPolicy }
        return "tested"
    }

    static func policyDisplayName(_ raw: String) -> String {
        raw == "member" ? "优先使用主力会员" : "按已测分工推荐"
    }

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
        let lid = !state.lead.isEmpty ? state.lead : (settings?.active.first ?? "")
        guard !lid.isEmpty else { return nil }
        return state.members.first(where: { $0.id == lid })
    }

    var currentWorkMember: MemberItem? {
        let wid = !state.prefer.isEmpty ? state.prefer : ((settings?.active.count ?? 0) > 1 ? settings!.active[1] : "")
        guard !wid.isEmpty else { return nil }
        return state.members.first(where: { $0.id == wid })
    }

    var currentReviewMember: MemberItem? {
        let rid = !state.review.isEmpty ? state.review : ((settings?.active.count ?? 0) > 2 ? settings!.active[2] : "")
        guard !rid.isEmpty else { return nil }
        return state.members.first(where: { $0.id == rid })
    }

    var runningJobsCount: Int {
        let coreRunning = state.jobs.filter(\.isInFlight).count
        return coreRunning + inFlightSubmissions.filter { item in !state.jobs.contains { $0.id == item.id } }.count
    }

    var pendingResolveJobsCount: Int {
        state.jobs.filter(\.isPendingResolve).count
    }

    var pendingJobsCount: Int { state.pendingCount ?? state.jobs.filter(\.isAwaitingAssessment).count }
    var readyMergeCount: Int { state.projects.filter { $0.ready && !$0.isAccepted }.count }
    var effectivePendingCount: Int { pendingJobsCount + readyMergeCount }
    var inboxSummary: String { "待验工单 \(pendingJobsCount) · 待合稿 \(readyMergeCount)" }

    var effectiveAttentionCount: Int {
        let jobs = state.attentionCount ?? state.jobs.filter(\.needsAttention).count
        return jobs + state.projects.filter { matchesProjectFilter($0, filter: .attention) }.count
    }

    func roleSnapshot(for roleIndex: Int) -> RoleLiveSnapshot {
        let title = (0..<3).contains(roleIndex) ? PlanData.roleTitles[roleIndex] : "岗位"
        let base: MemberItem? = {
            switch roleIndex {
            case 0: return currentLeadMember
            case 1: return currentWorkMember
            case 2: return currentReviewMember
            default: return nil
            }
        }()
        let related: [JobItem] = {
            switch roleIndex {
            case 0:
                return state.jobs.filter { $0.isAwaitingAssessment || $0.needsAttention }
            case 1:
                return state.jobs.filter { $0.kind == "work" || $0.kind.isEmpty }
            case 2:
                return state.jobs.filter { ["review", "blind", "critic"].contains($0.kind) }
            default:
                return []
            }
        }()
        let inFlight: [JobItem] = roleIndex == 0 ? [] : related.filter(\.isInFlight)

        // V17 strict check: ONLY switch displayed performer when core provided acceptance evidence
        var accepted: [MemberItem] = []
        var seenIds = Set<String>()
        for job in inFlight where job.hasAcceptanceEvidence {
            if !job.member.isEmpty, let found = state.members.first(where: { $0.id == job.member }) {
                if seenIds.insert(found.id).inserted { accepted.append(found) }
            } else if let foundByName = state.members.first(where: { !$0.name.isEmpty && $0.name == job.name }) {
                if seenIds.insert(foundByName.id).inserted { accepted.append(foundByName) }
            } else {
                let syntheticId = job.member.isEmpty ? "job-worker-\(job.id)" : job.member
                if seenIds.insert(syntheticId).inserted {
                    let displayName = job.name.isEmpty ? (job.model.isEmpty ? "接单成员" : job.model) : job.name
                    accepted.append(MemberItem(
                        id: syntheticId,
                        name: displayName,
                        source: job.source,
                        model: job.model,
                        family: Self.inferFamily(job.served.isEmpty ? job.model : job.served),
                        roles: [],
                        caps: [],
                        enabled: true,
                        verified: !job.served.isEmpty
                    ))
                }
            }
        }

        let displayed = accepted.first ?? base
        let waitingForRole: Bool = {
            if roleIndex == 0 {
                return effectivePendingCount > 0
            }
            return related.contains { j in
                j.isAwaitingAssessment && (base == nil || j.member.isEmpty || j.member == base?.id || j.name == base?.name)
            }
        }()

        let statusText: String = {
            if !accepted.isEmpty {
                return inFlight.contains(where: { $0.effectivePhase == "执行中" }) ? "执行中" : "已接单"
            }
            if !inFlight.isEmpty {
                return "已请求"
            }
            if isGloballyPaused {
                return "已暂停"
            }
            if !isTeamConfigured && base == nil {
                return "未配置"
            }
            if roleIndex == 0 && effectivePendingCount > 0 {
                return pendingJobsCount == 0 ? "待合稿" : "待验收"
            }
            if roleIndex == 0 && effectiveAttentionCount > 0 { return "需处理" }
            if waitingForRole {
                return "已交回"
            }
            if base == nil && isTeamConfigured {
                return "智能分配"
            }
            return "待命"
        }()

        var tempReason = ""
        if let disp = accepted.first, disp.id != base?.id {
            if let matchingJob = inFlight.first(where: { $0.hasAcceptanceEvidence && ($0.member == disp.id || $0.name == disp.name) }),
               !matchingJob.reason.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                tempReason = matchingJob.reason
            } else {
                tempReason = "本单已确认接单，交回后恢复默认分工。"
            }
        }

        return RoleLiveSnapshot(
            roleIndex: roleIndex,
            roleTitle: title,
            baseMember: base,
            displayedMember: displayed,
            acceptedMembers: accepted,
            inFlightJobs: inFlight,
            relatedJobs: related,
            statusText: statusText,
            isWorking: !inFlight.isEmpty,
            needsAttention: (roleIndex == 0 && (effectivePendingCount > 0 || effectiveAttentionCount > 0)) || waitingForRole,
            temporaryReason: tempReason
        )
    }

    static func inferFamily(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if trimmed.isEmpty || trimmed == "unknown" || trimmed == "未知" { return "unknown" }
        if trimmed == "human" { return "human" }
        var s = trimmed
        if s.hasPrefix("custom-local:") {
            s = String(s.dropFirst("custom-local:".count))
        }
        if let lastSlash = s.split(separator: "/").last {
            s = String(lastSlash)
        }
        if s.hasPrefix("gpt") || s.hasPrefix("codex") || s.hasPrefix("openai") ||
            s.range(of: #"^o[134]([0-9_.:-]|$)"#, options: .regularExpression) != nil {
            return "gpt"
        }
        if s.hasPrefix("claude") || s.hasPrefix("anthropic") { return "claude" }
        if s.hasPrefix("gemini") || s.hasPrefix("google") { return "gemini" }
        if s.hasPrefix("glm") || s.hasPrefix("zhipu") || s.contains("智谱") { return "glm" }
        if s.hasPrefix("deepseek") { return "deepseek" }
        if s.hasPrefix("kimi") || s.hasPrefix("moonshot") { return "kimi" }
        if s.hasPrefix("qwen") || s.contains("千问") || s.hasPrefix("tongyi") { return "qwen" }
        if s.hasPrefix("grok") { return "grok" }
        if s.hasPrefix("minimax") { return "minimax" }
        return trimmed
    }

    static func canonicalMemberFamily(_ member: MemberItem) -> String {
        let f = inferFamily(member.family)
        if f != "unknown" { return f }
        return inferFamily(member.model)
    }

    var knownAuthorFamilies: [String] {
        var seen = Set<String>()
        var result: [String] = []
        for item in state.members.map(\.family) + ["Claude", "GPT", "Gemini", "DeepSeek", "Kimi", "GLM", "Qwen"] {
            let trimmed = item.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, trimmed != "未知", trimmed.lowercased() != "unknown" else { continue }
            let key = Self.inferFamily(trimmed)
            if seen.insert(key).inserted {
                result.append(trimmed)
            }
        }
        return result
    }

    var composedAuthorString: String {
        var parts: [String] = []
        if draftAuthor == "__multi__" {
            parts.append(contentsOf: draftSelectedAuthors.sorted())
            let extra = draftCustomAuthor
                .components(separatedBy: CharacterSet(charactersIn: ",，、;；\n"))
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
            parts.append(contentsOf: extra)
        } else if draftAuthor == "__custom__" {
            let extra = draftCustomAuthor
                .components(separatedBy: CharacterSet(charactersIn: ",，、;；\n"))
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
            parts.append(contentsOf: extra)
        } else if draftAuthor == "__lead__" {
            if let lead = currentLeadMember {
                parts.append(lead.model.isEmpty ? lead.family : lead.model)
            }
        } else {
            parts.append(draftAuthor)
        }

        if draftKind == "critic" && !draftFromJobs.isEmpty {
            if draftAuthor == "unknown" { parts = [] }
            for jid in draftFromJobs {
                if let j = state.jobs.first(where: { $0.id == jid }) {
                    let workerModel = j.served.isEmpty ? j.model : j.served
                    if !workerModel.isEmpty { parts.append(workerModel) }
                    if !j.leadModel.isEmpty && (j.kind == "blind" || !j.leadDraft.isEmpty) {
                        parts.append(j.leadModel)
                    }
                    let origAuthors = j.author
                        .components(separatedBy: CharacterSet(charactersIn: ",，、;； "))
                        .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                        .filter { !$0.isEmpty && $0.lowercased() != "unknown" && $0.lowercased() != "human" }
                    parts.append(contentsOf: origAuthors)
                }
            }
        }

        var unique: [String] = []
        var seen = Set<String>()
        for p in parts {
            let clean = p.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !clean.isEmpty else { continue }
            if seen.insert(clean.lowercased()).inserted {
                unique.append(clean)
            }
        }
        if unique.count > 1 {
            unique.removeAll { $0.lowercased() == "human" }
            if unique.isEmpty { return "human" }
        }
        return unique.isEmpty ? "unknown" : unique.joined(separator: ",")
    }

    func sourceDisplayName(for sourceIDOrName: String) -> String {
        if let found = state.sources.first(where: { $0.id == sourceIDOrName || $0.name == sourceIDOrName }) {
            return found.name.isEmpty ? found.kind : found.name
        }
        return sourceIDOrName.isEmpty ? "未知来源" : sourceIDOrName
    }

    func isCodexMember(_ member: MemberItem?) -> Bool {
        guard let member else { return false }
        return state.sources.contains { $0.id == member.source && $0.kind == "codex" }
    }

    static func isJobRunning(_ status: String) -> Bool {
        ["运行中", "取消中", "已请求", "已接单", "执行中", "running", "queued"].contains(status.lowercased())
    }

    static func isJobPendingResolve(_ status: String) -> Bool {
        ["待核查", "待确认", "存疑", "unresolved"].contains(status.lowercased())
    }

    var dispatchCandidates: [MemberItem] {
        if draftKind == "work" { return workCandidates }
        if draftKind == "review" { return reviewCandidates }
        guard let lead = currentLeadMember else { return [] }
        let leadFam = Self.canonicalMemberFamily(lead)
        guard leadFam != "unknown" else { return [] }

        let tokens = composedAuthorString
            .components(separatedBy: CharacterSet(charactersIn: ",，、;； \t\n"))
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        guard !tokens.isEmpty else { return [] }

        var excluded: Set<String> = ["unknown", leadFam]
        for token in tokens {
            let lower = token.lowercased()
            if lower == "unknown" || lower == "未知" { return [] }
            if lower == "human" { continue }
            let fam = Self.inferFamily(lower)
            if fam == "unknown" { return [] }
            excluded.insert(fam)
        }
        return reviewCandidates.filter { member in
            let mf = Self.canonicalMemberFamily(member)
            return mf != "unknown" && !excluded.contains(mf)
        }
    }

    var dispatchBlockReason: String? {
        if isGloballyPaused {
            return "当前已暂停全部新派单，请先恢复派单。"
        }
        if state.lead.isEmpty && currentLeadMember == nil {
            return "尚未启用全局主导者，请先前往「分工配置」或「成员管理」选定主导。"
        }
        if draftKind == "blind" || draftKind == "critic" {
            guard let lead = currentLeadMember, Self.canonicalMemberFamily(lead) != "unknown" else {
                return "当前主导的模型家族未明确，无法发起独立双盲或挑刺，请改选已知家族主导或使用普通审稿。"
            }
            let tokens = composedAuthorString
                .components(separatedBy: CharacterSet(charactersIn: ",，、;； \t\n"))
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
            if tokens.isEmpty || tokens.contains(where: { $0.lowercased() == "unknown" || $0 == "未知" }) {
                return "作者家族尚未明确，暂不能发起独立评审。请补充参与写稿的作者或改为普通审稿。"
            }
            if dispatchCandidates.isEmpty {
                return "排除主导与全部作者家族（\(composedAuthorString)）及未知模型后，暂无合格的独立评审成员。请添加其他家族模型。"
            }
        } else if dispatchCandidates.isEmpty {
            return "当前暂无符合该岗位资格的已启用成员，请先在「分工配置」或「成员管理」中启用。"
        }
        return nil
    }

    func validateSelection() {
        if !draftMember.isEmpty && !dispatchCandidates.contains(where: { $0.id == draftMember }) {
            draftMember = ""
            noticeMessage = "原点名成员不适合当前任务或回避条件，已切换为按分工自动选择。"
        }
    }

    func matchesTaskFilter(_ job: JobItem, filter: TaskFilter) -> Bool {
        switch filter {
        case .all: return true
        case .running: return job.isInFlight
        case .pending: return job.isAwaitingAssessment
        case .attention: return job.needsAttention
        case .accepted: return job.isAccepted
        }
    }

    func matchesProjectFilter(_ project: ProjectItem, filter: TaskFilter) -> Bool {
        switch filter {
        case .all: return true
        case .running: return project.effectivePhase == "进行中"
        case .pending: return project.ready && !project.isAccepted
        case .attention: return project.effectivePhase == "需处理" && !project.parts.contains { part in
            state.jobs.contains { $0.id == part.job && $0.needsAttention }
        }
        case .accepted: return project.isAccepted
        }
    }

    func countForTaskFilter(_ filter: TaskFilter) -> Int {
        let jCount = state.jobs.filter { matchesTaskFilter($0, filter: filter) }.count
        let pCount = state.projects.filter { matchesProjectFilter($0, filter: filter) }.count
        let flightExtra = (filter == .all || filter == .running)
            ? inFlightSubmissions.filter { item in !state.jobs.contains { $0.id == item.id } }.count
            : 0
        return jCount + pCount + flightExtra
    }

    // MARK: Member Guard Helpers (V04)

    func occupiedRoleTitles(for memberId: String) -> [String] {
        var roles: [String] = []
        let leadId = !state.lead.isEmpty ? state.lead : (settings?.active.first ?? "")
        let workId = !state.prefer.isEmpty ? state.prefer : ((settings?.active.count ?? 0) > 1 ? settings!.active[1] : "")
        let revId = !state.review.isEmpty ? state.review : ((settings?.active.count ?? 0) > 2 ? settings!.active[2] : "")
        if leadId == memberId { roles.append("主导") }
        if workId == memberId { roles.append("执行") }
        if revId == memberId { roles.append("评审") }
        return roles
    }

    func runningJobCount(for member: MemberItem) -> Int {
        state.jobs.filter { j in
            j.isInFlight && (j.member == member.id || (!j.name.isEmpty && j.name == member.name))
        }.count
    }

    func isReferencedInPlanOrDraft(_ member: MemberItem) -> Bool {
        if let plan = activePlan {
            for pid in editingPick where !pid.isEmpty {
                if let item = plan.items.first(where: { $0.id == pid }),
                   (item.name == member.name || item.model == member.model) {
                    return true
                }
            }
        }
        return settings?.draft == true && occupiedRoleTitles(for: member.id).isEmpty == false
    }

    // MARK: Mutations

    func selectRole(role: String, memberId: String, days: Int? = nil, leadMode: String? = nil) {
        let targetDays = days ?? state.days
        if role == "prefer" && memberId == state.prefer && targetDays == state.days { return }
        let isLeadSelection = (role == "lead" && !memberId.isEmpty)
        let isCodexLead = isLeadSelection && isCodexMember(state.members.first { $0.id == memberId })
        let requestedLeadMode = isCodexLead ? (leadMode ?? "desktop") : nil
        Task {
            do {
                var payload: [String: Any] = [
                    "op": "select",
                    "role": role,
                    "id": memberId,
                    "days": targetDays
                ]
                if let requestedLeadMode {
                    payload["leadMode"] = requestedLeadMode
                }
                _ = try await CoreIPC.send(payload)
                actionError = nil
                if isLeadSelection {
                    noticeMessage = requestedLeadMode == "desktop"
                        ? "已选 Codex 桌面主导，未打开终端。请在分工配置中接入项目并授权这条聊天。实际型号未核实。"
                        : "已请求新主导会话，实际型号以客户端回执为准。原聊天不变。"
                }
                await refreshState()
                if hasLoadedSettings { await loadSettings(preserveErrors: true) }
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestToggleMemberRole(_ member: MemberItem, role: String) {
        guard member.caps.contains(role) else { return }
        let hasRole = member.roles.contains(role)
        if hasRole {
            let occupied = occupiedRoleTitles(for: member.id)
            let roleTitle = role == "lead" ? "主导" : (role == "work" ? "执行" : "评审")
            let running = runningJobCount(for: member)
            let inDraft = isReferencedInPlanOrDraft(member)
            if occupied.contains(roleTitle) || running > 0 || inDraft {
                pendingMemberConfirm = PendingMemberConfirm(
                    member: member,
                    action: .removeRole(role),
                    occupiedRoles: occupied.contains(roleTitle) ? [roleTitle] : [],
                    inDraftOrPlan: inDraft,
                    runningJobCount: running
                )
                return
            }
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
                if hasLoadedSettings { await loadSettings(preserveErrors: true) }
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestToggleMemberEnabled(_ member: MemberItem) {
        if member.enabled {
            let occupied = occupiedRoleTitles(for: member.id)
            let running = runningJobCount(for: member)
            let inDraft = isReferencedInPlanOrDraft(member) || settings?.draft == true
            if !occupied.isEmpty || running > 0 || inDraft {
                pendingMemberConfirm = PendingMemberConfirm(
                    member: member,
                    action: .disableMember,
                    occupiedRoles: occupied,
                    inDraftOrPlan: inDraft,
                    runningJobCount: running
                )
                return
            }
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
                if hasLoadedSettings { await loadSettings(preserveErrors: true) }
            } catch {
                actionError = error.localizedDescription
            }
        }
    }

    func requestRemoveMember(_ member: MemberItem) {
        pendingMemberConfirm = PendingMemberConfirm(
            member: member,
            action: .remove,
            occupiedRoles: occupiedRoleTitles(for: member.id),
            inDraftOrPlan: isReferencedInPlanOrDraft(member),
            runningJobCount: runningJobCount(for: member)
        )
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
                    if hasLoadedSettings { await loadSettings(preserveErrors: true) }
                } catch {
                    actionError = error.localizedDescription
                }
            }
        case .disableMember:
            performSetMemberEnabled(confirm.member, enabled: false)
        case .removeRole(let role):
            performToggleMemberRole(confirm.member, role: role)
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
                if hasLoadedSettings { await loadSettings(preserveErrors: true) }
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
        noticeMessage = "已添加「\(name)」（默认停用）。可在分工配置重新扫描，或在成员管理中启用。"
        await refreshState()
        if hasLoadedSettings {
            await loadSettings(preserveErrors: true)
        }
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
        noticeMessage = "已添加「\(name)」（默认停用）。可在分工配置重新扫描，或在成员管理中启用。"
        await refreshState()
        if hasLoadedSettings {
            await loadSettings(preserveErrors: true)
        }
    }

    // MARK: Setup, Pause, Policy, Rules & Plan APIs

    func loadSettings(preserveErrors: Bool = false, manual: Bool = false) async {
        if !manual, let rec = queryBlockStore.blockRecord(for: "settings") {
            self.isSettingsQueryBlocked = true
            self.settingsError = QueryPermissionBlockStore.formatBlockedDisplay(
                reason: rec.reason,
                lastUpdatedAt: rec.lastUpdatedAt
            )
            self.hasLoadedSettings = true
            return
        }

        guard !isLoadingSettings else { return }
        isLoadingSettings = true
        if !preserveErrors {
            settingsError = nil
        }
        defer { isLoadingSettings = false }

        do {
            let raw = try await CoreIPC.send(["op": "settings"])
            let decoded = try JSONDecoder().decode(SettingsData.self, from: raw)
            queryBlockStore.recordSuccess(for: "settings")
            syncQueryBlockPublishedStates()
            if let old = settings, old.rev != decoded.rev {
                self.activePlan = nil
                self.latestPlanToken = ""
            }
            self.settings = decoded
            self.state.paused = decoded.paused
            if selectedRuleIndex >= decoded.groups.count {
                selectedRuleIndex = 0
            }
            self.hasLoadedSettings = true
            self.settingsError = nil
            resolveInitialTabIfNeeded()
        } catch {
            self.hasLoadedSettings = true
            if LegionCoreError.isPermissionDeniedError(error) {
                let rec = queryBlockStore.recordPermissionDenied(for: "settings", reason: error.localizedDescription)
                self.settingsError = QueryPermissionBlockStore.formatBlockedDisplay(
                    reason: rec.reason,
                    lastUpdatedAt: rec.lastUpdatedAt
                )
                syncQueryBlockPublishedStates()
            } else {
                self.settingsError = error.localizedDescription
            }
        }
    }

    // Wait for an earlier manual resume to finish before persisting the exit pause.
    func pauseForQuit() async throws {
        let deadline = ContinuousClock.now + .seconds(12)
        while isTogglingPause {
            guard ContinuousClock.now < deadline else { throw LegionCoreError.coreRejected("上一次启停操作仍在进行。") }
            try await Task.sleep(nanoseconds: 40_000_000)
        }
        isTogglingPause = true
        defer { isTogglingPause = false }
        _ = try await CoreIPC.send(["op": "pause", "paused": true])
        let raw = try await CoreIPC.send(["op": "settings"])
        let saved = try JSONDecoder().decode(SettingsData.self, from: raw)
        guard saved.paused else { throw LegionCoreError.coreRejected("没有读到已暂停状态。") }
        // The pause is committed even when a user edited the registration by hand.
        if !isSelfCheck {
            let stateData = try await CoreIPC.send(["op":"chat_state"])
            let link = try JSONDecoder().decode(ChatLinkState.self,from:stateData)
            if link.pending && link.registered { _ = try await CoreIPC.send(["op":"chat_off"]) }
        }
        state.paused = true
        settings = saved
        latestPlanToken = ""
        activePlan = nil
    }

    func toggleGlobalPause(to targetPaused: Bool) {
        guard !isTogglingPause else { return }
        isTogglingPause = true
        actionError = nil
        planError = nil

        Task {
            defer { isTogglingPause = false }
            do {
                _ = try await CoreIPC.send([
                    "op": "pause",
                    "paused": targetPaused
                ])
                state.paused = targetPaused
                settings?.paused = targetPaused
                planMessage = nil
                noticeMessage = targetPaused ? nil : "已恢复新派单。"
                await loadSettings(preserveErrors: true)
                await refreshState()
            } catch {
                if managerTab == .setup {
                    planError = error.localizedDescription
                } else {
                    actionError = error.localizedDescription
                }
            }
        }
    }

    var isPlanBusy: Bool {
        isLoadingPlan || isQuoting || isSavingPlan || isApplyingPlan
    }

    func chooseExecutionPolicy(_ newPolicy: String) {
        let clean = (newPolicy == "member") ? "member" : "tested"
        showPolicySheet = false
        editingPolicy = clean
        if managerTab != .setup {
            managerTab = .setup
        }
        if activePlan != nil && (editingLocked.contains(true) || isEditingPlan) {
            isQuoteDirty = true
            requestQuote()
        } else {
            startPlan(mode: "auto", reset: false, policyOverride: clean)
        }
    }

    func cancelActivePlan() {
        guard !isApplyingPlan && !isSavingPlan else { return }
        activePlan = nil
        latestPlanToken = ""
        isQuoteDirty = false
        isPlanExpanded = false
        isEditingPlan = false
        expandedSetupRoleDrawer = nil
        editingPolicy = state.policy
        planError = nil
    }

    func startPlan(mode: String, reset: Bool = false, policyOverride: String? = nil, focusRoleIndex: Int? = nil) {
        guard !isPlanBusy else { return }
        isLoadingPlan = true
        activePlanMode = mode
        isRulesExpanded = false
        activePlan = nil
        latestPlanToken = ""
        planError = nil
        planMessage = nil
        needsFollowUpQuote = false
        expandedSetupRoleDrawer = focusRoleIndex

        let onlineFlag = queryOnline
        let requestedPolicy: String = {
            if let override = policyOverride, !override.isEmpty { return override }
            if reset || mode == "draft" { return "" }
            return editingPolicy
        }()

        Task {
            defer { isLoadingPlan = false }
            do {
                var payload: [String: Any] = [
                    "op": "plan",
                    "mode": mode,
                    "online": onlineFlag
                ]
                if reset {
                    payload["reset"] = true
                }
                if !requestedPolicy.isEmpty {
                    payload["policy"] = requestedPolicy
                }
                let raw = try await CoreIPC.send(payload)
                let decoded = try JSONDecoder().decode(PlanData.self, from: raw)
                self.activePlan = decoded
                self.latestPlanToken = decoded.token
                self.activePlanMode = mode
                self.editingRoutineOps = decoded.routineOps
                self.editingPick = decoded.pick
                self.editingLocked = decoded.locked
                if !decoded.policy.isEmpty {
                    self.editingPolicy = decoded.policy
                } else if !requestedPolicy.isEmpty {
                    self.editingPolicy = requestedPolicy
                }
                self.isQuoteDirty = false
                self.isEditingPlan = (mode == "manual" || focusRoleIndex != nil)
                self.isPlanExpanded = true
            } catch {
                self.planError = error.localizedDescription
                self.isPlanExpanded = true
            }
        }
    }

    func selectablePlanItems(forRoleIndex index: Int) -> [PlanCandidateItem] {
        guard let plan = activePlan, (0..<3).contains(index) else { return [] }
        let roleKey = PlanData.roleKeys[index]
        return plan.items.filter { $0.selectable && $0.roles.contains(roleKey) }
    }

    func candidateOptionLabel(for item: PlanCandidateItem, within candidates: [PlanCandidateItem]) -> String {
        func baseLabel(_ x: PlanCandidateItem) -> String {
            let plat = x.platform.isEmpty ? "未知平台" : x.platform
            let nm = x.name.isEmpty ? (x.model.isEmpty ? x.id : x.model) : x.name
            let src = x.source.isEmpty ? "默认来源" : x.source
            return "\(plat) · \(nm) · \(src)"
        }
        let base = baseLabel(item)
        let sameBase = candidates.filter { baseLabel($0) == base }
        if sameBase.count <= 1 {
            return base
        }
        func modelLabel(_ x: PlanCandidateItem) -> String {
            let mod = x.model.isEmpty ? "默认模型" : x.model
            return "\(baseLabel(x)) [\(mod)]"
        }
        let withModel = modelLabel(item)
        let sameModel = sameBase.filter { modelLabel($0) == withModel }
        if sameModel.count <= 1 {
            return withModel
        }
        func detailLabel(_ x: PlanCandidateItem) -> String {
            if x.detail.isEmpty { return modelLabel(x) }
            return "\(modelLabel(x)) · \(x.detail)"
        }
        let withDetail = detailLabel(item)
        let sameDetail = sameModel.filter { detailLabel($0) == withDetail }
        if sameDetail.count <= 1 {
            return withDetail
        }
        return "\(withDetail) (#\(item.id))"
    }

    func planItem(for id: String) -> PlanCandidateItem? {
        guard !id.isEmpty, let plan = activePlan else { return nil }
        return plan.items.first(where: { $0.id == id })
    }

    var hasCompletePlanPick: Bool {
        guard activePlan != nil, editingPick.count == 3 else { return false }
        for idx in 0..<3 {
            let pickedId = editingPick[idx].trimmingCharacters(in: .whitespacesAndNewlines)
            if idx == 2 && pickedId.isEmpty && activePlan?.desktopLead == true { continue }
            guard !pickedId.isEmpty, let item = planItem(for: pickedId), item.selectable, item.roles.contains(PlanData.roleKeys[idx]) else { return false }
        }
        return true
    }

    var missingRoleTitlesInPlan: [String] {
        guard activePlan != nil else { return [] }
        var missing: [String] = []
        for idx in 0..<3 {
            if idx == 2 && editingPick[idx].isEmpty && activePlan?.desktopLead == true { continue }
            if !selectablePlanItems(forRoleIndex: idx).contains(where: { $0.id == editingPick[idx] }) {
                missing.append(PlanData.roleTitles[idx])
            }
        }
        return missing
    }

    func userDidPickPlanRole(index: Int, newItemId: String) {
        guard (0..<3).contains(index) else { return }
        guard !isLoadingPlan && !isSavingPlan && !isApplyingPlan else { return }
        guard editingPick[index] != newItemId else { return }

        editingPick[index] = newItemId
        editingLocked[index] = true
        expandedSetupRoleDrawer = nil
        isQuoteDirty = true
        planError = nil
        planMessage = nil
        requestQuote()
    }

    func requestQuote() {
        guard !latestPlanToken.isEmpty else { return }
        guard !isLoadingPlan && !isSavingPlan && !isApplyingPlan else { return }

        if isQuoting {
            needsFollowUpQuote = true
            return
        }

        isQuoting = true
        planError = nil
        let reqToken = latestPlanToken
        let reqPick = SettingsData.padThreeStrings(editingPick)
        let reqLocked: [Bool] = {
            var arr = Array(editingLocked.prefix(3))
            while arr.count < 3 { arr.append(false) }
            return arr
        }()
        let reqPolicy = editingPolicy
        let reqRoutine = editingRoutineOps

        Task {
            do {
                var payload: [String: Any] = [
                    "op": "quote",
                    "routineOps": reqRoutine,
                    "token": reqToken,
                    "pick": reqPick,
                    "locked": reqLocked
                ]
                if !reqPolicy.isEmpty {
                    payload["policy"] = reqPolicy
                }
                let raw = try await CoreIPC.send(payload)
                let decoded = try JSONDecoder().decode(PlanData.self, from: raw)
                self.latestPlanToken = decoded.token

                let changedDuringFlight = self.needsFollowUpQuote || self.editingPick != reqPick || self.editingLocked != reqLocked || self.editingPolicy != reqPolicy || self.editingRoutineOps != reqRoutine
                self.needsFollowUpQuote = false
                self.isQuoting = false

                if changedDuringFlight {
                    self.activePlan = decoded
                    self.isQuoteDirty = true
                    self.requestQuote()
                } else {
                    self.activePlan = decoded
                    self.editingPick = decoded.pick
                    self.editingLocked = decoded.locked
                    if !decoded.policy.isEmpty {
                        self.editingPolicy = decoded.policy
                    }
                    self.isQuoteDirty = false
                }
            } catch {
                self.needsFollowUpQuote = false
                self.isQuoting = false
                self.isQuoteDirty = true
                self.planError = error.localizedDescription
            }
        }
    }

    func saveCurrentPlan() {
        guard !isPlanBusy, !isQuoteDirty, !latestPlanToken.isEmpty else { return }
        isSavingPlan = true
        planError = nil
        planMessage = nil
        let tokenToSend = latestPlanToken

        Task {
            defer { isSavingPlan = false }
            do {
                let raw = try await CoreIPC.send([
                    "op": "save_plan",
                    "token": tokenToSend
                ])
                let res = try? JSONDecoder().decode(PlanActionResult.self, from: raw)
                let msg = res?.message.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                self.activePlan = nil
                self.latestPlanToken = ""
                self.expandedSetupRoleDrawer = nil
                self.planMessage = msg.isEmpty ? "已保存分工草稿（未执行验证测试）。" : msg
                await loadSettings(preserveErrors: true)
                await refreshState()
            } catch {
                self.planError = error.localizedDescription
            }
        }
    }

    func applyCurrentPlan() {
        guard !isGloballyPaused, !isPlanBusy, !isQuoteDirty, !latestPlanToken.isEmpty, hasCompletePlanPick else { return }
        let desktopLead = activePlan?.desktopLead == true
        isApplyingPlan = true
        planError = nil
        planMessage = nil
        let tokenToSend = latestPlanToken

        Task {
            defer { isApplyingPlan = false }
            do {
                let raw = try await CoreIPC.send([
                    "op": "apply_plan",
                    "token": tokenToSend
                ])
                let res = try? JSONDecoder().decode(PlanActionResult.self, from: raw)
                let msg = res?.message.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                await loadSettings(preserveErrors: true)
                await refreshState()
                let doneMsg = msg.isEmpty ? "分工已验证并启用。" : msg
                self.planMessage = nil
                self.noticeMessage = doneMsg
                self.activePlan = nil
                self.latestPlanToken = ""
                self.isQuoteDirty = false
                self.isPlanExpanded = false
                self.isEditingPlan = false
                self.expandedSetupRoleDrawer = nil
                self.managerTab = desktopLead ? .setup : .overview
            } catch {
                self.planError = error.localizedDescription + " 原分工已保留，请重新扫描或调整建议。"
                self.latestPlanToken = ""
                await loadSettings(preserveErrors: true)
                await refreshState()
            }
        }
    }

    // MARK: Rule Group Editing & Reset

    func toggleRuleGroupExpanded(_ groupId: String) {
        if expandedRuleGroupIds.contains(groupId) {
            expandedRuleGroupIds.remove(groupId)
        } else {
            expandedRuleGroupIds.insert(groupId)
        }
    }

    func beginEditingRule(_ group: RuleGroupItem, fillDefault: Bool = false) {
        expandedRuleGroupIds.insert(group.id)
        editingRuleGroupId = group.id
        if fillDefault {
            ruleDrafts[group.id] = group.defaultText
            ruleMessage = "已填入「\(group.title)」默认内容，点击「保存规则」后生效。"
        } else if ruleDrafts[group.id] == nil {
            ruleDrafts[group.id] = group.text
        }
        ruleError = nil
    }

    func cancelEditingRule(_ groupId: String) {
        ruleDrafts.removeValue(forKey: groupId)
        if editingRuleGroupId == groupId {
            editingRuleGroupId = nil
        }
        ruleError = nil
    }

    func saveRuleGroup(_ group: RuleGroupItem) {
        guard savingRuleGroupId == nil, !isResettingAllRules, let currentRev = settings?.rev else { return }
        let rawText = ruleDrafts[group.id] ?? group.text
        let cleaned = RuleGroupItem.normalizeRuleLines(rawText)
        guard !cleaned.isEmpty else {
            ruleError = "规则内容不能为空，请至少填写一行或点击「恢复本组默认」。"
            return
        }

        savingRuleGroupId = group.id
        ruleError = nil
        ruleMessage = nil

        Task {
            defer { savingRuleGroupId = nil }
            do {
                _ = try await CoreIPC.send([
                    "op": "rule",
                    "id": group.id,
                    "text": cleaned,
                    "rev": currentRev
                ])
                ruleDrafts.removeValue(forKey: group.id)
                if editingRuleGroupId == group.id {
                    editingRuleGroupId = nil
                }
                ruleMessage = "已保存「\(group.title)」。"
                await loadSettings(preserveErrors: true)
            } catch {
                ruleError = error.localizedDescription
                await loadSettings(preserveErrors: true)
            }
        }
    }

    func confirmResetAllRules() {
        guard !isResettingAllRules, savingRuleGroupId == nil, let currentRev = settings?.rev else { return }
        isResettingAllRules = true
        ruleError = nil
        ruleMessage = nil

        Task {
            defer { isResettingAllRules = false }
            do {
                _ = try await CoreIPC.send([
                    "op": "rule",
                    "id": "*",
                    "reset": true,
                    "rev": currentRev
                ])
                showResetAllRulesConfirm = false
                ruleDrafts.removeAll()
                editingRuleGroupId = nil
                ruleMessage = "全部基础规则已恢复默认内容。"
                await loadSettings(preserveErrors: true)
            } catch {
                showResetAllRulesConfirm = false
                ruleError = error.localizedDescription
                await loadSettings(preserveErrors: true)
            }
        }
    }

    // MARK: Navigation Helpers for Dispatch / Reassign / Critic

    func jumpToDispatchForMember(_ member: MemberItem?, kind: String = "work") {
        inspectingRoleIndex = nil
        closeRailPanel()
        detailJobId = nil
        detailProjectId = nil
        draftComposerMode = "single"
        isComposerExpanded = true
        compareWork = false
        replaceJob = ""
        draftKind = kind
        if let m = member {
            draftMember = m.id
        } else {
            draftMember = ""
        }
        validateSelection()
        switchManagerTab(.tasks)
        onOpenManagerRequested?()
    }

    func jumpToDispatchForFailedJob(_ job: JobItem) {
        compareWork = false
        draftMember = ""
        detailJobId = nil
        draftComposerMode = "single"
        isComposerExpanded = true
        if ["work", "review", "critic", "blind"].contains(job.kind) {
            draftKind = job.kind
        }
        replaceJob = job.kind == "work" ? job.id : ""
        if !job.tier.isEmpty {
            draftTier = job.tier
        }
        validateSelection()
        switchManagerTab(.tasks)
        noticeMessage = "已展开手动派单：请点名替补成员并预览核对模型与费用，不会静默重发原工单。"
    }

    func prepareMergedCritic(fromJobs jobIds: [String], initialPrompt: String = "") {
        detailJobId = nil
        detailProjectId = nil
        draftComposerMode = "single"
        isComposerExpanded = true
        draftKind = "critic"
        draftMember = ""
        draftFromJobs = jobIds

        var authors = Set<String>()
        for jid in jobIds {
            if let j = state.jobs.first(where: { $0.id == jid }) {
                let w = j.served.isEmpty ? j.model : j.served
                if !w.isEmpty { authors.insert(w) }
                if !j.leadModel.isEmpty { authors.insert(j.leadModel) }
                for tok in j.author.components(separatedBy: CharacterSet(charactersIn: ",，、;； ")) {
                    let clean = tok.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !clean.isEmpty && clean.lowercased() != "unknown" && clean.lowercased() != "human" {
                        authors.insert(clean)
                    }
                }
            }
        }
        if let lead = currentLeadMember {
            authors.insert(lead.model.isEmpty ? lead.family : lead.model)
        }
        draftAuthor = "__multi__"
        draftSelectedAuthors = []
        draftCustomAuthor = authors.sorted().joined(separator:",")
        draftPrompt = initialPrompt
        validateSelection()
        switchManagerTab(.tasks)
        onOpenManagerRequested?()
        noticeMessage = "已准备合稿挑刺（关联 \(jobIds.count) 张工单），请填写目标与合并稿后预览派单。"
    }

    // MARK: Dispatch, Project, Assess & Retry Operations

    func previewOrder() {
        let promptText = draftPrompt.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !promptText.isEmpty, !isPreviewing else { return }

        let chosenKind = draftKind
        let replacement = replaceJob
        let comparison = replacement.isEmpty && compareWork && chosenKind == "work" && !draftMember.isEmpty
        let chosenMember = draftMember
        let chosenTier = ["light", "normal", "heavy"].contains(draftTier) ? draftTier : "normal"
        let chosenAuthor = chosenKind == "work" ? "human" : composedAuthorString
        let sealedDraft = draftLeadDraft.trimmingCharacters(in: .whitespacesAndNewlines)

        if chosenKind == "blind" && sealedDraft.isEmpty {
            actionError = "发起异构双盲前，请先填写并本地固定「主导的独立稿」（封存，不会发给另一方）。"
            return
        }

        let memberDisplay: String = {
            if chosenMember.isEmpty { return "按分工自动选择" }
            if let m = state.members.first(where: { $0.id == chosenMember }) {
                return "\(m.name)（请求模型：\(m.model.isEmpty ? "默认" : m.model)）"
            }
            return chosenMember
        }()

        let fromJobsSnapshot = (chosenKind == "critic") ? draftFromJobs.filter { !$0.isEmpty } : []

        isPreviewing = true
        actionError = nil

        Task {
            defer { isPreviewing = false }
            do {
                var payload: [String: Any] = [
                    "op": "preview",
                    "kind": chosenKind,
                    "prompt": promptText,
                    "member": chosenMember,
                    "parallel": comparison,
                    "replaceJob": replacement,
                    "tier": chosenTier,
                    "author": chosenAuthor
                ]
                if chosenKind == "blind" {
                    payload["leadDraft"] = sealedDraft
                }
                if chosenKind == "critic" && !fromJobsSnapshot.isEmpty {
                    payload["fromJobs"] = fromJobsSnapshot
                }
                let raw = try await CoreIPC.send(payload)
                guard let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any] else {
                    throw LegionCoreError.malformedResponse("预览结果无法解析")
                }
                let ticket = (obj["ticket"] as? String) ?? ""
                let summary = (obj["summary"] as? String) ?? ""
                guard !ticket.isEmpty else {
                    throw LegionCoreError.malformedResponse("核心未返回有效预览凭据 ticket")
                }
                guard summary.contains("\n\n实际发送全文\n") else {
                    throw LegionCoreError.malformedResponse("没有完整发送预览，已停止派单。")
                }
                let proposed = PreviewTicket(
                    ticket: ticket,
                    summary: summary,
                    kind: chosenKind,
                    requestedMemberName: memberDisplay,
                    promptPreview: String(promptText.prefix(120)),
                    sealedLeadDraft: chosenKind == "blind" ? sealedDraft : ""
                )
                if obj["configured"] as? Bool == true {
                    self.runOrder(proposed)
                } else {
                    self.pendingPreview = proposed
                }
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func previewProjectPart(project: ProjectItem, part: ProjectPartItem, memberId: String = "", tier: String = "normal") {
        let promptText = part.prompt.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !promptText.isEmpty, !isPreviewing else { return }
        let previousProjectSheet = detailProjectId ?? ""

        let memberDisplay: String = {
            if memberId.isEmpty { return "按执行分工自动选择" }
            if let m = state.members.first(where: { $0.id == memberId }) {
                return "\(m.name)（请求模型：\(m.model.isEmpty ? "默认" : m.model)）"
            }
            return memberId
        }()

        isPreviewing = true
        actionError = nil

        Task {
            defer { isPreviewing = false }
            do {
                var payload: [String: Any] = [
                    "op": "preview",
                    "kind": "work",
                    "project": project.id,
                    "part": part.id,
                    "prompt": promptText,
                    "tier": ["light", "normal", "heavy"].contains(tier) ? tier : "normal"
                ]
                if !memberId.isEmpty {
                    payload["member"] = memberId
                }
                let raw = try await CoreIPC.send(payload)
                guard let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any] else {
                    throw LegionCoreError.malformedResponse("子项预览结果无法解析")
                }
                let ticket = (obj["ticket"] as? String) ?? ""
                let summary = (obj["summary"] as? String) ?? ""
                guard !ticket.isEmpty else {
                    throw LegionCoreError.malformedResponse("核心未返回有效预览凭据 ticket")
                }
                self.detailProjectId = nil
                guard summary.contains("\n\n实际发送全文\n") else {
                    throw LegionCoreError.malformedResponse("没有完整发送预览，已停止派单。")
                }
                let proposed = PreviewTicket(
                    ticket: ticket,
                    summary: summary,
                    kind: "work",
                    requestedMemberName: memberDisplay,
                    promptPreview: String(promptText.prefix(120)),
                    projectTitle: project.title,
                    partTitle: part.title,
                    returnToProjectId: previousProjectSheet
                )
                if obj["configured"] as? Bool == true {
                    self.runOrder(proposed)
                } else {
                    self.pendingPreview = proposed
                }
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func retryPreviewJob(_ job: JobItem) {
        guard !isPreviewing else { return }
        let previousJobSheet = detailJobId ?? ""
        isPreviewing = true
        actionError = nil

        Task {
            defer { isPreviewing = false }
            do {
                let raw = try await CoreIPC.send([
                    "op": "retry_preview",
                    "id": job.id
                ])
                guard let obj = (try? JSONSerialization.jsonObject(with: raw, options: [])) as? [String: Any] else {
                    throw LegionCoreError.malformedResponse("返工预览结果无法解析")
                }
                let ticket = (obj["ticket"] as? String) ?? ""
                let summary = (obj["summary"] as? String) ?? ""
                guard !ticket.isEmpty else {
                    throw LegionCoreError.malformedResponse("核心未返回有效返工凭据 ticket")
                }
                self.detailJobId = nil
                guard summary.contains("\n\n实际发送全文\n") else {
                    throw LegionCoreError.malformedResponse("没有完整发送预览，已停止派单。")
                }
                let proposed = PreviewTicket(
                    ticket: ticket,
                    summary: summary,
                    kind: job.kind.isEmpty ? "work" : job.kind,
                    requestedMemberName: job.name.isEmpty ? job.model : job.name,
                    promptPreview: "返工 #\(job.id)",
                    isRetry: true,
                    returnToJobId: previousJobSheet
                )
                if obj["configured"] as? Bool == true {
                    self.runOrder(proposed)
                } else {
                    self.pendingPreview = proposed
                }
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func cancelPendingPreview() {
        guard let preview = pendingPreview else { return }
        Task { _ = try? await CoreIPC.send(["op": "discard_preview", "ticket": preview.ticket]) }
        let prevJob = preview.returnToJobId
        let prevProj = preview.returnToProjectId
        pendingPreview = nil
        if !prevJob.isEmpty {
            detailJobId = prevJob
        } else if !prevProj.isEmpty {
            detailProjectId = prevProj
        }
    }

    func confirmAndRunOrder(_ preview: PreviewTicket) {
        guard pendingPreview?.ticket == preview.ticket else { return }
        pendingPreview = nil
        runOrder(preview)
    }

    private func runOrder(_ preview: PreviewTicket) {
        if !preview.isRetry && preview.projectTitle.isEmpty {
            isComposerExpanded = false
            draftPrompt = ""
            compareWork = false
            replaceJob = ""
            if preview.kind == "blind" {
                draftLeadDraft = ""
            }
            if preview.kind == "critic" {
                draftFromJobs = []
            }
        }

        let flight = InFlightSubmission(
            id: preview.ticket,
            kind: preview.kind,
            promptSnippet: preview.promptPreview,
            startedAt: Date()
        )
        inFlightSubmissions.append(flight)

        Task {
            try? await Task.sleep(nanoseconds: 450_000_000)
            await refreshState()
        }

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
                    if let status = obj["status"] as? String, status == "待核查" || status == "已核查" {
                        noticeMessage = "收到迟到回执，请在原工单中核对。"
                    } else if let status = obj["status"] as? String, status == "异构未核实" {
                        noticeMessage = "已收到交回内容（实际服务型号未核实，请主导核对后验收）。"
                    } else {
                        noticeMessage = jobId.isEmpty ? "工单已交回，请主导核对验收。" : "工单 #\(jobId) 已交回，请在任务记录中核对验收。"
                    }
                }
                await refreshState()
            } catch {
                actionError = "工单执行返回错误：\(error.localizedDescription)"
                await refreshState()
            }
        }
    }

    func beginAssessJob(_ job: JobItem, decision: String) {
        detailProjectId = nil
        detailJobId = job.id
        isComposerExpanded = false
        assessmentEpoch = state.leadEpoch
        assessmentRev = state.rev
        assessmentReceipt = job.receipt
        assessingJobContext = AssessJobContext(jobId: job.id, decision: decision, evidence: "")
    }

    func submitAssessJob() {
        guard let ctx = assessingJobContext, !isSubmittingAssess else { return }
        let trimmed = ctx.evidence.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            actionError = "请填写" + ctx.placeholder + "。"
            return
        }
        isSubmittingAssess = true
        actionError = nil

        Task {
            defer { isSubmittingAssess = false }
            do {
                _ = try await CoreIPC.send([
                    "op": "assess",
                    "leadEpoch": assessmentEpoch,
                    "rev": assessmentRev,
                    "receipt": assessmentReceipt,
                    "id": ctx.jobId,
                    "decision": ctx.decision,
                    "evidence": trimmed
                ])
                self.assessingJobContext = nil
                self.noticeMessage = ctx.resultMessage
                await refreshState()
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func createProject() {
        guard !isCreatingProject else { return }
        let cleanTitle = projectDraftTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanTitle.isEmpty else {
            actionError = "请填写拆单计划标题。"
            return
        }
        let cleanedParts: [[String: String]] = projectDraftParts.compactMap { part in
            let t = part.title.trimmingCharacters(in: .whitespacesAndNewlines)
            let p = part.prompt.trimmingCharacters(in: .whitespacesAndNewlines)
            if t.isEmpty && p.isEmpty { return nil }
            return ["title": t, "prompt": p]
        }
        guard !cleanedParts.isEmpty else {
            actionError = "请至少填写一个子项的标题和要求。"
            return
        }
        if cleanedParts.contains(where: { ($0["title"] ?? "").isEmpty || ($0["prompt"] ?? "").isEmpty }) {
            actionError = "每个拆单子项均需同时填写子项标题与独立任务说明。"
            return
        }

        let draftEpoch = state.leadEpoch
        let draftRev = state.rev
        isCreatingProject = true
        actionError = nil

        Task {
            defer { isCreatingProject = false }
            do {
                let raw = try await CoreIPC.send([
                    "op": "create_project",
                    "leadEpoch": draftEpoch, "rev": draftRev,
                    "title": cleanTitle,
                    "parts": cleanedParts
                ])
                let created = try? JSONDecoder().decode(CreateProjectResult.self, from: raw)
                self.projectDraftTitle = ""
                self.projectDraftParts = [DraftProjectPart(), DraftProjectPart()]
                self.isComposerExpanded = false
                self.taskFilter = .all
                await refreshState()
                if let pid = created?.id, !pid.isEmpty {
                    self.detailProjectId = pid
                }
                self.noticeMessage = "已创建拆单计划「\(cleanTitle)」，尚未派单。"
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func beginAcceptProject(_ project: ProjectItem) {
        guard project.ready else { return }
        acceptProjectEvidence = ""
        acceptProjectText = ""
        detailProjectId = project.id
        detailJobId = nil
        isComposerExpanded = false
        projectEpoch = state.leadEpoch
        projectRev = state.rev
        mergeKey = project.mergeKey
        acceptingProjectId = project.id
    }

    func submitAcceptProject() {
        guard let pid = acceptingProjectId, !isSubmittingAcceptProject else { return }
        let finalText = acceptProjectText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !finalText.isEmpty else { actionError = "请先填写可交付的合稿正文。"; return }
        let trimmed = acceptProjectEvidence.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            actionError = "请填写合并核对记录与验收依据（必填）。"
            return
        }
        isSubmittingAcceptProject = true
        actionError = nil

        Task {
            defer { isSubmittingAcceptProject = false }
            do {
                _ = try await CoreIPC.send([
                    "op": "accept_project",
                    "deliverable": finalText,
                    "leadEpoch": projectEpoch,
                    "rev": projectRev,
                    "mergeKey": mergeKey,
                    "id": pid,
                    "evidence": trimmed
                ])
                self.acceptingProjectId = nil
                self.acceptProjectEvidence = ""
                self.acceptProjectText = ""
                self.noticeMessage = "拆单计划已完成合并核对与验收。"
                await refreshState()
            } catch {
                self.actionError = error.localizedDescription
            }
        }
    }

    func cancelJob(_ jobId: String) {
        guard jobActions.insert(jobId).inserted else { return }
        Task {
            defer { jobActions.remove(jobId) }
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

    func retrySave(_ job: JobItem, chooseFolder: Bool) {
        var request: [String: Any] = ["op": "save_reply", "id": job.id]
        if chooseFolder {
            let picker = NSOpenPanel()
            picker.canChooseFiles = false
            picker.canChooseDirectories = true
            picker.allowsMultipleSelection = false
            picker.prompt = "保存到这里"
            guard picker.runModal() == .OK, let url = picker.url else { return }
            request["folder"] = url.resolvingSymlinksInPath().path
        }
        Task {
            do {
                _ = try await CoreIPC.send(request)
                noticeMessage = "交回已保存，没有重新派单。"
                await refreshState()
            } catch { actionError = error.localizedDescription }
        }
    }

    func resolveJob(_ jobId: String) {
        guard jobActions.insert(jobId).inserted else { return }
        Task {
            defer { jobActions.remove(jobId) }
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

// MARK: - Shared UI Components, Asset Loaders & Solid Paper Select

@MainActor
enum LegionAssets {
    private static var cache: [String: NSImage?] = [:]

    static func optionalPNG(_ name: String) -> NSImage? {
        if let hit = cache[name] {
            return hit
        }
        let fm = FileManager.default
        if let url = Bundle.main.url(forResource: name, withExtension: "png"),
           let img = NSImage(contentsOf: url) {
            img.isTemplate = false
            cache[name] = img
            return img
        }
        let execDir = (Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments.first ?? "")).deletingLastPathComponent()
        let fallbacks = [
            execDir.appendingPathComponent("../Resources/\(name).png").standardized.path,
            execDir.appendingPathComponent("Resources/\(name).png").standardized.path,
            execDir.appendingPathComponent("../assets/\(name).png").standardized.path,
        ]
        for path in fallbacks where fm.isReadableFile(atPath: path) {
            if let img = NSImage(contentsOfFile: path) {
                img.isTemplate = false
                cache[name] = img
                return img
            }
        }
        cache[name] = Optional<NSImage>.none
        return nil
    }

    static func rolePNG(_ roleIndex: Int) -> NSImage? {
        switch roleIndex {
        case 0: return optionalPNG("Lead")
        case 1: return optionalPNG("Work")
        case 2: return optionalPNG("Review")
        default: return nil
        }
    }

    static func crewPNG() -> NSImage? {
        optionalPNG("Crew")
    }
}

enum LegionIcon {
    @MainActor
    static func image(size: CGFloat) -> NSImage {
        let base = LegionAssets.optionalPNG("Brand") ?? NSWorkspace.shared.icon(forFile: Bundle.main.bundlePath)
        let copy = (base.copy() as? NSImage) ?? base
        copy.size = NSSize(width: size, height: size)
        copy.isTemplate = false
        copy.accessibilityDescription = "河狸工坊"
        return copy
    }
}

struct BrandMarkView: View {
    var size: CGFloat = 22

    var body: some View {
        if let img = LegionAssets.optionalPNG("Brand") {
            Image(nsImage: img)
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: size, height: size)
                .accessibilityLabel("河狸工坊")
        } else {
            ZStack {
                RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
                    .fill(Theme.heroGoldBg)
                    .overlay(
                        RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
                            .stroke(Theme.heroGoldBorder, lineWidth: 1)
                    )
                Text("河")
                    .font(.system(size: max(10, size * 0.52), weight: .heavy))
                    .foregroundStyle(Theme.espresso)
            }
            .frame(width: size, height: size)
            .accessibilityLabel("河狸工坊")
        }
    }
}

struct RoleMedallionView: View {
    var roleIndex: Int
    var size: CGFloat = 48
    var isLive: Bool = false
    var hasAttention: Bool = false
    var isSelected: Bool = false
    var onDarkRail: Bool = false

    private var roleTitle: String {
        (0..<3).contains(roleIndex) ? PlanData.roleTitles[roleIndex] : "岗位"
    }

    private var beaverAccessorySymbol: String {
        switch roleIndex {
        case 0: return "crown.fill"
        case 1: return "pencil"
        default: return "eyeglasses"
        }
    }

    var body: some View {
        let pal = Theme.rolePalette(roleIndex)
        ZStack(alignment: .topTrailing) {
            ZStack {
                Circle()
                    .fill(pal.coin)
                if let img = LegionAssets.rolePNG(roleIndex) {
                    Image(nsImage: img)
                        .resizable()
                        .interpolation(.high)
                        .scaledToFill()
                        .frame(width: size, height: size)
                        .clipShape(Circle())
                } else {
                    // Clean readable text + symbol fallback when PNG is not yet provided
                    VStack(spacing: size <= 36 ? 0.5 : 1.5) {
                        Image(systemName: beaverAccessorySymbol)
                            .font(.system(size: max(9, size * 0.26), weight: .bold))
                            .foregroundStyle(pal.deepInk)
                        Text(roleTitle)
                            .font(.system(size: max(9, size * 0.24), weight: .heavy))
                            .foregroundStyle(pal.deepInk)
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)
                    }
                    .padding(2)
                }
            }
            .frame(width: size, height: size)
            .overlay(
                Circle()
                    .strokeBorder(onDarkRail ? Theme.rgb(0x38, 0x2B, 0x24) : pal.rim, lineWidth: onDarkRail ? 1.5 : 1.2)
            )
            .overlay(
                Circle()
                    .stroke(
                        isSelected ? pal.coin : (onDarkRail ? pal.rim.opacity(0.85) : Color.white.opacity(0.45)),
                        lineWidth: isSelected ? 2.4 : 1.0
                    )
                    .padding(isSelected ? -2.2 : (onDarkRail ? -1 : 0.8))
            )
            .shadow(color: Color.black.opacity(onDarkRail ? 0.18 : 0.07), radius: 2, y: 1)

            if isLive || hasAttention {
                let dotSize: CGFloat = size <= 36 ? 9.5 : 11
                Circle()
                    .fill(isLive ? Theme.rgb(0x86, 0xE3, 0xB7) : Theme.rgb(0xFF, 0xBB, 0x49))
                    .frame(width: dotSize, height: dotSize)
                    .overlay(
                        Circle()
                            .stroke(onDarkRail ? Theme.rgb(0x38, 0x2B, 0x24) : Theme.cardBg, lineWidth: 2)
                    )
                    .offset(x: 2, y: -1)
            }
        }
        .frame(width: size, height: size)
    }
}

struct CrewBannerView: View {
    var maxWidth: CGFloat = 205

    var body: some View {
        if let img = LegionAssets.crewPNG() {
            Image(nsImage: img)
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(maxWidth: maxWidth)
                .accessibilityLabel("河狸工坊团队横幅")
        } else {
            VStack(spacing: -8) {
                HStack(spacing: -8) {
                    RoleMedallionView(roleIndex: 1, size: 42)
                    RoleMedallionView(roleIndex: 0, size: 50)
                        .zIndex(1)
                    RoleMedallionView(roleIndex: 2, size: 42)
                }
                HStack(spacing: 6) {
                    BrandMarkView(size: 16)
                    Text("河狸工坊 · 三岗就位")
                        .font(.system(size: 12, weight: .bold))
                        .foregroundStyle(Theme.espresso)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .stroke(Theme.heroGoldBorder, lineWidth: 1.2)
                        )
                )
            }
            .padding(.vertical, 4)
            .frame(maxWidth: maxWidth)
            .accessibilityLabel("河狸工坊 · 主导、执行、评审三岗协作")
        }
    }
}

struct RoleBadgeTagView: View {
    let roleIndex: Int

    var body: some View {
        let pal = Theme.rolePalette(roleIndex)
        let title = (0..<3).contains(roleIndex) ? PlanData.roleTitles[roleIndex] : "岗位"
        HStack(spacing: 4) {
            Image(systemName: pal.symbol)
                .font(.system(size: 10.5, weight: .semibold))
            Text(title)
                .font(.system(size: 12.5, weight: .semibold))
        }
        .foregroundStyle(pal.badgeFg)
        .padding(.horizontal, 9)
        .padding(.vertical, 4.5)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(pal.badgeBg)
        )
        .fixedSize()
    }
}

struct DashedDividerView: View {
    var color: Color = Theme.dashedLine

    var body: some View {
        GeometryReader { geo in
            Path { path in
                path.move(to: CGPoint(x: 0, y: 0.5))
                path.addLine(to: CGPoint(x: geo.size.width, y: 0.5))
            }
            .stroke(color, style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        }
        .frame(height: 1)
    }
}

struct PhasePillView: View {
    let text: String

    var body: some View {
        let pair = Theme.phaseColors(text)
        Text(text.isEmpty ? "未知" : text)
            .font(.system(size: 12, weight: .semibold))
            .foregroundStyle(pair.fg)
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .background(Capsule(style: .continuous).fill(pair.bg))
            .fixedSize()
    }
}

struct PillSwitchView: View {
    var isOn: Bool
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack(alignment: isOn ? .trailing : .leading) {
                Capsule(style: .continuous)
                    .fill(isOn ? Theme.green : Theme.rgb(0xCF, 0xBF, 0xAA))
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
                        .fill(checked ? Theme.espresso : Theme.cardBg)
                        .frame(width: 19, height: 19)
                        .overlay(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .stroke(checked ? Theme.espresso : Theme.border, lineWidth: 1.4)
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

// MARK: - V19 Solid Opaque Cream Paper Select Dropdown

struct PaperSelectOption<Value: Hashable>: Identifiable, Equatable {
    var value: Value
    var label: String
    var subtitle: String = ""
    var isEnabled: Bool = true

    var id: Value { value }
}

fileprivate struct PaperDropdownEntry: Identifiable, Equatable {
    var index: Int
    var label: String
    var subtitle: String
    var isSelected: Bool
    var isEnabled: Bool

    var id: Int { index }
}

@MainActor
fileprivate final class PaperDropdownState: ObservableObject {
    @Published var entries: [PaperDropdownEntry] = []
    @Published var focusedIndex: Int = 0
    @Published var panelWidth: CGFloat = 240
    @Published var panelHeight: CGFloat = 160
    var onPick: ((Int) -> Void)?
    var onClose: (() -> Void)?
}

fileprivate final class PaperDropdownPanel: NSPanel {
    var onKeyHandler: ((NSEvent) -> Bool)?

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }

    override func keyDown(with event: NSEvent) {
        if let handler = onKeyHandler, handler(event) {
            return
        }
        super.keyDown(with: event)
    }

    override func cancelOperation(_ sender: Any?) {
        _ = onKeyHandler?(NSEvent.keyEvent(
            with: .keyDown,
            location: .zero,
            modifierFlags: [],
            timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: windowNumber,
            context: nil,
            characters: "\u{1b}",
            charactersIgnoringModifiers: "\u{1b}",
            isARepeat: false,
            keyCode: 53
        )!)
    }
}

fileprivate struct PaperDropdownMenuContentView: View {
    @ObservedObject var model: PaperDropdownState

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.vertical, showsIndicators: true) {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(model.entries) { entry in
                        let isFocused = (model.focusedIndex == entry.index)
                        Button {
                            guard entry.isEnabled else { return }
                            model.onPick?(entry.index)
                        } label: {
                            HStack(alignment: .center, spacing: 8) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(entry.label)
                                        .font(.system(size: 13.5, weight: entry.isSelected ? .semibold : .medium))
                                        .foregroundStyle(
                                            !entry.isEnabled
                                                ? Theme.textSub.opacity(0.55)
                                                : (entry.isSelected ? Theme.menuSelectedInk : Theme.espresso)
                                        )
                                        .fixedSize(horizontal: false, vertical: true)
                                    if !entry.subtitle.isEmpty {
                                        Text(entry.subtitle)
                                            .font(.system(size: 11.5))
                                            .foregroundStyle(Theme.textSub.opacity(entry.isEnabled ? 0.92 : 0.5))
                                            .fixedSize(horizontal: false, vertical: true)
                                    }
                                }
                                Spacer(minLength: 4)
                                if entry.isSelected {
                                    Image(systemName: "checkmark")
                                        .font(.system(size: 11.5, weight: .bold))
                                        .foregroundStyle(Theme.menuCheckInk)
                                }
                            }
                            .padding(.horizontal, 11)
                            .padding(.vertical, entry.subtitle.isEmpty ? 8 : 7)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(
                                RoundedRectangle(cornerRadius: 9, style: .continuous)
                                    .fill(
                                        entry.isSelected
                                            ? Theme.menuSelectedRow
                                            : (isFocused && entry.isEnabled ? Theme.menuHoverRow : Color.clear)
                                    )
                            )
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(!entry.isEnabled)
                        .id(entry.index)
                        .onHover { hovering in
                            if hovering && entry.isEnabled {
                                model.focusedIndex = entry.index
                            }
                        }
                    }
                }
                .padding(5)
            }
            .onChange(of: model.focusedIndex) { _, newIdx in
                proxy.scrollTo(newIdx, anchor: .center)
            }
            .onAppear {
                proxy.scrollTo(model.focusedIndex, anchor: .center)
            }
        }
        .frame(width: model.panelWidth, height: model.panelHeight)
        .background(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(Theme.menuPaperBg)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .strokeBorder(Theme.menuPaperBorder, lineWidth: 1)
        )
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .environment(\.colorScheme, .light)
    }
}

@MainActor
final class PaperDropdownManager: ObservableObject {
    static let shared = PaperDropdownManager()

    private final class WeakTrigger {
        weak var view: PaperTriggerNSView?
        init(_ view: PaperTriggerNSView) { self.view = view }
    }

    @Published private(set) var activeOwnerKey: String?
    @Published var hoveredOwnerKey: String?
    private var triggers: [String: WeakTrigger] = [:]
    private let state = PaperDropdownState()
    private var panel: PaperDropdownPanel?
    private weak var parentWindow: NSWindow?
    private weak var triggerView: NSView?
    private var localMonitor: Any?
    private var globalMonitor: Any?
    private var resignObserver: NSObjectProtocol?

    private init() {}

    fileprivate func registerTrigger(_ view: PaperTriggerNSView, forKey key: String) {
        triggers[key] = WeakTrigger(view)
    }

    fileprivate func anchorView(forKey key: String) -> PaperTriggerNSView? {
        triggers[key]?.view
    }

    fileprivate func toggle(
        ownerKey: String,
        anchorView: NSView,
        entries: [PaperDropdownEntry],
        initialFocus: Int,
        onPick: @escaping (Int) -> Void
    ) {
        if activeOwnerKey == ownerKey {
            close(restoreFocus: true)
        } else {
            open(ownerKey: ownerKey, anchorView: anchorView, entries: entries, initialFocus: initialFocus, onPick: onPick)
        }
    }

    fileprivate func open(
        ownerKey: String,
        anchorView: NSView,
        entries: [PaperDropdownEntry],
        initialFocus: Int,
        onPick: @escaping (Int) -> Void
    ) {
        close(restoreFocus: false)
        guard !entries.isEmpty, let hostWin = anchorView.window else { return }

        activeOwnerKey = ownerKey
        parentWindow = hostWin
        triggerView = anchorView

        let safeFocus: Int = {
            if entries.indices.contains(initialFocus) && entries[initialFocus].isEnabled {
                return initialFocus
            }
            return entries.first(where: \.isEnabled)?.index ?? 0
        }()

        state.entries = entries
        state.focusedIndex = safeFocus
        state.onPick = { [weak self] pickedIdx in
            self?.close(restoreFocus: true)
            onPick(pickedIdx)
        }
        state.onClose = { [weak self] in
            self?.close(restoreFocus: true)
        }

        let triggerRectInWin = anchorView.convert(anchorView.bounds, to: nil)
        let triggerScreenRect = hostWin.convertToScreen(triggerRectInWin)
        let screenFrame = (hostWin.screen ?? NSScreen.main)?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)

        let estimatedRowHeights = entries.reduce(CGFloat(10)) { acc, item in
            acc + (item.subtitle.isEmpty ? 37 : 53)
        }
        let spaceBelow = triggerScreenRect.minY - screenFrame.minY - 14
        let spaceAbove = screenFrame.maxY - triggerScreenRect.maxY - 14
        let openUpward = (spaceBelow < min(260, estimatedRowHeights)) && (spaceAbove > spaceBelow)

        let maxAllowedHeight = min(285, max(84, openUpward ? spaceAbove : spaceBelow))
        let pHeight = min(estimatedRowHeights, maxAllowedHeight)
        let pWidth = min(max(triggerScreenRect.width, 225), screenFrame.width - 24)
        let pX = min(max(screenFrame.minX + 12, triggerScreenRect.minX), screenFrame.maxX - pWidth - 12)
        let pY = openUpward ? (triggerScreenRect.maxY + 6) : (triggerScreenRect.minY - 6 - pHeight)

        state.panelWidth = pWidth
        state.panelHeight = pHeight

        let dropdown: PaperDropdownPanel
        if let existing = panel {
            dropdown = existing
        } else {
            let p = PaperDropdownPanel(
                contentRect: NSRect(x: pX, y: pY, width: pWidth, height: pHeight),
                styleMask: [.borderless],
                backing: .buffered,
                defer: false
            )
            p.isOpaque = false
            p.backgroundColor = .clear
            p.hasShadow = true
            p.level = .popUpMenu
            p.hidesOnDeactivate = true
            p.isReleasedWhenClosed = false
            p.appearance = NSAppearance(named: .aqua)
            let host = FirstMouseHostingView(rootView: PaperDropdownMenuContentView(model: state))
            host.sizingOptions = []
            p.contentView = host
            self.panel = p
            dropdown = p
        }

        dropdown.onKeyHandler = { [weak self] event in
            self?.handleKeyEvent(event) ?? false
        }
        dropdown.setFrame(NSRect(x: pX, y: pY, width: pWidth, height: pHeight), display: true)
        dropdown.invalidateShadow()
        hostWin.addChildWindow(dropdown, ordered: .above)
        dropdown.makeKeyAndOrderFront(nil)

        installMonitors(for: dropdown)
    }

    func close(restoreFocus: Bool = false) {
        removeMonitors()
        let prevTrigger = triggerView
        let prevParent = parentWindow
        activeOwnerKey = nil
        triggerView = nil
        parentWindow = nil

        if let dropdown = panel {
            if let parent = dropdown.parent {
                parent.removeChildWindow(dropdown)
            }
            dropdown.orderOut(nil)
        }
        if restoreFocus, let win = prevParent {
            win.makeKey()
            if let tv = prevTrigger, tv.acceptsFirstResponder {
                win.makeFirstResponder(tv)
            }
        }
    }

    private func moveFocus(delta: Int, toEdge: Bool = false) {
        let enabledIndices = state.entries.filter(\.isEnabled).map(\.index)
        guard !enabledIndices.isEmpty else { return }
        if toEdge {
            state.focusedIndex = delta < 0 ? enabledIndices.first! : enabledIndices.last!
            return
        }
        if let pos = enabledIndices.firstIndex(of: state.focusedIndex) {
            let nextPos = min(max(0, pos + delta), enabledIndices.count - 1)
            state.focusedIndex = enabledIndices[nextPos]
        } else {
            state.focusedIndex = enabledIndices.first!
        }
    }

    private func handleKeyEvent(_ event: NSEvent) -> Bool {
        switch event.keyCode {
        case 53: // Escape
            close(restoreFocus: true)
            return true
        case 48: // Tab
            close(restoreFocus: true)
            return false
        case 125: // Down Arrow
            moveFocus(delta: 1)
            return true
        case 126: // Up Arrow
            moveFocus(delta: -1)
            return true
        case 115: // Home
            moveFocus(delta: -1, toEdge: true)
            return true
        case 119: // End
            moveFocus(delta: 1, toEdge: true)
            return true
        case 36, 76, 49: // Return, Enter, Space
            let idx = state.focusedIndex
            if state.entries.indices.contains(idx) && state.entries[idx].isEnabled {
                state.onPick?(idx)
            }
            return true
        default:
            return false
        }
    }

    private func installMonitors(for dropdown: PaperDropdownPanel) {
        localMonitor = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown, .otherMouseDown, .keyDown]) { [weak self, weak dropdown] event in
            guard let self, let dropdown, self.activeOwnerKey != nil else { return event }
            if event.type == .keyDown {
                if self.handleKeyEvent(event) {
                    return nil
                }
                return event
            }
            if event.window !== dropdown {
                if let tv = self.triggerView, let win = tv.window, event.window === win {
                    let pt = tv.convert(event.locationInWindow, from: nil)
                    if tv.bounds.contains(pt) {
                        return event
                    }
                }
                self.close(restoreFocus: false)
            }
            return event
        }
        globalMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown, .otherMouseDown]) { [weak self] _ in
            Task { @MainActor in
                self?.close(restoreFocus: false)
            }
        }
        resignObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.didResignActiveNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.close(restoreFocus: false)
            }
        }
    }

    private func removeMonitors() {
        if let localMonitor {
            NSEvent.removeMonitor(localMonitor)
            self.localMonitor = nil
        }
        if let globalMonitor {
            NSEvent.removeMonitor(globalMonitor)
            self.globalMonitor = nil
        }
        if let resignObserver {
            NotificationCenter.default.removeObserver(resignObserver)
            self.resignObserver = nil
        }
    }
}

fileprivate final class PaperTriggerNSView: NSView {
    var ownerKey: String = ""
    var onActivate: ((PaperTriggerNSView) -> Void)?
    var isControlEnabled: Bool = true

    override var acceptsFirstResponder: Bool { isControlEnabled }

    override func keyDown(with event: NSEvent) {
        guard isControlEnabled else {
            super.keyDown(with: event)
            return
        }
        switch event.keyCode {
        case 36, 76, 49, 125, 126: // Return, Enter, Space, Down, Up
            onActivate?(self)
        default:
            super.keyDown(with: event)
        }
    }
}

fileprivate struct PaperSelectAnchorBridge: NSViewRepresentable {
    var ownerKey: String
    var isEnabled: Bool
    var onActivate: (PaperTriggerNSView) -> Void

    func makeNSView(context: Context) -> PaperTriggerNSView {
        let v = PaperTriggerNSView()
        v.ownerKey = ownerKey
        v.isControlEnabled = isEnabled
        v.onActivate = onActivate
        PaperDropdownManager.shared.registerTrigger(v, forKey: ownerKey)
        return v
    }

    func updateNSView(_ nsView: PaperTriggerNSView, context: Context) {
        nsView.ownerKey = ownerKey
        nsView.isControlEnabled = isEnabled
        nsView.onActivate = onActivate
        PaperDropdownManager.shared.registerTrigger(nsView, forKey: ownerKey)
    }
}

struct PaperSelect<Value: Hashable>: View {
    let controlID: String
    let title: String
    @Binding var selection: Value
    let options: [PaperSelectOption<Value>]
    var placeholder: String = "请选择"
    var isDisabled: Bool = false

    @ObservedObject private var manager = PaperDropdownManager.shared

    init(
        id: String? = nil,
        title: String,
        selection: Binding<Value>,
        options: [PaperSelectOption<Value>],
        placeholder: String = "请选择",
        isDisabled: Bool = false
    ) {
        self.controlID = id ?? title
        self.title = title
        self._selection = selection
        self.options = options
        self.placeholder = placeholder
        self.isDisabled = isDisabled
    }

    private var isOpen: Bool {
        manager.activeOwnerKey == controlID
    }

    private var isHovered: Bool {
        manager.hoveredOwnerKey == controlID
    }

    private var effectiveDisabled: Bool {
        isDisabled || options.isEmpty
    }

    private var selectedOption: PaperSelectOption<Value>? {
        options.first(where: { $0.value == selection })
    }

    private var displayLabel: String {
        selectedOption?.label ?? placeholder
    }

    private func triggerDropdown(from explicitView: PaperTriggerNSView?) {
        guard !effectiveDisabled, let anchor = explicitView ?? manager.anchorView(forKey: controlID) else { return }
        let entries = options.enumerated().map { idx, opt in
            PaperDropdownEntry(
                index: idx,
                label: opt.label,
                subtitle: opt.subtitle,
                isSelected: opt.value == selection,
                isEnabled: opt.isEnabled
            )
        }
        let currentIdx = options.firstIndex(where: { $0.value == selection }) ?? 0
        manager.toggle(ownerKey: controlID, anchorView: anchor, entries: entries, initialFocus: currentIdx) { pickedIdx in
            guard options.indices.contains(pickedIdx) else { return }
            selection = options[pickedIdx].value
        }
    }

    var body: some View {
        Button {
            triggerDropdown(from: nil)
        } label: {
            HStack(spacing: 8) {
                Text(displayLabel)
                    .font(.system(size: 13.5, weight: .medium))
                    .foregroundStyle(effectiveDisabled ? Theme.textSub : Theme.espresso)
                    .lineLimit(1)
                    .truncationMode(.tail)
                Spacer(minLength: 4)
                Image(systemName: isOpen ? "chevron.up" : "chevron.down")
                    .font(.system(size: 10.5, weight: .bold))
                    .foregroundStyle(Theme.selectChevron.opacity(effectiveDisabled ? 0.5 : 1.0))
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 9)
            .frame(minHeight: 38)
            .background(
                PaperSelectAnchorBridge(ownerKey: controlID, isEnabled: !effectiveDisabled) { view in
                    triggerDropdown(from: view)
                }
            )
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(
                        effectiveDisabled
                            ? Theme.selectDisabledBg
                            : ((isOpen || isHovered) ? Theme.selectHoverBg : Theme.selectBg)
                    )
            )
            .overlay(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .strokeBorder(
                        !effectiveDisabled && (isOpen || isHovered)
                            ? Theme.selectActiveBorder
                            : Theme.selectBorder,
                        lineWidth: 1
                    )
            )
            .overlay(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .stroke(isOpen ? Theme.selectFocusRing : Color.clear, lineWidth: 2.5)
                    .padding(-2)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(effectiveDisabled)
        .opacity(effectiveDisabled ? 0.74 : 1.0)
        .onHover { hovering in
            if hovering {
                manager.hoveredOwnerKey = controlID
            } else if manager.hoveredOwnerKey == controlID {
                manager.hoveredOwnerKey = nil
            }
        }
        .onDisappear {
            if manager.activeOwnerKey == controlID {
                manager.close()
            }
            if manager.hoveredOwnerKey == controlID {
                manager.hoveredOwnerKey = nil
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(title)
        .accessibilityValue(displayLabel)
        .accessibilityAddTraits(.isButton)
    }
}

// MARK: - Floating panel

private enum RailMetrics {
    static let compactShort: CGFloat = 54
    static let compactLong: CGFloat = 310
    static let expandedVertW: CGFloat = 142
    static let expandedHorizW: CGFloat = 468
    static let medallionSize: CGFloat = 34
    static let popoverWidth: CGFloat = 354
    static let popoverGap: CGFloat = 9
    static let edgeInset: CGFloat = 12

    static func barSize(edge: SidebarEdge, compact: Bool, visible: NSRect) -> NSSize {
        if edge.isHorizontal {
            let w = compact ? compactLong : expandedHorizW
            return NSSize(width: min(w, max(260, visible.width - 16)), height: compactShort)
        }
        let w = compact ? compactShort : expandedVertW
        return NSSize(width: w, height: min(compactLong, max(250, visible.height - 16)))
    }
}

struct FloatingWidgetView: View {
    @ObservedObject var store: LegionStore

    private var isHoriz: Bool { store.railEdge.isHorizontal }
    private var isDimmed: Bool {
        store.railDimWhenIdle && store.railPanelMode == nil && !store.railIsHovered && store.runningJobsCount == 0
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 27, style: .continuous)
        Group {
            if isHoriz {
                HStack(spacing: store.railCompact ? 6 : 8) { railContent }
                    .padding(.horizontal, 8)
            } else {
                VStack(spacing: 6) { railContent }
                    .padding(.vertical, 8)
                    .padding(.horizontal, store.railCompact ? 0 : 8)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(shape.fill(LinearGradient(
            colors: [Theme.railGradTop, Theme.railGradBottom],
            startPoint: isHoriz ? .leading : .top,
            endPoint: isHoriz ? .trailing : .bottom
        )))
        .overlay(shape.strokeBorder(Color.white.opacity(0.14), lineWidth: 1).allowsHitTesting(false))
        .clipShape(shape)
        .opacity(isDimmed ? 0.58 : 1.0)
        .animation(store.railReduceMotion ? nil : .easeInOut(duration: 0.16), value: isDimmed)
        .environment(\.colorScheme, .dark)
    }

    @ViewBuilder private var railContent: some View {
        gripHandle
        brandButton
        ForEach(0..<3, id: \.self) { roleButton($0) }
        Rectangle()
            .fill(Color.white.opacity(0.14))
            .frame(width: isHoriz ? 1 : (store.railCompact ? 22 : 116), height: isHoriz ? 22 : 1)
        utilButton(mode: .inbox, icon: "tray", label: "收件箱",
                   badge: store.effectivePendingCount,
                   dot: store.effectivePendingCount == 0 && store.effectiveAttentionCount > 0,
                   tip: "收件箱 · \(store.inboxSummary)")
        utilButton(mode: .quota, icon: "chart.pie", label: "额度", badge: 0, dot: false, tip: "额度")
        utilButton(mode: .settings, icon: "gearshape", label: "设置", badge: 0, dot: false, tip: "侧栏设置")
    }

    private var gripHandle: some View {
        let dots = ForEach(0..<4, id: \.self) { _ in
            Circle().fill(Theme.railInk.opacity(0.45)).frame(width: 3, height: 3)
        }
        return Group {
            if isHoriz { VStack(spacing: 3) { dots } } else { HStack(spacing: 3) { dots } }
        }
        .frame(width: isHoriz ? 14 : (store.railCompact ? 36 : 116), height: isHoriz ? 34 : 12)
        .contentShape(Rectangle())
        .onTapGesture { store.panel?.clickHeader() }
        .help("拖动可停靠四边，点击展开或收起")
    }

    private var brandButton: some View {
        Button {
            store.closeRailPanel()
            store.openManagerWindow(targetTab: store.isTeamConfigured ? .overview : .setup)
        } label: {
            HStack(spacing: 7) {
                BrandMarkView(size: 26)
                if !store.railCompact && !isHoriz {
                    Text("河狸工坊")
                        .font(.system(size: 12, weight: .bold))
                        .foregroundStyle(Theme.railInk)
                        .lineLimit(1)
                    Spacer(minLength: 0)
                }
            }
            .frame(maxWidth: (!store.railCompact && !isHoriz) ? .infinity : nil)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("打开河狸工坊")
    }

    private func roleButton(_ idx: Int) -> some View {
        let snap = store.roleSnapshot(for: idx)
        let mode = SidebarPanelMode.role(idx)
        let extra = max(0, snap.acceptedMembers.count - 1)
        let shortName: String = {
            if let m = snap.displayedMember {
                let n = m.name.isEmpty ? (m.model.isEmpty ? "成员" : m.model) : m.name
                return extra > 0 ? "\(n) +\(extra)" : n
            }
            return idx == 1 && store.isTeamConfigured ? "自动分配" : "待配置"
        }()
        let tip: String = {
            if let m = snap.displayedMember {
                let more = extra > 0 ? " 等\(snap.acceptedMembers.count)位" : ""
                let mod = m.model.isEmpty || m.model == m.name ? "" : " · \(m.model)"
                return "\(snap.roleTitle)：\(m.name)\(more)\(mod)（\(snap.statusText)）"
            }
            return "\(snap.roleTitle)：\(shortName)（\(snap.statusText)）"
        }()

        return Button { toggleTrigger(mode) } label: {
            HStack(spacing: isHoriz ? 5 : 7) {
                ZStack(alignment: .bottomTrailing) {
                    RoleMedallionView(
                        roleIndex: idx,
                        size: RailMetrics.medallionSize,
                        isLive: snap.isWorking,
                        hasAttention: snap.needsAttention,
                        isSelected: store.railPanelMode == mode,
                        onDarkRail: true
                    )
                    .animation(store.railReduceMotion ? nil : .easeInOut(duration: 0.16), value: store.railPanelMode == mode)
                    if extra > 0 && store.railCompact {
                        Text("+\(extra)")
                            .font(.system(size: 8.5, weight: .heavy).monospacedDigit())
                            .foregroundStyle(Theme.espresso)
                            .padding(.horizontal, 3.5).padding(.vertical, 1)
                            .background(Capsule().fill(Theme.railGold))
                            .offset(x: 3, y: 2)
                    }
                }
                if !store.railCompact {
                    VStack(alignment: .leading, spacing: 1) {
                        if !isHoriz {
                            Text(snap.roleTitle)
                                .font(.system(size: 9.5, weight: .semibold))
                                .foregroundStyle(Theme.railInk.opacity(0.65))
                        }
                        Text(shortName)
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(Theme.railInk)
                            .lineLimit(1)
                    }
                    .frame(maxWidth: isHoriz ? 52 : .infinity, alignment: .leading)
                }
            }
            .padding(.horizontal, !store.railCompact && !isHoriz ? 2 : 0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .background(RailTarget(mode: mode))
        .accessibilityLabel(tip)
    }

    private func utilButton(mode: SidebarPanelMode, icon: String, label: String, badge: Int, dot: Bool, tip: String) -> some View {
        let active = store.railPanelMode == mode
        return Button { toggleTrigger(mode) } label: {
            HStack(spacing: 7) {
                ZStack(alignment: .topTrailing) {
                    Image(systemName: icon)
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundStyle(active ? Theme.railGold : Theme.railInk.opacity(0.86))
                        .frame(width: 28, height: 26)
                        .background(RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(active ? Color.white.opacity(0.14) : Color.clear))
                    if badge > 0 {
                        Text(badge > 99 ? "99+" : "\(badge)")
                            .font(.system(size: 9, weight: .heavy).monospacedDigit())
                            .foregroundStyle(Theme.espresso)
                            .padding(.horizontal, 4).padding(.vertical, 1)
                            .background(Capsule().fill(Theme.railGold))
                            .offset(x: 3, y: -3)
                    } else if dot {
                        Circle().fill(Theme.railGold).frame(width: 6, height: 6).offset(x: 1, y: -1)
                    }
                }
                if !store.railCompact && !isHoriz {
                    Text(label).font(.system(size: 11.5, weight: .medium)).foregroundStyle(Theme.railInk)
                    Spacer(minLength: 0)
                }
            }
            .frame(maxWidth: (!store.railCompact && !isHoriz) ? .infinity : nil)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .background(RailTarget(mode: mode))
        .accessibilityLabel(tip)
    }

    private func toggleTrigger(_ mode: SidebarPanelMode) {
        if store.railPanelMode == mode && store.railPanelPinned {
            store.closeRailPanel()
        } else {
            store.showRailPanel(mode, pinned: true)
        }
    }
}

struct RailPopoverView: View {
    @ObservedObject var store: LegionStore

    private var mergedSources: [SourceItem] {
        var seen = Set<String>()
        return store.state.sources.filter { src in
            let key = src.id.isEmpty ? (src.name.isEmpty ? src.kind : src.name) : src.id
            return seen.insert(key).inserted
        }
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 18, style: .continuous)
        if let mode = store.railPanelMode {
            let meta = headerMeta(for: mode)
            VStack(spacing: 0) {
                HStack(alignment: .center, spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(meta.0).font(.system(size: 17, weight: .heavy)).foregroundStyle(Theme.textMain)
                        Text(meta.1).font(.system(size: 12)).foregroundStyle(Theme.textSub).lineLimit(1)
                    }
                    Spacer()
                    Button { store.showRailPanel(mode, pinned: !store.railPanelPinned) } label: {
                        Image(systemName: store.railPanelPinned ? "pin.fill" : "pin")
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(store.railPanelPinned ? Theme.accent : Theme.textSub)
                            .frame(width: 26, height: 26)
                    }.buttonStyle(.plain).help(store.railPanelPinned ? "取消固定" : "固定面板")
                    Button { store.closeRailPanel() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(Theme.textSub)
                            .frame(width: 26, height: 26)
                    }.buttonStyle(.plain).help("收起 (Esc)")
                }
                .padding(.horizontal, 16)
                .frame(height: 54)

                ScrollView(.vertical, showsIndicators: true) {
                    popoverBody(for: mode)
                        .id(mode.tagKey)
                        .padding(.horizontal, 16)
                        .padding(.bottom, 12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .background(GeometryReader { proxy in
                            Color.clear
                                .onChange(of: proxy.size.height, initial: true) { _, h in
                                    guard h > 0 else { return }
                                    DispatchQueue.main.async {
                                        if store.railPanelMode == mode {
                                            store.panel?.measure(h + 54 + (mode == .settings ? 42 : 0))
                                        }
                                    }
                                }
                        })
                }
                if mode == .settings {
                    Rectangle().fill(Theme.line).frame(height: 1)
                    Button("打开河狸工坊 →") {
                        store.closeRailPanel()
                        store.openManagerWindow()
                    }
                    .buttonStyle(.plain).font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.accent).frame(maxWidth: .infinity, minHeight: 41)
                    .background(Theme.railFootBg)
                }
            }
            .background(shape.fill(Theme.railPanelMilk))
            .overlay(shape.strokeBorder(Theme.railPanelBorder, lineWidth: 1).allowsHitTesting(false))
            .clipShape(shape)
            .environment(\.colorScheme, .light)
        }
    }

    private func headerMeta(for mode: SidebarPanelMode) -> (String, String) {
        switch mode {
        case .role(let idx):
            let snap = store.roleSnapshot(for: idx)
            let extra = snap.acceptedMembers.count > 1 ? " · \(snap.acceptedMembers.count) 位接单" : ""
            return (snap.roleTitle, snap.statusText + extra)
        case .inbox:
            let att = store.effectiveAttentionCount > 0 ? " · 需处理 \(store.effectiveAttentionCount)" : ""
            return ("收件箱", store.inboxSummary + att)
        case .quota:
            return ("额度", "只读缓存 · 同来源合并")
        case .settings:
            return ("侧栏设置", "停靠 \(store.railEdge.title) · 自动保存")
        }
    }

    @ViewBuilder private func popoverBody(for mode: SidebarPanelMode) -> some View {
        switch mode {
        case .role(let idx): roleBody(idx)
        case .inbox: inboxBody
        case .quota: quotaBody
        case .settings: settingsBody
        }
    }

    private func roleBody(_ idx: Int) -> some View {
        let snap = store.roleSnapshot(for: idx)
        let dispName: String = {
            if let m = snap.displayedMember {
                let n = m.name.isEmpty ? (m.model.isEmpty ? "未命名成员" : m.model) : m.name
                return snap.acceptedMembers.count > 1 ? "\(n) 等 \(snap.acceptedMembers.count) 个" : n
            }
            return idx == 1 && store.isTeamConfigured ? "按规则自动分配" : "待配置"
        }()
        let subInfo: String = {
            guard let m = snap.displayedMember else { return "前往分工配置选定模型" }
            let src = store.sourceDisplayName(for: m.source)
            return (m.model.isEmpty || m.model == m.name) ? src : "\(src) · \(m.model)"
        }()
        let roleSummary = ["定方向、拆单、合并和验收", "独立完成任务，交回成果", "审稿、双盲和独立挑刺"][idx]

        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 11) {
                RoleMedallionView(roleIndex: idx, size: 42, isLive: snap.isWorking, hasAttention: snap.needsAttention)
                VStack(alignment: .leading, spacing: 2) {
                    Text(dispName).font(.system(size: 15, weight: .bold)).foregroundStyle(Theme.textMain).lineLimit(1)
                    Text(subInfo).font(.system(size: 12)).foregroundStyle(Theme.textSub).lineLimit(2)
                    if snap.acceptedMembers.count > 1 {
                        Text("接单：" + snap.acceptedMembers.map(\.name).joined(separator: "、"))
                            .font(.system(size: 11)).foregroundStyle(Theme.accent).lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(11)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.headBg))

            if !snap.temporaryReason.isEmpty {
                Text("默认\(snap.roleTitle)：\(snap.baseMember?.name ?? "未设")。\(snap.temporaryReason)")
                    .font(.system(size: 12)).foregroundStyle(Theme.warnText)
                    .padding(9).frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.warnBg))
            } else {
                Text(roleSummary)
                    .font(.system(size: 12.5)).foregroundStyle(Theme.textSub)
            }

            if let live = snap.inFlightJobs.first {
                HStack(spacing: 6) {
                    Text("当前进度").font(.system(size: 12, weight: .medium)).foregroundStyle(Theme.textSub)
                    PhasePillView(text: live.effectivePhase)
                    Spacer()
                    if snap.inFlightJobs.count > 1 {
                        Text("共 \(snap.inFlightJobs.count) 单进行中").font(.system(size: 11.5)).foregroundStyle(Theme.textSub)
                    }
                }
            }

            HStack(spacing: 8) {
                Button("更换\(snap.roleTitle)") {
                    store.closeRailPanel()
                    store.openManagerWindow(targetTab: .setup)
                    store.startPlan(mode: "manual", focusRoleIndex: idx)
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold)).foregroundStyle(Theme.textMain)
                .frame(maxWidth: .infinity).padding(.vertical, 8)
                .background(Capsule().fill(Theme.cardBg).overlay(Capsule().stroke(Theme.border, lineWidth: 1)))

                if idx != 0 {
                    Button(idx == 2 ? "请它审稿" : "派给它做") {
                        store.jumpToDispatchForMember(snap.displayedMember, kind: idx == 2 ? "review" : "work")
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .bold)).foregroundStyle(Color.white)
                    .frame(maxWidth: .infinity).padding(.vertical, 8)
                    .background(Capsule().fill(Theme.espresso))
                    .disabled(store.isGloballyPaused)
                }
            }
        }
    }

    private var inboxBody: some View {
        let pendingJobs = store.state.jobs.filter(\.isAwaitingAssessment)
        let readyProjects = store.state.projects.filter { $0.ready && !$0.isAccepted }
        let attentionJobs = store.state.jobs.filter(\.needsAttention)
        return VStack(alignment: .leading, spacing: 8) {
            if pendingJobs.isEmpty && readyProjects.isEmpty && attentionJobs.isEmpty {
                Text("暂无待验收或需处理工单。")
                    .font(.system(size: 12.5)).foregroundStyle(Theme.textSub)
                    .frame(maxWidth: .infinity, alignment: .center).padding(.vertical, 14)
            } else {
                ForEach(Array(readyProjects.prefix(2))) { proj in
                    HStack(spacing: 8) {
                        Button {
                            store.closeRailPanel()
                            store.detailJobId = nil
                            store.isComposerExpanded = false
                            store.detailProjectId = proj.id
                            store.openManagerWindow(targetTab: .tasks)
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(proj.title.isEmpty ? "拆单计划 #\(proj.id)" : proj.title)
                                    .font(.system(size: 13, weight: .semibold)).foregroundStyle(Theme.textMain).lineLimit(1)
                                Text("拆单计划 · 共 \(proj.parts.count) 项子任务")
                                    .font(.system(size: 11.5)).foregroundStyle(Theme.textSub).lineLimit(1)
                            }.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                        }.buttonStyle(.plain)
                        Button("验收") {
                            store.closeRailPanel()
                            store.beginAcceptProject(proj)
                            store.openManagerWindow(targetTab: .tasks)
                        }
                        .buttonStyle(.plain).font(.system(size: 11.5, weight: .bold)).foregroundStyle(Color.white)
                        .padding(.horizontal, 10).padding(.vertical, 4).background(Capsule().fill(Theme.espresso))
                    }
                    .padding(10).background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.headBg))
                }
                ForEach(Array(pendingJobs.prefix(4))) { job in
                    VStack(alignment: .leading, spacing: 6) {
                        taskRow(job)
                        HStack(spacing: 6) {
                            Spacer()
                            Button("返工") {
                                store.closeRailPanel()
                                store.openManagerWindow(targetTab: .tasks)
                                store.beginAssessJob(job, decision: "rework")
                            }
                            .buttonStyle(.plain).font(.system(size: 11.5, weight: .semibold)).foregroundStyle(Theme.textMain)
                            .padding(.horizontal, 10).padding(.vertical, 4)
                            .background(Capsule().fill(Theme.cardBg).overlay(Capsule().stroke(Theme.border, lineWidth: 1)))
                            Button("验收") {
                                store.closeRailPanel()
                                store.openManagerWindow(targetTab: .tasks)
                                store.beginAssessJob(job, decision: "accept")
                            }
                            .buttonStyle(.plain).font(.system(size: 11.5, weight: .bold)).foregroundStyle(Color.white)
                            .padding(.horizontal, 10).padding(.vertical, 4).background(Capsule().fill(Theme.espresso))
                        }
                    }
                    .padding(10).background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.headBg))
                }
                if !attentionJobs.isEmpty {
                    DashedDividerView()
                    Text("需处理 (\(attentionJobs.count))").font(.system(size: 12, weight: .bold)).foregroundStyle(Theme.warnText)
                    ForEach(Array(attentionJobs.prefix(3))) { job in taskRow(job) }
                }
            }
            Button {
                openTasks(.all)
            } label: {
                Text("查看全部工单")
                    .font(.system(size: 12.5, weight: .semibold)).foregroundStyle(Theme.textMain)
                    .frame(maxWidth: .infinity).padding(.vertical, 7)
                    .background(Capsule().fill(Theme.cardBg).overlay(Capsule().stroke(Theme.border, lineWidth: 1)))
            }.buttonStyle(.plain).padding(.top, 2)
        }
    }

    private var quotaBody: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let qErr = store.quotaRefreshError, store.isRefreshQueryBlocked {
                HStack(alignment: .top, spacing: 8) {
                    Text(qErr)
                        .font(.system(size: 11.5))
                        .foregroundStyle(Theme.warnText)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 4)
                    Button(store.isRetryingAllQuota ? "重试中" : "手动重试") {
                        Task { await store.manualRetryAllQuotaRefresh() }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                    .disabled(store.isRetryingAllQuota)
                }
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.warnBg))
            }
            if mergedSources.isEmpty {
                Text("暂无已连接来源。").font(.system(size: 12.5)).foregroundStyle(Theme.textSub).padding(.vertical, 10)
            } else {
                ForEach(mergedSources) { src in
                    let isRetrying = store.retryingSourceIds.contains(src.id)
                    let updatedText = (src.checked != nil) ? "上次更新：\(Theme.formatTimestamp(src.checked))" : "上次更新：暂无记录"
                    let reasonText = src.refreshReason.trimmingCharacters(in: .whitespacesAndNewlines)
                    HStack(spacing: 11) {
                        QuotaRingView(percent: Theme.parsePercent(src.quota), quotaText: src.quota, size: 40)
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(src.name.isEmpty ? src.kind : src.name)
                                    .font(.system(size: 13.5, weight: .bold)).foregroundStyle(Theme.textMain).lineLimit(1)
                                Spacer()
                                Text("并发 \(src.limit)").font(.system(size: 11)).foregroundStyle(Theme.textSub)
                            }
                            Text(src.quota.isEmpty ? "未知" : src.quota)
                                .font(.system(size: 12)).foregroundStyle(Theme.textSub)
                                .fixedSize(horizontal: false, vertical: true)
                            if src.refreshBlocked {
                                HStack(spacing: 6) {
                                    Text((reasonText.isEmpty ? "权限受限，已暂停自动刷新" : reasonText) + " · " + updatedText)
                                        .font(.system(size: 11))
                                        .foregroundStyle(Theme.warnText)
                                        .fixedSize(horizontal: false, vertical: true)
                                    Spacer(minLength: 4)
                                    Button(isRetrying ? "重试中" : "手动重试") {
                                        Task { await store.manualRetrySourceQuota(sourceId: src.id) }
                                    }
                                    .buttonStyle(.plain)
                                    .font(.system(size: 11, weight: .semibold))
                                    .foregroundStyle(Theme.accent)
                                    .disabled(isRetrying)
                                }
                            } else if src.checked != nil {
                                Text(updatedText)
                                    .font(.system(size: 11))
                                    .foregroundStyle(Theme.textSub)
                            }
                        }
                    }
                    .padding(10).background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Theme.headBg))
                }
            }
            Text("仅读取现有缓存状态，不额外发查询或测试单；无明确总额分母时不伪造比例。")
                .font(.system(size: 11)).foregroundStyle(Theme.textSub)
            Button("查看额度明细") {
                store.closeRailPanel()
                store.openManagerWindow(targetTab: .overview)
                store.showQuotaSheet = true
            }
            .buttonStyle(.plain).font(.system(size: 12.5, weight: .semibold)).foregroundStyle(Theme.textMain)
            .frame(maxWidth: .infinity).padding(.vertical, 7)
            .background(Capsule().fill(Theme.cardBg).overlay(Capsule().stroke(Theme.border, lineWidth: 1)))
        }
    }

    private var settingsBody: some View {
        VStack(alignment: .leading, spacing: 11) {
            VStack(alignment: .leading, spacing: 6) {
                Text("停靠边缘").font(.system(size: 12.5, weight: .bold)).foregroundStyle(Theme.textMain)
                HStack(spacing: 6) {
                    ForEach(SidebarEdge.allCases) { edge in
                        let on = store.railEdge == edge
                        Button(edge.title) {
                            store.railEdge = edge
                            store.saveRailPreferences()
                            store.panel?.relayout(animated: !store.railReduceMotion)
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: on ? .bold : .medium))
                        .foregroundStyle(on ? Color.white : Theme.textMain)
                        .frame(maxWidth: .infinity).padding(.vertical, 6)
                        .background(Capsule().fill(on ? Theme.espresso : Theme.headBg))
                    }
                }
            }
            settingRow("紧凑显示", sub: "关闭后常显岗位型号", isOn: store.railCompact) {
                store.railCompact.toggle()
                store.saveRailPreferences()
                store.panel?.relayout(animated: !store.railReduceMotion)
            }
            settingRow("空闲时淡化", sub: nil, isOn: store.railDimWhenIdle) {
                store.railDimWhenIdle.toggle()
                store.saveRailPreferences()
            }
            settingRow("减少动效", sub: nil, isOn: store.railReduceMotion) {
                store.railReduceMotion.toggle()
                store.saveRailPreferences()
            }
            DashedDividerView()
            HStack(spacing: 6) {
                layerPill("置顶", on: store.pinPanel) { store.panel?.setPinned(true) }
                layerPill("贴在桌面", on: !store.pinPanel) { store.panel?.setPinned(false) }
                if !store.pinPanel {
                    layerPill(store.temporaryFront ? "回桌面层" : "临时前置", on: store.temporaryFront) {
                        if store.temporaryFront { store.panel?.returnToDesktop() } else { store.panel?.bringForward() }
                    }
                }
            }
            Button(store.isGloballyPaused ? "恢复新派单" : "暂停新派单") {
                store.toggleGlobalPause(to: !store.isGloballyPaused)
            }
            .buttonStyle(.plain).disabled(store.isTogglingPause)
            .font(.system(size: 12.5, weight: .semibold))
            .foregroundStyle(store.isGloballyPaused ? Color.white : Theme.warnText)
            .frame(maxWidth: .infinity).padding(.vertical, 7)
            .background(Capsule().fill(store.isGloballyPaused ? Theme.green : Theme.warnBg))
        }
    }

    private func taskRow(_ job: JobItem) -> some View {
        Button {
            store.closeRailPanel()
            store.isComposerExpanded = false
            store.detailProjectId = nil
            store.detailJobId = job.id
            store.openManagerWindow(targetTab: .tasks)
        } label: {
            HStack(spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(job.prompt.isEmpty ? (job.name.isEmpty ? "工单 #\(job.id)" : job.name) : job.prompt)
                        .font(.system(size: 13, weight: .semibold)).foregroundStyle(Theme.textMain).lineLimit(1)
                    Text("\(job.name.isEmpty ? job.model : job.name) · \(Theme.kindDisplay(job.kind))")
                        .font(.system(size: 11.5)).foregroundStyle(Theme.textSub).lineLimit(1)
                }
                Spacer(minLength: 6)
                PhasePillView(text: job.effectivePhase)
            }
            .padding(.vertical, 3).contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func settingRow(_ title: String, sub: String?, isOn: Bool, toggle: @escaping () -> Void) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.system(size: 13, weight: .semibold)).foregroundStyle(Theme.textMain)
                if let sub { Text(sub).font(.system(size: 11)).foregroundStyle(Theme.textSub) }
            }
            Spacer()
            PillSwitchView(isOn: isOn, action: toggle)
        }
    }

    private func layerPill(_ title: String, on: Bool, action: @escaping () -> Void) -> some View {
        Button(title, action: action)
            .buttonStyle(.plain).font(.system(size: 12, weight: on ? .bold : .medium))
            .foregroundStyle(on ? Color.white : Theme.textMain)
            .frame(maxWidth: .infinity).padding(.vertical, 6)
            .background(Capsule().fill(on ? Theme.espresso : Theme.headBg))
    }

    private func openTasks(_ filter: TaskFilter) {
        store.closeRailPanel()
        store.taskFilter = filter
        store.openManagerWindow(targetTab: .tasks)
    }
}

// MARK: - Independent Manager Window View (A 总表 + 来源并发 + 发一单 + 历史)

struct ManagerWindowView: View {
    @ObservedObject var store: LegionStore

    private struct RoleInspectIdentifier: Identifiable {
        let index: Int
        var id: Int { index }
    }

    private var inspectingRoleBinding: Binding<RoleInspectIdentifier?> {
        Binding(
            get: { store.inspectingRoleIndex.map { RoleInspectIdentifier(index: $0) } },
            set: { store.inspectingRoleIndex = $0?.index }
        )
    }

    var body: some View {
        VStack(spacing: 0) {
            topHeaderBar
            Divider().overlay(Theme.border.opacity(0.65))

            ScrollView(.vertical, showsIndicators: true) {
                VStack(alignment: .leading, spacing: 18) {
                    statusBanners
                    switch store.managerTab {
                    case .overview:
                        OverviewTabView(store: store)
                    case .setup:
                        SetupTabContentView(store: store)
                    case .roster:
                        rosterTableCard
                        sourcesAndToolsCard
                    case .tasks:
                        WorkshopTasks(store: store)
                    case .rules:
                        RulesTabView(store: store)
                    }
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 16)
                .frame(maxWidth: 1030)
                .frame(maxWidth: .infinity)
            }
            .defaultScrollAnchor(.top)
            .id([store.managerTab.rawValue, store.detailJobId ?? "", store.detailProjectId ?? "",
                 store.isComposerExpanded ? "open" : "closed"].joined(separator: "-"))
        }
        .background(Theme.pageBg)
        .foregroundStyle(Theme.textMain)
        .environment(\.colorScheme, .light)
        .onAppear {
            store.enterSetupArea()
        }
        .onChange(of: store.draftKind) { _, _ in store.validateSelection() }
        .onChange(of: store.draftAuthor) { _, _ in store.validateSelection() }
        .onChange(of: store.draftCustomAuthor) { _, _ in store.validateSelection() }
        .onChange(of: store.draftSelectedAuthors) { _, _ in store.validateSelection() }
        .onChange(of: store.draftFromJobs) { _, _ in store.validateSelection() }
        .sheet(isPresented: $store.showAddSheet, onDismiss: {
            store.addForm.wipeSecrets()
        }) {
            AddMemberSheetView(store: store, form: store.addForm)
        }
        .sheet(item: $store.pendingPreview) { preview in
            PreviewConfirmSheetView(
                preview: preview,
                onCancel: { store.cancelPendingPreview() },
                onConfirm: { store.confirmAndRunOrder(preview) }
            ).interactiveDismissDisabled()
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
        .sheet(item: inspectingRoleBinding) { item in
            RoleInspectorSheetView(store: store, roleIndex: item.index)
        }
        .sheet(isPresented: $store.showPolicySheet) {
            ExecutionPolicySheetView(store: store)
        }
        .sheet(isPresented: $store.showBasisExplainSheet) {
            BasisExplainSheetView(store: store)
        }
        .sheet(isPresented: $store.showQuotaSheet) {
            QuotaDetailsSheetView(store: store)
        }
    }

    // MARK: V8 Top Header Bar

    private var topHeaderBar: some View {
        HStack(spacing: 10) {
            Button {
                store.switchManagerTab(store.isTeamConfigured ? .overview : .setup)
            } label: {
                HStack(spacing: 8) {
                    BrandMarkView(size: 34)
                    Text("河狸工坊")
                        .font(.system(size: 18, weight: .heavy))
                        .foregroundStyle(Theme.textMain)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .focusEffectDisabled()
            .help("返回首页")

            HStack(spacing: 3) {
                managerNavTabButton(
                    tab: .overview,
                    title: "工坊概览",
                    badge: nil
                )
                managerNavTabButton(
                    tab: .setup,
                    title: "分工配置",
                    badge: (store.settings?.draft == true && !store.isTeamConfigured) ? "草稿" : nil
                )
                managerNavTabButton(
                    tab: .roster,
                    title: "成员管理",
                    badge: store.state.members.isEmpty ? nil : "\(store.state.members.count)"
                )
                managerNavTabButton(
                    tab: .tasks,
                    title: "任务记录",
                    badge: store.effectivePendingCount > 0
                        ? "待验 \(store.effectivePendingCount)"
                        : (store.runningJobsCount > 0 ? "进行 \(store.runningJobsCount)" : (store.effectiveAttentionCount > 0 ? "待办 \(store.effectiveAttentionCount)" : nil))
                )
                managerNavTabButton(
                    tab: .rules,
                    title: "工作规则",
                    badge: {
                        let m = store.settings?.groups.filter(\.isModifiedFromDefault).count ?? 0
                        return m > 0 ? "已改 \(m)" : nil
                    }()
                )
            }
            .padding(.leading, 8)

            Spacer(minLength: 8)

            Button {
                store.toggleGlobalPause(to: !store.isGloballyPaused)
            } label: {
                HStack(spacing: 6) {
                    if store.isTogglingPause {
                        ProgressView().controlSize(.small)
                    } else {
                        Circle()
                            .fill(store.isGloballyPaused ? Theme.rgb(0xC2, 0x7B, 0x2D) : Theme.green)
                            .frame(width: 7, height: 7)
                    }
                    Text(store.isGloballyPaused ? "恢复派单" : "暂停派单")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(store.isGloballyPaused ? Theme.rgb(0x24, 0x54, 0x3F) : Theme.textMain)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 6.5)
                .background(
                    Capsule(style: .continuous)
                        .fill(store.isGloballyPaused ? Theme.rgb(0xE0, 0xED, 0xDF) : Color.clear)
                )
            }
            .buttonStyle(.plain)
            .disabled(store.isTogglingPause)

            Button {
                Task {
                    await store.refreshState(isBackgroundPoll: false, manual: true)
                    if store.managerTab == .setup || store.managerTab == .rules || store.managerTab == .overview {
                        await store.loadSettings(preserveErrors: true, manual: true)
                    }
                }
            } label: {
                Text("刷新")
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.textMain)
                    .padding(.horizontal, 13)
                    .padding(.vertical, 6.5)
                    .background(
                        Capsule(style: .continuous)
                            .fill(Theme.cardBg)
                            .overlay(Capsule(style: .continuous).stroke(Theme.pillBorder, lineWidth: 1.2))
                    )
            }
            .buttonStyle(.plain)

            Button {
                store.openAddSheet()
            } label: {
                Text("＋ 添加成员")
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .background(
                        Capsule(style: .continuous)
                            .fill(Theme.espresso)
                    )
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 16)
        .frame(minHeight: 54)
        .background(Theme.barBg)
    }

    private func managerNavTabButton(tab: ManagerTab, title: String, badge: String?) -> some View {
        let active = (store.managerTab == tab)
        return Button {
            store.switchManagerTab(tab)
        } label: {
            HStack(spacing: 5) {
                Text(title)
                    .font(.system(size: 13.5, weight: active ? .bold : .medium))
                    .foregroundStyle(active ? Theme.tabGoldInk : Theme.textSub)
                if let badge, !badge.isEmpty {
                    Text(badge)
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundStyle(active ? Theme.tabGoldInk : Theme.accent)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 1.5)
                        .background(
                            Capsule(style: .continuous)
                                .fill(active ? Theme.cardBg.opacity(0.72) : Theme.blueSoft)
                        )
                }
            }
            .padding(.horizontal, 13)
            .padding(.vertical, 7)
            .background(
                Capsule(style: .continuous)
                    .fill(active ? Theme.tabGold : Color.clear)
            )
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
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
                Button(store.isStateQueryBlocked ? "手动重试" : "重试") {
                    store.actionError = nil
                    Task { await store.refreshState(isBackgroundPoll: false, manual: true) }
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

        if store.isGloballyPaused {
            HStack(spacing: 12) {
                Image(systemName: "pause.circle.fill")
                    .font(.system(size: 18))
                    .foregroundStyle(Theme.warnText)
                VStack(alignment: .leading, spacing: 2) {
                    Text("新派单已暂停")
                        .font(.system(size: 13, weight: .bold))
                        .foregroundStyle(Theme.warnText)
                    Text("已发任务可继续完成。重新打开工坊后仍暂停，点击右侧按钮才会恢复。")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.warnText.opacity(0.9))
                }
                Spacer()
                Button("恢复新派单") {
                    store.toggleGlobalPause(to: false)
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Color.white)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(Theme.blue))
                .disabled(store.isTogglingPause)
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        }

        if store.managerTab != .setup && store.hasLoadedOnce && !store.state.members.isEmpty && store.state.lead.isEmpty && !store.isGloballyPaused {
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
                        : "请在右侧或成员管理中选择主导。Codex 默认使用桌面聊天，其他客户端会新开会话。"
                    )
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.warnText.opacity(0.9))
                }
                Spacer()
                if !store.leadCandidates.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(store.leadCandidates.prefix(3)) { candidate in
                            let isCodex = store.isCodexMember(candidate)
                            Button(isCodex ? "选「\(candidate.name)」为桌面主导" : "选「\(candidate.name)」为主导") {
                                store.selectRole(role: "lead", memberId: candidate.id, leadMode: isCodex ? "desktop" : nil)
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
                    Text("成员分工总表")
                        .font(.system(size: 21, weight: .bold))
                    Text("勾选分工并启用成员，再选主导。Codex 默认使用桌面聊天。需要独立命令行时，点成员名选择。其他客户端仍会新开会话。")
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
                        Text("评审").frame(width: 68)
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

                Text("灰色横线 — 表示该成员不支持此角色。新增成员默认停用。占岗成员需先换人。点 × 仅从工坊移除，不改动原软件。")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            }

            Divider().overlay(Theme.line)

            HStack(spacing: 12) {
                roleChoice("全局主导", field: "lead", active: store.state.lead, members: store.leadCandidates)
                roleChoice("优先执行", field: "prefer", active: store.state.prefer, members: store.workCandidates)
                roleChoice("评审成员", field: "review", active: store.state.review, members: store.reviewCandidates)
            }
            Text(reviewerRuleNote).font(.caption).foregroundStyle(Theme.textSub)
            if store.isCodexMember(store.currentLeadMember) {
                Text(store.state.leadMode == "desktop"
                     ? "当前为桌面主导。请在分工配置中接入项目并授权聊天。实际型号未核实。"
                     : "当前未启用桌面主导。点 Codex 成员名，选择「设为桌面主导」即可切换。")
                    .font(.caption).foregroundStyle(Theme.textSub)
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
                    Text("欢迎使用 河狸工坊 · 三步添加第一个成员")
                        .font(.system(size: 16, weight: .bold))
                    Text("当前名单为空，系统已自动为您打开管理窗口。")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub)
                }
            }

            VStack(alignment: .leading, spacing: 8) {
                onboardingStepRow(num: "1", text: "选择本机工具，或添加兼容接口、Ollama 本地服务。")
                onboardingStepRow(num: "2", text: "新成员默认停用。勾选主导、执行或评审后，打开右侧的启用开关。")
                onboardingStepRow(num: "3", text: "在「分工配置」或「全局主导」栏选定主导，再到「任务记录」发一单。")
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
        return "双盲和挑刺按登记家族排除同家，回执未核实会单独标记。"
    }

    private func roleChoice(_ title: String, field: String, active: String, members: [MemberItem]) -> some View {
        VStack(alignment:.leading,spacing:6) {
            Text(title).font(.caption.bold()).foregroundStyle(Theme.textSub)
            PaperSelect(title:title,selection:Binding(get:{active},set:{store.selectRole(role:field,memberId:$0)}),options:[PaperSelectOption(value:"",label:field=="lead" ? "暂停主导" : "智能分配")]+members.map{PaperSelectOption(value:$0.id,label:$0.name,subtitle:$0.model)})
        }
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

                                VStack(alignment: .trailing, spacing: 2) {
                                    Text("额度：\(src.quota)")
                                        .font(.system(size: 12, weight: .medium))
                                        .foregroundStyle(Theme.textSub)
                                    if src.refreshBlocked {
                                        let reasonText = src.refreshReason.trimmingCharacters(in: .whitespacesAndNewlines)
                                        let updatedText = (src.checked != nil) ? "上次更新：\(Theme.formatTimestamp(src.checked))" : "上次更新：暂无记录"
                                        HStack(spacing: 6) {
                                            Text((reasonText.isEmpty ? "权限受限，已暂停自动刷新" : reasonText) + " · " + updatedText)
                                                .font(.system(size: 11))
                                                .foregroundStyle(Theme.warnText)
                                                .lineLimit(1)
                                            Button(store.retryingSourceIds.contains(src.id) ? "重试中" : "手动重试") {
                                                Task { await store.manualRetrySourceQuota(sourceId: src.id) }
                                            }
                                            .buttonStyle(.plain)
                                            .font(.system(size: 11, weight: .semibold))
                                            .foregroundStyle(Theme.blue)
                                            .disabled(store.retryingSourceIds.contains(src.id))
                                        }
                                    } else if let ts = src.checked {
                                        Text("上次更新：\(Theme.formatTimestamp(ts))")
                                            .font(.system(size: 11))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                }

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

}

// MARK: - Text tasks, receipts and manual assessment
private struct WorkshopAction: ButtonStyle {
    var primary = false
    @Environment(\.isEnabled) var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 13, weight: .semibold))
            .foregroundStyle(primary ? .white : Theme.espresso)
            .padding(.horizontal, 15).padding(.vertical, 8)
            .background(Capsule().fill(primary ? Theme.espresso : Theme.cardBg))
            .overlay(Capsule().stroke(primary ? Theme.espresso : Theme.border))
            .opacity(enabled ? (configuration.isPressed ? 0.65 : 1) : 0.45)
    }
}
extension View {
    fileprivate func taskPaper() -> some View {
        padding(20).frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 16).fill(Theme.cardBg))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.border))
    }
}
private struct WorkshopTasks: View {
    @ObservedObject var store: LegionStore
    private let kinds = ["work", "review", "blind", "critic"]
    private let tiers = [
        PaperSelectOption(value: "light", label: "轻活"), .init(value: "normal", label: "常规"),
        .init(value: "heavy", label: "重活"),
    ]
    private func options(_ members: [MemberItem]) -> [PaperSelectOption<String>] {
        [.init(value: "", label: "按当前分工选择")]
            + members.map {
                .init(
                    value: $0.id, label: $0.name,
                    subtitle: store.sourceDisplayName(for: $0.source) + " · " + $0.model)
            }
    }
    private func compose(_ mode: String) {
        store.detailProjectId = nil
        store.detailJobId = nil
        store.assessingJobContext = nil
        store.draftComposerMode = mode
        store.isComposerExpanded = true
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("任务记录").font(.title2.bold())
                Spacer()
                Button("拆成多单") { compose("project") }.buttonStyle(WorkshopAction())
                Button("＋ 手动派单") { compose("single") }.buttonStyle(WorkshopAction(primary: true))
            }
            if store.isComposerExpanded {
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Text(store.draftComposerMode == "project" ? "建立拆单计划" : "准备一张工单").font(.headline)
                        Spacer()
                        Button("收起") { store.isComposerExpanded = false }.buttonStyle(.plain)
                    }
                    if store.draftComposerMode == "project" { planEditor } else { composer }
                }.taskPaper()
            }
            if let id = store.detailProjectId, let p = store.state.projects.first(where: { $0.id == id }) {
                planDetail(p)
            }
            if let id = store.detailJobId, let j = store.state.jobs.first(where: { $0.id == id }) { jobDetail(j) }
            VStack(alignment: .leading, spacing: 12) {
                HStack(spacing: 8) {
                    ForEach(TaskFilter.allCases) { f in
                        Button {
                            store.taskFilter = f
                        } label: {
                            Text(f.rawValue + "  " + String(store.countForTaskFilter(f))).font(
                                .system(size: 13, weight: .semibold)
                            ).padding(.horizontal, 12).padding(.vertical, 7).background(
                                Capsule().fill(store.taskFilter == f ? Theme.tabGold : Theme.headBg))
                        }.buttonStyle(.plain)
                    }
                }
                if store.countForTaskFilter(store.taskFilter) == 0 {
                    Text("这里还没有符合条件的工单。").foregroundStyle(Theme.textSub).padding(.vertical, 16)
                }
                ForEach(
                    store.inFlightSubmissions.filter { item in
                        !store.state.jobs.contains(where: { $0.id == item.id })
                            && (store.taskFilter == .all || store.taskFilter == .running)
                    }
                ) { item in
                    Label("正在提交 · " + item.promptSnippet, systemImage: "clock").lineLimit(2)
                }
                ForEach(store.state.projects.filter { store.matchesProjectFilter($0, filter: store.taskFilter) }) {
                    p in
                    record(p.title, "拆单计划 · \(p.parts.count) 项", p.effectivePhase, "square.stack.3d.up") {
                        store.detailJobId = nil
                        store.detailProjectId = p.id
                        store.isComposerExpanded = false
                    }
                }
                ForEach(store.state.jobs.filter { store.matchesTaskFilter($0, filter: store.taskFilter) }) { j in
                    record(
                        j.prompt.isEmpty ? j.name : j.prompt,
                        Theme.kindDisplay(j.kind) + " · " + j.name + " · " + Theme.formatTimestamp(j.start),
                        j.effectivePhase, "doc.text"
                    ) { open(j) }
                }
            }.taskPaper()
        }.textFieldStyle(.roundedBorder)
    }
    private func open(_ j: JobItem) {
        store.detailProjectId = nil
        store.isComposerExpanded = false
        store.assessingJobContext = nil
        store.detailJobId = j.id
    }
    private func record(
        _ title: String, _ sub: String, _ phase: String, _ icon: String, action: @escaping () -> Void
    ) -> some View {
        VStack(spacing: 12) {
            Divider()
            Button(action: action) {
                HStack(spacing: 14) {
                    Image(systemName: icon).font(.system(size: 17)).foregroundStyle(Theme.accent).frame(
                        width: 38, height: 38
                    ).background(Theme.headBg, in: RoundedRectangle(cornerRadius: 11))
                    VStack(alignment: .leading, spacing: 5) {
                        Text(title).font(.system(size: 14, weight: .semibold)).lineLimit(1)
                        Text(sub).font(.caption).foregroundStyle(Theme.textSub).lineLimit(1)
                    }
                    Spacer()
                    PhasePillView(text: phase)
                    Image(systemName: "chevron.right").foregroundStyle(Theme.textSub)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain)
        }
    }
    @ViewBuilder private var composer: some View {
        HStack(spacing: 12) {
            PaperSelect(
                title: "任务类型", selection: $store.draftKind,
                options: kinds.map { .init(value: $0, label: Theme.kindDisplay($0)) })
            PaperSelect(title: "接单成员", selection: $store.draftMember, options: options(store.dispatchCandidates))
            if store.draftKind == "work" {
                PaperSelect(title: "任务轻重", selection: $store.draftTier, options: tiers)
            }
        }
        if !store.replaceJob.isEmpty {
            HStack {
                Text("补做已收尾的工单，请点名接收方。")
                Button("改为新任务") { store.replaceJob = "" }.buttonStyle(WorkshopAction())
            }
        } else if store.draftKind == "work" && !store.draftMember.isEmpty {
            Toggle("同文多人对照（允许重复发送，每单分别消耗额度）", isOn: $store.compareWork)
                .toggleStyle(.checkbox)
        }
        if ["blind", "critic"].contains(store.draftKind) {
            HStack {
                PaperSelect(
                    title: "稿件作者", selection: $store.draftAuthor,
                    options: [
                        .init(value: "human", label: "本人撰写"), .init(value: "__lead__", label: "当前主导"),
                        .init(value: "__multi__", label: "指定一位或多位作者"), .init(value: "unknown", label: "尚不清楚"),
                    ]
                ).frame(maxWidth: 250)
                if store.draftAuthor == "__multi__" { TextField("作者型号或家族，用逗号分隔", text: $store.draftCustomAuthor) }
                Spacer()
            }
            if store.draftKind == "blind" {
                Text("先固定主导稿，仅保存在本机。另一方只收到下方原始需求。").foregroundStyle(Theme.textSub)
                TextField("本地主导稿", text: $store.draftLeadDraft, axis: .vertical).lineLimit(3...8)
            } else {
                let sources = store.state.jobs.filter { ["已完成", "异构未核实"].contains($0.status) }
                if !sources.isEmpty {
                    DisclosureGroup("合稿来源 · 已选 \(store.draftFromJobs.count) 份，参与作者全部回避") {
                        ForEach(sources) { j in
                            Toggle(
                                j.name + " · " + String(j.prompt.prefix(52)),
                                isOn: Binding(
                                    get: { store.draftFromJobs.contains(j.id) },
                                    set: { v in
                                        store.draftFromJobs.removeAll { $0 == j.id }
                                        if v { store.draftFromJobs.append(j.id) }
                                    })
                            ).frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
            }
            Text("登记作者  " + store.composedAuthorString).font(.caption).foregroundStyle(Theme.textSub)
        }
        TextField(
            store.draftKind == "blind" ? "原始需求和客观背景" : (store.draftKind == "critic" ? "目标与待审稿" : "任务内容、交付要求和验收标准"),
            text: $store.draftPrompt, axis: .vertical
        ).lineLimit(4...12)
        HStack {
            if let reason = store.dispatchBlockReason {
                Text(reason).foregroundStyle(Theme.warnText).fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            Button("派单") { store.previewOrder() }.buttonStyle(WorkshopAction(primary: true)).disabled(
                store.isPreviewing || store.draftPrompt.isEmpty || store.dispatchBlockReason != nil)
        }
    }
    @ViewBuilder private var planEditor: some View {
        TextField("计划名称", text: $store.projectDraftTitle)
        ForEach($store.projectDraftParts) { $part in
            HStack {
                TextField("子项名称", text: $part.title).frame(width: 160)
                TextField("独立要求、交付物与验法", text: $part.prompt, axis: .vertical).lineLimit(2...8)
                Button {
                    store.projectDraftParts.removeAll { $0.id == part.id }
                } label: {
                    Image(systemName: "minus.circle")
                }.disabled(store.projectDraftParts.count == 1).buttonStyle(.plain)
            }
        }
        HStack {
            Button("＋ 添加子项") { store.projectDraftParts.append(DraftProjectPart()) }.buttonStyle(WorkshopAction())
            Spacer()
            Text("建计划不会发单，派单时按已配置分工执行").foregroundStyle(Theme.textSub)
            Button("保存计划") { store.createProject() }.buttonStyle(WorkshopAction(primary: true)).disabled(
                store.isCreatingProject)
        }
    }
    private func planDetail(_ p: ProjectItem) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(p.title).font(.title2.bold())
                PhasePillView(text: p.effectivePhase)
                Spacer()
                Button("收起") { store.detailProjectId = nil }.buttonStyle(.plain)
            }
            if !p.isAccepted && !p.ready {
                HStack {
                    PaperSelect(
                        title: "子单执行", selection: $store.planWorker, options: options(store.workCandidates))
                    PaperSelect(title: "子单轻重", selection: $store.planTier, options: tiers)
                }
            }
            ForEach(p.parts) { part in
                Divider()
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(part.title).bold()
                        Text(part.prompt).foregroundStyle(Theme.textSub).textSelection(.enabled)
                    }
                    Spacer()
                    PhasePillView(text: part.phase)
                    if let j = store.state.jobs.first(where: { $0.id == part.job }), !j.canReassign {
                        Button("查看子单") { open(j) }.buttonStyle(WorkshopAction())
                    } else {
                        Button(part.job.isEmpty ? "派单" : "预览另派") {
                            store.previewProjectPart(
                                project: p, part: part, memberId: store.planWorker, tier: store.planTier)
                        }.buttonStyle(WorkshopAction()).disabled(
                            store.isGloballyPaused || store.isPreviewing || p.isAccepted)
                    }
                }
            }
            if p.ready {
                if store.acceptingProjectId == p.id {
                    TextField("可直接交付的合稿正文", text: $store.acceptProjectText, axis: .vertical).lineLimit(3...10)
                    TextField("核对依据及未核实处", text: $store.acceptProjectEvidence, axis: .vertical).lineLimit(
                        2...6)
                    Button("确认合并验收") { store.submitAcceptProject() }.buttonStyle(WorkshopAction(primary: true))
                        .disabled(store.isSubmittingAcceptProject)
                } else {
                    Button("核对合稿") { store.beginAcceptProject(p) }.buttonStyle(WorkshopAction(primary: true))
                }
            } else if p.isAccepted {
                if p.deliverable.isEmpty {
                    Text("历史计划仅有验收记录，未保存合稿正文。").foregroundStyle(Theme.textSub)
                } else {
                    Text("合稿正文").bold()
                    Text(p.deliverable).textSelection(.enabled)
                    Button("复制合稿") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(p.deliverable, forType: .string)
                    }.buttonStyle(WorkshopAction())
                }
                Text("验收依据").bold()
                Text(p.evidence).textSelection(.enabled)
            } else if p.parts.contains(where: { $0.phase == "已终止" }) {
                Text("已终止的子单不算通过。需要继续时，可选择成员并预览另派。")
            } else {
                Text("逐项验收通过后，才可登记合稿核对结果。").foregroundStyle(Theme.textSub)
            }
        }.taskPaper()
    }
    private func jobDetail(_ j: JobItem) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(Theme.kindDisplay(j.kind) + " · " + j.name).font(.title2.bold())
                PhasePillView(text: j.effectivePhase)
                Spacer()
                Button("收起") { store.detailJobId = nil }.buttonStyle(.plain)
            }
            Text("请求  \(j.model)　实际  \(j.served.isEmpty ? "未核实" : j.served)　\(j.reason)").foregroundStyle(
                Theme.textSub
            ).textSelection(.enabled)
            Text(facts(j)).font(.caption).foregroundStyle(Theme.textSub).textSelection(.enabled)
            if j.status == "异构未核实" { Text("仅按登记家族回避，实际异构未核实。").foregroundStyle(Theme.warnText) }
            if !j.prompt.isEmpty {
                DisclosureGroup("查看原要求") {
                    Text(j.prompt).frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                }
            }
            if !j.leadDraft.isEmpty {
                DisclosureGroup("本地固定的主导稿") {
                    Text(j.leadDraft).frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                }
            }
            if !j.answer.isEmpty {
                ScrollView {
                    Text(j.answer).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }.frame(minHeight: 60, maxHeight: 245).padding(12).background(
                    Theme.headBg, in: RoundedRectangle(cornerRadius: 10))
            }
            if !j.evidence.isEmpty { Text("核对记录　" + j.evidence).textSelection(.enabled) }
            if !j.retryOf.isEmpty {
                Button("查看返工前的原始交回") {
                    if let original = store.state.jobs.first(where: { $0.id == j.retryOf }) { open(original) }
                }.buttonStyle(WorkshopAction())
            }
            FlowLayout(hSpacing: 8, vSpacing: 8) {
                if !j.project.isEmpty {
                    Button("返回计划") {
                        store.detailProjectId = j.project
                        store.detailJobId = nil
                    }
                }
                if j.isInFlight { Button("请求取消") { store.cancelJob(j.id) } }
                if j.savePending {
                    Button("重试保存") { store.retrySave(j, chooseFolder: false) }
                    Button("重新选择文件夹") { store.retrySave(j, chooseFolder: true) }
                    Button("放弃另存并结单") { store.resolveJob(j.id) }
                } else if j.isPendingResolve { Button("已核对服务端并结单") { store.resolveJob(j.id) } }
                if j.isAwaitingRework { Button("交给原人返工") { store.retryPreviewJob(j) } }
                if j.needsLeadDecision { Button("补核通过") { store.beginAssessJob(j, decision: "approve") } }
                if j.needsLeadDecision || j.isAwaitingRework {
                    Button("终止本单") { store.beginAssessJob(j, decision: "stop") }
                }
                if j.isAwaitingAssessment {
                    Button("记录缺口") { store.beginAssessJob(j, decision: "rework") }
                    Button("主导验收") { store.beginAssessJob(j, decision: "accept") }
                }
                if j.receivedAt != nil {
                    Button("合稿挑刺") { store.prepareMergedCritic(fromJobs: [j.id], initialPrompt: "") }
                    Button("复制结果") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(j.answer, forType: .string)
                    }
                }
                if !j.replacedBy.isEmpty { Text("已另派，补做编号 " + j.replacedBy).textSelection(.enabled) }
                if j.canReassign && j.replacedBy.isEmpty && j.kind == "work" && j.project.isEmpty && !j.prompt.isEmpty {
                    Button("补做预览") {
                        store.jumpToDispatchForFailedJob(j)
                        store.draftPrompt = j.prompt
                    }
                }
            }.buttonStyle(WorkshopAction())
            if let ctx = store.assessingJobContext, ctx.jobId == j.id,
               j.isAwaitingAssessment || j.needsLeadDecision || j.isAwaitingRework {
                if ctx.decision == "stop" {
                    Text("保留交回记录，不计入验收通过。之后可重新预览另派。")
                        .font(.callout).foregroundStyle(Theme.warnText)
                }
                TextField(
                    ctx.placeholder,
                    text: Binding(
                        get: { store.assessingJobContext?.evidence ?? "" },
                        set: { store.assessingJobContext?.evidence = $0 }), axis: .vertical
                ).lineLimit(2...8)
                Button(ctx.confirmTitle) { store.submitAssessJob() }.buttonStyle(
                    WorkshopAction(primary: true)
                ).disabled(store.isSubmittingAssess)
            }
        }.taskPaper()
    }
    private func facts(_ j: JobItem) -> String {
        var result = ["请求 " + Theme.formatTimestamp(j.start)]
        if let t = j.takenAt { result.append("接单 " + Theme.formatTimestamp(t)) } else { result.append("无中途接单回执") }
        if let t = j.receivedAt { result.append("交回 " + Theme.formatTimestamp(t)) }
        if let t = j.assessedAt { result.append("核对 " + Theme.formatTimestamp(t)) }
        if !j.receiptId.isEmpty { result.append("回执 " + j.receiptId) }
        return result.joined(separator: "   ·   ")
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
                            Text("主导请求")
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
                        Text(member.hasReply ? "有回执" : "暂无任务回执")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(member.hasReply ? Theme.green : Theme.warnText)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(
                                Capsule().fill(member.hasReply ? Theme.greenSoft : Theme.warnBg)
                            )
                    }
                }
            }
            .opacity(member.enabled ? 1.0 : 0.62)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.leading, 10)

            .contentShape(Rectangle())
            .onTapGesture {store.selectedTerm=0; store.memberActionsId=member.id}
            .help("点开查看成员、分配角色或派单")
            .popover(isPresented:Binding(get:{store.memberActionsId==member.id},set:{if !$0 && store.memberActionsId==member.id {store.memberActionsId=""}})) {
                VStack(alignment:.leading,spacing:12){
                    Text(member.name).font(.headline)
                    Text(member.model).font(.caption).textSelection(.enabled)
                    if member.enabled {
                        if member.roles.contains("lead") && member.caps.contains("lead") {
                            if store.isCodexMember(member) {
                                VStack(alignment: .leading, spacing: 8) {
                                    FlowLayout(hSpacing: 8, vSpacing: 8) {
                                        Button("设为桌面主导") {
                                            store.memberActionsId = ""
                                            store.selectRole(role: "lead", memberId: member.id, leadMode: "desktop")
                                        }
                                        .buttonStyle(WorkshopAction(primary: true))
                                        Button("用独立命令行主导") {
                                            store.memberActionsId = ""
                                            store.selectRole(role: "lead", memberId: member.id, leadMode: "cli")
                                        }
                                    }
                                    Text("桌面主导不打开终端。请另行接入项目、授权聊天。")
                                        .font(.caption)
                                        .foregroundStyle(Theme.textSub)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            } else {
                                Button("设为主导并打开新会话") {
                                    store.memberActionsId = ""
                                    store.selectRole(role: "lead", memberId: member.id)
                                }
                            }
                        }
                        if member.roles.contains("work") {
                            PaperSelect(title:"优先期限",selection:$store.selectedTerm,options:[0,1,3,7].map{PaperSelectOption(value:$0,label:$0==0 ? "长期" : "\($0) 天")})
                            HStack{Button("优先执行"){store.memberActionsId="";store.selectRole(role:"prefer",memberId:member.id,days:store.selectedTerm)}; Button("交给它做"){store.memberActionsId="";store.jumpToDispatchForMember(member)}}
                        }
                        if member.roles.contains("review") {HStack{Button("设为评审"){store.memberActionsId="";store.selectRole(role:"review",memberId:member.id)};Button("请它审稿"){store.memberActionsId="";store.jumpToDispatchForMember(member,kind:"review")}}}
                    } else {Button("启用成员"){store.memberActionsId="";store.requestToggleMemberEnabled(member)}}
                }.buttonStyle(WorkshopAction()).padding(18).frame(width:325).background(Theme.cardBg)
            }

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
                .help("从工坊移除")
            }
            .frame(width: 72)
        }
        .frame(minHeight: 64)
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
                Text("确认派单 · 核对接收方和费用")
                    .font(.system(size: 17, weight: .bold))
                Spacer()
            }

            VStack(alignment: .leading, spacing: 6) {
                Text("任务类型：\(Theme.kindDisplay(preview.kind))　·　您的请求：\(preview.requestedMemberName)")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.textSub)
                Text("下方可滚动查看发送全文。取消不会发出本单。")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.warnText)
            }

            ScrollView(.vertical, showsIndicators: true) {
                Text(verbatim: preview.summary)
                    .fixedSize(horizontal: false, vertical: true)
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
                    Text("仅发送本单")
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
                                .fill(confirm.isRemoveAction ? Theme.errText : Theme.blue)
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
                Text("添加河狸工坊成员")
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
        .background(Theme.cardBg)
        .foregroundStyle(Theme.textMain)
        .onDisappear {
            form.wipeSecrets()
        }
    }

    private var reuseSourceForm: some View {
        let sourceOpts: [PaperSelectOption<String>] = store.state.sources.map { src in
            PaperSelectOption(
                value: src.id,
                label: src.name.isEmpty ? src.kind : src.name,
                subtitle: "\(src.kind) · \(src.endpoint)"
            )
        }
        return VStack(alignment: .leading, spacing: 8) {
            Text("选择已有连接来源")
                .font(.system(size: 12.5, weight: .semibold))
            PaperSelect(
                id: "add-member-reuse-source",
                title: "已有连接来源",
                selection: $form.selectedSourceId,
                options: sourceOpts,
                placeholder: "请选择已有来源"
            )
            .onChange(of: form.selectedSourceId) { _, _ in
                form.discoveredModels = []
            }
        }
    }

    private var newConnectionForm: some View {
        let kindOpts: [PaperSelectOption<String>] = kindOptions.map { opt in
            PaperSelectOption(
                value: opt.kind,
                label: opt.title,
                subtitle: opt.path.isEmpty ? "" : opt.path
            )
        }
        return VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 5) {
                Text("接入类型")
                    .font(.system(size: 12.5, weight: .semibold))
                PaperSelect(
                    id: "add-member-kind",
                    title: "接入类型",
                    selection: $form.selectedKind,
                    options: kindOpts,
                    placeholder: "请选择接入类型"
                )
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

// MARK: - V8 Page 1: 工坊概览 (OverviewTabView)

struct OverviewTabView: View {
    @ObservedObject var store: LegionStore

    private var assignedUniqueModelCount: Int {
        let ids = [store.currentLeadMember?.id, store.currentWorkMember?.id, store.currentReviewMember?.id]
            .compactMap { $0 }
            .filter { !$0.isEmpty }
        return Set(ids).count
    }

    private var enabledMembersCount: Int {
        store.state.members.filter(\.enabled).count
    }

    private var modifiedRulesCount: Int {
        store.settings?.groups.filter(\.isModifiedFromDefault).count ?? 0
    }

    var body: some View {
        if !store.isTeamConfigured {
            emptyHomeGuide
        } else {
            HStack(alignment: .top, spacing: 16) {
                leftColumn
                    .frame(width: 258)
                rightColumn
                    .frame(maxWidth: .infinity)
            }
        }
    }

    private var emptyHomeGuide: some View {
        let hasDraft = (store.settings?.draft == true)
        return HStack(spacing: 26) {
            CrewBannerView(maxWidth: 220)
            VStack(alignment: .leading, spacing: 10) {
                Text(hasDraft ? "继续上次的分工" : "先组建你的团队")
                    .font(.system(size: 25, weight: .heavy))
                    .foregroundStyle(Theme.textMain)
                Text(hasDraft ? "有一份已保存的分工草稿，确认采用后即可在主导会话或工坊面板派单。" : "一键配置或手动挑选主导、执行与评审模型，验证确认后即可启用。")
                    .font(.system(size: 14))
                    .foregroundStyle(Theme.textSub)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 12) {
                    Button {
                        store.switchManagerTab(.setup)
                        if hasDraft {
                            store.startPlan(mode: "draft")
                        }
                    } label: {
                        Text(hasDraft ? "查看草稿 →" : "去配置 →")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(Color.white)
                            .padding(.horizontal, 20)
                            .padding(.vertical, 10)
                            .background(Capsule(style: .continuous).fill(Theme.espresso))
                    }
                    .buttonStyle(.plain)

                    if store.state.members.isEmpty {
                        Button {
                            store.openAddSheet()
                        } label: {
                            Text("＋ 添加第一个成员")
                                .font(.system(size: 13.5, weight: .semibold))
                                .foregroundStyle(Theme.textMain)
                                .padding(.horizontal, 16)
                                .padding(.vertical, 9.5)
                                .background(
                                    Capsule(style: .continuous)
                                        .fill(Theme.cardBg)
                                        .overlay(Capsule(style: .continuous).stroke(Theme.pillBorder, lineWidth: 1.2))
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.top, 4)
            }
            Spacer(minLength: 0)
        }
        .padding(28)
        .background(
            RoundedRectangle(cornerRadius: 18, style: .continuous)
                .fill(Theme.cardBg)
                .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(Theme.border, lineWidth: 1))
                .shadow(color: Color.black.opacity(0.04), radius: 6, y: 3)
        )
    }

    private var leftColumn: some View {
        let paused = store.isGloballyPaused
        let running = store.runningJobsCount
        let heroTitle = paused ? "新派单已暂停" : (running > 0 ? "有 \(running) 项正在处理" : "工坊已就位")
        let heroBrief = paused
            ? "已派出的任务继续执行，原分工保留。"
            : (running > 0 ? "可在最近任务或记录页查看进展。" : "已分配 \(max(1, assignedUniqueModelCount)) 个模型 · 可用 \(enabledMembersCount) 个")

        return VStack(spacing: 12) {
            // Hero Card
            VStack(spacing: 6) {
                CrewBannerView(maxWidth: 178)
                    .padding(.bottom, 2)
                Text(heroTitle)
                    .font(.system(size: 24, weight: .heavy))
                    .foregroundStyle(Theme.textMain)
                Text(heroBrief)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.rgb(0x60, 0x48, 0x26))
                    .multilineTextAlignment(.center)
                    .padding(.bottom, 10)

                Button {
                    if paused {
                        store.toggleGlobalPause(to: false)
                    } else {
                        store.switchManagerTab(.tasks)
                    }
                } label: {
                    HStack(spacing: 6) {
                        Text(paused ? "恢复派单" : "查看任务记录")
                            .font(.system(size: 14.5, weight: .bold))
                        if !paused {
                            Image(systemName: "arrow.right")
                                .font(.system(size: 12.5, weight: .bold))
                        }
                    }
                    .foregroundStyle(Color.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 11)
                    .background(
                        Capsule(style: .continuous)
                            .fill(paused ? Theme.green : Theme.espresso)
                    )
                }
                .buttonStyle(.plain)
                .disabled(store.isTogglingPause)
            }
            .padding(.horizontal, 20)
            .padding(.top, 14)
            .padding(.bottom, 15)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(paused ? Theme.heroPausedBg : Theme.heroGoldBg)
                    .overlay(alignment: .top) {
                        Circle()
                        .fill(paused ? Theme.rgb(0xF8, 0xF0, 0xDA) : Theme.heroGoldCircle)
                        .overlay(
                            Circle().stroke(Theme.rgb(0xCE, 0x9C, 0x4A), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                        )
                        .frame(width: 270, height: 270)
                        .offset(y: -157)
                    }
                    .clipShape(RoundedRectangle(cornerRadius: 17, style: .continuous))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .stroke(paused ? Theme.border : Theme.heroGoldBorder, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(0.05), radius: 5, y: 3)

            // 需要关注 Card
            VStack(alignment: .leading, spacing: 11) {
                HStack {
                    Text("需要关注")
                        .font(.system(size: 17.5, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Button("额度明细 ›") {
                        store.showQuotaSheet = true
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(.top, 14)

                HStack(spacing: 8) {
                    Button {
                        store.taskFilter = .pending
                        store.switchManagerTab(.tasks)
                    } label: {
                        HStack(spacing: 4) {
                            Text("\(store.effectivePendingCount)")
                                .font(.system(size: 18, weight: .heavy).monospacedDigit())
                            Text("待验收")
                                .font(.system(size: 13, weight: .semibold))
                        }
                        .foregroundStyle(Theme.rgb(0x37, 0x5F, 0x4E))
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 10)
                        .background(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .fill(Theme.rgb(0xE7, 0xEF, 0xE6))
                        )
                    }
                    .buttonStyle(.plain)

                    Button {
                        store.taskFilter = .attention
                        store.switchManagerTab(.tasks)
                    } label: {
                        HStack(spacing: 4) {
                            Text("\(store.effectiveAttentionCount)")
                                .font(.system(size: 18, weight: .heavy).monospacedDigit())
                            Text("需处理")
                                .font(.system(size: 13, weight: .semibold))
                        }
                        .foregroundStyle(Theme.rgb(0x83, 0x48, 0x30))
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 10)
                        .background(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .fill(Theme.rgb(0xF9, 0xEB, 0xD5))
                        )
                    }
                    .buttonStyle(.plain)
                }
                .padding(.bottom, 15)
            }
            .padding(.horizontal, 17)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
            )

            // 执行偏好 Entry
            Button {
                store.showPolicySheet = true
            } label: {
                HStack {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("执行偏好")
                            .font(.system(size: 14.5, weight: .bold))
                            .foregroundStyle(Theme.textMain)
                        Text(LegionStore.policyDisplayName(store.effectivePolicy))
                            .font(.system(size: 12))
                            .foregroundStyle(Theme.textSub)
                    }
                    Spacer()
                    Image(systemName: "chevron.right")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(.horizontal, 17)
                .padding(.vertical, 10)
                .background(
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            // 工作规则 Entry
            Button {
                store.switchManagerTab(.rules)
            } label: {
                HStack(spacing: 9) {
                    Image(systemName: "book")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(Theme.textMain)
                    Text("工作规则")
                        .font(.system(size: 15, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Text(modifiedRulesCount > 0 ? "已修改 \(modifiedRulesCount) 组" : "\(store.settings?.groups.count ?? 7) 组基础规则")
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.textSub)
                    Image(systemName: "arrow.right")
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(.horizontal, 17)
                .padding(.vertical, 15)
                .background(
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
    }

    private var rightColumn: some View {
        VStack(spacing: 16) {
            if store.activePlan != nil {
                HStack {
                    Text("有一份待确认的分工方案")
                        .font(.system(size: 13.5, weight: .semibold))
                    Spacer()
                    Button("继续核对 →") {
                        store.switchManagerTab(.setup)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 11)
                .background(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .fill(Theme.barBg)
                        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(Theme.heroGoldBorder, lineWidth: 1))
                )
            } else if store.settings?.draft == true {
                HStack {
                    Text("有一份未采用的分工草稿")
                        .font(.system(size: 13.5, weight: .semibold))
                    Spacer()
                    Button("查看草稿 →") {
                        store.switchManagerTab(.setup)
                        store.startPlan(mode: "draft")
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 11)
                .background(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .fill(Theme.barBg)
                        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(Theme.heroGoldBorder, lineWidth: 1))
                )
            }

            // 当前分工 Card
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Text("当前分工")
                        .font(.system(size: 20, weight: .heavy))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Button {
                        store.switchManagerTab(.setup)
                    } label: {
                        HStack(spacing: 4) {
                            Text("调整分工")
                            Image(systemName: "arrow.right")
                                .font(.system(size: 11, weight: .semibold))
                        }
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                    }
                    .buttonStyle(.plain)
                }
                .frame(minHeight: 56)

                if !store.state.basis.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    HStack {
                        Text(store.state.basis)
                            .font(.system(size: 12.5, weight: .medium))
                            .foregroundStyle(Theme.basisFg)
                            .lineLimit(1)
                        Spacer()
                        Button("查看依据 ›") {
                            store.showBasisExplainSheet = true
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(Theme.basisFg)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 7)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.basisBg))
                    .padding(.bottom, 8)
                }

                ForEach(0..<3, id: \.self) { idx in
                    DashedDividerView()
                    overviewRoleRow(index: idx)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 6)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    .shadow(color: Color.black.opacity(0.03), radius: 5, y: 2)
            )

            // 最近任务 Card
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Text("最近任务")
                        .font(.system(size: 20, weight: .heavy))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Button {
                        store.taskFilter = .all
                        store.switchManagerTab(.tasks)
                    } label: {
                        HStack(spacing: 4) {
                            Text("全部记录")
                            Image(systemName: "arrow.right")
                                .font(.system(size: 11, weight: .semibold))
                        }
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                    }
                    .buttonStyle(.plain)
                }
                .frame(minHeight: 56)

                let recentProjects = Array(store.state.projects.prefix(2))
                let recentJobs = Array(store.state.jobs.prefix(max(1, 4 - recentProjects.count)))

                if recentProjects.isEmpty && recentJobs.isEmpty {
                    DashedDividerView()
                    HStack(spacing: 8) {
                        Image(systemName: "tray")
                            .foregroundStyle(Theme.textSub)
                        Text("暂无任务记录。日常可在主导会话提需求，也可在任务记录页手动派单。")
                            .font(.system(size: 13))
                            .foregroundStyle(Theme.textSub)
                    }
                    .frame(maxWidth: .infinity, alignment: .center)
                    .padding(.vertical, 26)
                } else {
                    ForEach(recentProjects) { project in
                        DashedDividerView()
                        Button {
                            store.detailJobId = nil
                            store.isComposerExpanded = false
                            store.detailProjectId = project.id
                            store.switchManagerTab(.tasks)
                        } label: {
                            HStack(spacing: 13) {
                                ZStack {
                                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                                        .fill(Theme.headBg)
                                        .frame(width: 37, height: 37)
                                    Image(systemName: "square.stack.3d.up")
                                        .font(.system(size: 15, weight: .semibold))
                                        .foregroundStyle(Theme.accent)
                                }
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(project.title.isEmpty ? "拆单计划 #\(project.id)" : project.title)
                                        .font(.system(size: 14.5, weight: .semibold))
                                        .foregroundStyle(Theme.textMain)
                                        .lineLimit(1)
                                    Text("拆单计划 · 共 \(project.parts.count) 项子任务")
                                        .font(.system(size: 12))
                                        .foregroundStyle(Theme.textSub)
                                        .lineLimit(1)
                                }
                                Spacer()
                                PhasePillView(text: project.effectivePhase)
                                Image(systemName: "arrow.right")
                                    .font(.system(size: 12, weight: .medium))
                                    .foregroundStyle(Theme.textSub)
                            }
                            .padding(.vertical, 10)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }

                    ForEach(recentJobs) { job in
                        DashedDividerView()
                        Button {
                            store.detailProjectId = nil
                            store.isComposerExpanded = false
                            store.detailJobId = job.id
                            store.switchManagerTab(.tasks)
                        } label: {
                            HStack(spacing: 13) {
                                ZStack {
                                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                                        .fill(Theme.headBg)
                                        .frame(width: 37, height: 37)
                                    Image(systemName: job.kind == "work" || job.kind.isEmpty ? "list.clipboard" : "checkmark.shield")
                                        .font(.system(size: 15, weight: .semibold))
                                        .foregroundStyle(Theme.accent)
                                }
                                VStack(alignment: .leading, spacing: 3) {
                                    let titleLine = !job.prompt.isEmpty
                                        ? String(job.prompt.prefix(48))
                                        : (job.name.isEmpty ? "工单 #\(job.id)" : "\(job.name) · #\(job.id)")
                                    Text(titleLine)
                                        .font(.system(size: 14.5, weight: .semibold))
                                        .foregroundStyle(Theme.textMain)
                                        .lineLimit(1)
                                    let subLine = "\(Theme.kindDisplay(job.kind)) · \(job.name.isEmpty ? job.model : job.name)" +
                                        (job.reason.isEmpty ? "" : " · \(job.reason)")
                                    Text(subLine)
                                        .font(.system(size: 12))
                                        .foregroundStyle(Theme.textSub)
                                        .lineLimit(1)
                                }
                                Spacer()
                                PhasePillView(text: job.effectivePhase)
                                Image(systemName: "arrow.right")
                                    .font(.system(size: 12, weight: .medium))
                                    .foregroundStyle(Theme.textSub)
                            }
                            .padding(.vertical, 10)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 6)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    .shadow(color: Color.black.opacity(0.03), radius: 5, y: 2)
            )
        }
    }

    private func overviewRoleRow(index: Int) -> some View {
        let snap = store.roleSnapshot(for: index)
        let dispName: String = {
            if let m = snap.displayedMember {
                let base = m.name.isEmpty ? (m.model.isEmpty ? "未命名成员" : m.model) : m.name
                return snap.acceptedMembers.count > 1 ? "\(base) 等 \(snap.acceptedMembers.count) 个" : base
            }
            return index == 1 && store.isTeamConfigured ? "按规则自动分配" : "待配置"
        }()

        let subDetail: String = {
            if !snap.temporaryReason.isEmpty {
                let baseLabel = snap.baseMember?.name ?? "默认分工"
                return "本单接手 · 默认 \(baseLabel) · \(snap.temporaryReason)"
            }
            let savedReason = index < store.state.reasons.count ? store.state.reasons[index].trimmingCharacters(in: .whitespacesAndNewlines) : ""
            if let m = snap.displayedMember {
                let src = store.sourceDisplayName(for: m.source)
                if !savedReason.isEmpty {
                    return savedReason.contains(src) ? savedReason : "\(src) · \(savedReason)"
                }
                if index == 2 {
                    return "\(src) · 独立评审按作者回避"
                }
                if index == 1, let lead = store.currentLeadMember,
                   LegionStore.canonicalMemberFamily(lead) == LegionStore.canonicalMemberFamily(m) {
                    return "\(src) · 独立执行会话"
                }
                return m.model.isEmpty || m.model == m.name ? src : "\(src) · \(m.model)"
            }
            return savedReason.isEmpty ? PlanData.roleDescriptions[index] : savedReason
        }()

        let dotColor: Color = {
            if snap.isWorking || ["待验收", "待合稿"].contains(snap.statusText) {
                return Theme.rgb(0xE5, 0xA1, 0x40)
            }
            if store.isGloballyPaused || snap.statusText == "未配置" {
                return Theme.rgb(0xBF, 0x81, 0x35)
            }
            return Theme.rgb(0x3C, 0x8D, 0x65)
        }()

        let statusFg: Color = {
            if snap.isWorking || ["待验收", "待合稿"].contains(snap.statusText) {
                return Theme.rgb(0x93, 0x52, 0x12)
            }
            if store.isGloballyPaused || snap.statusText == "未配置" {
                return Theme.rgb(0x76, 0x52, 0x31)
            }
            return Theme.rgb(0x35, 0x63, 0x4D)
        }()

        let fullModelTip: String = {
            if let m = snap.displayedMember {
                return "\(snap.roleTitle)：\(m.name)（请求模型：\(m.model.isEmpty ? "默认" : m.model)）"
            }
            return "\(snap.roleTitle)：\(dispName)"
        }()

        return Button {
            store.inspectingRoleIndex = index
        } label: {
            HStack(spacing: 11) {
                RoleMedallionView(
                    roleIndex: index,
                    size: 46,
                    isLive: snap.isWorking,
                    hasAttention: snap.needsAttention
                )
                RoleBadgeTagView(roleIndex: index)
                VStack(alignment: .leading, spacing: 3) {
                    Text(dispName)
                        .font(.system(size: 16.5, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                        .lineLimit(1)
                    Text(subDetail)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                        .lineLimit(2)
                }
                Spacer(minLength: 8)
                HStack(spacing: 6) {
                    Circle()
                        .fill(dotColor)
                        .frame(width: 7, height: 7)
                    Text(snap.statusText)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(statusFg)
                }
                Image(systemName: "arrow.right")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(Theme.rgb(0x96, 0x7B, 0x57))
            }
            .padding(.vertical, 10)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(fullModelTip)
    }
}

// MARK: - V8 Page 2: 分工配置 · B1 Split Layout (SetupTabContentView)

private struct ChatLinkState: Decodable {
    var folder: String, message: String, worker: String, code: String
    var registered: Bool, pending: Bool, verified: Bool, allowed: Bool
}

@MainActor
private final class ChatLinkModel: ObservableObject {
    @Published var selected = ""
    @Published var link: ChatLinkState?
    @Published var warning = ""
    @Published var busy = false
    @Published var confirm = false
    @Published var inspected = false
}

private struct ChatLinkCard: View {
    @ObservedObject var store: LegionStore
    @StateObject private var model = ChatLinkModel()
    private var pending: Bool { model.link?.pending == true }
    private var folder: String { pending ? model.link?.folder ?? "" : model.selected }
    private func request(_ op: String) async {
        guard !model.busy else { return }
        model.busy = true
        defer { model.busy = false }
        var payload: [String:Any] = ["op":op, "folder":folder]
        if op == "chat_allow" {
            payload["code"] = model.link?.code
            payload["worker"] = model.link?.worker
        }
        do {
            let bytes = try await CoreIPC.send(payload)
            let next = try JSONDecoder().decode(ChatLinkState.self, from: bytes)
            model.link = next
            if !next.folder.isEmpty && (model.selected.isEmpty || next.pending) { model.selected = next.folder }
            if op == "chat_inspect" { model.inspected = true }
            if op == "chat_off" { model.inspected = false }
            model.warning = ""
        } catch {
            model.warning = error.localizedDescription
            model.inspected = false
            if let data = try? await CoreIPC.send(["op":"chat_state"]) {
                model.link = try? JSONDecoder().decode(ChatLinkState.self, from:data)
            }
        }
    }
    private func pick() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false; panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false; panel.prompt = "选择项目"
        guard panel.runModal() == .OK, let path = panel.url?.path else { return }
        model.selected = path; model.inspected = false
        Task { await request("chat_inspect") }
    }
    var body: some View {
        VStack(alignment:.leading, spacing:9) {
            HStack {
                Label("Codex 聊天接入", systemImage:"bubble.left.and.bubble.right")
                    .font(.system(size:16,weight:.bold))
                Spacer()
                if model.busy { ProgressView().controlSize(.small) }
            }
            if !folder.isEmpty {
                Text(folder).lineLimit(2).truncationMode(.middle).help(folder).textSelection(.enabled)
            }
            if store.isCodexMember(store.currentLeadMember) && store.state.leadMode != "desktop" {
                Text("请在成员管理点 Codex 成员名，选择「设为桌面主导」，再核对聊天。")
                    .foregroundStyle(Theme.warnText).fixedSize(horizontal:false,vertical:true)
            }
            Text("仅写入所选项目的 .codex/config.toml。同项目的聊天、编辑器和命令行可能看见入口。查码只确认连接，派单需单独授权。工坊未验证桌面聊天的实际型号。")
                .foregroundStyle(Theme.textSub).fixedSize(horizontal:false,vertical:true)
            if !model.warning.isEmpty {
                Text(model.warning).foregroundStyle(Theme.errText).fixedSize(horizontal:false,vertical:true).textSelection(.enabled)
            } else if let link = model.link {
                Text(link.message).foregroundStyle(link.verified ? Theme.green : Theme.textMain).fixedSize(horizontal:false,vertical:true).textSelection(.enabled)
            }
            if let v = model.link, v.verified && !store.isGloballyPaused && model.warning.isEmpty {
                Text("聊天校验码  \(v.code)").font(.system(size:12,weight:.semibold,design:.monospaced)).textSelection(.enabled)
                if v.worker.isEmpty {
                    Text("已接通只读查询。要派单，请选择 Codex 桌面主导和可直接执行文字任务的另一位成员，重新查码。")
                        .fixedSize(horizontal:false,vertical:true)
                } else if !v.allowed {
                    Button("允许这条聊天派单…") { model.confirm = true }
                }
            }
            if model.link?.allowed == true && !store.isGloballyPaused && model.warning.isEmpty {
                Text("已允许派单 · \(model.link?.worker ?? "")").foregroundStyle(Theme.green)
                Button("取消派单授权") { Task { await request("chat_revoke") } }
            }
            HStack(spacing:7) {
                if pending {
                    Button("检查连接") { Task { await request("chat_state") } }
                    Button("断开接入") { Task { await request("chat_off") } }
                } else {
                    Button(folder.isEmpty ? "选择项目" : "换项目") { pick() }
                    if !folder.isEmpty {
                        if model.inspected || (model.link?.folder == folder && model.warning.isEmpty) {
                            Button(model.link?.folder == folder ? "恢复接入" : "启用接入") { Task { await request("chat_on") } }.disabled(store.isGloballyPaused)
                        } else {
                            Button("重新检查") { Task { await request("chat_inspect") } }
                        }
                    }
                }
            }
            if pending && model.link?.verified != true {
                Text("查完校验码再点检查连接。停用后恢复，原聊天需重新查码。")
                    .foregroundStyle(Theme.textSub).fixedSize(horizontal:false,vertical:true)
            }
        }
        .font(.system(size:12.5)).foregroundStyle(Theme.textMain)
        .buttonStyle(.bordered).controlSize(.small).disabled(model.busy || store.isTogglingPause)
        .padding(15).frame(maxWidth:.infinity,alignment:.leading)
        .background(RoundedRectangle(cornerRadius:16).fill(Theme.cardBg))
        .overlay(RoundedRectangle(cornerRadius:16).stroke(Theme.border,lineWidth:1))
        .task(id:store.state.rev) { await request("chat_state") }
        .alert("只允许校验码一致的聊天派单？",isPresented:$model.confirm) {
            Button("取消",role:.cancel) {}
            Button("允许这条聊天") { Task { await request("chat_allow") } }
        } message: {
            Text("请核对聊天校验码 \(model.link?.code ?? "")。这条聊天可把普通文字直接交给 \(model.link?.worker ?? "")，可能消耗额度。暂停、退出、变更分工或断开后需重新授权。")
        }
    }
}

struct SetupTabContentView: View {
    @ObservedObject var store: LegionStore

    private var isPlanMode: Bool {
        store.activePlan != nil || store.isLoadingPlan
    }

    private var modifiedRulesCount: Int {
        store.settings?.groups.filter(\.isModifiedFromDefault).count ?? 0
    }

    private var currentBasisText: String {
        if let plan = store.activePlan {
            return plan.basis.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return store.state.basis.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var boardTitle: String {
        if store.activePlan != nil || store.isLoadingPlan {
            return (store.isEditingPlan || store.editingLocked.contains(true)) ? "自己安排分工" : "建议这样分工"
        }
        if store.isTeamConfigured {
            return store.isGloballyPaused ? "当前配置已停用" : "当前分工"
        }
        return "角色分工"
    }

    private var boardStatusTag: (text: String, isOn: Bool) {
        if store.activePlan != nil || store.isLoadingPlan {
            return ("待确认", false)
        }
        if store.isGloballyPaused {
            return ("已暂停", false)
        }
        if store.isTeamConfigured {
            return ("已启用", true)
        }
        if store.settings?.draft == true {
            return ("已存草稿", false)
        }
        return ("待配置", false)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            topStatusAlerts

            HStack(alignment: .top, spacing: 20) {
                leftSetupMenuColumn
                    .frame(width: 280)
                rightSetupBoardColumn
                    .frame(maxWidth: .infinity)
            }
        }
    }

    @ViewBuilder
    private var topStatusAlerts: some View {
        if let sNotice = store.settings?.notice.trimmingCharacters(in: .whitespacesAndNewlines), !sNotice.isEmpty {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: "info.circle.fill")
                    .foregroundStyle(Theme.accent)
                    .padding(.top, 1)
                Text(sNotice)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textMain)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(13)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        }

        if let sErr = store.settingsError {
            HStack(spacing: 12) {
                Image(systemName: "exclamationmark.octagon.fill")
                    .foregroundStyle(Theme.errText)
                Text(sErr)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.errText)
                    .textSelection(.enabled)
                Spacer()
                Button(store.isSettingsQueryBlocked ? "手动重试" : "重新读取") {
                    Task { await store.loadSettings(preserveErrors: false, manual: true) }
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Theme.accent)
            }
            .padding(13)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.errBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
            )
        }

        if let pMsg = store.planMessage {
            HStack(spacing: 10) {
                Image(systemName: "checkmark.circle.fill")
                    .foregroundStyle(Theme.green)
                Text(pMsg)
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textMain)
                    .textSelection(.enabled)
                Spacer()
                Button("关闭") {
                    store.planMessage = nil
                }
                .buttonStyle(.plain)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(Theme.accent)
            }
            .padding(12)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.greenSoft)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.green.opacity(0.3), lineWidth: 1))
            )
        }
    }

    private var leftSetupMenuColumn: some View {
        VStack(spacing: 13) {
            // 1. 一键配置 Golden Box
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 7) {
                    Text("一键配置")
                        .font(.system(size: 22, weight: .heavy))
                        .foregroundStyle(Theme.textMain)
                    Text("先看分工，确认后才短测。桌面主导可先不设评审。")
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.rgb(0x62, 0x4B, 0x2A))
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, 8)

                    Button {
                        store.startPlan(mode: "auto")
                    } label: {
                        HStack(spacing: 6) {
                            if store.isLoadingPlan && store.activePlanMode == "auto" {
                                ProgressView().controlSize(.small)
                            } else {
                                Image(systemName: "sparkles")
                                    .font(.system(size: 12.5, weight: .bold))
                            }
                            Text(
                                store.isLoadingPlan && store.activePlanMode == "auto"
                                    ? "正在扫描…"
                                    : ((store.isTeamConfigured || store.activePlan != nil) ? "重新扫描" : "开始一键配置")
                            )
                            .font(.system(size: 13.5, weight: .bold))
                        }
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 17)
                        .padding(.vertical, 9.5)
                        .background(
                            Capsule(style: .continuous)
                                .fill(store.isPlanBusy ? Color.gray.opacity(0.5) : Theme.espresso)
                        )
                    }
                    .buttonStyle(.plain)
                    .disabled(store.isPlanBusy)
                    Button("Codex 桌面主导 + Gemini 执行") {
                        store.startPlan(mode: "desktop")
                    }
                    .buttonStyle(WorkshopAction()).disabled(store.isPlanBusy)
                    Text("首次找 Gemini，先勾选下方在线名单。此组合不开终端，不改变聊天里的型号。")
                        .font(.system(size: 11.5)).foregroundStyle(Theme.textSub)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.top, 20)
                .padding(.bottom, 17)

                VStack(alignment: .leading, spacing: 3) {
                    Toggle(isOn: $store.queryOnline) {
                        Text("同时查询在线名单")
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(Theme.textMain)
                    }
                    .toggleStyle(.checkbox)
                    .disabled(store.isPlanBusy)

                    Text(store.queryOnline ? "扫描时一并读取反重力与已连接接口在线名单" : "默认只读取本机与本地配置")
                        .font(.system(size: 11.5))
                        .foregroundStyle(Theme.textSub)
                        .padding(.leading, 20)
                }
                .padding(.horizontal, 18)
                .padding(.vertical, 12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.rgb(0xFF, 0xF5, 0xDD).opacity(0.75))
                .overlay(alignment: .top) {
                    Rectangle().fill(Theme.heroGoldBorder.opacity(0.45)).frame(height: 1)
                }
            }
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.heroGoldBg)
            )
            .clipShape(RoundedRectangle(cornerRadius: 17, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .stroke(Theme.heroGoldBorder, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(0.04), radius: 4, y: 2)

            ChatLinkCard(store: store)

            // 2. 手动配置 Sage Card
            Button {
                store.startPlan(mode: "manual")
            } label: {
                HStack(spacing: 10) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("手动配置")
                            .font(.system(size: 19, weight: .heavy))
                            .foregroundStyle(Theme.textMain)
                        Text("自己选模型，也能单独换人")
                            .font(.system(size: 12.5))
                            .foregroundStyle(Theme.rgb(0x49, 0x5B, 0x46))
                    }
                    Spacer()
                    Image(systemName: "arrow.right")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Theme.rgb(0x3B, 0x52, 0x3D))
                }
                .padding(.horizontal, 17)
                .padding(.vertical, 18)
                .background(
                    RoundedRectangle(cornerRadius: 17, style: .continuous)
                        .fill(Theme.customSageBg)
                        .overlay(
                            RoundedRectangle(cornerRadius: 17, style: .continuous)
                                .stroke(Theme.customSageBorder, lineWidth: 1)
                        )
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(store.isPlanBusy)

            // 3. 执行偏好 Box
            Button {
                store.showPolicySheet = true
            } label: {
                HStack {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("执行偏好")
                            .font(.system(size: 14.5, weight: .bold))
                            .foregroundStyle(Theme.textMain)
                        Text(LegionStore.policyDisplayName(store.effectivePolicy))
                            .font(.system(size: 12))
                            .foregroundStyle(Theme.textSub)
                    }
                    Spacer()
                    Image(systemName: "chevron.right")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(.horizontal, 17)
                .padding(.vertical, 13)
                .background(
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(store.isApplyingPlan || store.isSavingPlan)

            // 4. 工作规则 Box
            Button {
                store.switchManagerTab(.rules)
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "book")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(Theme.textMain)
                    Text("工作规则")
                        .font(.system(size: 14.5, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Text(modifiedRulesCount > 0 ? "已改 \(modifiedRulesCount) 组" : "\(store.settings?.groups.count ?? 7) 组规则")
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                    Image(systemName: "arrow.right")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(.horizontal, 17)
                .padding(.vertical, 14)
                .background(
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
    }

    private var rightSetupBoardColumn: some View {
        VStack(alignment: .leading, spacing: 14) {
            if store.settings?.draft == true && !isPlanMode {
                HStack {
                    HStack(spacing: 8) {
                        Text("有一份待采用的分工草稿")
                            .font(.system(size: 13.5, weight: .bold))
                        Text("尚未验证启用")
                            .font(.system(size: 12))
                            .foregroundStyle(Theme.textSub)
                    }
                    Spacer()
                    Button("继续配置 →") {
                        store.startPlan(mode: "draft")
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.accent)
                    .disabled(store.isPlanBusy)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 11)
                .background(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .fill(Theme.barBg)
                        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(Theme.heroGoldBorder, lineWidth: 1))
                )
            }

            VStack(alignment: .leading, spacing: 0) {
                // Board Header
                HStack(spacing: 10) {
                    Text(boardTitle)
                        .font(.system(size: 22, weight: .heavy))
                        .foregroundStyle(Theme.textMain)

                    if isPlanMode && store.editingLocked.contains(true) {
                        Text("含手动指定")
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(Theme.accent)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(Theme.blueSoft))
                    }

                    Spacer()

                    if store.activePlan != nil && store.editingLocked.contains(true) {
                        Button("恢复自动推荐") {
                            store.startPlan(mode: "auto", reset: true)
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                        .disabled(store.isPlanBusy)
                    }

                    let tag = boardStatusTag
                    Text(tag.text)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(tag.isOn ? Theme.green : Theme.warnText)
                        .padding(.horizontal, 11)
                        .padding(.vertical, 4.5)
                        .background(
                            Capsule(style: .continuous)
                                .fill(tag.isOn ? Theme.greenSoft : Theme.warnBg)
                        )
                }
                .frame(minHeight: 66)

                Divider().overlay(Theme.line)

                if let err = store.planError {
                    HStack(alignment: .top, spacing: 10) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundStyle(Theme.errText)
                        Text(err)
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(Theme.errText)
                            .textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        Button("关闭") {
                            store.planError = nil
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                    }
                    .padding(12)
                    .background(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(Theme.errBg)
                            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                    )
                    .padding(.top, 12)
                }

                if !currentBasisText.isEmpty {
                    HStack {
                        Text(currentBasisText)
                            .font(.system(size: 12.5, weight: .medium))
                            .foregroundStyle(Theme.basisFg)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        Button("查看依据 ›") {
                            store.showBasisExplainSheet = true
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(Theme.basisFg)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 7.5)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.basisBg))
                    .padding(.top, 12)
                }

                // 3 B1 Role Rows
                if store.isLoadingPlan {
                    HStack(spacing: 10) {
                        ProgressView().controlSize(.small)
                        Text(store.queryOnline ? "正在读取本机与在线来源候选名单…" : "正在读取本机与本地分工候选…")
                            .font(.system(size: 13.5))
                            .foregroundStyle(Theme.textSub)
                    }
                    .padding(.vertical, 44)
                    .frame(maxWidth: .infinity, alignment: .center)
                } else if let plan = store.activePlan {
                    VStack(spacing: 0) {
                        ForEach(0..<3, id: \.self) { idx in
                            if idx > 0 {
                                DashedDividerView()
                            }
                            B1PlanRoleRowView(store: store, plan: plan, roleIndex: idx)
                        }
                    }
                    .padding(.vertical, 4)

                    let missingRoles = store.missingRoleTitlesInPlan
                    if plan.items.isEmpty || !missingRoles.isEmpty {
                        missingCandidateBanner(plan: plan, missingRoles: missingRoles)
                            .padding(.bottom, 12)
                    }

                    Divider().overlay(Theme.line)

                    VStack(alignment: .leading, spacing: 14) {
                        if plan.agyLead {
                            VStack(alignment: .leading, spacing: 5) {
                                Toggle("允许主导自动执行工坊日常管理操作", isOn: Binding(
                                    get: { store.editingRoutineOps },
                                    set: { value in
                                        store.editingRoutineOps = value
                                        store.isQuoteDirty = true
                                        store.requestQuote()
                                    }
                                )).toggleStyle(.checkbox).font(.system(size: 13, weight: .semibold))
                                Text("仅限工坊新开的反重力会话。读规则、查进度、建计划、登记验收和保存合稿。按已配置的分工直接执行普通文字单，额外费用会另问。")
                                    .font(.system(size: 12)).foregroundStyle(Theme.textSub)
                                    .fixedSize(horizontal: false, vertical: true).padding(.leading, 20)
                            }.disabled(store.isPlanBusy)
                        }
                        summaryBeforeApplyBox(plan: plan)
                        planActionButtonsRow

                        if !plan.notes.isEmpty {
                            PlanNotesDisclosureView(
                                notes: plan.notes,
                                isExpanded: $store.isPlanNotesExpanded
                            )
                        }

                        PlanItemsDetailDisclosureView(
                            items: plan.items,
                            pickedIds: store.editingPick,
                            isExpanded: $store.isPlanDetailsExpanded
                        )
                    }
                    .padding(.vertical, 16)
                } else {
                    VStack(spacing: 0) {
                        ForEach(0..<3, id: \.self) { idx in
                            if idx > 0 {
                                DashedDividerView()
                            }
                            activeOrEmptyRoleRow(index: idx)
                        }
                    }
                    .padding(.vertical, 4)

                    Divider().overlay(Theme.line)

                    idleBoardFooter
                        .padding(.vertical, 15)
                }
            }
            .padding(.horizontal, 22)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    .shadow(color: Color.black.opacity(0.03), radius: 5, y: 2)
            )
        }
    }

    private func activeOrEmptyRoleRow(index: Int) -> some View {
        let activeNames = store.settings?.activeNames ?? ["", "", ""]
        let activeIds = store.settings?.active ?? ["", "", ""]
        let fallbackId: String = {
            let fromSettings = index < activeIds.count ? activeIds[index].trimmingCharacters(in: .whitespacesAndNewlines) : ""
            if !fromSettings.isEmpty { return fromSettings }
            switch index {
            case 0: return store.state.lead
            case 1: return store.state.prefer
            case 2: return store.state.review
            default: return ""
            }
        }()
        let member = store.state.members.first(where: { $0.id == fallbackId })
        let rawActiveName = index < activeNames.count ? activeNames[index].trimmingCharacters(in: .whitespacesAndNewlines) : ""
        let titleText: String = {
            if let m = member {
                return m.name.isEmpty ? m.model : m.name
            }
            if !rawActiveName.isEmpty {
                return rawActiveName.components(separatedBy: " · ").first ?? rawActiveName
            }
            return store.isTeamConfigured ? (index == 1 ? "按规则自动分配" : "未选定模型") : PlanData.roleDescriptions[index]
        }()

        let savedReason = index < store.state.reasons.count ? store.state.reasons[index].trimmingCharacters(in: .whitespacesAndNewlines) : ""
        let subText: String = {
            if let m = member {
                let src = store.sourceDisplayName(for: m.source)
                let modelNote = (!m.model.isEmpty && m.model != m.name) ? " · \(m.model)" : ""
                let reasonNote = savedReason.isEmpty ? "" : " · \(savedReason)"
                return "\(src)\(modelNote)\(reasonNote)"
            }
            if !rawActiveName.isEmpty {
                let parts = rawActiveName.components(separatedBy: " · ")
                let rest = parts.dropFirst().joined(separator: " · ")
                return [rest, savedReason].filter { !$0.isEmpty }.joined(separator: " · ")
            }
            return savedReason
        }()

        return HStack(spacing: 14) {
            RoleMedallionView(roleIndex: index, size: 50)
            RoleBadgeTagView(roleIndex: index)

            VStack(alignment: .leading, spacing: 4) {
                Text(titleText)
                    .font(.system(size: 16.5, weight: .bold))
                    .foregroundStyle(Theme.textMain)
                    .fixedSize(horizontal: false, vertical: true)
                if !subText.isEmpty {
                    Text(subText)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Spacer(minLength: 8)

            Button {
                store.startPlan(mode: "manual", focusRoleIndex: index)
            } label: {
                HStack(spacing: 5) {
                    Text(store.isTeamConfigured ? "换模型" : "选择模型")
                        .font(.system(size: 13, weight: .semibold))
                    Image(systemName: "chevron.down")
                        .font(.system(size: 10.5, weight: .bold))
                }
                .foregroundStyle(Theme.rgb(0x68, 0x45, 0x24))
                .padding(.horizontal, 13)
                .padding(.vertical, 7)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.inputBg)
                        .overlay(Capsule(style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
            }
            .buttonStyle(.plain)
            .disabled(store.isPlanBusy)
        }
        .frame(minHeight: 88)
        .padding(.vertical, 6)
    }

    @ViewBuilder
    private var idleBoardFooter: some View {
        if store.isTeamConfigured {
            HStack(spacing: 12) {
                Text(store.isGloballyPaused ? "已暂停全部新派单，原分工保留" : "分工已生效")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(store.isGloballyPaused ? Theme.warnText : Theme.green)

                Button(store.isGloballyPaused ? "恢复使用" : "停用当前配置") {
                    store.toggleGlobalPause(to: !store.isGloballyPaused)
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .disabled(store.isTogglingPause)

                Spacer()

                Button {
                    store.startPlan(mode: "manual")
                } label: {
                    Text("调整分工")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Theme.textMain)
                        .padding(.horizontal, 15)
                        .padding(.vertical, 8)
                        .background(
                            Capsule(style: .continuous)
                                .fill(Theme.cardBg)
                                .overlay(Capsule(style: .continuous).stroke(Theme.pillBorder, lineWidth: 1.2))
                        )
                }
                .buttonStyle(.plain)
                .disabled(store.isPlanBusy)

                Button {
                    store.switchManagerTab(.overview)
                } label: {
                    Text("返回概览 →")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 17)
                        .padding(.vertical, 8.5)
                        .background(Capsule(style: .continuous).fill(Theme.espresso))
                }
                .buttonStyle(.plain)
            }
        } else {
            HStack(spacing: 8) {
                Image(systemName: "info.circle")
                    .foregroundStyle(Theme.textSub)
                Text("点左侧「一键配置」先看推荐名单，确认后才会发起短测。")
                    .font(.system(size: 13))
                    .foregroundStyle(Theme.textSub)
                Spacer()
                Button("＋ 添加成员") {
                    store.openAddSheet()
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Theme.accent)
            }
        }
    }

    private func missingCandidateBanner(plan: PlanData, missingRoles: [String]) -> some View {
        HStack(alignment: .top, spacing: 11) {
            Image(systemName: "person.crop.circle.badge.exclamationmark")
                .font(.system(size: 17))
                .foregroundStyle(Theme.warnText)
                .padding(.top, 1)
            VStack(alignment: .leading, spacing: 6) {
                Text(
                    plan.items.isEmpty
                        ? "还没有可用型号，暂时无法采用。"
                        : "请重新选择「\(missingRoles.joined(separator: "、"))」的可用型号。"
                )
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.warnText)
                HStack(spacing: 14) {
                    Button("＋ 添加成员") {
                        store.openAddSheet()
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.accent)

                    Button("前往成员管理") {
                        store.switchManagerTab(.roster)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.accent)

                    Button("重新扫描") {
                        store.startPlan(mode: store.isEditingPlan ? "manual" : "auto")
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.green)
                    .disabled(store.isPlanBusy)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 11, style: .continuous)
                .fill(Theme.warnBg)
                .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
        )
    }

    @ViewBuilder
    private func summaryBeforeApplyBox(plan: PlanData) -> some View {
        if store.isQuoting {
            HStack(spacing: 10) {
                ProgressView().controlSize(.small)
                Text("正在根据最新选择重新计算风险与费用摘要…")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.accent)
                Spacer()
            }
            .padding(13)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        } else if store.isQuoteDirty {
            HStack(spacing: 12) {
                Image(systemName: "arrow.triangle.2.circlepath.circle.fill")
                    .font(.system(size: 16))
                    .foregroundStyle(Theme.warnText)
                Text("分工或执行偏好已更改，旧摘要已失效。请点击「查看建议」刷新风险与费用摘要后再保存或采用。")
                    .font(.system(size: 12.5, weight: .medium))
                    .foregroundStyle(Theme.warnText)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                Button {
                    store.requestQuote()
                } label: {
                    Text("查看建议")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 7)
                        .background(Capsule(style: .continuous).fill(Theme.espresso))
                }
                .buttonStyle(.plain)
                .disabled(store.isPlanBusy)
            }
            .padding(13)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        } else {
            HStack(alignment: .top, spacing: 9) {
                Image(systemName: "info.circle")
                    .font(.system(size: 14))
                    .foregroundStyle(Theme.warnText)
                    .padding(.top, 2)
                VStack(alignment: .leading, spacing: 4) {
                    Text(store.hasCompletePlanPick ? "风险与费用摘要" : "下一步怎么做")
                        .font(.system(size: 12, weight: .bold))
                        .foregroundStyle(Theme.warnText)
                    Text(plan.summary.isEmpty ? "验证和新会话可能消耗现有账号额度，确认后才会发起短测。" : plan.summary)
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textMain)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            .padding(13)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.rgb(0xFA, 0xF1, 0xDC))
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        }
    }

    private var canClickApply: Bool {
        !store.isGloballyPaused && !store.isPlanBusy && !store.isQuoteDirty && !store.latestPlanToken.isEmpty && store.hasCompletePlanPick
    }

    private var canClickSave: Bool {
        !store.isPlanBusy && !store.isQuoteDirty && !store.latestPlanToken.isEmpty
    }

    private var planActionButtonsRow: some View {
        VStack(alignment: .leading, spacing: 10) {
            if store.isApplyingPlan {
                HStack(spacing: 10) {
                    ProgressView().controlSize(.small)
                    Text("正在逐项验证并采用配置（最多验证 3 项，耗时可能约 300 秒，请勿重复点击）…")
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(Theme.accent)
                    Spacer()
                }
                .padding(11)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.blueSoft))
            }

            HStack(spacing: 10) {
                Button("取消调整") {
                    store.cancelActivePlan()
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .disabled(store.isApplyingPlan || store.isSavingPlan)

                Button {
                    store.toggleGlobalPause(to: !store.isGloballyPaused)
                } label: {
                    Text(store.isGloballyPaused ? "恢复新派单" : "暂停派单")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(store.isGloballyPaused ? Theme.green : Theme.warnText)
                }
                .buttonStyle(.plain)
                .disabled(store.isTogglingPause)

                Spacer()

                Button {
                    store.saveCurrentPlan()
                } label: {
                    HStack(spacing: 5) {
                        if store.isSavingPlan {
                            ProgressView().controlSize(.small)
                        }
                        Text(store.isSavingPlan ? "保存中…" : "只存草稿")
                            .font(.system(size: 13, weight: .semibold))
                    }
                    .foregroundStyle(canClickSave ? Theme.textMain : Theme.textSub)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 9)
                    .background(
                        Capsule(style: .continuous)
                            .fill(Theme.cardBg)
                            .overlay(Capsule(style: .continuous).stroke(canClickSave ? Theme.pillBorder : Theme.border, lineWidth: 1.2))
                    )
                }
                .buttonStyle(.plain)
                .disabled(!canClickSave)

                Button {
                    store.applyCurrentPlan()
                } label: {
                    HStack(spacing: 6) {
                        if store.isApplyingPlan {
                            ProgressView().controlSize(.small)
                        }
                        Text(store.isApplyingPlan ? "验证并采用中…" : "验证并采用")
                            .font(.system(size: 13.5, weight: .bold))
                    }
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 19)
                    .padding(.vertical, 9.5)
                    .background(
                        Capsule(style: .continuous)
                            .fill(canClickApply ? Theme.espresso : Color.gray.opacity(0.45))
                    )
                }
                .buttonStyle(.plain)
                .disabled(!canClickApply)
            }
        }
    }
}

struct B1PlanRoleRowView: View {
    @ObservedObject var store: LegionStore
    let plan: PlanData
    let roleIndex: Int

    private var roleTitle: String {
        PlanData.roleTitles[roleIndex]
    }

    private var isLocked: Bool {
        roleIndex < store.editingLocked.count ? store.editingLocked[roleIndex] : false
    }

    private var pickedId: String {
        roleIndex < store.editingPick.count ? store.editingPick[roleIndex] : ""
    }

    private var candidates: [PlanCandidateItem] {
        store.selectablePlanItems(forRoleIndex: roleIndex)
    }

    private var currentItem: PlanCandidateItem? {
        store.planItem(for: pickedId)
    }

    private var roleReason: String {
        guard roleIndex < plan.reasons.count else {return ""}
        let reason = plan.reasons[roleIndex]
        guard let item = currentItem else { return reason }
        return reason.replacingOccurrences(of: " · " + item.source, with: "")
    }

    private var paperOptions: [PaperSelectOption<String>] {
        candidates.map { item in
            let otherRoles = (0..<3).compactMap { j -> String? in
                guard j != roleIndex, j < store.editingPick.count, store.editingPick[j] == item.id else { return nil }
                return PlanData.roleTitles[j]
            }
            let alsoNote = otherRoles.isEmpty ? "" : " · 兼任\(otherRoles.joined(separator: "、"))"
            let sub = [
                item.platform.isEmpty ? "" : item.platform,
                item.source,
                item.model.isEmpty || item.model == item.name ? "" : item.model
            ].filter { !$0.isEmpty }.joined(separator: " · ") + alsoNote
            let label = item.name.isEmpty ? (item.model.isEmpty ? item.id : item.model) : item.name
            return PaperSelectOption(
                value: item.id,
                label: "\(label)（\(item.platform.isEmpty ? item.source : item.platform)）",
                subtitle: sub,
                isEnabled: item.selectable
            )
        }
    }

    private var selectionBinding: Binding<String> {
        Binding(
            get: {
                let id = pickedId
                return candidates.contains(where: { $0.id == id }) ? id : ""
            },
            set: { newValue in
                let currentMapped = candidates.contains(where: { $0.id == pickedId }) ? pickedId : ""
                guard !newValue.isEmpty, newValue != currentMapped else { return }
                store.userDidPickPlanRole(index: roleIndex, newItemId: newValue)
            }
        )
    }

    var body: some View {
        let expanded = store.expandedSetupRoleDrawer == roleIndex
        VStack(alignment:.leading,spacing:8) {
        HStack(alignment: .center, spacing: 14) {
            RoleMedallionView(roleIndex: roleIndex, size: 50)
            RoleBadgeTagView(roleIndex: roleIndex)

            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 7) {
                    if let item = currentItem {
                        Text(item.name.isEmpty ? (item.model.isEmpty ? item.id : item.model) : item.name)
                            .font(.system(size: 16, weight: .bold))
                            .foregroundStyle(Theme.textMain)
                    } else {
                        Text(roleIndex == 2 && plan.desktopLead ? "暂不设评审" : "未选定\(roleTitle)模型")
                            .font(.system(size: 15.5, weight: .bold))
                            .foregroundStyle(Theme.warnText)
                    }
                    if isLocked {
                        Text("手动")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(Theme.accent)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 1.5)
                            .background(Capsule().fill(Theme.blueSoft))
                    }
                }

                if let item = currentItem {
                    let meta = "\(item.platform.isEmpty ? "本地" : item.platform) · \(item.source.isEmpty ? "默认来源" : item.source)" +
                        ((!item.model.isEmpty && item.model != item.name) ? " · \(item.model)" : "")
                    Text(meta)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                        .lineLimit(2).help(meta)
                }

                if !roleReason.isEmpty {
                    Text(roleReason)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.basisFg)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            if roleIndex == 2 && plan.desktopLead && !pickedId.isEmpty {
                Button("暂不设评审") { store.userDidPickPlanRole(index: 2, newItemId: "") }
                    .buttonStyle(WorkshopAction()).disabled(store.isPlanBusy)
            }
            if candidates.isEmpty {
                Button("＋ 添加成员") {
                    store.openAddSheet()
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Theme.accent)
            } else {
                Button(expanded ? "收起  ⌃" : (currentItem == nil ? "选择模型  ⌄" : "换模型  ⌄")) {
                    store.expandedSetupRoleDrawer = expanded ? nil : roleIndex
                }.buttonStyle(WorkshopAction()).disabled(store.isPlanBusy)
            }
        }.frame(minHeight:82)
        if expanded && !candidates.isEmpty {
            HStack {
                Text("选择\(roleTitle)").font(.subheadline.bold())
                PaperSelect(id:"b1-plan-role-\(roleIndex)",title:"为\(roleTitle)选择模型",selection:selectionBinding,options:paperOptions,placeholder:"选择\(roleTitle)模型",isDisabled:store.isPlanBusy)
            }.padding(12).background(Theme.headBg,in:RoundedRectangle(cornerRadius:12))
        }
        }.padding(.vertical,8)
    }
}

// MARK: - V8 Sheets: Role Inspector, Policy, Basis & Quota Details

struct RoleInspectorSheetView: View {
    @ObservedObject var store: LegionStore
    let roleIndex: Int

    private var roleNote: String {
        switch roleIndex {
        case 0:
            return "负责判断、拆单、合并与验收。普通执行可交给同家独立会话，执行者不能再派单。"
        case 1:
            return "只完成分配的工作并交回成果。在开启主力会员优先时，可按轻、常规、重使用同会员独立执行会话。"
        default:
            return "普通审稿允许同家自查并明示；异构双盲与独立挑刺会自动排除主导、全部作者与未知家族。"
        }
    }

    var body: some View {
        let snap = store.roleSnapshot(for: roleIndex)
        let dispName = snap.displayedMember?.name ?? (roleIndex == 1 ? "按规则自动分配" : "待配置")
        let sourceText = snap.displayedMember.map { store.sourceDisplayName(for: $0.source) } ?? "未绑定来源"
        let modelText = snap.displayedMember?.model ?? ""
        let savedReason = roleIndex < store.state.reasons.count ? store.state.reasons[roleIndex].trimmingCharacters(in: .whitespacesAndNewlines) : ""
        let acceptedCount = snap.relatedJobs.filter(\.isAccepted).count

        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("\(snap.roleTitle) · \(dispName)")
                    .font(.system(size: 19, weight: .heavy))
                Spacer()
                PhasePillView(text: snap.statusText)
            }

            HStack(spacing: 14) {
                RoleMedallionView(
                    roleIndex: roleIndex,
                    size: 54,
                    isLive: snap.isWorking,
                    hasAttention: snap.needsAttention
                )
                VStack(alignment: .leading, spacing: 4) {
                    RoleBadgeTagView(roleIndex: roleIndex)
                    Text(sourceText + (modelText.isEmpty ? "" : " · 请求模型：\(modelText)"))
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.textSub)
                }
                Spacer()
            }
            .padding(13)
            .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Theme.headBg))

            if !snap.temporaryReason.isEmpty {
                Text("当前接手说明：默认\(snap.roleTitle)为 \(snap.baseMember?.name ?? "未设置")。\(snap.temporaryReason)")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.warnText)
                    .padding(11)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.warnBg))
            }

            if !savedReason.isEmpty {
                Text("分工依据：\(savedReason)")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(Theme.basisFg)
                    .padding(11)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.basisBg))
            }

            Text(roleNote)
                .font(.system(size: 13.5))
                .foregroundStyle(Theme.textSub)
                .fixedSize(horizontal: false, vertical: true)

            Text("相关工单 \(snap.relatedJobs.count) 条，已完成主导验收 \(acceptedCount) 条。")
                .font(.system(size: 12.5, weight: .medium))
                .foregroundStyle(Theme.textSub)

            HStack(spacing: 10) {
                Button("关闭") {
                    store.inspectingRoleIndex = nil
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .padding(.horizontal, 15)
                .padding(.vertical, 8)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(Capsule(style: .continuous).stroke(Theme.border, lineWidth: 1))
                )

                Spacer()

                Button("换模型") {
                    store.inspectingRoleIndex = nil
                    store.switchManagerTab(.setup)
                    store.startPlan(mode: "manual", focusRoleIndex: roleIndex)
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.textMain)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(Capsule(style: .continuous).stroke(Theme.pillBorder, lineWidth: 1.2))
                )

                if store.isGloballyPaused {
                    Button("恢复派单") {
                        store.inspectingRoleIndex = nil
                        store.toggleGlobalPause(to: false)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 17)
                    .padding(.vertical, 8.5)
                    .background(Capsule(style: .continuous).fill(Theme.green))
                } else if roleIndex == 0 {
                    Button("查看待办任务") {
                        store.inspectingRoleIndex = nil
                        store.taskFilter = store.effectivePendingCount > 0 ? .pending : .all
                        store.switchManagerTab(.tasks)
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 17)
                    .padding(.vertical, 8.5)
                    .background(Capsule(style: .continuous).fill(Theme.espresso))
                } else {
                    Button(roleIndex == 2 ? "请它审稿" : "派给它做") {
                        store.jumpToDispatchForMember(
                            snap.displayedMember,
                            kind: roleIndex == 2 ? "review" : "work"
                        )
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 17)
                    .padding(.vertical, 8.5)
                    .background(Capsule(style: .continuous).fill(Theme.espresso))
                }
            }
        }
        .padding(24)
        .frame(width: 490)
        .background(Theme.cardBg)
        .foregroundStyle(Theme.textMain)
    }
}

struct ExecutionPolicySheetView: View {
    @ObservedObject var store: LegionStore

    var body: some View {
        let current = store.effectivePolicy
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("执行偏好")
                    .font(.system(size: 20, weight: .heavy))
                Spacer()
                Button("关闭") {
                    store.showPolicySheet = false
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.accent)
            }

            Text("先检查权限与角色资格，再按执行偏好推荐普通执行模型。更改后生成分工方案，保存草稿或验证采用后持久生效。")
                .font(.system(size: 13))
                .foregroundStyle(Theme.textSub)
                .fixedSize(horizontal: false, vertical: true)

            policyOptionButton(
                policyKey: "member",
                title: "优先使用主力会员 (member)",
                detail: "普通执行可使用与主导同家的独立会话，并支持按轻、常规、重匹配档位。不改变独立评审回避规则。",
                isSelected: current == "member"
            )

            policyOptionButton(
                policyKey: "tested",
                title: "按已测分工推荐 (tested)",
                detail: "同一巴迪连接下三个精确型号齐备且合资格时参考开发样本分工，否则按角色资格与可用名单推荐。",
                isSelected: current != "member"
            )

            Text("手动锁定的岗位在重扫时保留。双盲与独立挑刺始终排除主导和全部作者家族。")
                .font(.system(size: 12))
                .foregroundStyle(Theme.textSub)

            HStack {
                Spacer()
                Button("返回") {
                    store.showPolicySheet = false
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(Capsule(style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
            }
        }
        .padding(24)
        .frame(width: 490)
        .background(Theme.cardBg)
        .foregroundStyle(Theme.textMain)
    }

    private func policyOptionButton(policyKey: String, title: String, detail: String, isSelected: Bool) -> some View {
        Button {
            store.chooseExecutionPolicy(policyKey)
        } label: {
            HStack(alignment: .center, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(title)
                        .font(.system(size: 14.5, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                    Text(detail)
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.textSub)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 8)
                Image(systemName: isSelected ? "checkmark.circle.fill" : "chevron.right")
                    .font(.system(size: 16, weight: .bold))
                    .foregroundStyle(isSelected ? Theme.green : Theme.textSub)
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(isSelected ? Theme.rgb(0xFF, 0xED, 0xBC) : Theme.inputBg)
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(isSelected ? Theme.heroGoldBorder : Theme.border, lineWidth: 1.2)
                    )
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

struct BasisExplainSheetView: View {
    @ObservedObject var store: LegionStore

    var body: some View {
        let plan = store.activePlan
        let basis = (plan?.basis.isEmpty == false ? plan?.basis : store.state.basis) ?? ""
        let reasons = (plan != nil && plan!.reasons.contains(where: { !$0.isEmpty })) ? plan!.reasons : store.state.reasons
        let policy = plan?.policy.isEmpty == false ? plan!.policy : store.effectivePolicy

        VStack(alignment: .leading, spacing: 15) {
            Text("这套分工怎么来的？")
                .font(.system(size: 20, weight: .heavy))

            HStack {
                Text("当前执行偏好：\(LegionStore.policyDisplayName(policy))")
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.basisFg)
                Spacer()
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Theme.basisBg))

            if !basis.isEmpty {
                Text(basis)
                    .font(.system(size: 13.5, weight: .medium))
                    .foregroundStyle(Theme.textMain)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(spacing: 0) {
                ForEach(0..<3, id: \.self) { idx in
                    if idx > 0 { DashedDividerView() }
                    let rTitle = PlanData.roleTitles[idx]
                    let rName: String = {
                        if plan != nil, idx < store.editingPick.count, let item = store.planItem(for: store.editingPick[idx]) {
                            return item.name.isEmpty ? item.model : item.name
                        }
                        return store.roleSnapshot(for: idx).displayedMember?.name ?? "未指定"
                    }()
                    let rReason = idx < reasons.count ? reasons[idx] : ""
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            RoleBadgeTagView(roleIndex: idx)
                            Spacer()
                            Text(rName)
                                .font(.system(size: 14, weight: .bold))
                        }
                        if !rReason.isEmpty {
                            Text(rReason)
                                .font(.system(size: 12.5))
                                .foregroundStyle(Theme.textSub)
                                .fixedSize(horizontal: false, vertical: true)
                        } else {
                            Text("\(rTitle)岗位按角色资格与当前偏好选定。")
                                .font(.system(size: 12.5))
                                .foregroundStyle(Theme.textSub)
                        }
                    }
                    .padding(.vertical, 10)
                }
            }
            .padding(.horizontal, 14)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.headBg))

            Text("双盲和独立挑刺是按单触发的独立步骤，发单前会重新排除主导、全部作者家族与未知模型。")
                .font(.system(size: 12.5))
                .foregroundStyle(Theme.textSub)
                .fixedSize(horizontal: false, vertical: true)

            HStack {
                Spacer()
                Button("知道了") {
                    store.showBasisExplainSheet = false
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(Color.white)
                .padding(.horizontal, 18)
                .padding(.vertical, 8.5)
                .background(Capsule(style: .continuous).fill(Theme.espresso))
            }
        }
        .padding(24)
        .frame(width: 490)
        .background(Theme.cardBg)
        .foregroundStyle(Theme.textMain)
    }
}

struct QuotaDetailsSheetView: View {
    @ObservedObject var store: LegionStore

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Text("额度来源明细")
                    .font(.system(size: 20, weight: .heavy))
                Spacer()
                Text("按来源合并 · 共用额度仅计一次")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
            }

            if let qErr = store.quotaRefreshError {
                HStack(alignment: .center, spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(Theme.warnText)
                    Text(qErr)
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.warnText)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    if store.isRefreshQueryBlocked {
                        Button(store.isRetryingAllQuota ? "重试中..." : "手动重试") {
                            Task { await store.manualRetryAllQuotaRefresh() }
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                        .disabled(store.isRetryingAllQuota)
                    } else {
                        Button("关闭") {
                            store.quotaRefreshError = nil
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(Theme.textSub)
                    }
                }
                .padding(11)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(Theme.warnBg)
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
                )
            }

            if store.state.sources.isEmpty {
                Text("当前尚未添加任何连接来源。")
                    .font(.system(size: 13.5))
                    .foregroundStyle(Theme.textSub)
                    .padding(.vertical, 16)
            } else {
                ScrollView(.vertical, showsIndicators: true) {
                    VStack(spacing: 10) {
                        ForEach(store.state.sources) { src in
                            let pct = Theme.parsePercent(src.quota)
                            let isRetrying = store.retryingSourceIds.contains(src.id)
                            let updatedText = (src.checked != nil) ? "上次更新：\(Theme.formatTimestamp(src.checked))" : "上次更新：暂无记录"
                            let reasonText = src.refreshReason.trimmingCharacters(in: .whitespacesAndNewlines)
                            HStack(spacing: 13) {
                                QuotaRingView(percent: pct, quotaText: src.quota, size: 48)
                                VStack(alignment: .leading, spacing: 4) {
                                    HStack {
                                        Text(src.name.isEmpty ? src.kind : src.name)
                                            .font(.system(size: 14, weight: .bold))
                                        Spacer()
                                        Text("并发上限 \(src.limit)")
                                            .font(.system(size: 11.5))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                    Text(src.quota.isEmpty || src.quota == "未知" ? "余量未知" : src.quota)
                                        .font(.system(size: 12.5))
                                        .foregroundStyle(Theme.textSub)
                                        .fixedSize(horizontal: false, vertical: true)
                                    if src.refreshBlocked {
                                        HStack(alignment: .center, spacing: 8) {
                                            VStack(alignment: .leading, spacing: 2) {
                                                Text(reasonText.isEmpty ? "权限被拒绝，已暂停自动刷新" : reasonText)
                                                    .font(.system(size: 12, weight: .medium))
                                                    .foregroundStyle(Theme.warnText)
                                                    .fixedSize(horizontal: false, vertical: true)
                                                Text(updatedText)
                                                    .font(.system(size: 11.5))
                                                    .foregroundStyle(Theme.textSub)
                                            }
                                            Spacer()
                                            Button(isRetrying ? "重试中..." : "手动重试") {
                                                Task { await store.manualRetrySourceQuota(sourceId: src.id) }
                                            }
                                            .buttonStyle(.plain)
                                            .font(.system(size: 12, weight: .semibold))
                                            .foregroundStyle(Color.white)
                                            .padding(.horizontal, 11)
                                            .padding(.vertical, 5)
                                            .background(Capsule(style: .continuous).fill(Theme.espresso))
                                            .disabled(isRetrying)
                                        }
                                        .padding(8)
                                        .background(
                                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                                .fill(Theme.warnBg)
                                                .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
                                        )
                                    } else if src.checked != nil {
                                        Text(updatedText)
                                            .font(.system(size: 11.5))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                }
                            }
                            .padding(12)
                            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.headBg))
                        }
                    }
                }
                .frame(maxHeight: 320)
            }

            Text("仅在来源具有明确百分比分母时绘制比例环；积分无总额或未知时仅展示原始数值或未知，绝不伪造余额比例。")
                .font(.system(size: 12))
                .foregroundStyle(Theme.textSub)
                .fixedSize(horizontal: false, vertical: true)

            HStack {
                Button("查看成员与来源") {
                    store.showQuotaSheet = false
                    store.switchManagerTab(.roster)
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.accent)

                Spacer()

                Button("关闭") {
                    store.showQuotaSheet = false
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(Color.white)
                .padding(.horizontal, 18)
                .padding(.vertical, 8)
                .background(Capsule(style: .continuous).fill(Theme.espresso))
            }
        }
        .padding(24)
        .frame(width: 480)
        .background(Theme.cardBg)
        .foregroundStyle(Theme.textMain)
    }
}

struct QuotaRingView: View {
    let percent: Double?
    let quotaText: String
    var size: CGFloat = 50

    private var centerText: String {
        if let pct = percent {
            return "\(Int((pct * 100).rounded()))%"
        }
        if quotaText.contains("积分") {
            return "积分"
        }
        return "—"
    }

    var body: some View {
        ZStack {
            Circle()
                .stroke(Theme.rgb(0xEA, 0xDF, 0xC9), lineWidth: 5)
            if let pct = percent {
                Circle()
                    .trim(from: 0, to: CGFloat(min(1.0, max(0.0, pct))))
                    .stroke(
                        pct <= 0.1 ? Theme.warnText : Theme.rgb(0x54, 0x87, 0x6E),
                        style: StrokeStyle(lineWidth: 5, lineCap: .round)
                    )
                    .rotationEffect(.degrees(-90))
            }
            Text(centerText)
                .font(.system(size: 11, weight: .bold).monospacedDigit())
                .foregroundStyle(percent == nil ? Theme.textSub : Theme.textMain)
        }
        .frame(width: size, height: size)
    }
}

struct PlanNotesDisclosureView: View {
    let notes: [String]
    @Binding var isExpanded: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                isExpanded.toggle()
            } label: {
                HStack(spacing: 6) {
                    Text("补充说明（\(notes.count) 条）")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                    Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                }
            }
            .buttonStyle(.plain)

            if isExpanded {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(Array(notes.enumerated()), id: \.offset) { _, line in
                        HStack(alignment: .top, spacing: 8) {
                            Text("•")
                                .foregroundStyle(Theme.textSub)
                            Text(line)
                                .font(.system(size: 13))
                                .foregroundStyle(Theme.textMain)
                                .textSelection(.enabled)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(Theme.headBg)
                )
            }
        }
    }
}

struct PlanItemsDetailDisclosureView: View {
    let items: [PlanCandidateItem]
    let pickedIds: [String]
    @Binding var isExpanded: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                isExpanded.toggle()
            } label: {
                HStack(spacing: 6) {
                    Text("查看来源与候选模型详情（\(items.count) 项）")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                    Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.blue)
                }
            }
            .buttonStyle(.plain)

            if isExpanded {
                if items.isEmpty {
                    Text("暂无已发现的候选条目。")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub)
                        .padding(.vertical, 4)
                } else {
                    VStack(spacing: 0) {
                        ForEach(items) { item in
                            let isPicked = pickedIds.contains(item.id)
                            VStack(alignment: .leading, spacing: 4) {
                                HStack(alignment: .firstTextBaseline, spacing: 8) {
                                    Text("\(item.platform.isEmpty ? "未知平台" : item.platform) · \(item.name.isEmpty ? (item.model.isEmpty ? item.id : item.model) : item.name)")
                                        .font(.system(size: 13.5, weight: .semibold))
                                        .foregroundStyle(Theme.textMain)
                                    if !item.source.isEmpty {
                                        Text(item.source)
                                            .font(.system(size: 12))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                    if isPicked {
                                        Text("当前选中")
                                            .font(.system(size: 11, weight: .semibold))
                                            .foregroundStyle(Theme.blue)
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 1)
                                            .background(Capsule().fill(Theme.blueSoft))
                                    }
                                    if !item.selectable {
                                        Text("不可选")
                                            .font(.system(size: 11, weight: .medium))
                                            .foregroundStyle(Theme.textSub)
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 1)
                                            .background(Capsule().fill(Theme.trackBg))
                                    }
                                    Spacer()
                                    if !item.status.isEmpty {
                                        Text(item.status)
                                            .font(.system(size: 12, weight: .medium))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                }

                                HStack(spacing: 12) {
                                    Text("模型原名：\(item.model.isEmpty ? "—" : item.model)")
                                        .font(.system(size: 12))
                                        .foregroundStyle(Theme.textSub)
                                    if !item.roles.isEmpty {
                                        let roleLabels = item.roles.map { r -> String in
                                            switch r {
                                            case "lead": return "主导"
                                            case "work": return "执行"
                                            case "review": return "审稿"
                                            default: return r
                                            }
                                        }.joined(separator: "/")
                                        Text("支持角色：\(roleLabels)")
                                            .font(.system(size: 12))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                    if !item.detail.isEmpty {
                                        Text(item.detail)
                                            .font(.system(size: 12))
                                            .foregroundStyle(Theme.textSub)
                                    }
                                }
                                .textSelection(.enabled)
                            }
                            .padding(.vertical, 9)
                            Divider().overlay(Theme.line)
                        }
                    }
                    .padding(.horizontal, 12)
                    .padding(.top, 4)
                    .background(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(Theme.headBg)
                    )
                }
            }
        }
    }
}

// MARK: - V8 Page 5: 工作规则与自动化 (RulesTabView — Zero Hardcoded Rule Copy)

struct RulesTabView: View {
    @ObservedObject var store: LegionStore

    private var groups: [RuleGroupItem] {
        store.settings?.groups ?? []
    }

    private var features: [AutomationFeatureItem] {
        store.settings?.features ?? []
    }

    private var modifiedCount: Int {
        groups.filter(\.isModifiedFromDefault).count
    }

    private var canTriggerRestoreAll: Bool {
        !store.isResettingAllRules && store.savingRuleGroupId == nil && (modifiedCount > 0 || !store.ruleDrafts.isEmpty)
    }

    private var safeSelectedIndex: Int {
        guard !groups.isEmpty else { return 0 }
        return min(max(0, store.selectedRuleIndex), groups.count - 1)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(alignment: .bottom) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("工作规则")
                        .font(.system(size: 25, weight: .heavy))
                    Text("基础规则默认生效，可逐组编辑。独立评审（双盲与挑刺）始终不附带自定义立场倾向。")
                        .font(.system(size: 13.5))
                        .foregroundStyle(Theme.textSub)
                }
                Spacer()
                if !groups.isEmpty {
                    Button("恢复全部默认") {
                        store.showResetAllRulesConfirm = true
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(canTriggerRestoreAll ? Theme.accent : Theme.textSub.opacity(0.55))
                    .disabled(!canTriggerRestoreAll)
                }
            }

            if let sErr = store.settingsError {
                HStack(spacing: 12) {
                    Image(systemName: "exclamationmark.octagon.fill")
                        .foregroundStyle(Theme.errText)
                    Text(sErr)
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(Theme.errText)
                        .textSelection(.enabled)
                    Spacer()
                    Button(store.isSettingsQueryBlocked ? "手动重试" : "重新读取") {
                        Task { await store.loadSettings(preserveErrors: false, manual: true) }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(13)
                .background(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(Theme.errBg)
                        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                )
            }

            if let rErr = store.ruleError {
                HStack(spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(Theme.errText)
                    Text(rErr)
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(Theme.errText)
                        .textSelection(.enabled)
                    Spacer()
                    Button("关闭") {
                        store.ruleError = nil
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.textSub)
                }
                .padding(12)
                .background(
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .fill(Theme.errBg)
                        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                )
            }

            if let rMsg = store.ruleMessage {
                HStack(spacing: 8) {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundStyle(Theme.green)
                    Text(rMsg)
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Button("知道了") {
                        store.ruleMessage = nil
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Theme.greenSoft))
            }

            if store.showResetAllRulesConfirm {
                HStack(spacing: 14) {
                    Text("确认将全部基础规则恢复为默认内容，并清除未保存编辑草稿？")
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(Theme.warnText)
                    Spacer()
                    Button("取消") {
                        store.showResetAllRulesConfirm = false
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(Theme.textSub)

                    Button {
                        store.confirmResetAllRules()
                    } label: {
                        HStack(spacing: 5) {
                            if store.isResettingAllRules {
                                ProgressView().controlSize(.small)
                            }
                            Text(store.isResettingAllRules ? "恢复中…" : "确认恢复")
                                .font(.system(size: 12.5, weight: .bold))
                        }
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6.5)
                        .background(Capsule(style: .continuous).fill(Theme.espresso))
                    }
                    .buttonStyle(.plain)
                    .disabled(store.isResettingAllRules)
                }
                .padding(13)
                .background(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(Theme.warnBg)
                        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
                )
            }

            if store.isLoadingSettings && store.settings == nil {
                HStack(spacing: 10) {
                    ProgressView().controlSize(.small)
                    Text("正在读取工作规则…")
                        .font(.system(size: 13.5))
                        .foregroundStyle(Theme.textSub)
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 17, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
            } else if groups.isEmpty {
                HStack {
                    Text("暂未读取到基础规则条目。")
                        .font(.system(size: 13.5))
                        .foregroundStyle(Theme.textSub)
                    Spacer()
                    Button("重新读取") {
                        Task { await store.loadSettings() }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                }
                .padding(20)
                .background(
                    RoundedRectangle(cornerRadius: 17, style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
            } else {
                HStack(alignment: .top, spacing: 18) {
                    // Left group list
                    VStack(spacing: 4) {
                        ForEach(Array(groups.enumerated()), id: \.element.id) { idx, group in
                            let isCurrent = (idx == safeSelectedIndex)
                            let hasUnsaved: Bool = {
                                guard let draft = store.ruleDrafts[group.id] else { return false }
                                return RuleGroupItem.normalizeRuleLines(draft) != RuleGroupItem.normalizeRuleLines(group.text)
                            }()
                            Button {
                                store.selectedRuleIndex = idx
                            } label: {
                                HStack(spacing: 8) {
                                    Text(group.title)
                                        .font(.system(size: 14, weight: isCurrent ? .bold : .medium))
                                        .foregroundStyle(isCurrent ? Theme.tabGoldInk : Theme.textMain)
                                    Spacer(minLength: 4)
                                    if hasUnsaved {
                                        Text("待保存")
                                            .font(.system(size: 11, weight: .semibold))
                                            .foregroundStyle(Theme.warnText)
                                    } else if group.isModifiedFromDefault {
                                        Text("已改")
                                            .font(.system(size: 11, weight: .semibold))
                                            .foregroundStyle(Theme.accent)
                                    }
                                }
                                .padding(.horizontal, 14)
                                .padding(.vertical, 11)
                                .background(
                                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                                        .fill(isCurrent ? Theme.heroGoldBg : Color.clear)
                                )
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(9)
                    .frame(width: 235)
                    .background(
                        RoundedRectangle(cornerRadius: 17, style: .continuous)
                            .fill(Theme.cardBg)
                            .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
                    )

                    // Right rule editor
                    activeRuleEditorCard(group: groups[safeSelectedIndex])
                        .frame(maxWidth: .infinity)
                }
            }

            // Automation Features Card (6 items planned, strictly closed)
            VStack(alignment: .leading, spacing: 0) {
                AutomationFeaturesColumnView(store: store, features: features)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 8)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
            )
        }
    }

    private func activeRuleEditorCard(group: RuleGroupItem) -> some View {
        let draftBinding = Binding<String>(
            get: { store.ruleDrafts[group.id] ?? group.text },
            set: { store.ruleDrafts[group.id] = $0 }
        )
        let currentDraft = store.ruleDrafts[group.id] ?? group.text
        let hasUnsaved = RuleGroupItem.normalizeRuleLines(currentDraft) != RuleGroupItem.normalizeRuleLines(group.text)
        let isSavingThis = (store.savingRuleGroupId == group.id)

        return VStack(alignment: .leading, spacing: 13) {
            HStack {
                Text(group.title)
                    .font(.system(size: 19, weight: .heavy))
                    .foregroundStyle(Theme.textMain)
                Spacer()
                Button("恢复本组默认值") {
                    store.ruleDrafts[group.id] = group.defaultText
                    store.ruleMessage = "已填入「\(group.title)」默认值，点击「保存规则」后写入生效。"
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .disabled(isSavingThis)
            }
            .padding(.top, 18)

            TextEditor(text: draftBinding)
                .font(.system(size: 14))
                .lineSpacing(5)
                .scrollContentBackground(.hidden)
                .padding(11)
                .frame(minHeight: 205, maxHeight: 290)
                .background(
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .fill(Theme.inputBg)
                        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.selectBorder, lineWidth: 1))
                )

            if !group.guardText.isEmpty {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "lock.shield")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(Theme.rgb(0x66, 0x58, 0x3E))
                        .padding(.top, 2)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("程序保护（只读，不可由规则文字覆盖）")
                            .font(.system(size: 12, weight: .bold))
                            .foregroundStyle(Theme.textMain)
                        Text(group.guardText)
                            .font(.system(size: 12.5))
                            .foregroundStyle(Theme.rgb(0x66, 0x58, 0x3E))
                            .textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.pageBg))
            }

            HStack(spacing: 10) {
                Text(hasUnsaved ? "当前本组有修改待保存" : (group.isModifiedFromDefault ? "当前已保存自定义规则" : "当前已保存（默认生效）"))
                    .font(.system(size: 12.5))
                    .foregroundStyle(hasUnsaved ? Theme.warnText : Theme.textSub)

                Spacer()

                Button("撤销修改") {
                    store.cancelEditingRule(group.id)
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(hasUnsaved ? Theme.textMain : Theme.textSub.opacity(0.5))
                .padding(.horizontal, 15)
                .padding(.vertical, 8)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(Capsule(style: .continuous).stroke(hasUnsaved ? Theme.pillBorder : Theme.border, lineWidth: 1.2))
                )
                .disabled(!hasUnsaved || isSavingThis)

                Button {
                    store.saveRuleGroup(group)
                } label: {
                    HStack(spacing: 5) {
                        if isSavingThis {
                            ProgressView().controlSize(.small)
                        }
                        Text(isSavingThis ? "保存中…" : "保存规则")
                            .font(.system(size: 13, weight: .bold))
                    }
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 18)
                    .padding(.vertical, 8.5)
                    .background(
                        Capsule(style: .continuous)
                            .fill(store.savingRuleGroupId == nil && !store.isResettingAllRules ? Theme.espresso : Color.gray.opacity(0.45))
                    )
                }
                .buttonStyle(.plain)
                .disabled(store.savingRuleGroupId != nil || store.isResettingAllRules)
            }
            .padding(.bottom, 19)
        }
        .padding(.horizontal, 20)
        .background(
            RoundedRectangle(cornerRadius: 17, style: .continuous)
                .fill(Theme.cardBg)
                .overlay(RoundedRectangle(cornerRadius: 17, style: .continuous).stroke(Theme.border, lineWidth: 1))
        )
    }
}

struct AutomationFeaturesColumnView: View {
    @ObservedObject var store: LegionStore
    let features: [AutomationFeatureItem]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                store.isAutomationExpanded.toggle()
            } label: {
                HStack(spacing: 10) {
                    Text("自动化功能")
                        .font(.system(size: 15.5, weight: .bold))
                        .foregroundStyle(Theme.textMain)
                    Spacer()
                    Text("规划中 · 全部关闭")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 2.5)
                        .background(Capsule().fill(Theme.trackBg))
                    Image(systemName: store.isAutomationExpanded ? "chevron.down" : "chevron.right")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Theme.textSub)
                }
                .frame(minHeight: 46)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if store.isAutomationExpanded {
                if features.isEmpty {
                    Text("核心暂未返回自动化功能介绍。")
                        .font(.system(size: 13))
                        .foregroundStyle(Theme.textSub)
                        .padding(.vertical, 10)
                } else {
                    ForEach(Array(features.enumerated()), id: \.offset) { idx, feature in
                        AutomationFeatureRowView(
                            index: idx,
                            feature: feature,
                            isOpen: store.expandedFeatureIndices.contains(idx)
                        ) {
                            if store.expandedFeatureIndices.contains(idx) {
                                store.expandedFeatureIndices.remove(idx)
                            } else {
                                store.expandedFeatureIndices.insert(idx)
                            }
                        }
                        Divider().overlay(Theme.line)
                    }
                }
            }
        }
    }
}

struct AutomationFeatureRowView: View {
    let index: Int
    let feature: AutomationFeatureItem
    let isOpen: Bool
    let onToggleExpand: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                Button(action: onToggleExpand) {
                    HStack(spacing: 7) {
                        Image(systemName: isOpen ? "chevron.down" : "chevron.right")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(Theme.textSub)
                        Text(feature.title)
                            .font(.system(size: 14.5, weight: isOpen ? .semibold : .medium))
                            .foregroundStyle(isOpen ? Theme.blue : Theme.textMain)
                        Spacer(minLength: 0)
                    }
                    .frame(minHeight: 42)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                // Strictly non-interactive disabled switch ("规划中 · 全部关闭", cannot enable)
                HStack(spacing: 6) {
                    Text("关闭")
                        .font(.system(size: 11.5))
                        .foregroundStyle(Theme.textSub)
                    ZStack(alignment: .leading) {
                        Capsule(style: .continuous)
                            .fill(Theme.trackBg)
                            .frame(width: 34, height: 19)
                        Circle()
                            .fill(Color.white.opacity(0.85))
                            .frame(width: 13, height: 13)
                            .padding(.leading, 3)
                    }
                }
                .opacity(0.75)
                .allowsHitTesting(false)
                .accessibilityLabel("\(feature.title)：规划中，全部关闭")
            }

            if isOpen {
                VStack(alignment: .leading, spacing: 6) {
                    if !feature.on.isEmpty {
                        featureLine(label: "开启后", text: feature.on)
                    }
                    if !feature.off.isEmpty {
                        featureLine(label: "关闭时", text: feature.off)
                    }
                    if !feature.limit.isEmpty {
                        featureLine(label: "限制", text: feature.limit)
                    }
                }
                .padding(.leading, 18)
                .padding(.bottom, 12)
            }
        }
    }

    private func featureLine(label: String, text: String) -> some View {
        HStack(alignment: .top, spacing: 8) {
            Text(label)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(Theme.green)
                .frame(width: 44, alignment: .leading)
            Text(text)
                .font(.system(size: 13))
                .foregroundStyle(Theme.textMain)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

// MARK: - AppKit Windows & Application Delegate

final class FirstMouseHostingView<Content: View>: NSHostingView<Content> {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

// A non-activating panel must also track its individual buttons when another app is key.
private struct RailTarget: NSViewRepresentable {
    let mode: SidebarPanelMode
    func makeNSView(context: Context) -> TargetView { TargetView() }
    func updateNSView(_ view: TargetView, context: Context) { view.mode = mode }

    final class TargetView: NSView {
        var mode: SidebarPanelMode?
        private var tracking: NSTrackingArea?
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
        override func updateTrackingAreas() {
            super.updateTrackingAreas()
            if let tracking { removeTrackingArea(tracking) }
            let area = NSTrackingArea(rect: .zero, options: [.activeAlways, .inVisibleRect, .mouseEnteredAndExited, .mouseMoved, .cursorUpdate], owner: self)
            addTrackingArea(area)
            tracking = area
        }
        override func resetCursorRects() { addCursorRect(bounds, cursor: .pointingHand) }
        override func cursorUpdate(with event: NSEvent) { NSCursor.pointingHand.set() }
        override func mouseMoved(with event: NSEvent) {
            if !NSApp.isActive { NSCursor.pointingHand.set() }
        }
        override func mouseEntered(with event: NSEvent) {
            guard let rail = window as? FloatingOverlayWindow, let mode else { return }
            NSCursor.pointingHand.set()
            rail.enterTarget(mode)
        }
    }
}

private final class RailHoverHostingView<Content: View>: NSHostingView<Content> {
    var onHover: ((Bool) -> Void)?
    private var trackArea: NSTrackingArea?
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let trackArea { removeTrackingArea(trackArea) }
        let area = NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self, userInfo: nil)
        addTrackingArea(area)
        trackArea = area
    }
    override func mouseEntered(with event: NSEvent) { super.mouseEntered(with: event); onHover?(true) }
    override func mouseExited(with event: NSEvent) { super.mouseExited(with: event); onHover?(false) }
}

private final class RailPopoverPanel: NSPanel {
    var onEscape: (() -> Void)?
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    override func cancelOperation(_ sender: Any?) { onEscape?() }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { onEscape?() } else { super.keyDown(with: event) }
    }
}

final class FloatingOverlayWindow: NSPanel {
    let store: LegionStore
    private let prefs: AppPreferences
    private let popover: RailPopoverPanel
    private var measuredPopoverHeight: CGFloat = 218
    private var isDragging = false
    private var press: (down: NSEvent, anchor: NSPoint, origin: NSPoint)?
    private var localClick: Any?
    private var outsideClick: Any?
    private var escMonitor: Any?
    private var appSwitch: NSObjectProtocol?
    private var revealOnly = false

    init(store: LegionStore, prefs: AppPreferences? = nil) {
        self.store = store
        let resolvedPrefs = prefs ?? store.prefs
        self.prefs = resolvedPrefs
        store.loadRailPreferences(prefs: resolvedPrefs)
        store.pinPanel = resolvedPrefs.object(forKey: "panel.pin") as? Bool ?? true
        store.isFloatingCollapsed = (store.railPanelMode == nil)

        let vis = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let sz = RailMetrics.barSize(edge: store.railEdge, compact: store.railCompact, visible: vis)
        let pop = RailPopoverPanel(
            contentRect: NSRect(x: vis.midX, y: vis.midY, width: RailMetrics.popoverWidth, height: 330),
            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false
        )
        pop.appearance = NSAppearance(named: .aqua)
        pop.animationBehavior = .none
        pop.isOpaque = false
        pop.isFloatingPanel = true
        pop.becomesKeyOnlyIfNeeded = true
        pop.hidesOnDeactivate = false
        pop.isReleasedWhenClosed = false
        pop.hasShadow = true
        pop.backgroundColor = .clear
        self.popover = pop

        super.init(contentRect: NSRect(origin: vis.origin, size: sz),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        store.panel = self
        title = "河狸工坊"
        appearance = NSAppearance(named: .darkAqua)
        isOpaque = false
        acceptsMouseMovedEvents = true
        isMovableByWindowBackground = false
        isFloatingPanel = true
        becomesKeyOnlyIfNeeded = true
        hidesOnDeactivate = false
        isReleasedWhenClosed = false
        hasShadow = true
        backgroundColor = .clear

        let railHost = RailHoverHostingView(rootView: FloatingWidgetView(store: store))
        railHost.sizingOptions = []
        railHost.onHover = { [weak store] inside in
            guard let store else { return }
            store.railIsHovered = inside
            if !inside { store.scheduleRailAutoHideIfUnpinned() }
        }
        contentView = railHost

        let popHost = RailHoverHostingView(rootView: RailPopoverView(store: store))
        popHost.sizingOptions = []
        popHost.onHover = { [weak store] inside in
            guard let store else { return }
            store.railDetailIsHovered = inside
            if !inside { store.scheduleRailAutoHideIfUnpinned() }
        }
        pop.contentView = popHost
        pop.onEscape = { [weak store] in store?.closeRailPanel() }

        store.onRailLayoutChanged = { [weak self] in self?.relayout() }
        setPinned(store.pinPanel)
        relayout()
        NotificationCenter.default.addObserver(self, selector: #selector(screenChanged),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
    }

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    override func cancelOperation(_ sender: Any?) { store.closeRailPanel() }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { store.closeRailPanel() } else { super.keyDown(with: event) }
    }
    override func orderOut(_ sender: Any?) {
        press = nil
        isDragging = false
        returnToDesktop()
        store.closeRailPanel()
        popover.orderOut(nil)
        super.orderOut(sender)
    }
    @objc private func screenChanged(_ n: Notification) { relayout() }

    func enterTarget(_ mode: SidebarPanelMode) {
        guard !isDragging, !store.railPanelPinned, store.railPanelMode != mode else { return }
        store.showRailPanel(mode, pinned: false)
    }

    private func targetCenter(in view: NSView) -> NSPoint? {
        if let target = view as? RailTarget.TargetView, target.mode == store.railPanelMode {
            let rect = convertToScreen(target.convert(target.bounds, to: nil))
            return NSPoint(x: rect.midX, y: rect.midY)
        }
        for child in view.subviews {
            if let point = targetCenter(in: child) { return point }
        }
        return nil
    }

    private func beginDrag() {
        isDragging = true
        if !store.railPanelPinned { store.closeRailPanel() }
        popover.orderOut(nil)
        bringForward()
        // 拖动后的临时前置由下一次外部点击结束，切换应用本身不撤销。
        if let appSwitch { NSWorkspace.shared.notificationCenter.removeObserver(appSwitch); self.appSwitch = nil }
        level = .statusBar
        orderFrontRegardless()
    }

    private func finishDrag() {
        isDragging = false
        if !store.pinPanel { level = .floating }
        let c = NSPoint(x: frame.midX, y: frame.midY)
        let targetScreen = NSScreen.screens.first { $0.frame.contains(c) } ?? screen ?? NSScreen.main
        let v = targetScreen?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let dists: [(SidebarEdge, CGFloat)] = [
            (.left, abs(c.x - v.minX)), (.right, abs(v.maxX - c.x)),
            (.top, abs(v.maxY - c.y)), (.bottom, abs(c.y - v.minY))
        ]
        let edge = dists.min(by: { $0.1 < $1.1 })?.0 ?? store.railEdge
        let sz = RailMetrics.barSize(edge: edge, compact: store.railCompact, visible: v)
        let inset = RailMetrics.edgeInset
        let ratio: CGFloat = edge.isHorizontal
            ? ((c.x - sz.width / 2) - (v.minX + inset)) / max(1, v.width - 2 * inset - sz.width)
            : ((v.maxY - inset - sz.height) - (c.y - sz.height / 2)) / max(1, v.height - 2 * inset - sz.height)
        store.railEdge = edge
        store.railRatio = min(1, max(0, ratio))
        store.saveRailPreferences(prefs: prefs)
        relayout(animated: !store.railReduceMotion, on: targetScreen)
    }

    func measure(_ height: CGFloat) {
        guard height > 80 else { return }
        let h = ceil(height)
        guard abs(h - measuredPopoverHeight) >= 1 else { return }
        measuredPopoverHeight = h
        if store.railPanelMode != nil && !isDragging { positionPopover() }
    }

    func resize() { relayout() }

    func relayout(animated: Bool = false, on targetScreen: NSScreen? = nil) {
        guard !isDragging else { return }
        let vis = (targetScreen ?? screen ?? NSScreen.main)?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let sz = RailMetrics.barSize(edge: store.railEdge, compact: store.railCompact, visible: vis)
        let inset = RailMetrics.edgeInset
        let x: CGFloat
        let y: CGFloat
        switch store.railEdge {
        case .left:
            x = vis.minX + inset
            let span = max(0, vis.height - 2 * inset - sz.height)
            y = vis.maxY - inset - sz.height - store.railRatio * span
        case .right:
            x = vis.maxX - inset - sz.width
            let span = max(0, vis.height - 2 * inset - sz.height)
            y = vis.maxY - inset - sz.height - store.railRatio * span
        case .top:
            let span = max(0, vis.width - 2 * inset - sz.width)
            x = vis.minX + inset + store.railRatio * span
            y = vis.maxY - inset - sz.height
        case .bottom:
            let span = max(0, vis.width - 2 * inset - sz.width)
            x = vis.minX + inset + store.railRatio * span
            y = vis.minY + inset
        }
        let rect = NSRect(x: round(x), y: round(y), width: round(sz.width), height: round(sz.height))
        if frame != rect { setFrame(rect, display: true, animate: animated); invalidateShadow() }
        syncPopover()
    }

    private func syncPopover() {
        if store.railPanelMode != nil && isVisible && !isDragging {
            positionPopover()
            popover.level = level
            popover.collectionBehavior = collectionBehavior
            popover.orderFrontRegardless()
            if store.railPanelPinned { popover.makeKey() }
            if escMonitor == nil {
                escMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] ev in
                    guard let self, ev.keyCode == 53, self.store.railPanelMode != nil,
                          (ev.window === self || ev.window === self.popover) else { return ev }
                    self.store.closeRailPanel()
                    return nil
                }
            }
        } else {
            popover.orderOut(nil)
            store.railDetailIsHovered = false
            if let escMonitor { NSEvent.removeMonitor(escMonitor); self.escMonitor = nil }
        }
    }

    private func positionPopover() {
        let vis = (screen ?? NSScreen.main)?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let center = contentView.flatMap { targetCenter(in: $0) } ?? NSPoint(x: frame.midX, y: frame.midY)
        let preferredWidth: CGFloat
        if case .role = store.railPanelMode { preferredWidth = 324 } else { preferredWidth = RailMetrics.popoverWidth }
        let w = min(preferredWidth, max(260, vis.width - 20))
        let h = min(max(150, measuredPopoverHeight), min(540, vis.height - 20))
        let gap = RailMetrics.popoverGap
        let rawX: CGFloat
        let rawY: CGFloat
        switch store.railEdge {
        case .right:
            rawX = frame.minX - gap - w
            rawY = center.y - h / 2
        case .left:
            rawX = frame.maxX + gap
            rawY = center.y - h / 2
        case .top:
            rawX = center.x - w / 2
            rawY = frame.minY - gap - h
        case .bottom:
            rawX = center.x - w / 2
            rawY = frame.maxY + gap
        }
        let x = min(max(rawX, vis.minX + 8), vis.maxX - w - 8)
        let y = min(max(rawY, vis.minY + 8), vis.maxY - h - 8)
        let rect = NSRect(x: round(x), y: round(y), width: round(w), height: round(h))
        if popover.frame != rect { popover.setFrame(rect, display: true); popover.invalidateShadow() }
    }

    private var coveredByWindow: Bool {
        let list = CGWindowListCopyWindowInfo([.optionOnScreenAboveWindow, .excludeDesktopElements], CGWindowID(windowNumber)) as? [[String: Any]] ?? []
        let top = NSScreen.screens.first?.frame.maxY ?? 0
        let area = CGRect(x: frame.minX, y: top - frame.maxY, width: frame.width, height: frame.height)
        return list.contains { item in
            guard let layer = item[kCGWindowLayer as String] as? Int, layer <= NSWindow.Level.floating.rawValue,
                  let b = item[kCGWindowBounds as String] as? [String: CGFloat],
                  let x = b["X"], let y = b["Y"], let w = b["Width"], let h = b["Height"] else { return false }
            return area.intersects(CGRect(x: x, y: y, width: w, height: h))
        }
    }

    // 先分清单击与拖动，避免头像或设置按钮在拖动结束时被误触。
    override func sendEvent(_ event: NSEvent) {
        switch event.type {
        case .leftMouseDown:
            press = (event, convertPoint(toScreen: event.locationInWindow), frame.origin)
            revealOnly = !store.pinPanel && localClick == nil && coveredByWindow
            if store.pinPanel || revealOnly { bringForward() }
            return
        case .leftMouseDragged, .leftMouseUp:
            guard let start = press else { break }
            let point = convertPoint(toScreen: event.locationInWindow)
            let dx = point.x - start.anchor.x, dy = point.y - start.anchor.y
            if !isDragging && hypot(dx, dy) > 4 { beginDrag() }
            if isDragging {
                setFrameOrigin(NSPoint(x: start.origin.x + dx, y: start.origin.y + dy))
            }
            if event.type == .leftMouseUp {
                press = nil
                if isDragging {
                    finishDrag()
                } else {
                    // 原生按钮可能在 mouseDown 中同步跟踪到松手。
                    NSApp.postEvent(event, atStart: true)
                    super.sendEvent(start.down)
                }
            }
            return
        case .rightMouseDown:
            if store.pinPanel || coveredByWindow { bringForward() }
        default: break
        }
        super.sendEvent(event)
        if event.type == .leftMouseUp { revealOnly = false }
    }

    func clickHeader() {
        if !revealOnly { store.toggleFloatingCollapsed() }
    }

    func bringForward() {
        if !store.pinPanel && localClick == nil {
            localClick = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown, .otherMouseDown]) { [weak self] ev in
                if let self, let w = ev.window, w !== self && w !== self.popover && (w.level == .normal || w.sheetParent != nil || w is NSPanel) {
                    self.returnToDesktop()
                }
                return ev
            }
            store.temporaryFront = true
            level = .floating
            popover.level = .floating
            outsideClick = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown, .otherMouseDown]) { [weak self] _ in
                self?.returnToDesktop()
            }
            appSwitch = NSWorkspace.shared.notificationCenter.addObserver(
                forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main
            ) { [weak self] n in
                guard let app = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
                      app.processIdentifier != ProcessInfo.processInfo.processIdentifier else { return }
                self?.returnToDesktop()
            }
        }
        orderFrontRegardless()
        if store.railPanelMode != nil { syncPopover() }
    }

    func returnToDesktop() {
        guard !isDragging else { return }
        if !store.pinPanel {
            let lvl = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopIconWindow)) + 1)
            level = lvl
            popover.level = lvl
        }
        stopWatchingOutside()
    }

    private func stopWatchingOutside() {
        if let localClick { NSEvent.removeMonitor(localClick); self.localClick = nil }
        if let outsideClick { NSEvent.removeMonitor(outsideClick); self.outsideClick = nil }
        if let appSwitch { NSWorkspace.shared.notificationCenter.removeObserver(appSwitch); self.appSwitch = nil }
        revealOnly = false
        store.temporaryFront = false
    }

    func setPinned(_ pin: Bool) {
        if store.pinPanel != pin { store.pinPanel = pin }
        prefs.set(pin, forKey: "panel.pin")
        stopWatchingOutside()
        let lvl = pin ? NSWindow.Level.statusBar : NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopIconWindow)) + 1)
        let beh: NSWindow.CollectionBehavior = pin ? [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary] : [.canJoinAllSpaces, .stationary, .ignoresCycle]
        level = lvl; popover.level = lvl
        collectionBehavior = beh; popover.collectionBehavior = beh
        if isVisible && pin {
            orderFrontRegardless()
            if store.railPanelMode != nil { popover.orderFrontRegardless() }
        }
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private var statusItem: NSStatusItem?
    private let statusMenu = NSMenu()

    private func setupStatusItem() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        statusItem = item
        let title = "河狸工坊"
        let image = LegionIcon.image(size:19)
        image.accessibilityDescription = title
        item.button?.image = image
        item.button?.toolTip = title
        item.button?.setAccessibilityLabel(title)
        statusMenu.delegate = self
        item.menu = statusMenu
    }

    func menuNeedsUpdate(_ menu:NSMenu) {
        guard menu === statusMenu, let win = floatingWindow else { return }
        menu.removeAllItems()
        func add(_ title:String, _ action:Selector, checked:Bool=false) {
            let item = menu.addItem(withTitle:title,action:action,keyEquivalent:"")
            item.target = self
            item.state = checked ? .on : .off
        }
        let heading = menu.addItem(withTitle:"河狸工坊",action:nil,keyEquivalent:"")
        heading.isEnabled = false
        add("打开河狸工坊",#selector(menuOpenManager))
        add(store.temporaryFront ? "回到桌面层" : "临时显示在前面",#selector(toggleFront))
        add(win.isVisible ? "隐藏悬浮窗":"显示悬浮窗",#selector(toggleVisibility))
        add(store.isFloatingCollapsed ? "展开完整面板":"收起为小条",#selector(toggleFold))
        menu.addItem(.separator())
        add("置顶（一直在最上面）",#selector(pin),checked:store.pinPanel)
        add("贴在桌面",#selector(desktop),checked: !store.pinPanel)
        menu.addItem(.separator())
        add("立即刷新",#selector(menuRefresh))
        add("暂停新派单并退出河狸工坊",#selector(quitApp))
    }
    @objc private func toggleFront() {
        if store.temporaryFront { floatingWindow?.returnToDesktop() }
        else { floatingWindow?.bringForward() }
    }
    @objc private func toggleVisibility() {
        guard let win = floatingWindow else { return }
        if win.isVisible { win.returnToDesktop(); win.orderOut(nil) }
        else { win.bringForward() }
    }
    @objc private func toggleFold() {
        if floatingWindow?.isVisible == false { floatingWindow?.bringForward() }
        store.toggleFloatingCollapsed()
    }
    @objc private func pin() { floatingWindow?.setPinned(true) }
    @objc private func desktop() { floatingWindow?.setPinned(false) }
    @objc private func quitApp() { NSApp.terminate(nil) }

    private let isSelfCheck: Bool
    private let store: LegionStore

    private(set) var floatingWindow: FloatingOverlayWindow?
    private(set) var managerWindow: NSWindow?

    override init() {
        self.isSelfCheck = CommandLine.arguments.contains("--self-check")
        self.store = LegionStore(isSelfCheck: self.isSelfCheck)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMainMenu()
        setupFloatingWindow()
        setupStatusItem()

        store.onOpenManagerRequested = { [weak self] in
            self?.showManagerWindow()
        }
        showManagerWindow()
        if isSelfCheck {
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
        }

        store.start()
    }

    private var quitting = false
    private var pauseConfirmedForQuit = false

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        // Keep the normal event loop running while the core writes and verifies the pause.
        if pauseConfirmedForQuit { return .terminateNow }
        guard !quitting else { return .terminateCancel }
        quitting = true
        Task { @MainActor in
            do {
                try await store.pauseForQuit()
                pauseConfirmedForQuit = true
                sender.terminate(nil)
            } catch {
                quitting = false
                let alert = NSAlert()
                alert.messageText = "暂停或断开接入未完成，工坊暂未退出"
                alert.informativeText = "请在分工配置中检查接入状态。已发出的任务可能继续运行。\n" + error.localizedDescription
                alert.addButton(withTitle: "返回工坊")
                alert.runModal()
                showManagerWindow()
            }
        }
        return .terminateCancel
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let statusItem { NSStatusBar.system.removeStatusItem(statusItem) }
        floatingWindow?.returnToDesktop()
        store.stop()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        floatingWindow?.bringForward()
        showManagerWindow()
        return true
    }

    // MARK: Window Builders

    private func setupFloatingWindow() {
        let win = FloatingOverlayWindow(store:store)
        floatingWindow = win
        win.orderFrontRegardless()
    }

    func showManagerWindow() {
        floatingWindow?.returnToDesktop()
        if let existing = managerWindow {
            store.enterSetupArea()
            existing.makeKeyAndOrderFront(nil)
            NSApp.activate()
            return
        }

        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let width = min(956, max(820, screenFrame.width * 0.74))
        let height = min(656, max(560, screenFrame.height * 0.78))
        let originX = screenFrame.minX + (screenFrame.width - width) * 0.45
        let originY = screenFrame.minY + (screenFrame.height - height) * 0.52

        let win = NSWindow(
            contentRect: NSRect(x: originX, y: originY, width: width, height: height),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        win.title = "河狸工坊"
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
        appMenu.addItem(withTitle: "打开河狸工坊", action: #selector(menuOpenManager), keyEquivalent: "m")
        appMenu.addItem(withTitle: "显示悬浮窗", action: #selector(menuShowFloating), keyEquivalent: "l")
        appMenu.addItem(withTitle: "立即刷新状态", action: #selector(menuRefresh), keyEquivalent: "r")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "暂停新派单并退出河狸工坊", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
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
        floatingWindow?.bringForward()
    }

    @objc private func menuRefresh() {
        Task { await store.refreshState(isBackgroundPoll: false, manual: true) }
    }
}

// MARK: - Single-Page Protected Location Install Guide (Zero Background / Zero Protected Resource Reads)

@MainActor
final class InstallGuideModel: ObservableObject {
    let gate: StartupGateDecision
    let sourceBundlePathOverride: String?
    let userHomePath: String
    let expectedBundleID: String
    private let openAppHandler: (URL) async throws -> Void
    private let terminateHandler: () -> Void

    @Published var destinationStatus: DestinationInstallStatus
    @Published var isWorking = false
    @Published var errorMessage: String?

    init(
        gate: StartupGateDecision,
        sourceBundlePathOverride: String? = nil,
        userHomePath: String? = nil,
        expectedBundleID: String = AppBuildIdentity.expectedBundleIdentifier,
        openAppHandler: ((URL) async throws -> Void)? = nil,
        terminateHandler: (() -> Void)? = nil
    ) {
        self.gate = gate
        self.sourceBundlePathOverride = sourceBundlePathOverride
        #if LEGION_TEST_BUILD
        self.userHomePath = userHomePath ?? AppBuildIdentity.isolatedTestHomePath()
        #else
        self.userHomePath = userHomePath ?? AppBuildIdentity.realUserHomePath()
        #endif
        self.expectedBundleID = expectedBundleID
        self.destinationStatus = gate.initialDestinationStatus
        self.openAppHandler = openAppHandler ?? { appURL in
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
                let cfg = NSWorkspace.OpenConfiguration()
                cfg.activates = true
                if let running = NSRunningApplication.runningApplications(withBundleIdentifier: AppBuildIdentity.expectedBundleIdentifier).first(where: {
                    $0.processIdentifier != ProcessInfo.processInfo.processIdentifier && $0.bundleURL?.resolvingSymlinksInPath().path == appURL.resolvingSymlinksInPath().path
                }) {
                    running.activate(options: [])
                    cont.resume(returning: ())
                    return
                }
                cfg.createsNewApplicationInstance = true
                #if LEGION_TEST_BUILD
                cfg.environment = ProcessInfo.processInfo.environment
                #endif
                NSWorkspace.shared.openApplication(at: appURL, configuration: cfg) { opened, err in
                    if let err {
                        cont.resume(throwing: BundleInstallError.openFailed("启动已安装应用失败：\(err.localizedDescription)"))
                    } else if opened?.bundleURL?.resolvingSymlinksInPath().standardizedFileURL.path != appURL.resolvingSymlinksInPath().standardizedFileURL.path {
                        cont.resume(throwing: BundleInstallError.openFailed("未能打开已安装的版本。请从应用程序中打开。"))
                    } else {
                        cont.resume(returning: ())
                    }
                }
            }
        }
        self.terminateHandler = terminateHandler ?? {
            NSApp.terminate(nil)
        }
    }

    var primaryButtonTitle: String {
        switch destinationStatus {
        case .installedValid:
            return "打开已安装版"
        case .notInstalled:
            return "安装并打开"
        case .conflict:
            return "重新检查"
        }
    }

    func refreshDestinationStatus() {
        destinationStatus = BundleInstaller.inspectDestinationStatus(
            targetAppURL: gate.targetAppURL,
            applicationsDirURL: gate.applicationsDirURL,
            userHomePath: userHomePath,
            expectedBundleID: expectedBundleID
        )
    }

    func cancelAndQuit() {
        terminateHandler()
    }

    func performPrimaryAction() async {
        guard !isWorking else { return }
        errorMessage = nil
        refreshDestinationStatus()

        switch destinationStatus {
        case .conflict:
            return

        case .installedValid:
            isWorking = true
            defer { isWorking = false }
            do {
                let verifiedURL = try BundleInstaller.verifyInstalledBeforeOpen(
                    targetAppURL: gate.targetAppURL,
                    applicationsDirURL: gate.applicationsDirURL,
                    userHomePath: userHomePath,
                    expectedBundleID: expectedBundleID
                )
                try await openAppHandler(verifiedURL)
                terminateHandler()
            } catch {
                refreshDestinationStatus()
                errorMessage = error.localizedDescription
            }

        case .notInstalled:
            isWorking = true
            defer { isWorking = false }
            let rawSource = sourceBundlePathOverride
                ?? InstallLocationGate.deriveEnclosingAppBundlePath(from: InstallLocationGate.currentProcessExecutablePath())
                ?? gate.detectedPath
            let appsDir = gate.applicationsDirURL
            let homePath = userHomePath
            let bundleID = expectedBundleID
            do {
                let installedURL = try await Task.detached(priority: .userInitiated) {
                    try BundleInstaller.installVerifiedBundle(
                        from: URL(fileURLWithPath: rawSource, isDirectory: true),
                        to: appsDir,
                        userHomePath: homePath,
                        expectedBundleID: bundleID
                    )
                }.value
                try await openAppHandler(installedURL)
                terminateHandler()
            } catch {
                refreshDestinationStatus()
                errorMessage = error.localizedDescription
            }
        }
    }
}

struct InstallGuideView: View {
    @ObservedObject var model: InstallGuideModel

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 12) {
                ZStack {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(Theme.heroGoldBg)
                        .overlay(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .stroke(Theme.heroGoldBorder, lineWidth: 1)
                        )
                    Text("河")
                        .font(.system(size: 21, weight: .heavy))
                        .foregroundStyle(Theme.espresso)
                }
                .frame(width: 42, height: 42)
                .accessibilityLabel(AppBuildIdentity.appDisplayName)

                VStack(alignment: .leading, spacing: 3) {
                    Text(AppBuildIdentity.appDisplayName)
                        .font(.system(size: 20, weight: .heavy))
                        .foregroundStyle(Theme.textMain)
                    Text("安装后再打开，减少重复询问")
                        .font(.system(size: 12.5))
                        .foregroundStyle(Theme.textSub)
                }
                Spacer()
            }

            VStack(alignment: .leading, spacing: 8) {
                Text("当前启动位置：\(model.gate.reasonSummary)")
                    .font(.system(size: 13.5, weight: .bold))
                    .foregroundStyle(Theme.textMain)
                Text("后台查询已暂停。把河狸工坊放进「应用程序」后，日常刷新就不用从这里读取文件。")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.textSub)
                    .fixedSize(horizontal: false, vertical: true)
                Divider().overlay(Theme.border.opacity(0.6))
                Text("安装到 \(model.gate.targetAppURL.path)")
                    .font(.system(size: 11.5))
                    .foregroundStyle(Theme.textSub)
                    .textSelection(.enabled)
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.cardBg)
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.border, lineWidth: 1))
            )

            statusSection

            if let err = model.errorMessage {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(Theme.errText)
                    Text(err)
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(Theme.errText)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(Theme.errBg)
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Theme.errBorder, lineWidth: 1))
                )
            }

            Spacer(minLength: 4)

            HStack(spacing: 12) {
                Button("取消退出") {
                    model.cancelAndQuit()
                }
                .buttonStyle(.plain)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.textMain)
                .padding(.horizontal, 18)
                .padding(.vertical, 9)
                .background(
                    Capsule(style: .continuous)
                        .fill(Theme.cardBg)
                        .overlay(Capsule(style: .continuous).stroke(Theme.border, lineWidth: 1))
                )
                .disabled(model.isWorking)

                Spacer()

                Button {
                    Task { await model.performPrimaryAction() }
                } label: {
                    HStack(spacing: 8) {
                        if model.isWorking {
                            ProgressView().controlSize(.small)
                        }
                        Text(model.isWorking ? "处理中..." : model.primaryButtonTitle)
                            .font(.system(size: 13.5, weight: .bold))
                    }
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 22)
                    .padding(.vertical, 9)
                    .background(Capsule(style: .continuous).fill(Theme.espresso))
                }
                .buttonStyle(.plain)
                .disabled(model.isWorking)
            }
        }
        .padding(24)
        .frame(width: 520)
        .frame(minHeight: 330)
        .background(Theme.pageBg)
        .foregroundStyle(Theme.textMain)
        .environment(\.colorScheme, .light)
    }

    @ViewBuilder
    private var statusSection: some View {
        switch model.destinationStatus {
        case .installedValid:
            VStack(alignment: .leading, spacing: 5) {
                Text("这台 Mac 已安装河狸工坊")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.rgb(0x24, 0x54, 0x3F))
                Text("将打开已安装的河狸工坊，并退出当前副本。")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.textMain)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(13)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.greenSoft)
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.green.opacity(0.3), lineWidth: 1))
            )

        case .notInstalled:
            VStack(alignment: .leading, spacing: 5) {
                Text("首次安装")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.textMain)
                Text("点一次「安装并打开」即可。已有文件会保留，桌面上的项目也不会移动。")
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.textSub)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(13)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.headBg)
            )

        case .conflict(let detail):
            VStack(alignment: .leading, spacing: 5) {
                Text("这里已有同名文件，已保留原件")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Theme.warnText)
                Text(detail)
                    .font(.system(size: 12.5))
                    .foregroundStyle(Theme.warnText)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
            .padding(13)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(Theme.warnBg)
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Theme.warnBorder, lineWidth: 1))
            )
        }
    }
}

@MainActor
final class InstallGuideAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let model: InstallGuideModel
    private var window: NSWindow?

    init(gate: StartupGateDecision) {
        self.model = InstallGuideModel(gate: gate)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMinimalMenu()
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 520, height: 360),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        win.title = AppBuildIdentity.appDisplayName
        win.isReleasedWhenClosed = false
        win.delegate = self
        win.backgroundColor = NSColor(calibratedRed: 0.969, green: 0.953, blue: 0.918, alpha: 1.0)
        win.contentView = NSHostingView(rootView: InstallGuideView(model: model))
        win.center()
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        self.window = win
    }

    func windowWillClose(_ notification: Notification) {
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    private func setupMinimalMenu() {
        let mainMenu = NSMenu()
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "退出 \(AppBuildIdentity.appDisplayName)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu
        NSApp.mainMenu = mainMenu
    }
}

// MARK: - Library-Mode Entry Point (swiftc -parse-as-library)

#if !LEGION_UNIT_TEST_HARNESS
@main
#endif
struct LegionMacMain {
    @MainActor private static var retainedDelegate: NSObject?

    @MainActor
    static func main() {
        // Earliest entry gate BEFORE starting any background timer, instance check, floating rail, status item, or CoreIPC.
        let gate = InstallLocationGate.evaluateStartup()
        let app = NSApplication.shared
        app.appearance = NSAppearance(named: .aqua)
        if gate.requiresGuide {
            app.setActivationPolicy(.regular)
            let guideDelegate = InstallGuideAppDelegate(gate: gate)
            retainedDelegate = guideDelegate
            app.delegate = guideDelegate
            withExtendedLifetime(guideDelegate) { app.run() }
        } else {
            if Bundle.main.bundleURL.pathExtension == "app", Bundle.main.bundleIdentifier != AppBuildIdentity.expectedBundleIdentifier {
                fputs("应用标识不匹配，已停止。\n", stderr)
                exit(2)
            }
            app.setActivationPolicy(.accessory)
            let delegate = AppDelegate()
            retainedDelegate = delegate
            app.delegate = delegate
            withExtendedLifetime(delegate) { app.run() }
        }
    }
}

// MARK: - Managed Lead Native Confirmation Queue & Local Unix Socket Channel

import CryptoKit
import Darwin

@_silgen_name("pthread_fchdir_np")
private func legionConfirmThreadFchdir(_ fd: Int32) -> Int32

private enum LeadConfirmCrypto {
    static func sha256Hex(_ text: String) -> String {
        let digest = SHA256.hash(data: Data(text.utf8))
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    static func approvalProof(id: String, nonce: String, sha256: String) -> String {
        sha256Hex("\(id):\(nonce):\(sha256):approve")
    }

    static func isLowerHex(_ s: String, minLen: Int, maxLen: Int) -> Bool {
        let count = s.utf8.count
        guard count >= minLen, count <= maxLen, s.unicodeScalars.count == count else { return false }
        for b in s.utf8 {
            let ok = (b >= 0x30 && b <= 0x39) || (b >= 0x61 && b <= 0x66)
            if !ok { return false }
        }
        return true
    }
}

private struct LeadConfirmMeta: Sendable {
    let shortOrder: String
    let fullOrder: String
    let isRework: Bool
    let receiverChannel: String
    let modelName: String
    let routeLine: String
    let channelAndFeeLine: String
    let shortFeeAndChannel: String
    let compactCharLabel: String
    let fullCharLabel: String
    let promptSnippet: String

    static func parse(fullText: String, scalarCount: Int, fallbackID: String) -> LeadConfirmMeta {
        let marker = "\n\n实际发送全文\n"
        let headerPart: String
        let bodyPart: String
        let hasSplit: Bool
        if let range = fullText.range(of: marker) {
            headerPart = String(fullText[..<range.lowerBound])
            bodyPart = String(fullText[range.upperBound...])
            hasSplit = true
        } else {
            headerPart = fullText
            bodyPart = fullText
            hasSplit = false
        }

        let headerLines = headerPart
            .components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }

        // 1. Order / ticket number
        var extractedOrder = ""
        let orderPatterns = [
            #"(?:单号|工单编号|工单号|工单|票据编号|票据|编号)\s*[:：#]?\s*([A-Za-z0-9_.:#-]{4,64})"#
        ]
        for line in headerLines {
            for pat in orderPatterns {
                if let m = firstCapture(pattern: pat, in: line) {
                    extractedOrder = m
                    break
                }
            }
            if !extractedOrder.isEmpty { break }
        }
        let shortOrder: String
        let fullOrder: String
        if extractedOrder.isEmpty {
            let short = String(fallbackID.prefix(8))
            shortOrder = "#\(short)"
            fullOrder = "#\(short)"
        } else {
            let clean = extractedOrder.hasPrefix("#") ? String(extractedOrder.dropFirst()) : extractedOrder
            if clean.count > 12 && LeadConfirmCrypto.isLowerHex(clean.lowercased(), minLen: 16, maxLen: 64) {
                shortOrder = "#\(clean.prefix(8))"
                fullOrder = "#\(clean.prefix(12))（\(clean)）"
            } else {
                let prefixed = extractedOrder.hasPrefix("#") ? extractedOrder : "#\(extractedOrder)"
                shortOrder = prefixed
                fullOrder = prefixed
            }
        }

        // 2. Rework indicator
        let isRework = headerLines.contains {
            $0.hasPrefix("退回原执行者") || $0.hasPrefix("将发送原要求、上轮交回")
        }

        // 3. Receiver, channel & model
        var routeLine = ""
        var receiverChannel = ""
        var modelName = ""
        var endpointText = ""
        var feeParts: [String] = []
        var promptChars: Int?

        for line in headerLines {
            if routeLine.isEmpty && line.contains("→") {
                routeLine = line
                let parts = line.components(separatedBy: "→")
                if let rhs = parts.last?.trimmingCharacters(in: .whitespaces), !rhs.isEmpty {
                    receiverChannel = rhs
                }
            } else if modelName.isEmpty && line.hasPrefix("请求 ") {
                let rest = String(line.dropFirst(3)).trimmingCharacters(in: .whitespaces)
                let seg = rest.components(separatedBy: "·").first?.trimmingCharacters(in: .whitespaces) ?? rest
                modelName = seg
            } else if endpointText.isEmpty && line.hasPrefix("连接 ") {
                endpointText = line
            }
            if line.contains("费用") || line.contains("套餐") || line.contains("余额") || line.contains("计费") || line.contains("价格") || line.contains("消耗额度") {
                feeParts.append(line)
            }
            if promptChars == nil {
                if let numStr = firstCapture(pattern: #"任务正文\s*(\d+)\s*字"#, in: line),
                   let n = Int(numStr) {
                    promptChars = n
                } else if let numStr = firstCapture(pattern: #"共\s*(\d+)\s*字"#, in: line),
                          let n = Int(numStr) {
                    promptChars = n
                }
            }
        }

        if receiverChannel.isEmpty {
            receiverChannel = headerLines.first(where: { !$0.hasPrefix("单号") && !$0.hasPrefix("编号") }) ?? "受管派单"
        }
        if modelName.isEmpty {
            modelName = isRework ? "原执行模型（返工）" : "见下方摘要"
        }
        if routeLine.isEmpty {
            routeLine = "\(receiverChannel) · \(modelName)"
        } else if !routeLine.contains(modelName) && modelName != "见下方摘要" {
            routeLine = "\(routeLine)  ·  模型 \(modelName)"
        }

        let feeJoined = feeParts.isEmpty ? "请核对原摘要中的登录、套餐或计费说明" : feeParts.joined(separator: " ")
        let channelAndFeeLine = endpointText.isEmpty ? feeJoined : "\(endpointText)  ·  \(feeJoined)"
        let shortFee = feeParts.first ?? "请核对渠道与费用说明"
        let shortFeeAndChannel = endpointText.isEmpty ? shortFee : "\(shortFee) · \(endpointText)"

        // 4. Character counts
        let compactCharLabel: String
        let fullCharLabel: String
        if let pChars = promptChars {
            compactCharLabel = "正文 \(pChars) 字 · 全文 \(scalarCount) 字"
            fullCharLabel = "任务正文 \(pChars) 字  ·  确认全文 \(scalarCount) 字"
        } else if hasSplit {
            let outCount = bodyPart.unicodeScalars.count
            compactCharLabel = "发送 \(outCount) 字 · 全文 \(scalarCount) 字"
            fullCharLabel = "实际发送 \(outCount) 字  ·  确认全文 \(scalarCount) 字"
        } else {
            compactCharLabel = "全文 \(scalarCount) 字"
            fullCharLabel = "确认全文 \(scalarCount) 字"
        }

        // 5. Distinctive prompt snippet for parallel 3-row identification
        let promptSource: String
        if let pChars = promptChars, pChars > 0, bodyPart.unicodeScalars.count >= pChars {
            promptSource = String(bodyPart.unicodeScalars.suffix(pChars))
        } else {
            promptSource = bodyPart
        }
        let nonEmptyPromptLines = promptSource
            .components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        let rawSnippet = nonEmptyPromptLines.first ?? "点击查看完整发送内容"
        let snippet = rawSnippet.count > 46 ? String(rawSnippet.prefix(46)) + "…" : rawSnippet

        return LeadConfirmMeta(
            shortOrder: shortOrder,
            fullOrder: fullOrder,
            isRework: isRework,
            receiverChannel: receiverChannel,
            modelName: modelName,
            routeLine: routeLine,
            channelAndFeeLine: channelAndFeeLine,
            shortFeeAndChannel: shortFeeAndChannel,
            compactCharLabel: compactCharLabel,
            fullCharLabel: fullCharLabel,
            promptSnippet: snippet
        )
    }

    private static func firstCapture(pattern: String, in text: String) -> String? {
        guard let rx = try? NSRegularExpression(pattern: pattern, options: []) else { return nil }
        let ns = text as NSString
        let range = NSRange(location: 0, length: ns.length)
        guard let match = rx.firstMatch(in: text, options: [], range: range),
              match.numberOfRanges > 1 else { return nil }
        let cap = match.range(at: 1)
        guard cap.location != NSNotFound else { return nil }
        return ns.substring(with: cap)
    }
}

private struct LeadConfirmItem: Sendable {
    let id: String
    let nonce: String
    let sha256: String
    let scalarCount: Int
    let fullText: String
    let meta: LeadConfirmMeta
}

private enum LeadConfirmStyle {
    static func color(_ r: Int, _ g: Int, _ b: Int, _ a: CGFloat = 1.0) -> NSColor {
        NSColor(srgbRed: CGFloat(r) / 255.0, green: CGFloat(g) / 255.0, blue: CGFloat(b) / 255.0, alpha: a)
    }

    static let pageBg = color(0xF6, 0xF0, 0xE3)
    static let barBg = color(0xFF, 0xFD, 0xF6)
    static let cardBg = color(0xFF, 0xFD, 0xF7)
    static let inputBg = color(0xFF, 0xFC, 0xF5)
    static let headBg = color(0xF1, 0xEB, 0xDE)
    static let border = color(0xCD, 0xBB, 0x9F)
    static let line = color(0xE1, 0xD7, 0xC6)
    static let textMain = color(0x30, 0x2A, 0x22)
    static let textSub = color(0x67, 0x5E, 0x51)
    static let accent = color(0x75, 0x43, 0x29)
    static let accentHover = color(0x5E, 0x34, 0x1E)
    static let pillBorder = color(0x49, 0x3A, 0x29)
    static let rowSelectedBg = color(0xFF, 0xF3, 0xD1)
    static let rowSelectedBorder = color(0xAC, 0x79, 0x33)
    static let rowHoverBg = color(0xF8, 0xF0, 0xE0)
    static let badgeGoldBg = color(0xFF, 0xE2, 0xA0)
    static let badgeGoldBorder = color(0xB5, 0x8F, 0x48)
    static let badgeGoldInk = color(0x38, 0x29, 0x16)
    static let badgeNeutralBg = color(0xED, 0xE3, 0xCB)
    static let warnBg = color(0xFB, 0xEF, 0xD9)
    static let warnBorder = color(0xDF, 0xC0, 0x94)
    static let warnText = color(0x96, 0x48, 0x1F)
}

private final class LeadConfirmButton: NSButton {
    enum Kind {
        case primary
        case secondary
    }

    private let kind: Kind
    private var isHovered = false
    private var tracking: NSTrackingArea?

    init(title: String, kind: Kind, identifier: String) {
        self.kind = kind
        super.init(frame: .zero)
        self.title = title
        self.isBordered = false
        self.bezelStyle = .regularSquare
        self.setButtonType(.momentaryPushIn)
        self.translatesAutoresizingMaskIntoConstraints = false
        self.setAccessibilityIdentifier(identifier)
        self.setAccessibilityLabel(title)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { nil }

    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override var intrinsicContentSize: NSSize {
        let font = NSFont.systemFont(ofSize: 13.0, weight: kind == .primary ? .semibold : .medium)
        let sz = (title as NSString).size(withAttributes: [.font: font])
        return NSSize(width: ceil(sz.width) + 32, height: 34)
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
        tracking = area
    }

    override func mouseEntered(with event: NSEvent) {
        super.mouseEntered(with: event)
        isHovered = true
        needsDisplay = true
    }

    override func mouseExited(with event: NSEvent) {
        super.mouseExited(with: event)
        isHovered = false
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        let rect = bounds.insetBy(dx: 0.5, dy: 0.5)
        let path = NSBezierPath(roundedRect: rect, xRadius: 8, yRadius: 8)
        let fill: NSColor
        let fg: NSColor
        switch kind {
        case .primary:
            if !isEnabled {
                fill = LeadConfirmStyle.border
            } else if isHighlighted || isHovered {
                fill = LeadConfirmStyle.accentHover
            } else {
                fill = LeadConfirmStyle.accent
            }
            fg = .white
            fill.setFill()
            path.fill()
        case .secondary:
            fill = (isHighlighted || isHovered) ? LeadConfirmStyle.rowHoverBg : LeadConfirmStyle.cardBg
            fg = LeadConfirmStyle.textMain
            fill.setFill()
            path.fill()
            LeadConfirmStyle.pillBorder.withAlphaComponent(0.55).setStroke()
            path.lineWidth = 1.0
            path.stroke()
        }

        let font = NSFont.systemFont(ofSize: 13.0, weight: kind == .primary ? .semibold : .medium)
        let attrs: [NSAttributedString.Key: Any] = [
            .font: font,
            .foregroundColor: fg,
        ]
        let ns = title as NSString
        let sz = ns.size(withAttributes: attrs)
        let textOrigin = NSPoint(
            x: round((bounds.width - sz.width) * 0.5),
            y: round((bounds.height - sz.height) * 0.5)
        )
        ns.draw(at: textOrigin, withAttributes: attrs)
    }
}

private final class LeadConfirmQueueRowView: NSView {
    let itemID: String
    private let meta: LeadConfirmMeta
    var isSelected: Bool {
        didSet {
            if oldValue != isSelected { needsDisplay = true }
        }
    }
    var onSelect: ((String) -> Void)?
    private var isHovered = false
    private var tracking: NSTrackingArea?

    override var isFlipped: Bool { true }

    init(item: LeadConfirmItem, isSelected: Bool, onSelect: @escaping (String) -> Void) {
        self.itemID = item.id
        self.meta = item.meta
        self.isSelected = isSelected
        self.onSelect = onSelect
        super.init(frame: .zero)
        setAccessibilityElement(true)
        setAccessibilityRole(.button)
        setAccessibilityIdentifier("confirm-row-\(item.id)")
        setAccessibilityLabel("单号 \(meta.shortOrder)，\(meta.receiverChannel)，\(meta.modelName)，\(meta.compactCharLabel)")
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { nil }

    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func accessibilityPerformPress() -> Bool {
        onSelect?(itemID)
        return true
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
        tracking = area
    }

    override func mouseEntered(with event: NSEvent) {
        super.mouseEntered(with: event)
        isHovered = true
        needsDisplay = true
    }

    override func mouseExited(with event: NSEvent) {
        super.mouseExited(with: event)
        isHovered = false
        needsDisplay = true
    }

    override func mouseDown(with event: NSEvent) {
        onSelect?(itemID)
    }

    override func draw(_ dirtyRect: NSRect) {
        let cardRect = bounds.insetBy(dx: 1, dy: 1)
        let cardPath = NSBezierPath(roundedRect: cardRect, xRadius: 8, yRadius: 8)
        let bg: NSColor = isSelected ? LeadConfirmStyle.rowSelectedBg : (isHovered ? LeadConfirmStyle.rowHoverBg : LeadConfirmStyle.cardBg)
        bg.setFill()
        cardPath.fill()

        let stroke: NSColor = isSelected ? LeadConfirmStyle.rowSelectedBorder : LeadConfirmStyle.border
        stroke.setStroke()
        cardPath.lineWidth = isSelected ? 1.5 : 1.0
        cardPath.stroke()

        if isSelected {
            let barRect = NSRect(x: 5, y: 10, width: 3.5, height: max(12, bounds.height - 20))
            let barPath = NSBezierPath(roundedRect: barRect, xRadius: 1.75, yRadius: 1.75)
            LeadConfirmStyle.accent.setFill()
            barPath.fill()
        }

        var cursorX: CGFloat = 15
        let topY: CGFloat = 8

        // Order pill
        cursorX = drawPill(
            text: "单号 \(meta.shortOrder)",
            x: cursorX,
            y: topY,
            bg: isSelected ? LeadConfirmStyle.badgeGoldBg : LeadConfirmStyle.badgeNeutralBg,
            border: isSelected ? LeadConfirmStyle.badgeGoldBorder : LeadConfirmStyle.border,
            fg: LeadConfirmStyle.badgeGoldInk
        ) + 6

        if meta.isRework {
            cursorX = drawPill(
                text: "返工",
                x: cursorX,
                y: topY,
                bg: LeadConfirmStyle.warnBg,
                border: LeadConfirmStyle.warnBorder,
                fg: LeadConfirmStyle.warnText
            ) + 6
        }

        // Right-hand char count & view indicator
        let statusText = isSelected ? "● 查看中" : "点击查看"
        let rightText = "\(meta.compactCharLabel)   \(statusText)" as NSString
        let rightAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 11.5, weight: isSelected ? .semibold : .medium),
            .foregroundColor: isSelected ? LeadConfirmStyle.accent : LeadConfirmStyle.textSub,
        ]
        let rightSize = rightText.size(withAttributes: rightAttrs)
        let rightX = max(cursorX + 40, bounds.width - rightSize.width - 12)
        rightText.draw(at: NSPoint(x: rightX, y: topY + 2), withAttributes: rightAttrs)

        // Receiver + Model title
        let titleStyle = NSMutableParagraphStyle()
        titleStyle.lineBreakMode = .byTruncatingMiddle
        let titleAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 12.5, weight: .semibold),
            .foregroundColor: LeadConfirmStyle.textMain,
            .paragraphStyle: titleStyle,
        ]
        let titleMaxWidth = max(20, rightX - cursorX - 10)
        let titleStr = "\(meta.receiverChannel) · \(meta.modelName)" as NSString
        titleStr.draw(in: NSRect(x: cursorX, y: topY + 1, width: titleMaxWidth, height: 18), withAttributes: titleAttrs)

        // Second line: fee/channel + prompt snippet
        let subStyle = NSMutableParagraphStyle()
        subStyle.lineBreakMode = .byTruncatingTail
        let subAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 11.5, weight: .regular),
            .foregroundColor: LeadConfirmStyle.textSub,
            .paragraphStyle: subStyle,
        ]
        let subStr = "\(meta.shortFeeAndChannel)  ｜  任务：\(meta.promptSnippet)" as NSString
        subStr.draw(in: NSRect(x: 15, y: 31, width: max(40, bounds.width - 27), height: 17), withAttributes: subAttrs)
    }

    private func drawPill(text: String, x: CGFloat, y: CGFloat, bg: NSColor, border: NSColor, fg: NSColor) -> CGFloat {
        let font = NSFont.monospacedSystemFont(ofSize: 11.0, weight: .semibold)
        let attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: fg]
        let ns = text as NSString
        let sz = ns.size(withAttributes: attrs)
        let rect = NSRect(x: x, y: y, width: ceil(sz.width) + 12, height: 19)
        let path = NSBezierPath(roundedRect: rect, xRadius: 5, yRadius: 5)
        bg.setFill()
        path.fill()
        border.setStroke()
        path.lineWidth = 0.8
        path.stroke()
        ns.draw(at: NSPoint(x: rect.minX + 6, y: rect.minY + round((rect.height - sz.height) * 0.5)), withAttributes: attrs)
        return rect.maxX
    }
}

private final class LeadConfirmQueueDocumentView: NSView {
    static let rowHeight: CGFloat = 54
    static let rowSpacing: CGFloat = 6
    static let verticalPad: CGFloat = 4

    private var rowViews: [LeadConfirmQueueRowView] = []

    override var isFlipped: Bool { true }

    static func preferredScrollHeight(for count: Int) -> CGFloat {
        let visibleCount = max(1, min(count, 3))
        let exact = verticalPad * 2
            + CGFloat(visibleCount) * rowHeight
            + CGFloat(max(0, visibleCount - 1)) * rowSpacing
        return count > 3 ? exact + 18 : exact
    }

    func update(items: [LeadConfirmItem], selectedID: String?, viewportWidth: CGFloat, viewportHeight: CGFloat, onSelect: @escaping (String) -> Void) {
        rowViews.forEach { $0.removeFromSuperview() }
        rowViews = items.map { item in
            let v = LeadConfirmQueueRowView(item: item, isSelected: item.id == selectedID, onSelect: onSelect)
            addSubview(v)
            return v
        }
        relayout(viewportWidth: viewportWidth, viewportHeight: viewportHeight)
    }

    func updateSelection(selectedID: String?) {
        for row in rowViews {
            row.isSelected = (row.itemID == selectedID)
        }
    }

    func relayout(viewportWidth: CGFloat, viewportHeight: CGFloat) {
        let count = rowViews.count
        let contentHeight = Self.verticalPad * 2
            + CGFloat(count) * Self.rowHeight
            + CGFloat(max(0, count - 1)) * Self.rowSpacing
        let w = max(200, viewportWidth)
        let h = max(viewportHeight, contentHeight)
        frame = NSRect(x: 0, y: 0, width: w, height: h)
        var y = Self.verticalPad
        for row in rowViews {
            row.frame = NSRect(x: 2, y: y, width: max(120, w - 4), height: Self.rowHeight)
            y += Self.rowHeight + Self.rowSpacing
        }
    }
}

private final class LeadConfirmCardBoxView: NSView {
    private let bgColor: NSColor
    private let borderColor: NSColor
    private let cornerRadius: CGFloat

    init(bg: NSColor, border: NSColor, radius: CGFloat = 9) {
        self.bgColor = bg
        self.borderColor = border
        self.cornerRadius = radius
        super.init(frame: .zero)
        translatesAutoresizingMaskIntoConstraints = false
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { nil }

    override func draw(_ dirtyRect: NSRect) {
        let rect = bounds.insetBy(dx: 0.5, dy: 0.5)
        let path = NSBezierPath(roundedRect: rect, xRadius: cornerRadius, yRadius: cornerRadius)
        bgColor.setFill()
        path.fill()
        borderColor.setStroke()
        path.lineWidth = 1.0
        path.stroke()
    }
}

private final class LeadConfirmPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

private final class LeadConfirmSocketServer: @unchecked Sendable {
    private static let maxRequestBytes = 1_048_576
    private static let maxConnections = 32
    private static let headerReadTimeout: TimeInterval = 5.0
    private static let decisionTimeout: TimeInterval = 300.0
    private static let socketFileName = "ui.sock"

    private final class ClientConn {
        let fd: Int32
        var readSource: DispatchSourceRead?
        var headerTimer: DispatchWorkItem?
        var decisionTimer: DispatchWorkItem?
        var buffer = Data()
        var requestID: String?
        var isWaitingDecision = false
        var isClosed = false

        init(fd: Int32) {
            self.fd = fd
        }
    }

    private let ioQueue = DispatchQueue(label: "org.legionopen.confirm.socket", qos: .userInitiated)
    private var listenFD: Int32 = -1
    private var acceptSource: DispatchSourceRead?
    private var confirmDirPath: String = ""
    private var boundSocketInode: ino_t = 0
    private var pendingReads: [Int32: ClientConn] = [:]
    private var activeRequests: [String: (conn: ClientConn, item: LeadConfirmItem)] = [:]
    private var isStopped = false

    var onEnqueue: (@Sendable (LeadConfirmItem) -> Void)?
    var onWithdraw: (@Sendable (String) -> Void)?

    static func resolveHomePath() -> String {
        if let raw = ProcessInfo.processInfo.environment["LEGION_HOME"], !raw.isEmpty {
            return (raw as NSString).expandingTildeInPath
        }
        return AppBuildIdentity.effectiveDataHomeURL().path
    }

    func start() {
        ioQueue.async { [weak self] in
            self?.startOnIOQueue()
        }
    }

    func resolve(id: String, approved: Bool, item: LeadConfirmItem) {
        ioQueue.async { [weak self] in
            self?.resolveOnIOQueue(id: id, approved: approved, fallbackItem: item)
        }
    }

    func rejectMany(ids: [String]) {
        ioQueue.async { [weak self] in
            guard let self else { return }
            for id in ids {
                if let entry = self.activeRequests[id] {
                    self.resolveOnIOQueue(id: id, approved: false, fallbackItem: entry.item)
                }
            }
        }
    }

    func shutdownSync() {
        ioQueue.sync {
            isStopped = true
            let allIDs = Array(activeRequests.keys)
            for id in allIDs {
                if let entry = activeRequests[id] {
                    resolveOnIOQueue(id: id, approved: false, fallbackItem: entry.item)
                }
            }
            for (_, conn) in pendingReads {
                teardownConn(conn)
            }
            pendingReads.removeAll()
            if let src = acceptSource {
                acceptSource = nil
                src.cancel()
            } else if listenFD >= 0 {
                Darwin.close(listenFD)
                listenFD = -1
            }
            cleanupBoundSocketNode()
        }
    }

    private func startOnIOQueue() {
        guard !isStopped, listenFD < 0 else { return }
        let homePath = Self.resolveHomePath()
        guard homePath.hasPrefix("/") else { return }

        let euid = geteuid()
        var stHome = stat()
        if Darwin.lstat(homePath, &stHome) != 0 {
            guard errno == ENOENT else { return }
            try? FileManager.default.createDirectory(
                atPath: homePath,
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700]
            )
        }

        let dirFlags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW
        let homeFD = Darwin.open(homePath, dirFlags)
        guard homeFD >= 0 else { return }

        var homeStat = stat()
        guard Darwin.fstat(homeFD, &homeStat) == 0,
              homeStat.st_uid == euid,
              (homeStat.st_mode & 0o022) == 0 else {
            Darwin.close(homeFD)
            return
        }

        _ = Darwin.mkdirat(homeFD, "confirm", 0o700)
        let confFD = Darwin.openat(homeFD, "confirm", dirFlags)
        Darwin.close(homeFD)
        guard confFD >= 0 else { return }
        defer {
            _ = legionConfirmThreadFchdir(-1)
            Darwin.close(confFD)
        }

        _ = Darwin.fchmod(confFD, 0o700)
        var confStat = stat()
        guard Darwin.fstat(confFD, &confStat) == 0,
              confStat.st_uid == euid,
              (confStat.st_mode & 0o077) == 0 else {
            return
        }

        guard legionConfirmThreadFchdir(confFD) == 0 else { return }

        var sockStat = stat()
        if Darwin.lstat(Self.socketFileName, &sockStat) == 0 {
            guard (sockStat.st_mode & S_IFMT) == S_IFSOCK, sockStat.st_uid == euid else {
                return
            }
            if Self.isSocketActivelyListening(name: Self.socketFileName) {
                return
            }
            guard Darwin.unlink(Self.socketFileName) == 0 else { return }
        } else if errno != ENOENT {
            return
        }

        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return }
        _ = Darwin.fcntl(fd, F_SETFD, FD_CLOEXEC)
        let fl = Darwin.fcntl(fd, F_GETFL, 0)
        if fl >= 0 { _ = Darwin.fcntl(fd, F_SETFL, fl | O_NONBLOCK) }

        guard var addr = Self.makeUnixAddr(Self.socketFileName) else {
            Darwin.close(fd)
            return
        }
        _ = Darwin.fchmod(fd, 0o600)
        let bindRC = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                Darwin.bind(fd, sa, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard bindRC == 0 else {
            Darwin.close(fd)
            return
        }
        _ = Darwin.chmod(Self.socketFileName, 0o600)

        var boundStat = stat()
        guard Darwin.lstat(Self.socketFileName, &boundStat) == 0,
              (boundStat.st_mode & S_IFMT) == S_IFSOCK,
              boundStat.st_uid == euid else {
            _ = Darwin.unlink(Self.socketFileName)
            Darwin.close(fd)
            return
        }

        guard Darwin.listen(fd, 32) == 0 else {
            _ = Darwin.unlink(Self.socketFileName)
            Darwin.close(fd)
            return
        }

        self.confirmDirPath = (homePath as NSString).appendingPathComponent("confirm")
        self.boundSocketInode = boundStat.st_ino
        self.listenFD = fd

        let source = DispatchSource.makeReadSource(fileDescriptor: fd, queue: ioQueue)
        source.setEventHandler { [weak self] in
            self?.acceptLoop()
        }
        source.setCancelHandler { [weak self] in
            Darwin.close(fd)
            if self?.listenFD == fd {
                self?.listenFD = -1
            }
        }
        self.acceptSource = source
        source.resume()
    }

    private func cleanupBoundSocketNode() {
        guard !confirmDirPath.isEmpty, boundSocketInode != 0 else { return }
        let dirFlags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW
        let confFD = Darwin.open(confirmDirPath, dirFlags)
        guard confFD >= 0 else { return }
        defer {
            _ = legionConfirmThreadFchdir(-1)
            Darwin.close(confFD)
        }
        guard legionConfirmThreadFchdir(confFD) == 0 else { return }
        var st = stat()
        if Darwin.lstat(Self.socketFileName, &st) == 0,
           (st.st_mode & S_IFMT) == S_IFSOCK,
           st.st_ino == boundSocketInode {
            _ = Darwin.unlink(Self.socketFileName)
        }
        boundSocketInode = 0
    }

    private static func isSocketActivelyListening(name: String) -> Bool {
        let probe = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard probe >= 0 else { return false }
        defer { Darwin.close(probe) }
        _ = Darwin.fcntl(probe, F_SETFD, FD_CLOEXEC)
        guard var addr = makeUnixAddr(name) else { return false }
        let rc = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                Darwin.connect(probe, sa, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        return rc == 0
    }

    private static func makeUnixAddr(_ name: String) -> sockaddr_un? {
        let utf8 = Array(name.utf8CString)
        var addr = sockaddr_un()
        let maxLen = MemoryLayout.size(ofValue: addr.sun_path)
        guard utf8.count <= maxLen else { return nil }
        addr.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        addr.sun_family = sa_family_t(AF_UNIX)
        withUnsafeMutableBytes(of: &addr.sun_path) { buf in
            for (idx, ch) in utf8.enumerated() {
                buf[idx] = UInt8(bitPattern: ch)
            }
        }
        return addr
    }

    private func acceptLoop() {
        guard !isStopped, listenFD >= 0 else { return }
        while true {
            let clientFD = Darwin.accept(listenFD, nil, nil)
            if clientFD < 0 {
                if errno == EINTR { continue }
                break
            }
            configureAcceptedClient(fd: clientFD)
        }
    }

    private func configureAcceptedClient(fd: Int32) {
        _ = Darwin.fcntl(fd, F_SETFD, FD_CLOEXEC)
        var one: Int32 = 1
        _ = Darwin.setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        let fl = Darwin.fcntl(fd, F_GETFL, 0)
        if fl >= 0 { _ = Darwin.fcntl(fd, F_SETFL, fl | O_NONBLOCK) }

        if isStopped || (pendingReads.count + activeRequests.count) >= Self.maxConnections {
            Darwin.close(fd)
            return
        }

        var peerUID: uid_t = 0
        var peerGID: gid_t = 0
        guard Darwin.getpeereid(fd, &peerUID, &peerGID) == 0, peerUID == geteuid() else {
            Darwin.close(fd)
            return
        }

        let conn = ClientConn(fd: fd)
        pendingReads[fd] = conn

        let headerTimeout = DispatchWorkItem { [weak self, weak conn] in
            guard let self, let conn, !conn.isWaitingDecision else { return }
            self.pendingReads.removeValue(forKey: conn.fd)
            self.teardownConn(conn)
        }
        conn.headerTimer = headerTimeout
        ioQueue.asyncAfter(deadline: .now() + Self.headerReadTimeout, execute: headerTimeout)

        let source = DispatchSource.makeReadSource(fileDescriptor: fd, queue: ioQueue)
        source.setEventHandler { [weak self, weak conn] in
            guard let self, let conn else { return }
            self.handleReadable(conn)
        }
        source.setCancelHandler {
            Darwin.close(fd)
        }
        conn.readSource = source
        source.resume()
    }

    private func handleReadable(_ conn: ClientConn) {
        guard !conn.isClosed else { return }
        var chunk = [UInt8](repeating: 0, count: 16_384)
        while true {
            let n = Darwin.read(conn.fd, &chunk, chunk.count)
            if n > 0 {
                if conn.isWaitingDecision {
                    // Client sent unexpected extra bytes while awaiting decision -> protocol violation
                    withdrawDisconnectedClient(conn)
                    return
                }
                conn.buffer.append(chunk, count: n)
                if conn.buffer.count > Self.maxRequestBytes {
                    pendingReads.removeValue(forKey: conn.fd)
                    teardownConn(conn)
                    return
                }
                if let nlIndex = conn.buffer.firstIndex(of: 0x0A) {
                    let afterNL = conn.buffer.index(after: nlIndex)
                    if afterNL < conn.buffer.endIndex {
                        // Trailing bytes after single JSON request line are disallowed
                        pendingReads.removeValue(forKey: conn.fd)
                        teardownConn(conn)
                        return
                    }
                    let lineData = conn.buffer.subdata(in: conn.buffer.startIndex..<nlIndex)
                    conn.buffer.removeAll(keepingCapacity: false)
                    processRequestLine(lineData, conn: conn)
                    return
                }
            } else if n == 0 {
                // Client disconnected (EOF)
                if conn.isWaitingDecision {
                    withdrawDisconnectedClient(conn)
                } else {
                    pendingReads.removeValue(forKey: conn.fd)
                    teardownConn(conn)
                }
                return
            } else {
                if errno == EINTR { continue }
                if errno == EAGAIN || errno == EWOULDBLOCK { break }
                if conn.isWaitingDecision {
                    withdrawDisconnectedClient(conn)
                } else {
                    pendingReads.removeValue(forKey: conn.fd)
                    teardownConn(conn)
                }
                return
            }
        }
    }

    private func processRequestLine(_ lineData: Data, conn: ClientConn) {
        conn.headerTimer?.cancel()
        conn.headerTimer = nil
        pendingReads.removeValue(forKey: conn.fd)

        guard !isStopped,
              let obj = (try? JSONSerialization.jsonObject(with: lineData, options: [])) as? [String: Any],
              (obj["v"] as? Int) == 1,
              (obj["op"] as? String) == "confirm",
              let reqID = obj["id"] as? String,
              LeadConfirmCrypto.isLowerHex(reqID, minLen: 32, maxLen: 32),
              activeRequests[reqID] == nil,
              let nonce = obj["nonce"] as? String,
              LeadConfirmCrypto.isLowerHex(nonce, minLen: 16, maxLen: 128),
              let sha256 = obj["sha256"] as? String,
              LeadConfirmCrypto.isLowerHex(sha256, minLen: 64, maxLen: 64),
              let expectedLen = obj["length"] as? Int,
              expectedLen > 0,
              let summary = obj["summary"] as? String,
              !summary.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            teardownConn(conn)
            return
        }

        let scalarCount = summary.unicodeScalars.count
        guard scalarCount == expectedLen,
              LeadConfirmCrypto.sha256Hex(summary) == sha256 else {
            sendReply(fd: conn.fd, id: reqID, sha256: sha256, length: scalarCount, nonce: nonce, approved: false)
            teardownConn(conn)
            return
        }

        let meta = LeadConfirmMeta.parse(fullText: summary, scalarCount: scalarCount, fallbackID: reqID)
        let item = LeadConfirmItem(
            id: reqID,
            nonce: nonce,
            sha256: sha256,
            scalarCount: scalarCount,
            fullText: summary,
            meta: meta
        )

        conn.requestID = reqID
        conn.isWaitingDecision = true
        activeRequests[reqID] = (conn, item)

        let timeoutItem = DispatchWorkItem { [weak self] in
            guard let self, let entry = self.activeRequests[reqID] else { return }
            self.resolveOnIOQueue(id: reqID, approved: false, fallbackItem: entry.item)
            self.onWithdraw?(reqID)
        }
        conn.decisionTimer = timeoutItem
        ioQueue.asyncAfter(deadline: .now() + Self.decisionTimeout, execute: timeoutItem)

        onEnqueue?(item)
    }

    private func withdrawDisconnectedClient(_ conn: ClientConn) {
        if let reqID = conn.requestID {
            activeRequests.removeValue(forKey: reqID)
            onWithdraw?(reqID)
        }
        teardownConn(conn)
    }

    private func resolveOnIOQueue(id: String, approved: Bool, fallbackItem: LeadConfirmItem) {
        guard let entry = activeRequests.removeValue(forKey: id) else { return }
        let conn = entry.conn
        let item = entry.item
        guard item.id == fallbackItem.id && item.sha256 == fallbackItem.sha256 else {
            sendReply(fd: conn.fd, id: item.id, sha256: item.sha256, length: item.scalarCount, nonce: item.nonce, approved: false)
            teardownConn(conn)
            return
        }
        sendReply(fd: conn.fd, id: item.id, sha256: item.sha256, length: item.scalarCount, nonce: item.nonce, approved: approved)
        teardownConn(conn)
    }

    private func sendReply(fd: Int32, id: String, sha256: String, length: Int, nonce: String, approved: Bool) {
        var payload: [String: Any] = [
            "v": 1,
            "id": id,
            "sha256": sha256,
            "length": length,
            "approved": approved,
        ]
        if approved {
            payload["proof"] = LeadConfirmCrypto.approvalProof(id: id, nonce: nonce, sha256: sha256)
        }
        guard var data = try? JSONSerialization.data(withJSONObject: payload, options: []) else { return }
        data.append(0x0A)
        _ = Self.writeAll(fd: fd, data: data)
        _ = Darwin.shutdown(fd, SHUT_WR)
    }

    private func teardownConn(_ conn: ClientConn) {
        guard !conn.isClosed else { return }
        conn.isClosed = true
        conn.headerTimer?.cancel()
        conn.headerTimer = nil
        conn.decisionTimer?.cancel()
        conn.decisionTimer = nil
        if let src = conn.readSource {
            conn.readSource = nil
            src.cancel()
        } else {
            Darwin.close(conn.fd)
        }
    }

    private static func writeAll(fd: Int32, data: Data) -> Bool {
        data.withUnsafeBytes { rawBuf in
            guard let base = rawBuf.baseAddress else { return true }
            var offset = 0
            let total = rawBuf.count
            while offset < total {
                let written = Darwin.write(fd, base.advanced(by: offset), total - offset)
                if written > 0 {
                    offset += written
                    continue
                }
                if written < 0 && errno == EINTR {
                    continue
                }
                if written < 0 && (errno == EAGAIN || errno == EWOULDBLOCK) {
                    var pfd = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
                    if Darwin.poll(&pfd, 1, 1000) > 0 {
                        continue
                    }
                }
                return false
            }
            return true
        }
    }
}

@MainActor
final class LeadConfirmCenter: NSObject, NSWindowDelegate {
    static let shared = LeadConfirmCenter()

    private let server = LeadConfirmSocketServer()
    private var hasStarted = false
    private var hasPositionedOnce = false
    private var termObserver: NSObjectProtocol?

    private var items: [LeadConfirmItem] = []
    private var selectedID: String?
    private var displayedTextID: String?

    private var panel: LeadConfirmPanel?
    private var queueBadgeLabel: NSTextField?
    private var queueBadgeBox: LeadConfirmCardBoxView?
    private var queueScrollView: NSScrollView?
    private var queueDocView: LeadConfirmQueueDocumentView?
    private var queueHeightConstraint: NSLayoutConstraint?

    private var metaLine1Label: NSTextField?
    private var metaLine2Label: NSTextField?
    private var metaLine3Label: NSTextField?

    private var fullTextScrollView: NSScrollView?
    private var fullTextView: NSTextView?

    private var footerHintLabel: NSTextField?
    private var cancelButton: LeadConfirmButton?
    private var approveButton: LeadConfirmButton?

    private override init() {
        super.init()
    }

    func start() {
        guard !hasStarted else { return }
        hasStarted = true

        server.onEnqueue = { item in
            DispatchQueue.main.async {
                LeadConfirmCenter.shared.enqueue(item)
            }
        }
        server.onWithdraw = { reqID in
            DispatchQueue.main.async {
                LeadConfirmCenter.shared.withdraw(id: reqID)
            }
        }
        termObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification,
            object: nil,
            queue: .main
        ) { _ in
            MainActor.assumeIsolated {
                LeadConfirmCenter.shared.stop()
            }
        }
        server.start()
    }

    func stop() {
        if let termObserver {
            NotificationCenter.default.removeObserver(termObserver)
            self.termObserver = nil
        }
        items.removeAll()
        selectedID = nil
        displayedTextID = nil
        fullTextView?.string = ""
        panel?.orderOut(nil)
        server.shutdownSync()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        rejectAllDueToWindowClose()
        return false
    }

    private func enqueue(_ item: LeadConfirmItem) {
        guard !NSScreen.screens.isEmpty else {
            server.resolve(id: item.id, approved: false, item: item)
            return
        }
        guard !items.contains(where: { $0.id == item.id }) else {
            server.resolve(id: item.id, approved: false, item: item)
            return
        }

        let wasEmpty = items.isEmpty
        items.append(item)
        if selectedID == nil || !items.contains(where: { $0.id == selectedID }) {
            selectedID = item.id
        }

        ensurePanelBuilt()
        guard let panel else {
            items.removeAll { $0.id == item.id }
            server.resolve(id: item.id, approved: false, item: item)
            return
        }

        if wasEmpty || !panel.isVisible {
            positionPanelIfNeeded(panel)
            // Show non-intrusively without activating NSApp or stealing keyboard focus
            panel.orderFrontRegardless()
        }

        refreshUI()

        if !panel.isVisible {
            rejectAllDueToDisplayFault()
            return
        }
        if selectedID == item.id && !verifyCurrentDisplayMatches(item: item) {
            removeAndResolve(id: item.id, approved: false)
        }
    }

    private func withdraw(id: String) {
        guard let idx = items.firstIndex(where: { $0.id == id }) else { return }
        let wasSelected = (selectedID == id)
        items.remove(at: idx)
        if items.isEmpty {
            selectedID = nil
            displayedTextID = nil
            fullTextView?.string = ""
            panel?.orderOut(nil)
            return
        }
        if wasSelected {
            let nextIdx = min(idx, items.count - 1)
            selectedID = items[nextIdx].id
        }
        refreshUI()
    }

    private func selectRow(id: String) {
        guard items.contains(where: { $0.id == id }) else { return }
        guard selectedID != id else { return }
        selectedID = id
        refreshUI()
        if let current = items.first(where: { $0.id == id }),
           !verifyCurrentDisplayMatches(item: current) {
            removeAndResolve(id: id, approved: false)
        }
    }

    @objc private func handleCancelClicked(_ sender: Any?) {
        guard let targetID = selectedID else { return }
        removeAndResolve(id: targetID, approved: false)
    }

    @objc private func handleApproveClicked(_ sender: Any?) {
        if (NSApp.currentEvent?.clickCount ?? 1) > 1 {
            return
        }
        guard let targetID = selectedID,
              let item = items.first(where: { $0.id == targetID }) else {
            return
        }
        let displayOK = verifyCurrentDisplayMatches(item: item)
        removeAndResolve(id: targetID, approved: displayOK)
    }

    private func removeAndResolve(id: String, approved: Bool) {
        guard let idx = items.firstIndex(where: { $0.id == id }) else { return }
        let item = items.remove(at: idx)
        server.resolve(id: item.id, approved: approved, item: item)

        if items.isEmpty {
            selectedID = nil
            displayedTextID = nil
            fullTextView?.string = ""
            panel?.orderOut(nil)
            return
        }
        let nextIdx = min(idx, items.count - 1)
        selectedID = items[nextIdx].id
        refreshUI()
        if let nextItem = items.first(where: { $0.id == selectedID }),
           !verifyCurrentDisplayMatches(item: nextItem) {
            removeAndResolve(id: nextItem.id, approved: false)
        }
    }

    private func rejectAllDueToWindowClose() {
        let pendingIDs = items.map(\.id)
        items.removeAll()
        selectedID = nil
        displayedTextID = nil
        fullTextView?.string = ""
        panel?.orderOut(nil)
        if !pendingIDs.isEmpty {
            server.rejectMany(ids: pendingIDs)
        }
    }

    private func rejectAllDueToDisplayFault() {
        rejectAllDueToWindowClose()
    }

    private func verifyCurrentDisplayMatches(item: LeadConfirmItem) -> Bool {
        guard let panel,
              panel.isVisible,
              !NSScreen.screens.isEmpty,
              let tv = fullTextView,
              let scroll = fullTextScrollView,
              tv.window === panel,
              !tv.isHiddenOrHasHiddenAncestor else {
            return false
        }
        panel.contentView?.layoutSubtreeIfNeeded()
        guard scroll.frame.width > 80, scroll.frame.height > 40 else {
            return false
        }
        let rendered = tv.string
        return rendered == item.fullText && LeadConfirmCrypto.sha256Hex(rendered) == item.sha256
    }

    private func positionPanelIfNeeded(_ panel: LeadConfirmPanel) {
        let vis = (panel.screen ?? NSScreen.main ?? NSScreen.screens.first)?.visibleFrame
            ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        if !hasPositionedOnce {
            hasPositionedOnce = true
            let w = min(668, max(580, vis.width - 120))
            let h = min(648, max(500, vis.height - 72))
            let x = max(vis.minX + 16, vis.maxX - w - 88)
            let y = max(vis.minY + 16, vis.maxY - h - 32)
            panel.setFrame(NSRect(x: round(x), y: round(y), width: round(w), height: round(h)), display: false)
            return
        }
        var f = panel.frame
        if !vis.intersects(f) {
            f.origin.x = min(max(f.origin.x, vis.minX + 16), vis.maxX - f.width - 16)
            f.origin.y = min(max(f.origin.y, vis.minY + 16), vis.maxY - f.height - 16)
            panel.setFrame(f, display: false)
        }
    }

    private func refreshUI() {
        guard let panel,
              let queueBadgeLabel,
              let queueScrollView,
              let queueDocView,
              let queueHeightConstraint,
              let metaLine1Label,
              let metaLine2Label,
              let metaLine3Label,
              let fullTextView,
              let footerHintLabel,
              let approveButton,
              let cancelButton else { return }

        queueBadgeLabel.stringValue = "待确认 \(items.count) 单 · 逐单确认"

        let targetQueueHeight = LeadConfirmQueueDocumentView.preferredScrollHeight(for: items.count)
        if queueHeightConstraint.constant != targetQueueHeight {
            queueHeightConstraint.constant = targetQueueHeight
        }
        panel.contentView?.layoutSubtreeIfNeeded()

        let viewportW = max(360, queueScrollView.contentSize.width)
        let viewportH = max(54, queueScrollView.contentSize.height)
        queueDocView.update(
            items: items,
            selectedID: selectedID,
            viewportWidth: viewportW,
            viewportHeight: viewportH
        ) { [weak self] pickedID in
            self?.selectRow(id: pickedID)
        }

        guard let selectedID,
              let current = items.first(where: { $0.id == selectedID }) else {
            metaLine1Label.stringValue = ""
            metaLine2Label.stringValue = ""
            metaLine3Label.stringValue = ""
            fullTextView.string = ""
            displayedTextID = nil
            footerHintLabel.stringValue = ""
            approveButton.isEnabled = false
            cancelButton.isEnabled = false
            return
        }

        let reworkTag = current.meta.isRework ? "　｜　类型：返工单（单独确认）" : ""
        metaLine1Label.stringValue = "单号：\(current.meta.fullOrder)　｜　字数：\(current.meta.fullCharLabel)\(reworkTag)"
        metaLine2Label.stringValue = "接收与模型：\(current.meta.routeLine)"
        metaLine3Label.stringValue = "渠道与费用：\(current.meta.channelAndFeeLine)"

        if displayedTextID != current.id || fullTextView.string != current.fullText {
            displayedTextID = current.id
            fullTextView.string = current.fullText
            fullTextView.font = NSFont.systemFont(ofSize: 13.0, weight: .regular)
            fullTextView.textColor = LeadConfirmStyle.textMain
            fullTextView.scrollRangeToVisible(NSRange(location: 0, length: 0))
        }

        footerHintLabel.stringValue = "当前操作仅针对 单号 \(current.meta.shortOrder)"
        approveButton.isEnabled = true
        cancelButton.isEnabled = true
    }

    private func makeLabel(font: NSFont, color: NSColor, wraps: Bool = false) -> NSTextField {
        let tf = wraps ? NSTextField(wrappingLabelWithString: "") : NSTextField(labelWithString: "")
        tf.translatesAutoresizingMaskIntoConstraints = false
        tf.font = font
        tf.textColor = color
        tf.drawsBackground = false
        tf.isBezeled = false
        tf.isEditable = false
        tf.isSelectable = false
        if !wraps {
            tf.lineBreakMode = .byTruncatingTail
            tf.maximumNumberOfLines = 1
        } else {
            tf.maximumNumberOfLines = 2
        }
        return tf
    }

    private func ensurePanelBuilt() {
        guard panel == nil else { return }

        let win = LeadConfirmPanel(
            contentRect: NSRect(x: 0, y: 0, width: 668, height: 648),
            styleMask: [.titled, .closable, .resizable, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        win.title = "河狸工坊 · 确认派单"
        win.appearance = NSAppearance(named: .aqua)
        win.isFloatingPanel = true
        win.level = .floating
        win.becomesKeyOnlyIfNeeded = true
        win.hidesOnDeactivate = false
        win.isReleasedWhenClosed = false
        win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        win.minSize = NSSize(width: 580, height: 500)
        win.backgroundColor = LeadConfirmStyle.pageBg
        win.delegate = self

        let root = NSView(frame: NSRect(x: 0, y: 0, width: 668, height: 648))
        root.wantsLayer = true
        root.layer?.backgroundColor = LeadConfirmStyle.pageBg.cgColor

        // 1. Top Header Bar
        let topBar = LeadConfirmCardBoxView(bg: LeadConfirmStyle.barBg, border: LeadConfirmStyle.line, radius: 0)
        let iconView = NSImageView()
        iconView.translatesAutoresizingMaskIntoConstraints = false
        iconView.image = LegionIcon.image(size: 24)
        iconView.imageScaling = .scaleProportionallyUpOrDown

        let titleLabel = makeLabel(
            font: .systemFont(ofSize: 15.5, weight: .bold),
            color: LeadConfirmStyle.textMain
        )
        titleLabel.stringValue = "河狸工坊 · 主导派单确认"

        let subLabel = makeLabel(
            font: .systemFont(ofSize: 11.5, weight: .regular),
            color: LeadConfirmStyle.textSub
        )
        subLabel.stringValue = "每次只发送选中的一单。关闭窗口会取消所有待确认任务。"

        let badgeBox = LeadConfirmCardBoxView(
            bg: LeadConfirmStyle.badgeGoldBg,
            border: LeadConfirmStyle.badgeGoldBorder,
            radius: 7
        )
        let badgeLabel = makeLabel(
            font: .systemFont(ofSize: 12.0, weight: .semibold),
            color: LeadConfirmStyle.badgeGoldInk
        )
        badgeLabel.stringValue = "待确认 1 单 · 逐单确认"
        badgeBox.addSubview(badgeLabel)

        topBar.addSubview(iconView)
        topBar.addSubview(titleLabel)
        topBar.addSubview(subLabel)
        topBar.addSubview(badgeBox)

        // 2. Queue Section (3 parallel rows visible simultaneously)
        let queueCaption = makeLabel(
            font: .systemFont(ofSize: 12.0, weight: .semibold),
            color: LeadConfirmStyle.textSub
        )
        queueCaption.stringValue = "选择一单查看全文"

        let qScroll = NSScrollView()
        qScroll.translatesAutoresizingMaskIntoConstraints = false
        qScroll.hasVerticalScroller = true
        qScroll.hasHorizontalScroller = false
        qScroll.autohidesScrollers = true
        qScroll.borderType = .noBorder
        qScroll.drawsBackground = false

        let qDoc = LeadConfirmQueueDocumentView(frame: NSRect(x: 0, y: 0, width: 636, height: 62))
        qScroll.documentView = qDoc
        qScroll.contentView.postsBoundsChangedNotifications = true
        qScroll.postsFrameChangedNotifications = true
        NotificationCenter.default.addObserver(
            forName: NSView.frameDidChangeNotification,
            object: qScroll,
            queue: .main
        ) { [weak qScroll, weak qDoc] _ in
            MainActor.assumeIsolated {
                guard let qScroll, let qDoc else { return }
                qDoc.relayout(viewportWidth: qScroll.contentSize.width, viewportHeight: qScroll.contentSize.height)
            }
        }

        let qHeight = qScroll.heightAnchor.constraint(equalToConstant: 62)

        // 3. Selected Order Metadata Box
        let metaBox = LeadConfirmCardBoxView(
            bg: LeadConfirmStyle.cardBg,
            border: LeadConfirmStyle.border,
            radius: 9
        )
        let m1 = makeLabel(font: .systemFont(ofSize: 12.5, weight: .semibold), color: LeadConfirmStyle.textMain)
        let m2 = makeLabel(font: .systemFont(ofSize: 12.0, weight: .medium), color: LeadConfirmStyle.textMain)
        let m3 = makeLabel(font: .systemFont(ofSize: 12.0, weight: .medium), color: LeadConfirmStyle.warnText, wraps: true)
        m1.isSelectable = true
        m2.isSelectable = true
        m3.isSelectable = true
        metaBox.addSubview(m1)
        metaBox.addSubview(m2)
        metaBox.addSubview(m3)

        // 4. Scrollable Full Outbound Text Box
        let fullCaption = makeLabel(
            font: .systemFont(ofSize: 12.0, weight: .semibold),
            color: LeadConfirmStyle.textSub
        )
        fullCaption.stringValue = "当前单完整摘要与实际发送全文（上下滚动核对全部内容）"

        let textFrameBox = LeadConfirmCardBoxView(
            bg: LeadConfirmStyle.inputBg,
            border: LeadConfirmStyle.border,
            radius: 9
        )
        let tScroll = NSScrollView()
        tScroll.translatesAutoresizingMaskIntoConstraints = false
        tScroll.hasVerticalScroller = true
        tScroll.hasHorizontalScroller = false
        tScroll.autohidesScrollers = false
        tScroll.borderType = .noBorder
        tScroll.drawsBackground = true
        tScroll.backgroundColor = LeadConfirmStyle.inputBg

        let initSize = NSSize(width: 610, height: 260)
        let storage = NSTextStorage()
        let layoutMgr = NSLayoutManager()
        storage.addLayoutManager(layoutMgr)
        let container = NSTextContainer(containerSize: NSSize(width: initSize.width, height: .greatestFiniteMagnitude))
        container.widthTracksTextView = true
        layoutMgr.addTextContainer(container)

        let tv = NSTextView(frame: NSRect(origin: .zero, size: initSize), textContainer: container)
        tv.minSize = NSSize(width: 0, height: initSize.height)
        tv.maxSize = NSSize(width: CGFloat.greatestFiniteMagnitude, height: CGFloat.greatestFiniteMagnitude)
        tv.isVerticallyResizable = true
        tv.isHorizontallyResizable = false
        tv.autoresizingMask = [.width]
        tv.isEditable = false
        tv.isSelectable = true
        tv.isRichText = false
        tv.importsGraphics = false
        tv.isAutomaticQuoteSubstitutionEnabled = false
        tv.isAutomaticDashSubstitutionEnabled = false
        tv.isAutomaticTextReplacementEnabled = false
        tv.isAutomaticSpellingCorrectionEnabled = false
        tv.drawsBackground = true
        tv.backgroundColor = LeadConfirmStyle.inputBg
        tv.textColor = LeadConfirmStyle.textMain
        tv.font = .systemFont(ofSize: 13.0, weight: .regular)
        tv.textContainerInset = NSSize(width: 12, height: 12)
        tv.setAccessibilityIdentifier("confirm-full-text")

        tScroll.documentView = tv
        textFrameBox.addSubview(tScroll)

        // 5. Bottom Per-Order Action Bar
        let bottomBar = LeadConfirmCardBoxView(bg: LeadConfirmStyle.barBg, border: LeadConfirmStyle.line, radius: 0)
        let btnCancel = LeadConfirmButton(title: "取消", kind: .secondary, identifier: "confirm-cancel-single")
        btnCancel.target = self
        btnCancel.action = #selector(handleCancelClicked(_:))

        let footerHint = makeLabel(
            font: .systemFont(ofSize: 12.0, weight: .medium),
            color: LeadConfirmStyle.textSub
        )

        let btnApprove = LeadConfirmButton(title: "仅发送本单", kind: .primary, identifier: "confirm-approve-single")
        btnApprove.target = self
        btnApprove.action = #selector(handleApproveClicked(_:))

        bottomBar.addSubview(btnCancel)
        bottomBar.addSubview(footerHint)
        bottomBar.addSubview(btnApprove)

        root.addSubview(topBar)
        root.addSubview(queueCaption)
        root.addSubview(qScroll)
        root.addSubview(metaBox)
        root.addSubview(fullCaption)
        root.addSubview(textFrameBox)
        root.addSubview(bottomBar)

        NSLayoutConstraint.activate([
            topBar.topAnchor.constraint(equalTo: root.topAnchor),
            topBar.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            topBar.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            topBar.heightAnchor.constraint(equalToConstant: 58),

            iconView.leadingAnchor.constraint(equalTo: topBar.leadingAnchor, constant: 16),
            iconView.centerYAnchor.constraint(equalTo: topBar.centerYAnchor),
            iconView.widthAnchor.constraint(equalToConstant: 24),
            iconView.heightAnchor.constraint(equalToConstant: 24),

            titleLabel.leadingAnchor.constraint(equalTo: iconView.trailingAnchor, constant: 10),
            titleLabel.topAnchor.constraint(equalTo: topBar.topAnchor, constant: 10),
            titleLabel.trailingAnchor.constraint(lessThanOrEqualTo: badgeBox.leadingAnchor, constant: -12),

            subLabel.leadingAnchor.constraint(equalTo: titleLabel.leadingAnchor),
            subLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 2),
            subLabel.trailingAnchor.constraint(lessThanOrEqualTo: badgeBox.leadingAnchor, constant: -12),

            badgeBox.trailingAnchor.constraint(equalTo: topBar.trailingAnchor, constant: -16),
            badgeBox.centerYAnchor.constraint(equalTo: topBar.centerYAnchor),
            badgeLabel.topAnchor.constraint(equalTo: badgeBox.topAnchor, constant: 5),
            badgeLabel.bottomAnchor.constraint(equalTo: badgeBox.bottomAnchor, constant: -5),
            badgeLabel.leadingAnchor.constraint(equalTo: badgeBox.leadingAnchor, constant: 10),
            badgeLabel.trailingAnchor.constraint(equalTo: badgeBox.trailingAnchor, constant: -10),

            queueCaption.topAnchor.constraint(equalTo: topBar.bottomAnchor, constant: 10),
            queueCaption.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            queueCaption.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),

            qScroll.topAnchor.constraint(equalTo: queueCaption.bottomAnchor, constant: 5),
            qScroll.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 14),
            qScroll.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -14),
            qHeight,

            metaBox.topAnchor.constraint(equalTo: qScroll.bottomAnchor, constant: 8),
            metaBox.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            metaBox.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),

            m1.topAnchor.constraint(equalTo: metaBox.topAnchor, constant: 9),
            m1.leadingAnchor.constraint(equalTo: metaBox.leadingAnchor, constant: 12),
            m1.trailingAnchor.constraint(equalTo: metaBox.trailingAnchor, constant: -12),

            m2.topAnchor.constraint(equalTo: m1.bottomAnchor, constant: 4),
            m2.leadingAnchor.constraint(equalTo: m1.leadingAnchor),
            m2.trailingAnchor.constraint(equalTo: m1.trailingAnchor),

            m3.topAnchor.constraint(equalTo: m2.bottomAnchor, constant: 4),
            m3.leadingAnchor.constraint(equalTo: m1.leadingAnchor),
            m3.trailingAnchor.constraint(equalTo: m1.trailingAnchor),
            m3.bottomAnchor.constraint(equalTo: metaBox.bottomAnchor, constant: -9),

            fullCaption.topAnchor.constraint(equalTo: metaBox.bottomAnchor, constant: 10),
            fullCaption.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            fullCaption.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),

            textFrameBox.topAnchor.constraint(equalTo: fullCaption.bottomAnchor, constant: 5),
            textFrameBox.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            textFrameBox.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),
            textFrameBox.bottomAnchor.constraint(equalTo: bottomBar.topAnchor, constant: -12),
            textFrameBox.heightAnchor.constraint(greaterThanOrEqualToConstant: 150),

            tScroll.topAnchor.constraint(equalTo: textFrameBox.topAnchor, constant: 2),
            tScroll.leadingAnchor.constraint(equalTo: textFrameBox.leadingAnchor, constant: 2),
            tScroll.trailingAnchor.constraint(equalTo: textFrameBox.trailingAnchor, constant: -2),
            tScroll.bottomAnchor.constraint(equalTo: textFrameBox.bottomAnchor, constant: -2),

            bottomBar.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            bottomBar.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            bottomBar.bottomAnchor.constraint(equalTo: root.bottomAnchor),
            bottomBar.heightAnchor.constraint(equalToConstant: 56),

            btnCancel.leadingAnchor.constraint(equalTo: bottomBar.leadingAnchor, constant: 16),
            btnCancel.centerYAnchor.constraint(equalTo: bottomBar.centerYAnchor),

            btnApprove.trailingAnchor.constraint(equalTo: bottomBar.trailingAnchor, constant: -16),
            btnApprove.centerYAnchor.constraint(equalTo: bottomBar.centerYAnchor),

            footerHint.leadingAnchor.constraint(greaterThanOrEqualTo: btnCancel.trailingAnchor, constant: 12),
            footerHint.trailingAnchor.constraint(lessThanOrEqualTo: btnApprove.leadingAnchor, constant: -12),
            footerHint.centerXAnchor.constraint(equalTo: bottomBar.centerXAnchor),
            footerHint.centerYAnchor.constraint(equalTo: bottomBar.centerYAnchor),
        ])

        win.contentView = root
        self.panel = win
        self.queueBadgeBox = badgeBox
        self.queueBadgeLabel = badgeLabel
        self.queueScrollView = qScroll
        self.queueDocView = qDoc
        self.queueHeightConstraint = qHeight
        self.metaLine1Label = m1
        self.metaLine2Label = m2
        self.metaLine3Label = m3
        self.fullTextScrollView = tScroll
        self.fullTextView = tv
        self.footerHintLabel = footerHint
        self.cancelButton = btnCancel
        self.approveButton = btnApprove
    }
}
