import Foundation

/// Only an IPv4 host on the current local Wi-Fi subnet. No DNS or network discovery.
struct WiFiLink: Equatable {
    let name: String
    let address: String
    let mask: String
    let router: String?

    static func number(_ text: String) -> UInt32? {
        let parts = text.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        var value: UInt32 = 0
        for part in parts {
            guard let byte = UInt8(part), String(byte) == part else { return nil }
            value = (value << 8) | UInt32(byte)
        }
        return value
    }

    func accepts(_ target: String) -> Bool {
        guard let ip = Self.number(target), let local = Self.number(address),
              let bits = Self.number(mask), bits != 0, ip != local,
              ip & bits == local & bits else { return false }
        let host = ip & ~bits
        guard host != 0, host != ~bits else { return false }
        return ip >> 24 == 10 || ip >> 20 == 0xac1 || ip >> 16 == 0xc0a8 ||
            (0xa9fe0100...0xa9fefeff).contains(ip)
    }

    var suggested: String {
        guard let router, accepts(router) else { return "" }
        return router
    }
}
