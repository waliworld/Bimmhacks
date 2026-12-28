import Foundation

enum ReportError: String, LocalizedError {
    case format = "Choose a Bimmhacks MGU backup or Pocket report in JSON format."
    case size = "Choose a JSON file up to 4 MB."
    case vin = "The report does not contain a valid 17-character VIN."
    case codes = "The fault list in this file is not valid."
    case mismatch = "This file belongs to another vehicle. No comparison was made."
    case missing = "Both reports need recorded fault data. A missing list does not mean zero faults."
    var errorDescription: String? { rawValue }
}

struct Report: Equatable {
    let vin: String
    let dtcs: [String]?
    let taken: String?
    var maskedVIN: String { "••••• " + vin.suffix(7) }
    static let limit = 4 * 1024 * 1024

    static func validVIN(_ value: String) -> Bool {
        value.utf8.count == 17 && value.utf8.allSatisfy {
            (48...57).contains($0) || ((65...90).contains($0) && ![73, 79, 81].contains($0))
        }
    }

    private struct Manifest: Codable {
        let tool: String?
        let module: String?
        let vin: String
        let taken: String?
        let dtcs: [String]?
    }

    static func load(_ data: Data) throws -> Report {
        guard data.count <= limit else { throw ReportError.size }
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let record = try? JSONDecoder().decode(Manifest.self, from: data),
              record.module?.uppercased() == "MGU" ||
              (record.module == nil && record.tool == "bimmhacks coding backup")
        else { throw ReportError.format }
        let vin = record.vin.uppercased()
        guard record.vin.utf8.count == 17, validVIN(vin) else { throw ReportError.vin }
        // Refuse ambiguous exports instead of silently ignoring conflicting identity or fault fields.
        if let nested = root["vehicle"] {
            guard let vehicle = nested as? [String: Any],
                  vehicle["vin"] == nil || (vehicle["vin"] as? String)?.uppercased() == vin,
                  vehicle["module"] == nil || (vehicle["module"] as? String)?.uppercased() == "MGU",
                  vehicle["dtcs"] == nil else { throw ReportError.format }
        }
        guard root["faults"] == nil, root["fault_codes"] == nil else { throw ReportError.format }
        let codes = record.dtcs?.map { $0.uppercased() }
        if let codes {
            guard codes.count <= 5000, codes.allSatisfy({ code in
                code.utf8.count == 6 && code.utf8.allSatisfy { (48...57).contains($0) || (65...70).contains($0) }
            }) else { throw ReportError.codes }
        }
        return Report(vin: vin, dtcs: codes.map { Set($0).sorted() }, taken: record.taken)
    }

    func exported() throws -> Data {
        let record = Manifest(tool: "Bimmhacks Pocket", module: "MGU", vin: vin, taken: taken, dtcs: dtcs)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try encoder.encode(record)
    }

    struct Comparison: Equatable {
        let new: [String]
        let absent: [String]
        let repeated: [String]
    }

    func compared(to previous: Report) throws -> Comparison {
        guard previous.vin == vin else { throw ReportError.mismatch }
        guard let now = dtcs, let before = previous.dtcs else { throw ReportError.missing }
        let current = Set(now), earlier = Set(before)
        return Comparison(new: current.subtracting(earlier).sorted(),
                          absent: earlier.subtracting(current).sorted(),
                          repeated: current.intersection(earlier).sorted())
    }
}
