import Foundation
import XCTest
@testable import PocketCore

final class ReviewTests: XCTestCase {
    private let vin = "WBA12345678901234"
    private let sha = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    func testPartialExportAndReimport() throws {
        let partial = Report(vin: vin, dtcs: [], taken: nil, coverage: .partial)
        let bytes = try partial.exported()
        XCTAssertFalse(String(decoding: bytes, as: UTF8.self).contains("\"dtcs\""))
        let reopened = try Report.load(bytes)
        XCTAssertNil(reopened.dtcs)
        XCTAssertEqual(reopened.coverage, .partial)
        XCTAssertThrowsError(try reopened.compared(to: Report(vin: vin, dtcs: ["AABBCC"], taken: nil)))
    }

    func testCoverageConsistency() {
        let json = #"{"vin":"WBA12345678901234","module":"MGU","faultCoverage":"complete"}"#
        XCTAssertThrowsError(try Report.load(Data(json.utf8)))
    }

    func testEscapedDuplicateKeys() {
        let json = #"{"vin":"WBA12345678901234","module":"MGU","dtcs":[],"dt\u0063s":["AABBCC"]}"#
        XCTAssertThrowsError(try Report.load(Data(json.utf8)))
    }

    func testWindowsBackupText() throws {
        let body = """
        BMW MGU coding backup (diagnostic link)
        =======================================
        Taken:   2026-03-01T10:23:04Z
        VIN:     WBA12345678901234
        Fault codes at backup time (2):
          ABCDEF, 10a110
        """
        let report = try ReportImport.text(Data(body.replacingOccurrences(of: "\n", with: "\r\n").utf8))
        XCTAssertEqual(report.dtcs, ["10A110", "ABCDEF"])
        XCTAssertEqual(report.coverage, .unspecified)
        XCTAssertThrowsError(try ReportImport.text(Data(body.replacingOccurrences(of: "(2)", with: "(3)").utf8)))
    }

    func testCaptureTimes() throws {
        func time(_ stamp: String) throws -> String? {
            try ReportImport.text(Data("VIN: \(vin)\nModule: MGU\nTaken: \(stamp)".utf8)).captureTime
        }
        XCTAssertEqual(try time("20260301T102304"), "2026-03-01 10:23:04 · Desktop local time")
        XCTAssertEqual(try time("2026-03-01T10:23:04Z"), try time("2026-03-01T10:23:04.001Z"))
        XCTAssertNotNil(try time("2026-03-01T10:23:04Z"))
        XCTAssertNil(try time("20260230T102304"))
        XCTAssertNil(try time("unknown"))
    }

    func testPlainTextAliases() throws {
        let body = "VIN=\(vin)\necu: MGU\nFault Codes: p0300 U0131-02"
        XCTAssertEqual(try ReportImport.text(Data(body.utf8)).dtcs, ["P0300", "U0131-02"])
        XCTAssertThrowsError(try ReportImport.text(Data((body + "\ndtcs: none").utf8)))
    }

    func testManifest() throws {
        let json = """
        {"tool":"bimmhacks coding backup","vin":"\(vin)","ncd_captured":true,
        "ncd_files":["demo.ncd"],"ncd_sha256":{"demo.ncd":"\(sha)"},"cafd":[{"version":"00000ABC"}]}
        """
        let backup = try XCTUnwrap(Report.load(Data(json.utf8)).backup)
        XCTAssertEqual(backup.cafds, ["00000ABC"])
        XCTAssertTrue(backup.captured)
        XCTAssertEqual(try backup.check(["demo.ncd":sha.uppercased()]), .hashesMatch)
        XCTAssertThrowsError(try backup.check(["demo.ncd":"wrong"]))
        XCTAssertThrowsError(try backup.check(["other.ncd":sha]))
    }

    func testInvalidManifestNamesAndHashes() {
        for names in [["../a.ncd"], ["x.NCD","x.ncd"], ["f.txt"], ["\\x.ncd"]] {
            XCTAssertThrowsError(try BackupSummary(["ncdfiles": names]))
        }
        XCTAssertThrowsError(try BackupSummary(["ncdfiles":["a.ncd"],"ncdsha256":["b.ncd":sha]]))
        XCTAssertThrowsError(try BackupSummary(["ncdfiles":["a.ncd"],"ncdsha256":["a.ncd":"short"]]))
    }

    func testFilesFromDisk() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("example.ncd")
        let text = folder.appendingPathComponent("example.TXT")
        try Data("VIN: \(vin)\nmodule: MGU\ndtcs: none".utf8).write(to: text)
        XCTAssertEqual(try ReviewFiles.report(at: text).dtcs, [])
        let names = try BackupSummary(["ncdfiles":["example.ncd"]])
        XCTAssertThrowsError(try ReviewFiles.verify([], for: names))
        XCTAssertThrowsError(try ReviewFiles.verify([file], for: names))
        try Data().write(to: file)
        XCTAssertThrowsError(try ReviewFiles.verify([file], for: names))
        try Data("abc".utf8).write(to: file)
        XCTAssertEqual(try ReviewFiles.verify([file], for: names), .namesOnly)
        #if canImport(CryptoKit)
        let signed = try BackupSummary(["ncdfiles":["example.ncd"], "ncdsha256":["example.ncd": sha]])
        XCTAssertEqual(try ReviewFiles.verify([file], for: signed), .hashesMatch)
        try Data("abd".utf8).write(to: file)
        XCTAssertThrowsError(try ReviewFiles.verify([file], for: signed)) {
            XCTAssertEqual($0 as? ReportError, .changed)
        }
        #endif
        try Data(repeating: 65, count: Report.limit + 1).write(to: file)
        XCTAssertThrowsError(try ReviewFiles.verify([file], for: names))
    }
}
