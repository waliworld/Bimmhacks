import Foundation

enum ReportError: String, LocalizedError {
    case format = "Choose one MGU report or a Bimmhacks backup manifest."
    case size = "Choose a file up to 4 MiB."
    case vin = "The report needs a valid 17-character VIN."
    case conflict = "Conflicting or repeated fields. Export a single vehicle and module."
    case codes = "The fault list is invalid or incomplete."
    case mismatch = "The VINs differ. No comparison was made."
    case missing = "Both reports need a fault list. Missing data does not mean zero faults."
    case partial = "Partial scans cannot establish that a fault is absent. Repeat the read."
    case manifest = "Choose the JSON manifest from an extracted Bimmhacks backup. Open ordinary reports under Reports."
    case files = "Select exactly the NCD files listed in the original manifest."
    case changed = "The selected files differ from the recorded checksums. Keep your originals."
    var errorDescription: String? { rawValue }
}

struct Report: Equatable {
    enum Coverage: String, Codable {
        case complete, partial, unavailable, unspecified
    }

    let vin: String
    let dtcs: [String]?
    let taken: String?
    let coverage: Coverage
    let backup: BackupSummary?
    var maskedVIN: String { "••••• " + vin.suffix(7) }
    var captureTime: String? {
        guard let taken, taken.utf8.count <= 64 else { return nil }
        if taken.range(of: #"^[0-9]{8}T[0-9]{6}$"#, options: .regularExpression) != nil {
            // Windows records wall time without a time zone. Keep the original clock reading.
            let format = DateFormatter()
            format.locale = Locale(identifier: "en_US_POSIX")
            format.timeZone = TimeZone(secondsFromGMT: 0)
            format.dateFormat = "yyyyMMdd'T'HHmmss"
            guard let date = format.date(from: taken), format.string(from: date) == taken else { return nil }
            format.dateFormat = "yyyy-MM-dd HH:mm:ss"
            return format.string(from: date) + " · Desktop local time"
        }
        let format = ISO8601DateFormatter()
        if let date = format.date(from: taken) { return date.formatted() }
        format.formatOptions.insert(.withFractionalSeconds)
        return format.date(from: taken)?.formatted()
    }

    static let limit = 4 * 1024 * 1024

    init(vin: String, dtcs: [String]?, taken: String?, coverage: Coverage? = nil,
         backup: BackupSummary? = nil) {
        self.vin = vin
        self.taken = taken
        self.backup = backup
        let scope = coverage ?? (dtcs == nil ? .unavailable : .unspecified)
        self.coverage = scope
        // Older desktop readers do not know about coverage. Never expose a partial list as complete.
        self.dtcs = scope == .partial || scope == .unavailable ? nil : dtcs
    }

    static func validVIN(_ value: String) -> Bool {
        value.utf8.count == 17 && value.utf8.allSatisfy {
            (48...57).contains($0) || ((65...90).contains($0) && ![73, 79, 81].contains($0))
        }
    }

    static func load(_ data: Data) throws -> Report {
        try ReportImport.load(data)
    }

    private struct Export: Encodable {
        let tool = "Bimmhacks Pocket"
        let module = "MGU"
        let vin: String
        let taken: String?
        let dtcs: [String]?
        let faultCoverage: Coverage
    }

    func exported() throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try encoder.encode(Export(vin: vin, taken: taken, dtcs: dtcs, faultCoverage: coverage))
    }

    struct Comparison: Equatable {
        let new: [String]
        let absent: [String]
        let repeated: [String]
    }

    func compared(to previous: Report) throws -> Comparison {
        guard previous.vin == vin else { throw ReportError.mismatch }
        guard coverage != .partial, previous.coverage != .partial else { throw ReportError.partial }
        guard let now = dtcs, let before = previous.dtcs else { throw ReportError.missing }
        let current = Set(now), earlier = Set(before)
        return Comparison(new: current.subtracting(earlier).sorted(),
                          absent: earlier.subtracting(current).sorted(),
                          repeated: current.intersection(earlier).sorted())
    }
}
