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
    @State private var exporting = false
    @State private var confirmExport = false
    @State private var document: ExportFile?
    @FocusState private var editing: Bool

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    header
                    connection
                    if let report = model.report {
                        results(report)
                    }
                    files
                    Text("Pocket reads identification and stored faults only. Reports stay in this session until you save them to Files.")
                        .font(.footnote).foregroundStyle(.secondary).padding(.horizontal, 4)
                }
                .padding(16)
                .frame(maxWidth: 620)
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
            .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
                switch result {
                case .success(let url): model.importFile(url)
                case .failure: model.fileError = "The file could not be opened."
                }
            }
            .confirmationDialog("This JSON report includes the full VIN and recorded fault codes.",
                                isPresented: $confirmExport, titleVisibility: .visible) {
                Button("Save to Files") {
                    guard let report = model.report else { return }
                    do {
                        document = try ExportFile(report)
                        exporting = true
                    } catch { model.fileError = "Could not prepare this report." }
                }
            }
            .fileExporter(isPresented: $exporting, document: document,
                          contentType: .json, defaultFilename: "Pocket-MGU-report") { result in
                document = nil
                if case .failure = result { model.fileError = "The report was not saved." }
            }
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
                LabeledContent("iPhone address", value: link.address)
                    .font(.subheadline).foregroundStyle(.secondary)
                Text("ENET gateway").font(.subheadline.bold())
                TextField("Local IPv4 address", text: $model.target)
                    .keyboardType(.numbersAndPunctuation).autocorrectionDisabled()
                    .textInputAutocapitalization(.never).font(.body.monospacedDigit())
                    .textFieldStyle(.roundedBorder).focused($editing)
                    .disabled(model.progress != nil)
                if !model.target.isEmpty && !link.accepts(model.target) {
                    note("Use a private address on the same Wi-Fi subnet as this iPhone.")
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
            Label("Last read", systemImage: "checkmark.circle.fill").font(.headline)
            Text(report.maskedVIN).font(.title3.monospaced().bold()).privacySensitive()
            if let timestamp = report.taken,
               let date = ISO8601DateFormatter().date(from: timestamp) {
                Text(date.formatted()).font(.footnote).foregroundStyle(.secondary)
            }
            Divider()
            codes(report)
            Button { confirmExport = true } label: {
                Label("Save report", systemImage: "square.and.arrow.down")
                    .frame(maxWidth: .infinity)
            }.buttonStyle(.bordered).controlSize(.large)
        }.card()
    }

    private var files: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Compare reports", systemImage: "doc.on.doc").font(.headline)
            if let previous = model.previous {
                LabeledContent("Imported VIN", value: previous.maskedVIN).privacySensitive()
                if let diff = model.comparison {
                    group("New", diff.new)
                    group("No longer reported", diff.absent)
                    group("Still reported", diff.repeated)
                } else { codes(previous) }
            } else {
                Text("Open a Pocket report or the JSON manifest from a Bimmhacks MGU backup. Comparison requires the same VIN.")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
            if let error = model.fileError { note(error) }
            Button { importing = true } label: {
                Label("Open JSON from Files", systemImage: "folder")
                    .frame(maxWidth: .infinity)
            }.buttonStyle(.bordered).controlSize(.large)
            if model.report != nil || model.previous != nil {
                Button("Clear session", role: .destructive) { model.forget() }
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
        }.card().disabled(model.progress != nil)
    }

    @ViewBuilder private func codes(_ report: Report) -> some View {
        if let codes = report.dtcs { group("Stored faults", codes) }
        else { note("Fault data unavailable. The fault count is unknown.") }
    }

    private func group(_ title: String, _ codes: [String]) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            LabeledContent(title, value: String(codes.count)).font(.subheadline.bold())
            if !codes.isEmpty {
                Text(codes.joined(separator: "  ")).font(.body.monospaced())
                    .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }
        }
    }

    private func note(_ message: String) -> some View {
        Label(message, systemImage: "exclamationmark.triangle")
            .font(.footnote).padding(10).background(.orange.opacity(0.13), in: RoundedRectangle(cornerRadius: 10))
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
                Section("What gets saved") {
                    Text("Reports include the full VIN and available head-unit fault codes. They contain no coding data. Use On My iPhone to keep the saved file local.")
                }
            }
            .navigationTitle("Connection guide").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
        }
    }
}
