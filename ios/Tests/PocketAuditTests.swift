import Foundation
import XCTest
@testable import PocketCore

// Synthetic inputs only. No network, hardware or customer data.
final class PocketAuditTests: XCTestCase {
    private let vin = "WBA12345678901234"

    private func frame(_ contents: [UInt8], sender: UInt8 = 0x63) -> Data {
        let size = contents.count + 2
        return Data([0, 0, UInt8(size >> 8), UInt8(size & 255), 0, 1, sender, 0xf4] + contents)
    }

    private func emptyResponse(_ coverage: UInt8) throws -> HeadUnitRead.Reply? {
        var reader = FrameReader()
        return try reader.receive(frame([0x59,2,coverage]), for: .faults)
    }

    func testPartialPendingOnlyCannotMasqueradeAsFullEmpty() {
        XCTAssertNotEqual(try? emptyResponse(4), .faults([]))
    }

    func testPartialConfirmedOnlyCannotMasqueradeAsFullEmpty() {
        XCTAssertNotEqual(try? emptyResponse(8), .faults([]))
    }

    func testPartialReadCannotRemoveEarlierFaults() throws {
        guard case let .faults(codes)? = try? emptyResponse(4) else { return }
        let old = Report(vin: vin, dtcs: ["AABBCC"], taken: nil)
        let partial = Report(vin: vin, dtcs: codes, taken: nil)
        let diff = try? partial.compared(to: old)
        XCTAssertNil(diff, "An incomplete result should not support comparison. Found absent: \(diff?.absent ?? [])")
    }

    func testCompleteAndUnrelatedCoverage() throws {
        XCTAssertEqual(try emptyResponse(12), .faults([]))
        XCTAssertEqual(try emptyResponse(255), .faults([]))
        XCTAssertThrowsError(try emptyResponse(0))
        XCTAssertThrowsError(try emptyResponse(3))
    }

    func testUnrelatedStatusCannotBecomeStoredFault() throws {
        var reader = FrameReader()
        let data = frame([0x59,2,255,0xAA,0xBB,0xCC,0])
        let decoded = try? reader.receive(data, for: .faults)
        XCTAssertNotEqual(decoded, .faults(["AABBCC"]), "Record did not match either requested status")
    }

    func testSplitFaultFrame() throws {
        let data = frame([0x59,2,255,0x0a,0xbb,0xcc,8])
        for i in 0..<data.count {
            var reader = FrameReader()
            XCTAssertNil(try reader.receive(data.prefix(i), for: .faults))
            XCTAssertEqual(try reader.receive(data.dropFirst(i), for: .faults), .faults(["0ABBCC"]))
        }
    }

    func testFrameBoundaries() throws {
        var reader = FrameReader()
        var rows = [UInt8]()
        for i in 0..<5000 { rows += [0, UInt8(i >> 8), UInt8(i & 255), 8] }
        let valid = frame([0x59,2,255] + rows)
        XCTAssertNil(try reader.receive(valid.prefix(8192), for: .faults))
        let rest = try reader.receive(valid.dropFirst(8192), for: .faults)
        guard case .faults(let codes) = rest else { return XCTFail("No result for maximum valid frame") }
        XCTAssertEqual(codes.count,5000)
        XCTAssertThrowsError(try reader.receive(frame([0x59,2,255] + rows + [1,2,3,8]), for:.faults))
    }

    func testUnrelatedSourceNotAccepted() throws {
        var reader = FrameReader()
        let frameA = frame([0x59,2,255,1,2,3,4], sender: 0x31)
        XCTAssertNil(try reader.receive(frameA, for: .faults))
        XCTAssertEqual(try reader.receive(frame([0x59,2,255]), for: .faults), .faults([]))
    }

    func testCaseCollision() {
        let data = Data(#"{"vin":"WBA12345678901234","VIN":"WBA12345678901235","module":"MGU","dtcs":[]}"#.utf8)
        XCTAssertThrowsError(try Report.load(data))
    }
    func testRepeatedVIN() {
        let data = Data(#"{"vin":"WBA12345678901234","vin":"WBA12345678901235","module":"MGU","dtcs":[]}"#.utf8)
        XCTAssertThrowsError(try Report.load(data))
    }
    func testConflictingModuleAlias() {
        let data = Data(#"{"vin":"WBA12345678901234","module":"MGU","ecu":"DME","dtcs":[]}"#.utf8)
        XCTAssertThrowsError(try Report.load(data))
    }
    func testConflictingFaultAlias() {
        let data = Data(#"{"vin":"WBA12345678901234","module":"MGU","dtcs":[],"faultCodes":["010203"]}"#.utf8)
        XCTAssertThrowsError(try Report.load(data))
    }
    func testConflictingNestedFaults() {
        let data = Data(#"{"vin":"WBA12345678901234","module":"MGU","dtcs":[],"vehicle":{"faults":["010203"]}}"#.utf8)
        XCTAssertThrowsError(try Report.load(data))
    }

    func testReportCodeLimits() throws {
        let valid = Report(vin: vin,dtcs:Array(repeating:"AABCDE",count:5000),taken:nil)
        let invalid = Report(vin: vin,dtcs:Array(repeating:"AABCDE",count:5001),taken:nil)
        XCTAssertEqual(try Report.load(valid.exported()).dtcs, ["AABCDE"])
        XCTAssertThrowsError(try Report.load(invalid.exported()))
    }
    func testLinkBoundaries() {
        let a = WiFiLink(name:"en0",address:"172.31.1.15",mask:"255.255.255.0",router:"8.8.8.8")
        XCTAssertEqual(a.suggested, "")
        XCTAssertTrue(a.accepts("172.31.1.14"))
        XCTAssertFalse(a.accepts("172.31.0.14"))
        for input in ["172.31.1.0","172.31.1.255","172.31.1.15","172.31.1.03","172.31.1.-2","172.31.1.23 ", "example.test"] {
            XCTAssertFalse(a.accepts(input))
        }
    }
}
