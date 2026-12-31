import Foundation
import Network
import Darwin

extension WiFiLink {
    static func current(_ path: NWPath) -> WiFiLink? {
        let interfaces = path.availableInterfaces.filter { $0.type == .wifi }.map(\.name)
        let routers = path.gateways.compactMap { endpoint -> String? in
            guard case let .hostPort(.ipv4(address), _) = endpoint else { return nil }
            return address.rawValue.map { String($0) }.joined(separator: ".")
        }
        var first: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&first) == 0 else { return nil }
        defer { freeifaddrs(first) }
        var cursor = first
        while let entry = cursor?.pointee {
            cursor = entry.ifa_next
            let name = String(cString: entry.ifa_name)
            guard interfaces.contains(name), entry.ifa_flags & UInt32(IFF_UP) != 0,
                  let address = ipv4(entry.ifa_addr), let mask = ipv4(entry.ifa_netmask) else { continue }
            let network = WiFiLink(name: name, address: address, mask: mask, router: nil)
            return WiFiLink(name: name, address: address, mask: mask,
                            router: routers.first(where: network.accepts))
        }
        return nil
    }

    private static func ipv4(_ socket: UnsafeMutablePointer<sockaddr>?) -> String? {
        guard let socket, socket.pointee.sa_family == AF_INET else { return nil }
        var result = [CChar](repeating: 0, count: Int(NI_MAXHOST))
        guard getnameinfo(socket, socklen_t(socket.pointee.sa_len), &result,
                          socklen_t(result.count), nil, 0, NI_NUMERICHOST) == 0 else { return nil }
        return String(cString: result)
    }
}

/// All callbacks run on the main queue. One connection, two fixed reads and no background retry.
final class Adapter {
    private let connection: NWConnection
    private var step: HeadUnitRead = .vin
    private var frames = FrameReader()
    private var vin: String?
    private var deadline: DispatchWorkItem?
    private var startedReading = false
    private var finished = false
    var status: ((String) -> Void)?
    var completion: ((Report?, String?) -> Void)?

    init?(target: String, network: WiFiLink) {
        guard network.accepts(target), let address = IPv4Address(target) else { return nil }
        let parameters = NWParameters.tcp
        parameters.requiredInterfaceType = .wifi
        parameters.preferNoProxies = true
        connection = NWConnection(host: .ipv4(address), port: 6801, using: parameters)
    }

    func start() {
        status?("Connecting over Wi-Fi…")
        setDeadline(seconds: 18)
        connection.stateUpdateHandler = { [weak self] state in
            guard let self, !self.finished else { return }
            switch state {
            case .ready:
                guard !self.startedReading else { return }
                self.startedReading = true
                self.sendRead()
            case .waiting:
                if self.connection.currentPath?.unsatisfiedReason == .localNetworkDenied {
                    self.finish("Allow Local Network for Pocket in iPhone Settings, then try again.")
                } else {
                    self.status?("Waiting for the adapter…")
                }
            case .failed:
                self.finish(ReadFailure.connection.localizedDescription)
            default: break
            }
        }
        connection.start(queue: .main)
    }

    private func setDeadline(seconds: Int) {
        deadline?.cancel()
        let timeout = DispatchWorkItem { [weak self] in
            self?.finish(ReadFailure.timeout.localizedDescription)
        }
        deadline = timeout
        DispatchQueue.main.asyncAfter(deadline: .now() + .seconds(seconds), execute: timeout)
    }

    private func sendRead() {
        setDeadline(seconds: 6)
        status?(step == .vin ? "Reading the head-unit VIN…" : "VIN received. Reading stored faults…")
        connection.send(content: step.request, completion: .contentProcessed { [weak self] error in
            guard let self, !self.finished else { return }
            if error != nil { self.finish(ReadFailure.connection.localizedDescription) }
            else { self.receive() }
        })
    }

    private func receive() {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 8192) { [weak self] bytes, _, ended, error in
            guard let self, !self.finished else { return }
            do {
                if let bytes, let reply = try self.frames.receive(bytes, for: self.step) {
                    switch reply {
                    case .vin(let value):
                        self.vin = value
                        self.step = .faults
                        if ended || error != nil { self.finish(ReadFailure.connection.localizedDescription) }
                        else { self.sendRead() }
                    case .faults(let codes):
                        self.finish(nil, codes: codes)
                    }
                } else if ended || error != nil {
                    self.finish(ReadFailure.connection.localizedDescription)
                } else {
                    self.receive()
                }
            } catch {
                self.finish(error.localizedDescription, partial: (error as? ReadFailure) == .partial)
            }
        }
    }

    private func finish(_ problem: String?, codes: [String]? = nil, partial: Bool = false) {
        guard !finished else { return }
        let report = vin.map {
            Report(vin: $0, dtcs: codes, taken: ISO8601DateFormatter().string(from: Date()),
                   coverage: partial ? .partial : codes == nil ? .unavailable : .complete)
        }
        let done = completion
        cancel()
        done?(report, problem)
    }

    func cancel() {
        finished = true
        deadline?.cancel()
        connection.stateUpdateHandler = nil
        connection.cancel()
        completion = nil
        status = nil
    }
}
