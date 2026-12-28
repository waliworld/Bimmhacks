import Foundation
#if canImport(CryptoKit)
import CryptoKit
#endif

/// The caller runs this synchronous reader off the UI thread. It never writes to a provider.
enum ReviewFiles {
    static func report(at url: URL) throws -> Report {
        let data = try read(url)
        switch url.pathExtension.lowercased() {
        case "json": return try Report.load(data)
        case "txt": return try ReportImport.text(data)
        default: throw ReportError.format
        }
    }

    static func verify(_ urls: [URL], for backup: BackupSummary) throws -> BackupSummary.Check {
        guard urls.count == backup.files.count, urls.count <= BackupSummary.fileLimit,
              Set(urls.map(\.lastPathComponent)) == Set(backup.files) else { throw ReportError.files }
        var selected: [String: String] = [:]
        for url in urls {
            try Task.checkCancellation()
            let bytes = try read(url)
            guard !bytes.isEmpty else { throw ReportError.files }
            var digest = ""
            if backup.hashes != nil {
                #if canImport(CryptoKit)
                digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
                #else
                throw ReportError.files
                #endif
            }
            selected[url.lastPathComponent] = digest
        }
        return try backup.check(selected)
    }

    private static func read(_ url: URL) throws -> Data {
        guard url.isFileURL else { throw ReportError.format }
        try Task.checkCancellation()
        #if os(iOS) || os(macOS)
        let access = url.startAccessingSecurityScopedResource()
        defer { if access { url.stopAccessingSecurityScopedResource() } }
        #endif
        func contents(at file: URL) throws -> Data {
            let info = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])
            guard info.isRegularFile == true, info.isSymbolicLink != true else { throw ReportError.files }
            let handle = try FileHandle(forReadingFrom: file)
            defer { try? handle.close() }
            var data = Data()
            while let chunk = try handle.read(upToCount: 65536), !chunk.isEmpty {
                try Task.checkCancellation()
                guard data.count + chunk.count <= Report.limit else { throw ReportError.size }
                data.append(chunk)
            }
            return data
        }
        #if os(iOS) || os(macOS)
        var error: NSError?
        var result: Result<Data, Error>?
        NSFileCoordinator().coordinate(readingItemAt: url, options: [], error: &error) { file in
            result = Result { try contents(at: file) }
        }
        if let error { throw error }
        guard let result else { throw ReportError.files }
        return try result.get()
        #else
        return try contents(at: url)
        #endif
    }
}
