import Foundation

enum ReadFailure: String, LocalizedError {
    case malformed = "Unexpected ENET response. Check the adapter and vehicle compatibility."
    case refused = "The head unit declined this read."
    case badVIN = "The head unit returned an invalid VIN."
    case timeout = "No response. Check the adapter address, ignition and Local Network permission."
    case connection = "Connection ended. Verify the ENET address and close other diagnostic apps."
    case partial = "Partial scan. The head unit did not cover both pending and confirmed faults. The fault count is unknown."
    case inconsistent = "The head unit returned inconsistent fault status data. Repeat the read before comparing."
    var errorDescription: String? { rawValue }
}

/// Closed read-only protocol. The UI can request only identification and stored fault reports.
enum HeadUnitRead: Equatable {
    case vin, faults

    var request: Data {
        let query: [UInt8] = self == .vin ? [0x22, 0xf1, 0x90] : [0x19, 0x02, 0x0c]
        return Data([0, 0, 0, 5, 0, 1, 0xf4, 0x63] + query)
    }

    enum Reply: Equatable {
        case vin(String)
        case faults([String])
    }

    func decode(_ body: ArraySlice<UInt8>) throws -> Reply? {
        // Responses must come from the head unit and be addressed to this tester.
        guard body.starts(with: [0x63, 0xf4]) else { return nil }
        let payload = Array(body.dropFirst(2))
        if payload.count == 3 && payload[0] == 0x7f {
            guard payload[1] == (self == .vin ? 0x22 : 0x19) else { return nil }
            if payload[2] == 0x78 { return nil } // Response pending, under the same deadline.
            throw ReadFailure.refused
        }
        switch self {
        case .vin:
            guard payload.count == 20, payload.starts(with: [0x62, 0xf1, 0x90]),
                  let value = String(bytes: payload.dropFirst(3), encoding: .ascii),
                  Report.validVIN(value) else { throw ReadFailure.badVIN }
            return .vin(value)
        case .faults:
            guard payload.count >= 3, payload.starts(with: [0x59, 0x02]),
                  (payload.count - 3) % 4 == 0,
                  payload.count <= 3 + 4 * 5000 else { throw ReadFailure.malformed }
            // A partial or inconsistent list cannot be used to establish an absence.
            let requested: UInt8 = 0x0c
            guard payload[2] & requested == requested else { throw ReadFailure.partial }
            var codes: Set<String> = []
            for i in stride(from: 3, to: payload.count, by: 4) {
                guard payload[i + 3] & requested != 0 else { throw ReadFailure.inconsistent }
                let code = payload[i..<(i + 3)].map { String(format: "%02X", $0) }.joined()
                codes.insert(code)
            }
            return .faults(codes.sorted())
        }
    }
}

/// TCP can split a frame or deliver an acknowledgement and a response together.
struct FrameReader {
    private var bytes: [UInt8] = []

    mutating func receive(_ data: Data, for read: HeadUnitRead) throws -> HeadUnitRead.Reply? {
        guard data.count <= 32768 - bytes.count else { throw ReadFailure.malformed }
        bytes.append(contentsOf: data)
        var offset = 0
        defer { bytes.removeFirst(offset) }
        while bytes.count - offset >= 6 {
            let size = bytes[offset..<(offset + 4)].reduce(0) { $0 * 256 + Int($1) }
            guard size <= 20005 else { throw ReadFailure.malformed }
            let end = offset + 6 + size
            guard bytes.count >= end else { return nil }
            let kind = Int(bytes[offset + 4]) * 256 + Int(bytes[offset + 5])
            let start = offset + 6
            offset = end
            if kind == 2 { continue } // Transport acknowledgement only.
            guard kind == 1 && size >= 3 else { throw ReadFailure.malformed }
            if let reply = try read.decode(bytes[start..<end]) {
                // Only one read is outstanding. Ignore unsolicited trailing data.
                offset = bytes.count
                return reply
            }
        }
        return nil
    }
}
