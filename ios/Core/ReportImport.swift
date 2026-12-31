import Foundation

/// Metadata only. The manifest and all selected NCDs remain read-only.
struct BackupSummary: Equatable {
    let cafds: [String]
    let files: [String]
    let hashes: [String: String]?
    let captured: Bool
    static let fileLimit = 64

    init(_ fields: [String: Any]) throws {
        let versions = fields["cafd"] as? [[String: Any]] ?? []
        guard versions.count <= 128 else { throw ReportError.format }
        cafds = try versions.map {
            guard let id = $0["version"] as? String, id.utf8.count == 8,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else { throw ReportError.format }
            return id.uppercased()
        }
        guard fields["ncdfiles"] == nil || fields["ncdfiles"] is [String],
              fields["ncdsha256"] == nil || fields["ncdsha256"] is [String: String] else {
            throw ReportError.files
        }
        files = fields["ncdfiles"] as? [String] ?? []
        captured = fields["ncdcaptured"] as? Bool == true
        hashes = fields["ncdsha256"] as? [String: String]
        guard files.count <= Self.fileLimit, Set(files.map { $0.lowercased() }).count == files.count,
              files.allSatisfy({ $0.lowercased().hasSuffix(".ncd") && $0.utf8.count <= 255 &&
                  !$0.contains("/") && !$0.contains("\\") && !$0.hasPrefix(".") }) else {
            throw ReportError.files
        }
        if let hashes {
            guard Set(hashes.keys) == Set(files), hashes.values.allSatisfy({
                $0.utf8.count == 64 && $0.allSatisfy { $0.isASCII && $0.isHexDigit }
            }) else { throw ReportError.files }
        }
    }

    enum Check: Equatable { case namesOnly, hashesMatch }

    func check(_ selected: [String: String]) throws -> Check {
        guard !files.isEmpty, Set(files) == Set(selected.keys) else { throw ReportError.files }
        guard let hashes else { return .namesOnly }
        for (file, digest) in hashes {
            guard selected[file]?.lowercased() == digest.lowercased() else { throw ReportError.changed }
        }
        return .hashesMatch
    }
}

enum ReportImport {
    typealias Fields = [String: Any]

    // Foundation dictionaries collapse duplicate keys. Scan UTF-8 string boundaries before
    // decoding, including escaped names. Leave JSON syntax and value parsing to Foundation.
    private static func rejectDuplicateKeys(_ data: Data) throws {
        let bytes = Array(data)
        var objects: [Set<String>] = []
        var index = 0
        while index < bytes.count {
            switch bytes[index] {
            case 123:
                guard objects.count < 128 else { throw ReportError.format }
                objects.append([])
            case 125:
                guard objects.popLast() != nil else { throw ReportError.format }
            case 34:
                let start = index
                index += 1
                while index < bytes.count && bytes[index] != 34 {
                    index += bytes[index] == 92 ? 2 : 1
                }
                guard index < bytes.count else { throw ReportError.format }
                var after = index + 1
                while after < bytes.count && [9,10,13,32].contains(bytes[after]) { after += 1 }
                if after < bytes.count && bytes[after] == 58 {
                    guard !objects.isEmpty, index - start <= 4096,
                          let key = try? JSONDecoder().decode(String.self, from: Data(bytes[start...index]))
                    else { throw ReportError.format }
                    let level = objects.count - 1
                    guard objects[level].insert(key.lowercased()).inserted else { throw ReportError.conflict }
                }
            default: break
            }
            index += 1
        }
    }

    private static func key(_ name: String) -> String {
        let value = name.lowercased().filter { !" _-".contains($0) }
        switch value {
        case "ecu": return "module"
        case "faults", "faultcodes", "dtc": return "dtcs"
        default: return value
        }
    }

    private static func normalized(_ raw: Fields) throws -> Fields {
        var result: Fields = [:]
        for (name, value) in raw {
            guard result.updateValue(value, forKey: key(name)) == nil else { throw ReportError.conflict }
        }
        return result
    }

    private static func identity(_ field: String, _ root: Fields, _ nested: Fields) throws -> String? {
        var found: String?
        for record in [root, nested] {
            guard let value = record[field], !(value is NSNull) else { continue }
            guard let value = value as? String, value.utf8.count <= 64,
                  value.utf8.allSatisfy({ $0 < 128 }) else { throw ReportError.format }
            let clean = value.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
            if let found, clean != found { throw ReportError.conflict }
            found = clean
        }
        return found
    }

    static func load(_ data: Data) throws -> Report {
        guard data.count <= Report.limit else { throw ReportError.size }
        guard !data.contains(0), String(data: data, encoding: .utf8) != nil else { throw ReportError.format }
        try rejectDuplicateKeys(data)
        guard let object = try? JSONSerialization.jsonObject(with: data) as? Fields else { throw ReportError.format }
        return try parse(object)
    }

    private static func parse(_ object: Fields) throws -> Report {
        let fields = try normalized(object)
        guard fields["vehicle"] == nil || fields["vehicle"] is Fields else { throw ReportError.format }
        let vehicle = try normalized(fields["vehicle"] as? Fields ?? [:])
        guard vehicle["dtcs"] == nil, vehicle["faultcoverage"] == nil else { throw ReportError.conflict }
        let isBackup = (fields["tool"] as? String)?.lowercased() == "bimmhacks coding backup"
        let module = try identity("module", fields, vehicle)
        guard module == "MGU" || (module == nil && isBackup) else { throw ReportError.format }
        guard let vin = try identity("vin", fields, vehicle), Report.validVIN(vin) else { throw ReportError.vin }
        var codes: [String]?
        if let value = fields["dtcs"], !(value is NSNull) {
            var list: [String]
            if let strings = value as? [String] { list = strings }
            else if let text = value as? String {
                let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
                guard !clean.isEmpty else { throw ReportError.codes }
                list = clean.lowercased() == "none" ? [] :
                    clean.split(maxSplits: 5000, whereSeparator: { $0.isWhitespace || $0 == "," || $0 == ";" }).map(String.init)
                if list.isEmpty && clean.lowercased() != "none" { throw ReportError.codes }
            } else { throw ReportError.codes }
            guard list.count <= 5000 else { throw ReportError.codes }
            var unique = Set<String>()
            for raw in list {
                guard raw.utf8.count <= 16, raw.utf8.allSatisfy({ $0 < 128 }) else { throw ReportError.codes }
                let code = raw.trimmingCharacters(in: .whitespaces).uppercased()
                guard code.range(of: #"^(?:[A-F0-9]{6}|[PCBU][0-3][A-F0-9]{3}(?:-[A-F0-9]{2})?)$"#,
                                 options: .regularExpression) != nil, !code.contains(where: { $0.isWhitespace })
                else { throw ReportError.codes }
                unique.insert(code)
            }
            codes = unique.sorted()
        }
        var scope: Report.Coverage?
        if let declared = fields["faultcoverage"] {
            guard let label = declared as? String, let parsed = Report.Coverage(rawValue: label),
                  parsed != .complete || codes != nil else { throw ReportError.format }
            scope = parsed
        }
        let backup = try isBackup ? BackupSummary(fields) : nil
        return Report(vin: vin, dtcs: codes, taken: fields["taken"] as? String, coverage: scope, backup: backup)
    }

    static func text(_ data: Data) throws -> Report {
        guard data.count <= Report.limit else { throw ReportError.size }
        guard !data.contains(0), let source = String(data: data, encoding: .utf8) else { throw ReportError.format }
        let lines = source.split(whereSeparator: { $0.isNewline }).map { $0.trimmingCharacters(in: .whitespaces) }
        let desktop = lines.first == "BMW MGU coding backup (diagnostic link)"
        var fields: Fields = desktop ? ["module": "MGU"] : [:]
        var expected: Int?
        for (i, line) in lines.enumerated() {
            guard let cut = line.firstIndex(where: { $0 == ":" || $0 == "=" }) else { continue }
            var name = key(String(line[..<cut]))
            var value = line[line.index(after: cut)...].trimmingCharacters(in: .whitespaces)
            if desktop && line.hasPrefix("Fault codes at backup time (") {
                guard let start = line.firstIndex(of: "("), let end = line.firstIndex(of: ")"),
                      start < end, let n = Int(line[line.index(after: start)..<end]), n >= 0,
                      lines.indices.contains(i+1) else { throw ReportError.codes }
                expected = n
                name = "dtcs"
                value = lines[i+1]
            }
            guard ["vin","module","taken","dtcs","faultcoverage"].contains(name) else { continue }
            guard fields.updateValue(value, forKey: name) == nil else { throw ReportError.conflict }
        }
        let report = try parse(fields)
        if let expected, report.dtcs?.count != expected { throw ReportError.codes }
        return report
    }
}
