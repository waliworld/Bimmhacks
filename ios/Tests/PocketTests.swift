import XCTest
@testable import PocketCore

final class PocketTests: XCTestCase {
    private let vin = "WBA12345678901234"

    private func frame(_ payload: [UInt8], source: UInt8 = 0x63) -> Data {
        let n = payload.count + 2
        return Data([0, 0, UInt8(n >> 8), UInt8(n & 255), 0, 1, source, 0xf4] + payload)
    }

    func testPrivateWiFiSubnet() {
        let link = WiFiLink(name: "en0", address: "192.168.5.22", mask: "255.255.255.0", router: "192.168.5.1")
        XCTAssertEqual(link.suggested, "192.168.5.1")
        for bad in ["192.168.5.0", "192.168.5.255", "192.168.5.22", "192.168.6.1", "127.0.0.1",
                    "1.2.3.4", "example.org", "192.168.5.2:123", "192.168.5.001", "192.168.5.256", ""] {
            XCTAssertFalse(link.accepts(bad), bad)
        }
        let isolated = WiFiLink(name: "en0", address: "169.254.22.3", mask: "255.255.0.0", router: nil)
        XCTAssertEqual(isolated.suggested, "")
        XCTAssertTrue(isolated.accepts("169.254.33.4"))
        XCTAssertFalse(isolated.accepts("169.254.0.1"))
    }

    func testOnlyFixedReadRequests() {
        XCTAssertEqual(Array(HeadUnitRead.vin.request), [0,0,0,5,0,1,0xf4,0x63,0x22,0xf1,0x90])
        XCTAssertEqual(Array(HeadUnitRead.faults.request), [0,0,0,5,0,1,0xf4,0x63,0x19,2,12])
    }

    func testEveryVINFrameSplit() throws {
        let response = frame([0x62, 0xf1, 0x90] + Array(vin.utf8))
        for i in 0..<response.count {
            var parser = FrameReader()
            XCTAssertNil(try parser.receive(response.prefix(i), for: .vin))
            XCTAssertEqual(try parser.receive(response.dropFirst(i), for: .vin), .vin(vin))
        }
    }

    func testAcknowledgementPendingAndWrongModule() throws {
        var parser = FrameReader()
        let ack = Data([0,0,0,2,0,2,0x63,0xf4])
        let pending = frame([0x7f,0x22,0x78])
        let wrong = frame([0x62,0xf1,0x90] + Array(vin.utf8), source: 1)
        let valid = frame([0x62,0xf1,0x90] + Array(vin.utf8))
        XCTAssertEqual(try parser.receive(ack + pending + wrong + valid, for: .vin), .vin(vin))
    }

    func testMalformedAndRefused() throws {
        var parser = FrameReader()
        XCTAssertThrowsError(try parser.receive(frame([0x7f,0x22,0x31]), for: .vin))
        XCTAssertThrowsError(try parser.receive(frame([0x62,0xf1,0x90,0]), for: .vin))
        XCTAssertThrowsError(try parser.receive(frame([0x59,2,0xff,0]), for: .faults))
        XCTAssertThrowsError(try parser.receive(frame([0x59,2,0]), for: .faults))
        XCTAssertThrowsError(try parser.receive(Data([255,255,255,255,0,1]), for: .faults))
    }

    func testFaultsAndEmpty() throws {
        var parser = FrameReader()
        let rows: [UInt8] = [0xb7,0xf8,0xe5,8, 0x01,0x02,0x03,4, 0xb7,0xf8,0xe5,8]
        XCTAssertEqual(try parser.receive(frame([0x59,2,255] + rows), for: .faults), .faults(["010203", "B7F8E5"]))
        XCTAssertEqual(try parser.receive(frame([0x59,2,255]), for: .faults), .faults([]))
    }

    func testExportRoundTripAndPrivacy() throws {
        let sample = Report(vin: vin, dtcs: ["AABBCC"], taken: "2026-01-10T10:00:00Z")
        XCTAssertFalse(sample.maskedVIN.contains(vin))
        XCTAssertTrue(sample.maskedVIN.hasSuffix("8901234"))
        let data = try sample.exported()
        XCTAssertEqual(try Report.load(data), sample)
        if let path = ProcessInfo.processInfo.environment["POCKET_FIXTURE"] {
            try data.write(to: URL(fileURLWithPath: path))
        }
    }

    func testCompareAndImportManifest() throws {
        let original = Data(#"{"tool":"bimmhacks coding backup","schema":3,"vin":"WBA12345678901234","dtcs":["aa00bb","010203"],"coding":{}}"#.utf8)
        let previous = try Report.load(original)
        let current = Report(vin: vin, dtcs: ["010203", "ABCDEF"], taken: nil)
        let result = try current.compared(to: previous)
        XCTAssertEqual(result.new, ["ABCDEF"])
        XCTAssertEqual(result.absent, ["AA00BB"])
        XCTAssertEqual(result.repeated, ["010203"])
    }

    func testRejectsOtherCarsModulesAndMissingData() throws {
        let current = Report(vin: vin, dtcs: [], taken: nil)
        let missing = Report(vin: vin, dtcs: nil, taken: nil)
        XCTAssertThrowsError(try current.compared(to: Report(vin: "WBA12345678901235", dtcs: [], taken: nil)))
        XCTAssertThrowsError(try current.compared(to: missing))
        XCTAssertNil(try Report.load(missing.exported()).dtcs)
        XCTAssertEqual(try Report.load(current.exported()).dtcs, [])
        XCTAssertThrowsError(try Report.load(Data(#"{"module":"DME","vin":"WBA12345678901234"}"#.utf8)))
        XCTAssertThrowsError(try Report.load(Data(#"{"module":"MGU","vin":"WBA1234567890123I"}"#.utf8)))
        XCTAssertThrowsError(try Report.load(Data(#"{"module":"MGU","vin":"WBA12345678901234","dtcs":["BAD"]}"#.utf8)))
        XCTAssertThrowsError(try Report.load(Data(count: Report.limit + 1)))
    }

    func testConflictingIdentityFields() {
        XCTAssertThrowsError(try Report.load(Data(#"{"module":"MGU","vin":"WBA12345678901234","vehicle":{"vin":"WBA12345678901235"}}"#.utf8)))
        XCTAssertThrowsError(try Report.load(Data(#"{"module":"MGU","vin":"WBA12345678901234","dtcs":[],"faults":["AFFE44"]}"#.utf8)))
    }
}
