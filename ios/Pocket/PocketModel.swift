import SwiftUI
import Network

@MainActor
final class PocketModel: ObservableObject {
    enum Page: String { case home, vehicle, reports, backups }
    enum Selection { case reference, second, manifest, ncd }
    @Published var page: Page = .home
    @Published private(set) var manifest: Report?
    @Published private(set) var backupError: String?
    @Published private(set) var checkedWiFi = false
    @Published private(set) var link: WiFiLink?
    @Published var target = ""
    @Published private(set) var progress: String?
    @Published private(set) var warning: String?
    @Published private(set) var report: Report?
    @Published private(set) var previous: Report?
    @Published private(set) var second: Report?
    @Published private(set) var comparison: Report.Comparison?
    @Published private(set) var comparisonError: String?
    @Published private(set) var fileCheck: BackupSummary.Check?
    @Published private(set) var loading = false
    @Published private(set) var useSecond = false
    @Published private(set) var fileError: String?
    private let monitor = NWPathMonitor(requiredInterfaceType: .wifi)
    private var active: Adapter?
    private var fileTask: Task<Void, Never>?
    private var revision = 0

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            DispatchQueue.main.async { self?.update(link: .current(path)) }
        }
        monitor.start(queue: .main)
    }

    func refresh() { update(link: .current(monitor.currentPath)) }

    func checkWiFi() {
        refresh()
        checkedWiFi = link == nil
    }

    private func update(link current: WiFiLink?) {
        guard current != link else { return }
        let interrupted = active != nil
        stop()
        checkedWiFi = false
        link = current
        target = current?.suggested ?? ""
        if interrupted { warning = "Wi-Fi changed. The read stopped. Check the new address before starting again." }
    }

    var canRead: Bool { link?.accepts(target) == true && progress == nil && !loading }
    var comparedReport: Report? { useSecond ? second : report }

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
        comparisonError = nil
        useSecond = false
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

    private func invalidateFiles() {
        revision += 1
        fileTask?.cancel()
        fileTask = nil
        loading = false
    }

    private func reset(_ selection: Selection) {
        invalidateFiles()
        setError(nil, for: selection)
        switch selection {
        case .reference:
            previous = nil
            second = nil
            comparison = nil
            comparisonError = nil
            useSecond = false
        case .second:
            second = nil
            comparison = nil
            comparisonError = nil
            useSecond = true
        case .manifest:
            manifest = nil
            fileCheck = nil
        case .ncd: fileCheck = nil
        }
    }

    private func setError(_ message: String?, for selection: Selection) {
        switch selection {
        case .reference, .second: fileError = message
        case .manifest, .ncd: backupError = message
        }
    }

    func openDocument(_ url: URL) {
        guard url.isFileURL else { return }
        page = .reports
        importFiles([url], as: .reference)
    }

    func reviewBackup() {
        guard let previous, previous.backup != nil, !loading, progress == nil else { return }
        if manifest != previous {
            reset(.manifest)
            manifest = previous
        }
        page = .backups
    }

    func compareManifest() {
        guard let manifest, !loading, progress == nil else { return }
        if previous != manifest {
            reset(.reference)
            previous = manifest
            compare()
        }
        page = .reports
    }

    func pickerFailed(_ selection: Selection, error: Error) {
        let cause = error as NSError
        if cause.domain == NSCocoaErrorDomain && cause.code == NSUserCancelledError { return }
        reset(selection)
        setError("The selected file could not be opened. Check access in Files.", for: selection)
    }

    func importFiles(_ urls: [URL], as selection: Selection) {
        guard !urls.isEmpty else { return }
        stop()
        reset(selection)
        let token = revision
        let backup = manifest?.backup
        loading = true
        fileTask = Task { [weak self] in
            let job = Task.detached(priority: .userInitiated) { () throws -> (Report?, BackupSummary.Check?) in
                if selection == .ncd {
                    guard let backup else { throw ReportError.files }
                    return (nil, try ReviewFiles.verify(urls, for: backup))
                }
                guard urls.count == 1 else { throw ReportError.format }
                let report = try ReviewFiles.report(at: urls[0])
                if selection == .manifest && report.backup == nil { throw ReportError.manifest }
                return (report, nil)
            }
            let result = await withTaskCancellationHandler(operation: { await job.result },
                                                            onCancel: { job.cancel() })
            guard let self, token == self.revision, !Task.isCancelled else { return }
            self.loading = false
            self.fileTask = nil
            switch result {
            case .success(let value):
                switch selection {
                case .reference: self.previous = value.0
                case .second: self.second = value.0
                case .manifest: self.manifest = value.0
                case .ncd: self.fileCheck = value.1
                }
                self.compare()
            case .failure(let error):
                self.setError((error as? ReportError)?.localizedDescription ?? "Could not read the selection. Check the file in Files.", for: selection)
            }
        }
    }

    func selectSecond(_ enabled: Bool) {
        useSecond = enabled
        fileError = nil
        compare()
    }

    private func compare() {
        comparison = nil
        comparisonError = nil
        guard let current = comparedReport, let previous else { return }
        do { comparison = try current.compared(to: previous) }
        catch { comparisonError = error.localizedDescription }
    }

    func forget() {
        stop()
        reset(.reference)
        reset(.manifest)
        report = nil
        warning = nil
    }
}
