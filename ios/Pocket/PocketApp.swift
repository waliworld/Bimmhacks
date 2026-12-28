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
    @State private var showFiles = false
    @State private var confirmExport = false
    @State private var document: ExportFile?
    @FocusState private var editing: Bool

    var body: some View {
        NavigationStack {
            ScrollViewReader { reader in
                GeometryReader { bounds in
                    ScrollView {
                        let wide = bounds.size.width >= 820
                        let layout = wide ? AnyLayout(HStackLayout(alignment: .top, spacing: 18))
                                          : AnyLayout(VStackLayout(spacing: 18))
                        layout {
                            VStack(alignment: .leading, spacing: 18) {
                                header
                                connection
                                if let report = model.report { results(report) }
                            }.frame(maxWidth: .infinity)
                            VStack(alignment: .leading, spacing: 18) {
                                files.id("files")
                                if let baseline = model.previous {
                                    if let manifest = baseline.backup { backup(manifest) }
                                    compare
                                }
                                Text("Pocket reads the head unit only. Reports stay in memory until you save them to Files.")
                                    .font(.footnote).foregroundStyle(.secondary).padding(.horizontal, 4)
                            }.frame(maxWidth: .infinity)
                        }
                        .padding(16).frame(maxWidth: wide ? 1160 : 620)
                        .frame(maxWidth: .infinity)
                    }
                    .onChange(of: showFiles) { _ in
                        if !wide { withAnimation { reader.scrollTo("files", anchor: .top) } }
                    }
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .background(Color(uiColor: .systemGroupedBackground))
            .navigationTitle("Bimmhacks Pocket")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button { help = true } label: {
                        Label("Connection help", systemImage: "questionmark.circle")
                    }
                }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") { editing = false }
                }
            }
            .sheet(isPresented: $help) { SetupHelp() }
            .fileImporter(isPresented: $importing,
                          allowedContentTypes: selection == .ncd ? [.data] : [.json, .plainText],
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
        }
        .onOpenURL { url in
            guard url.isFileURL else { return }
            editing = false
            model.importFiles([url], as: .reference)
            showFiles.toggle()
        }
        .onChange(of: phase) { phase in
            if phase == .background { model.stop() }
            if phase == .active { model.refresh() }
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
        .background(LinearGradient(colors: [Color(red: 0.06, green: 0.14, blue: 0.28),
                                             Color(red: 0.06, green: 0.28, blue: 0.68)],
                                   startPoint: .topLeading, endPoint: .bottomTrailing),
                    in: RoundedRectangle(cornerRadius: 22))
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
                Button { model.refresh() } label: {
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
            Label("Reports & backups", systemImage: "folder.fill").font(.headline)
            if let reference = model.previous {
                Text("Reference file").font(.subheadline.bold()).foregroundStyle(.secondary)
                summary(reference)
            } else {
                Text("Compare two reports offline or check the NCD files in an existing backup. Open an MGU report or the extracted backup manifest.")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
            if model.loading { ProgressView("Reading files…") }
            if let message = model.fileError { note(message) }
            Button { pick(.reference) } label: {
                Label(model.previous == nil ? "Open JSON or TXT" : "Replace reference", systemImage: "doc.badge.plus")
                    .frame(maxWidth: .infinity)
            }.buttonStyle(.bordered).controlSize(.large).disabled(model.loading || model.progress != nil)
            if model.previous != nil || model.report != nil || model.loading || model.fileError != nil {
                Button(model.loading ? "Cancel and clear session" : "Clear session", role: .destructive) {
                    model.forget()
                    saveMessage = nil
                }.disabled(model.progress != nil)
            }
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
            if model.useSecond, let second = model.second { summary(second) }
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
        if let timestamp = report.taken, let date = ISO8601DateFormatter().date(from: timestamp) {
            Text(date.formatted()).font(.footnote).foregroundStyle(.secondary)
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
                    Text("Open a JSON or TXT report as the reference, then choose a second report for the same VIN. No adapter is needed.")
                    Text("For a desktop backup, tap its ZIP in Files to extract it. Open the JSON manifest here, then select all listed NCD files together.")
                }
                Section("What gets saved") {
                    Text("Reports include the full VIN and available head-unit fault codes. They contain no coding data. Choose local storage in Files to keep a copy on this device.")
                }
            }
            .navigationTitle("Connection guide").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
        }
    }
}
