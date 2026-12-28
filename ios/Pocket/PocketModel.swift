import SwiftUI
import Network

@MainActor
final class PocketModel: ObservableObject {
    @Published private(set) var link: WiFiLink?
    @Published var target = ""
    @Published private(set) var progress: String?
    @Published private(set) var warning: String?
    @Published private(set) var report: Report?
    @Published private(set) var previous: Report?
    @Published private(set) var comparison: Report.Comparison?
    @Published var fileError: String?
    private let monitor = NWPathMonitor(requiredInterfaceType: .wifi)
    private var active: Adapter?

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            DispatchQueue.main.async { self?.update(link: .current(path)) }
        }
        monitor.start(queue: .main)
    }

    func refresh() { update(link: .current(monitor.currentPath)) }

    private func update(link current: WiFiLink?) {
        guard current != link else { return }
        stop()
        link = current
        target = current?.suggested ?? ""
        warning = nil
    }

    var canRead: Bool { link?.accepts(target) == true && progress == nil }

    func read() {
        let chosenLink = link
        refresh()
        guard link == chosenLink else {
            warning = "The Wi-Fi network changed. Confirm the new address before reading."
            return
        }
        guard canRead, let link, let adapter = Adapter(target: target, network: link) else { return }
        report = nil
        comparison = nil
        warning = nil
        fileError = nil
        active = adapter
        adapter.status = { [weak self] message in self?.progress = message }
        adapter.completion = { [weak self] report, warning in
            guard let self else { return }
            self.active = nil
            self.progress = nil
            self.report = report
            self.warning = warning
            self.compare()
        }
        adapter.start()
    }

    func stop() {
        guard let active else { return }
        active.cancel()
        self.active = nil
        progress = nil
        warning = "Read stopped. Start again when the adapter is ready."
    }

    func importFile(_ url: URL) {
        previous = nil
        comparison = nil
        fileError = nil
        do {
            let access = url.startAccessingSecurityScopedResource()
            defer { if access { url.stopAccessingSecurityScopedResource() } }
            let handle = try FileHandle(forReadingFrom: url)
            defer { try? handle.close() }
            let data = try handle.read(upToCount: Report.limit + 1) ?? Data()
            previous = try Report.load(data)
            compare()
        } catch {
            fileError = (error as? ReportError)?.localizedDescription ?? "Could not open that file in Files."
        }
    }

    private func compare() {
        comparison = nil
        guard let report, let previous else { return }
        do { comparison = try report.compared(to: previous) }
        catch { fileError = error.localizedDescription }
    }

    func forget() {
        previous = nil
        report = nil
        warning = nil
        comparison = nil
        fileError = nil
    }
}
