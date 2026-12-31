import SwiftUI
import UIKit
import UniformTypeIdentifiers

@main
struct PocketApp: App {
    var body: some Scene { WindowGroup { PocketView() } }
}

private struct ExportFile: FileDocument {
    static var readableContentTypes: [UTType] { [.json] }
    let data: Data
    init(_ report: Report) throws { data = try report.exported() }
    init(configuration: ReadConfiguration) throws {
        guard let bytes = configuration.file.regularFileContents else { throw ReportError.format }
        data = bytes
    }
    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}

private struct PocketView: View {
    @Environment(\.scenePhase) private var phase
    @StateObject private var model = PocketModel()
    @State private var help = false
    @State private var importing = false
    @State private var selection: PocketModel.Selection = .reference
    @State private var exporting = false
    @State private var saveMessage: String?
    @State private var example = false
    @State private var reportScreen = UUID()
    @State private var confirmExport = false
    @State private var document: ExportFile?
    @FocusState private var editing: Bool

    var body: some View {
        TabView(selection: $model.page) {
            home.tabItem { Label("Home", systemImage: "house.fill") }.tag(PocketModel.Page.home)
            vehicle.tabItem { Label("Vehicle", systemImage: "car.fill") }.tag(PocketModel.Page.vehicle)
            reports.id(reportScreen)
                .tabItem { Label("Reports", systemImage: "doc.text.fill") }.tag(PocketModel.Page.reports)
            backups.tabItem { Label("Backups", systemImage: "archivebox.fill") }.tag(PocketModel.Page.backups)
        }
        .onChange(of: model.page) { _ in editing = false }
        .sheet(isPresented: $help) { SetupHelp() }
        .sheet(isPresented: $example) { ExampleReview() }
        .fileImporter(isPresented: $importing,
                      allowedContentTypes: importTypes,
                      allowsMultipleSelection: selection == .ncd) { result in
            switch result {
            case .success(let urls): model.importFiles(urls, as: selection)
            case .failure(let error): model.pickerFailed(selection, error: error)
            }
        }
        .confirmationDialog("This JSON report includes the full VIN and recorded fault codes.",
                            isPresented: $confirmExport, titleVisibility: .visible) {
            Button("Save to Files") {
                guard let report = model.report else { return }
                do {
                    saveMessage = nil
                    document = try ExportFile(report)
                    exporting = true
                } catch { saveMessage = "Could not prepare this report." }
            }
        }
        .fileExporter(isPresented: $exporting, document: document,
                      contentType: .json, defaultFilename: "Pocket-MGU-report") { result in
            document = nil
            switch result {
            case .failure: saveMessage = "The report was not saved."
            case .success: saveMessage = "Report saved to Files."
            }
        }
        .onOpenURL { url in
            guard url.isFileURL else { return }
            editing = false
            help = false
            example = false
            reportScreen = UUID()
            model.openDocument(url)
        }
        .onChange(of: phase) { phase in
            if phase == .background { model.stop() }
            if phase == .active { model.refresh() }
        }
    }

    private var importTypes: [UTType] {
        switch selection {
        case .ncd: return [.data]
        case .manifest: return [.json]
        case .reference, .second: return [.json, .plainText]
        }
    }

    private var home: some View {
        NavigationStack {
            Columns {
                Button { model.page = .vehicle } label: {
                    VStack(alignment: .leading, spacing: 14) {
                        HStack(spacing: 8) {
                            Image(systemName: "car.fill")
                            Text("MHD RED  /  ENET").font(.caption.bold()).tracking(1)
                            Spacer()
                            Image(systemName: model.link == nil ? "wifi.slash" : "wifi")
                        }.foregroundStyle(Color(red: 0.66, green: 0.93, blue: 1))
                        Text("Vehicle diagnostics").font(.title2.bold())
                        Text(model.progress ?? (model.link == nil
                             ? "Connect over Wi-Fi to read the VIN and head-unit faults."
                             : "Confirm the adapter network and read the VIN and head-unit faults."))
                            .font(.subheadline).foregroundStyle(.white.opacity(0.9))
                        Label(model.report == nil ? "Open vehicle" : "View last read", systemImage: "arrow.right.circle.fill")
                            .font(.subheadline.bold()).padding(.top, 2)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .foregroundStyle(.white).padding(20).background(bluePanel)
                }.buttonStyle(.plain)
                if model.warning != nil && model.progress == nil {
                    Button("Review vehicle message") { model.page = .vehicle }
                }
            } detail: {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Offline tools").font(.title3.bold())
                    shortcut("Reports", "Open JSON or TXT and compare fault lists.",
                             "doc.text.magnifyingglass", .blue, .reports)
                    shortcut("Backups", "Review CAFD IDs and check existing NCD files.",
                             "archivebox.fill", .teal, .backups)
                    exampleButton
                }
            }
            .navigationTitle("Bimmhacks Pocket").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button { help = true } label: { Label("Pocket guide", systemImage: "questionmark.circle") }
                }
            }
        }
    }

    private var bluePanel: some View {
        RoundedRectangle(cornerRadius: 22)
            .fill(LinearGradient(colors: [Color(red: 0.06, green: 0.14, blue: 0.28),
                                         Color(red: 0.06, green: 0.28, blue: 0.68)],
                                 startPoint: .topLeading, endPoint: .bottomTrailing))
    }

    private func shortcut(_ title: String, _ description: String, _ icon: String, _ color: Color,
                          _ destination: PocketModel.Page) -> some View {
        Button { model.page = destination } label: {
            HStack(spacing: 14) {
                Image(systemName: icon).font(.title2).foregroundStyle(color)
                    .frame(width: 44, height: 44)
                    .background(color.opacity(0.12), in: RoundedRectangle(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 5) {
                    Text(title).font(.headline)
                    Text(description).font(.subheadline).foregroundStyle(.secondary)
                }.fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.footnote.bold()).foregroundStyle(.secondary)
            }.card()
        }.buttonStyle(.plain).accessibilityIdentifier("home-" + destination.rawValue)
    }

    private var exampleButton: some View {
        Button { example = true } label: {
            Label("Try a sample comparison", systemImage: "play.circle.fill")
                .font(.subheadline.bold()).frame(maxWidth: .infinity, minHeight: 44)
        }
    }

    private var vehicle: some View {
        NavigationStack {
            Columns {
                header
                connection
            } detail: {
                if let report = model.report {
                    results(report)
                    Button("Compare with a saved report") {
                        model.selectSecond(false)
                        model.page = .reports
                    }
                } else {
                    Text("Live reads require a local ENET connection. You can use Reports and Backups offline.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Vehicle").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") { editing = false }
                }
            }
        }
    }

    private var reports: some View {
        NavigationStack {
            Columns {
                files
                if model.previous == nil { exampleButton }
            } detail: {
                if model.previous != nil {
                    compare
                } else if let report = model.report {
                    results(report)
                }
                sessionTools
            }
            .navigationTitle("Reports").navigationBarTitleDisplayMode(.inline)
        }
    }

    private var backups: some View {
        NavigationStack {
            Columns {
                VStack(alignment: .leading, spacing: 12) {
                    Label("Review a backup", systemImage: "archivebox").font(.headline)
                    if let manifest = model.manifest {
                        Text(manifest.maskedVIN).font(.title3.monospaced().bold()).privacySensitive()
                        if let time = manifest.captureTime { Text(time).font(.footnote).foregroundStyle(.secondary) }
                    } else {
                        Text("Tap the backup ZIP in Files to extract it. Open the JSON manifest here, then choose the listed NCD files together.")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                    if let message = model.backupError { note(message) }
                    Button { pick(.manifest) } label: {
                        Label(model.manifest == nil ? "Open backup JSON" : "Replace backup", systemImage: "folder")
                            .frame(maxWidth: .infinity)
                    }.buttonStyle(.borderedProminent).controlSize(.large).disabled(busy)
                    if model.manifest?.dtcs != nil {
                        Button("Use as report reference") { model.compareManifest() }.disabled(busy)
                    }
                    Text("Review only. Pocket cannot capture or restore vehicle coding.")
                        .font(.footnote).foregroundStyle(.secondary)
                }.card()
            } detail: {
                if let data = model.manifest?.backup { backup(data) }
                sessionTools
            }
            .navigationTitle("Backups").navigationBarTitleDisplayMode(.inline)
        }
    }

    private var busy: Bool { model.loading || model.progress != nil }

    @ViewBuilder private var sessionTools: some View {
        if model.loading { ProgressView("Reading files…") }
        if let progress = model.progress {
            Button("Vehicle read in progress · \(progress)") { model.page = .vehicle }
        }
        if model.previous != nil || model.report != nil || model.manifest != nil ||
           model.loading || model.fileError != nil || model.backupError != nil {
            Button(model.loading ? "Cancel and clear session" : "Clear session", role: .destructive) {
                model.forget()
                saveMessage = nil
            }.disabled(model.progress != nil)
            Text("Clears the live read, reports and backup review from memory. Saved files stay in Files.")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "cable.connector.horizontal")
                Text("MHD RED  /  ENET").font(.caption.bold()).tracking(1.2)
                Spacer()
                Image(systemName: model.link == nil ? "wifi.slash" : "wifi")
                    .foregroundStyle(Color(red: 0.52, green: 0.98, blue: 0.91))
            }
            Text(model.link == nil ? "Join adapter Wi-Fi" : "Wi-Fi available")
                .font(.title2.bold())
            Text(model.link == nil
                 ? "Park safely, plug in the adapter and select its network in Settings → Wi-Fi."
                 : "Confirm you joined the red adapter’s network. The VIN read checks vehicle access.")
                .font(.subheadline).foregroundStyle(.white.opacity(0.92))
            Button { help = true } label: {
                Label("Connection guide", systemImage: "arrow.up.right.circle")
                    .font(.subheadline.bold()).frame(minHeight: 36)
            }.buttonStyle(.plain)
        }
        .foregroundStyle(.white)
        .padding(20)
        .background(bluePanel)
    }

    private var connection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Head unit", systemImage: "car.fill").font(.headline)
            if let link = model.link {
                LabeledContent("Device address", value: link.address)
                    .font(.subheadline).foregroundStyle(.secondary)
                Text("ENET gateway").font(.subheadline.bold())
                TextField("Local IPv4 address", text: $model.target)
                    .keyboardType(.numbersAndPunctuation).autocorrectionDisabled()
                    .textInputAutocapitalization(.never).font(.body.monospacedDigit())
                    .textFieldStyle(.roundedBorder).focused($editing)
                    .disabled(model.progress != nil)
                if !model.target.isEmpty && !link.accepts(model.target) {
                    note("Use a private address on the same Wi-Fi subnet as this device.")
                } else if model.target == link.suggested && !model.target.isEmpty {
                    Text("Suggested from the Wi-Fi router. Change it if your ENET gateway uses a different address.")
                        .font(.footnote).foregroundStyle(.secondary)
                } else {
                    Text("Use the gateway address from your adapter setup.").font(.footnote).foregroundStyle(.secondary)
                }
            }
            if let warning = model.warning { note(warning) }
            if let progress = model.progress {
                HStack { ProgressView(); Text(progress).font(.subheadline) }
                Button("Stop reading") { model.stop() }.buttonStyle(.bordered)
            } else if model.link == nil {
                if model.checkedWiFi {
                    note("No Wi-Fi address found. Join the adapter network in Settings → Wi-Fi. Stay connected if iOS says there is no internet.")
                }
                Button { model.checkWiFi() } label: {
                    Label("Check Wi-Fi", systemImage: "arrow.clockwise").frame(maxWidth: .infinity)
                }.buttonStyle(.bordered).controlSize(.large)
            } else {
                Button {
                    editing = false
                    saveMessage = nil
                    model.read()
                } label: {
                    Label("Read VIN and faults", systemImage: "waveform.path.ecg")
                        .font(.headline).frame(maxWidth: .infinity)
                }.buttonStyle(.borderedProminent).controlSize(.large).disabled(!model.canRead)
            }
        }.card()
    }

    private func results(_ report: Report) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Last read", systemImage: "clock").font(.headline)
            summary(report)
            Button { confirmExport = true } label: {
                Label("Save report", systemImage: "square.and.arrow.down").frame(maxWidth: .infinity)
            }.buttonStyle(.bordered).controlSize(.large)
            if let saveMessage { Text(saveMessage).font(.footnote) }
        }.card()
    }

    private func pick(_ type: PocketModel.Selection) {
        editing = false
        selection = type
        importing = true
    }

    private var files: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Reference report", systemImage: "doc.text").font(.headline)
            if let reference = model.previous {
                summary(reference)
                if reference.backup != nil {
                    Button("Review backup contents") { model.reviewBackup() }.disabled(busy)
                }
            } else {
                Text("Open a saved MGU report, then choose another file for the same VIN or compare it with your last read.")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
            if let message = model.fileError { note(message) }
            Button { pick(.reference) } label: {
                Label(model.previous == nil ? "Open JSON or TXT" : "Replace reference", systemImage: "doc.badge.plus")
                    .frame(maxWidth: .infinity)
            }.buttonStyle(.borderedProminent).controlSize(.large).disabled(busy)
        }.card()
    }

    private func backup(_ manifest: BackupSummary) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Backup contents", systemImage: "archivebox").font(.headline)
            if !manifest.cafds.isEmpty { group("CAFD IDs", manifest.cafds) }
            if !manifest.captured { note("The manifest does not confirm a coding capture.") }
            if manifest.files.isEmpty {
                Text("No NCD files listed.").font(.subheadline)
            } else {
                DisclosureGroup("NCD files (\(manifest.files.count))") {
                    ForEach(manifest.files, id: \.self) { name in
                        Text(name).font(.footnote.monospaced()).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                Text("Select all listed NCD files together in Files. This check cannot establish whether the backup can be restored.")
                    .font(.footnote).foregroundStyle(.secondary)
                Button { pick(.ncd) } label: {
                    Label("Check NCD files", systemImage: "doc.text.magnifyingglass").frame(maxWidth: .infinity)
                }.buttonStyle(.bordered)
                if let check = model.fileCheck {
                    if check == .hashesMatch {
                        Label("Names and SHA-256 checksums match the manifest.", systemImage: "checkmark.circle")
                    } else {
                        note("Names match and files are nonempty. This manifest has no checksums to verify contents.")
                    }
                }
            }
        }.card().disabled(model.loading || model.progress != nil)
    }

    private var compare: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Compare fault lists", systemImage: "arrow.left.arrow.right").font(.headline)
            if model.report != nil {
                Picker("Compare reference with", selection: Binding(
                    get: { model.useSecond }, set: { model.selectSecond($0) }
                )) {
                    Text("Last read").tag(false)
                    Text("Second file").tag(true)
                }.pickerStyle(.segmented)
            }
            if let current = model.comparedReport { summary(current) }
            Button { pick(.second) } label: {
                Label(model.second == nil ? "Open second file" : "Replace second file", systemImage: "doc.on.doc")
                    .frame(maxWidth: .infinity)
            }.buttonStyle(.bordered)
            if let reason = model.comparisonError { note(reason) }
            if let diff = model.comparison {
                Divider()
                group("Only in comparison", diff.new)
                group("Only in reference", diff.absent)
                group("In both", diff.repeated)
                Text("An absent code alone cannot confirm a repair. Compare reports with matching scan coverage.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }.card().disabled(model.loading || model.progress != nil)
    }

    @ViewBuilder private func summary(_ report: Report) -> some View {
        Text(report.maskedVIN).font(.title3.monospaced().bold()).privacySensitive()
        if let time = report.captureTime {
            Text(time).font(.footnote).foregroundStyle(.secondary)
        }
        if let codes = report.dtcs {
            group("Stored faults", codes)
            if report.coverage == .unspecified {
                Text("This file does not specify scan coverage.").font(.footnote).foregroundStyle(.secondary)
            }
        } else {
            note(report.coverage == .partial ? "Partial read. Fault count unknown. Repeat the read."
                                              : "Fault data unavailable. The fault count is unknown.")
        }
    }

    private func group(_ title: String, _ codes: [String]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            LabeledContent(title, value: String(codes.count)).font(.subheadline.bold())
            if !codes.isEmpty {
                Text(codes.prefix(12).joined(separator: "  ")).font(.body.monospaced())
                    .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                if codes.count > 12 {
                    NavigationLink("Browse all \(codes.count)") { CodeList(title: title, codes: codes) }
                }
            }
        }
    }

    private func note(_ message: String) -> some View {
        Label(message, systemImage: "exclamationmark.triangle")
            .font(.footnote).padding(10).background(.orange.opacity(0.13), in: RoundedRectangle(cornerRadius: 10))
    }
}

private struct CodeList: View {
    let title: String
    let codes: [String]
    @State private var filter = ""

    var body: some View {
        let shown = filter.isEmpty ? codes : codes.filter { $0.localizedCaseInsensitiveContains(filter) }
        List(shown.indices, id: \.self) { index in
            Text(shown[index]).font(.body.monospaced()).textSelection(.enabled)
        }.searchable(text: $filter).navigationTitle(title)
    }
}

private extension View {
    func card() -> some View {
        self.padding(18).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 18))
    }
}

private struct SetupHelp: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        NavigationStack {
            List {
                Section("MHD Red ENET") {
                    Text("1. Park safely. Connect the adapter to OBD and switch on the ignition. Close any other diagnostic app.")
                    Text("2. In Settings → Wi-Fi join your adapter’s private network. Stay connected if iOS says there is no internet.")
                    Text("3. Return to Pocket. Confirm the ENET gateway address and tap Read VIN and faults. Allow Local Network access when prompted.")
                }
                Section("If the read fails") {
                    Text("The Router entry under Wi-Fi → ⓘ is a suggestion. Some adapters bridge the vehicle using another address. Confirm the gateway with your adapter documentation.")
                    Text("Pocket only supports a reachable ENET gateway on the local Wi-Fi subnet. It does not search the network.")
                    Button("Open Pocket settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                }
                Section("Offline review") {
                    Text("Under Reports, open a JSON or TXT report as the reference, then choose a second report for the same VIN. No adapter is needed.")
                    Text("For a desktop backup, tap its ZIP in Files to extract it. Under Backups, open the JSON manifest and select all listed NCD files together.")
                }
                Section("What gets saved") {
                    Text("Reports include the full VIN and available head-unit fault codes. They contain no coding data. Choose local storage in Files to keep a copy on this device.")
                }
            }
            .navigationTitle("Pocket guide").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
        }
    }
}

/// Keep both sections reachable on a small phone and use the extra width in a full iPad window.
private struct Columns<Main: View, Detail: View>: View {
    @Environment(\.dynamicTypeSize) private var typeSize
    private let main: Main
    private let detail: Detail

    init(@ViewBuilder main: () -> Main, @ViewBuilder detail: () -> Detail) {
        self.main = main()
        self.detail = detail()
    }

    var body: some View {
        GeometryReader { bounds in
            let wide = bounds.size.width >= 820 && !typeSize.isAccessibilitySize
            let layout = wide ? AnyLayout(HStackLayout(alignment: .top, spacing: 18))
                              : AnyLayout(VStackLayout(spacing: 18))
            ScrollView {
                layout {
                    VStack(alignment: .leading, spacing: 16) { main }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    VStack(alignment: .leading, spacing: 16) { detail }
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(16).frame(maxWidth: wide ? 1160 : 620)
                .frame(maxWidth: .infinity)
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Color(uiColor: .systemGroupedBackground))
    }
}

/// This sample uses the real comparison logic without access to any user session.
private struct ExampleReview: View {
    @Environment(\.dismiss) private var dismiss
    @State private var partial = false

    var body: some View {
        let first = Report(vin: "WBA12345678901234", dtcs: ["112233", "AABBCC"], taken: nil, coverage: .complete)
        let next = Report(vin: first.vin, dtcs: ["112233", "DDEEFF"], taken: nil,
                          coverage: partial ? .partial : .complete)
        NavigationStack {
            List {
                Section {
                    Picker("Second scan", selection: $partial) {
                        Text("Complete").tag(false)
                        Text("Partial").tag(true)
                    }.pickerStyle(.segmented)
                } header: {
                    Text("Second scan")
                } footer: {
                    Text("These fictional reports stay separate from your files and vehicle. Switch scans to see how incomplete data affects the comparison.")
                }
                Section("Sample reports") {
                    row("First scan", first.dtcs)
                    row("Second scan", next.dtcs)
                }
                Section("Comparison") {
                    if let diff = try? next.compared(to: first) {
                        row("Only in second", diff.new).accessibilityIdentifier("sample-result")
                        row("Only in first", diff.absent)
                        row("In both", diff.repeated)
                    } else {
                        Label(ReportError.partial.rawValue, systemImage: "exclamationmark.triangle")
                            .accessibilityIdentifier("sample-incomplete")
                    }
                }
            }
            .navigationTitle("Sample comparison").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
        }
    }

    private func row(_ title: String, _ codes: [String]?) -> some View {
        LabeledContent(title) {
            Text(codes?.joined(separator: "  ") ?? "Unknown").font(.subheadline.monospaced())
        }
    }
}
