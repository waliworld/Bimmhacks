"""Portable model checks. Run at the Pocket repo root with Python 3 and Swift 6.1+.
Copies model logic to a temporary directory and supplies deterministic stand-ins for
SwiftUI, Network, and the vehicle adapter.
No real sockets or vehicle services are involved. Not a simulator test.
"""
from pathlib import Path
import subprocess
import tempfile

stubs = r"""
import Foundation
@propertyWrapper struct Published<Value> { var wrappedValue: Value }
protocol ObservableObject {}
enum MockInterface { case wifi }
final class NWPathMonitor {
    static var path: WiFiLink?
    var pathUpdateHandler: ((WiFiLink?) -> Void)?
    init(requiredInterfaceType: MockInterface) {}
    var currentPath: WiFiLink? { Self.path }
    func start(queue: DispatchQueue) {}
}
extension WiFiLink {
    static func current(_ path: WiFiLink?) -> WiFiLink? { path }
}
#if os(Linux)
extension URL {
    func startAccessingSecurityScopedResource() -> Bool { false }
    func stopAccessingSecurityScopedResource() {}
}
#endif
final class Adapter {
    static var last: Adapter?
    static var starts = 0
    var cancelled = false
    var status: ((String) -> Void)?
    var completion: ((Report?, String?) -> Void)?
    init?(target: String, network: WiFiLink) {
        guard network.accepts(target) else { return nil }
    }
    func start() { Self.last = self; Self.starts += 1; status?("Reading") }
    func cancel() { cancelled = true; status = nil; completion = nil }
}
"""
checks = r"""
@main
struct ModelChecks {
    @MainActor
    static func main() async throws {
        var passed = 0, failed = 0
        func check(_ label: String, _ condition: Bool) {
            print(condition ? "PASS" : "FAIL", label)
            if condition { passed += 1 } else { failed += 1 }
        }
        let primary = WiFiLink(name: "en0", address: "192.168.5.9", mask: "255.255.255.0", router: "192.168.5.1")
        let other = WiFiLink(name: "en0", address: "192.168.7.9", mask: "255.255.255.0", router: "192.168.7.1")
        let model = PocketModel()
        check("Starts on Home without the adapter", model.page == .home && model.link == nil)
        model.checkWiFi()
        check("Checking with no address gives feedback", model.checkedWiFi)
        model.read()
        check("No read before a Wi-Fi link exists", Adapter.starts == 0)
        NWPathMonitor.path = primary
        model.refresh()
        check("A fresh Wi-Fi address clears offline guidance", !model.checkedWiFi && model.link == primary)
        model.read()
        model.read()
        check("Single read at a time", Adapter.starts == 1)
        NWPathMonitor.path = other
        model.refresh()
        check("Link change cancels in-flight read", Adapter.last?.cancelled == true && model.progress == nil)
        check("Link change preserves the interruption warning", model.warning != nil)
        NWPathMonitor.path = primary
        model.read()
        check("Changed target requires a fresh tap", Adapter.starts == 1 && model.warning != nil)
        model.read()
        model.stop()
        check("Manual stop preserves the interruption warning", model.warning != nil && model.progress == nil)
        model.read()
        let vin = "WBA12345678901234"
        Adapter.last?.completion?(Report(vin: vin, dtcs: ["AABBCC"], taken: nil), nil)
        let url = URL(fileURLWithPath: CommandLine.arguments[1])
        try Report(vin: vin, dtcs: [], taken: nil).exported().write(to: url)
        model.importFiles([url], as: .reference)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Import of a valid report produces a comparison", model.comparison?.new == ["AABBCC"])
        model.pickerFailed(.reference, error: CocoaError(.userCancelled))
        check("Cancelled picker preserves original results", model.previous != nil && model.comparison != nil)
        model.importFiles([url], as: .second)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Comparing two files uses the second selection", model.useSecond && model.comparison?.new == [])
        model.pickerFailed(.second, error: CocoaError(.fileReadUnknown))
        check("Failed second selection preserves only the reference", model.previous != nil && model.second == nil && model.comparison == nil)
        model.selectSecond(false)
        check("Switching to the live report recalculates the comparison", model.comparison?.new == ["AABBCC"])
        model.pickerFailed(.reference, error: CocoaError(.fileReadUnknown))
        check("File picker failure clears stale comparison", model.previous == nil && model.comparison == nil)
        try Data("broken".utf8).write(to: url)
        model.importFiles([url], as: .reference)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("File decode failure clears stale comparison", model.previous == nil && model.comparison == nil && model.fileError != nil)
        try Report(vin: vin, dtcs: [], taken: nil).exported().write(to: url)
        model.importFiles([url], as: .reference)
        model.importFiles([url.deletingLastPathComponent().appendingPathComponent("missing.json")], as: .reference)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Earlier result cannot replace newer failure", model.previous == nil && model.fileError != nil)
        model.importFiles([url], as: .reference)
        model.forget()
        try await Task.sleep(nanoseconds: 50_000_000)
        check("Clearing invalidates pending imports", model.previous == nil && !model.loading)
        check("Clear session removes displayed results", model.report == nil && model.fileError == nil)
        NWPathMonitor.path = nil
        model.refresh()
        let starts = Adapter.starts
        model.openDocument(url)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Open from Files goes to Reports offline", model.page == .reports && model.previous?.vin == vin)
        model.importFiles([url], as: .second)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        let diff = model.comparison
        model.page = .backups
        model.importFiles([url], as: .manifest)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Normal report cannot pass as a backup", model.manifest == nil && model.backupError != nil)
        check("Backup error leaves report comparison intact", model.fileError == nil && diff != nil && model.comparison == diff)
        let folder = url.deletingLastPathComponent()
        let backup = folder.appendingPathComponent("backup.json")
        let ncd = folder.appendingPathComponent("example.ncd")
        let fixture = #"{"tool":"bimmhacks coding backup","vin":"WBA12345678901234","dtcs":["112233"],"ncd_files":["example.ncd"]}"#
        try Data(fixture.utf8).write(to: backup)
        try Data("demo".utf8).write(to: ncd)
        model.importFiles([backup], as: .manifest)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Backup opens separately", model.manifest?.backup != nil && model.backupError == nil && model.comparison == diff)
        model.importFiles([ncd], as: .ncd)
        while model.loading { try await Task.sleep(nanoseconds: 1_000_000) }
        check("Backup tab checks files with no network", model.fileCheck == .namesOnly)
        model.compareManifest()
        check("Compare shortcut uses the backup as reference", model.page == .reports && model.previous == model.manifest && model.second == nil)
        model.reviewBackup()
        check("Backups shortcut preserves same file result", model.page == .backups && model.fileCheck == .namesOnly)
        model.pickerFailed(.manifest, error: CocoaError(.fileReadUnknown))
        check("Replacement failure clears stale file result", model.fileCheck == nil && model.manifest == nil)
        model.reviewBackup()
        check("Reference manifest can open directly in Backups", model.manifest != nil && model.backupError == nil)
        model.forget()
        check("Clear session clears both tabs", model.manifest == nil && model.previous == nil && model.fileCheck == nil)
        check("No vehicle reads from offline tools", Adapter.starts == starts)
        print("Model totals", passed, "passed,", failed, "failed")
        if failed > 0 { exit(1) }
    }
}
"""
model = Path("ios/Pocket/PocketModel.swift").read_text()
picker = Path("ios/Pocket/PocketApp.swift").read_text()
if 'case .failure(let error): model.pickerFailed(selection, error: error)' not in picker:
    raise RuntimeError("File picker behavior changed. Update this test to match the new handler.")
model = model.replace("import SwiftUI\nimport Network\n", "")
with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)
    file = temp / "Model.swift"
    file.write_text(stubs + model + checks)
    subprocess.run(["swiftc", "-parse-as-library", *sorted(Path("ios/Core").glob("*.swift")),
                    str(file), "-o", str(temp / "checks")], check=True)
    raise SystemExit(subprocess.run([str(temp / "checks"), str(temp / "example.json")]).returncode)
