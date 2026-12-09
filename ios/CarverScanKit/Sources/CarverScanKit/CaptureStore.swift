import Foundation

public enum SendState: String, Codable, Equatable {
    case notSent
    case sent
    case failed
}

public struct CaptureItem: Equatable {
    public let url: URL
    public let capturedAt: Date
    public let expression: String
    public let sizeBytes: Int
    public let sendState: SendState

    public init(
        url: URL,
        capturedAt: Date,
        expression: String,
        sizeBytes: Int,
        sendState: SendState
    ) {
        self.url = url
        self.capturedAt = capturedAt
        self.expression = expression
        self.sizeBytes = sizeBytes
        self.sendState = sendState
    }
}

public enum CaptureStoreError: Error, LocalizedError {
    case noDocumentsDirectory

    public var errorDescription: String? {
        switch self {
        case .noDocumentsDirectory:
            return "The app's Documents directory is unavailable."
        }
    }
}

/// Saved captures under `Documents/Captures/`.
///
/// Captures are written before any network activity, protected with complete
/// file protection and excluded from backup. Nothing is deleted automatically.
public final class CaptureStore {
    public let directory: URL

    private let fileManager: FileManager
    private var states: [String: SendState] = [:]

    public init(
        directory: URL? = nil,
        fileManager: FileManager = .default
    ) throws {
        self.fileManager = fileManager
        if let directory {
            self.directory = directory
        } else {
            guard let documents = fileManager.urls(
                for: .documentDirectory, in: .userDomainMask
            ).first else {
                throw CaptureStoreError.noDocumentsDirectory
            }
            self.directory = documents.appendingPathComponent(
                "Captures", isDirectory: true
            )
        }
        try fileManager.createDirectory(
            at: self.directory, withIntermediateDirectories: true
        )
        loadStates()
    }

    public func save(_ data: Data, metadata: CaptureMetadata) throws -> CaptureItem {
        let capturedAt = Self.date(from: metadata.capturedAt) ?? Date()
        let name = Self.fileName(for: capturedAt, expression: metadata.expression ?? "")
        let url = directory.appendingPathComponent(name)
        try data.write(to: url, options: .atomic)
        applyFileAttributes(to: url)
        states[name] = .notSent
        try persistStates()
        return CaptureItem(
            url: url,
            capturedAt: capturedAt,
            expression: Self.displayExpression(from: name),
            sizeBytes: data.count,
            sendState: .notSent
        )
    }

    public func list() throws -> [CaptureItem] {
        let keys: [URLResourceKey] = [.contentModificationDateKey, .fileSizeKey]
        let urls = try fileManager.contentsOfDirectory(
            at: directory,
            includingPropertiesForKeys: keys,
            options: [.skipsHiddenFiles]
        )
        var items: [CaptureItem] = []
        for url in urls where url.pathExtension == "cscn" {
            let values = try? url.resourceValues(forKeys: Set(keys))
            items.append(
                CaptureItem(
                    url: url,
                    capturedAt: Self.date(fromFileName: url.lastPathComponent)
                        ?? values?.contentModificationDate
                        ?? .distantPast,
                    expression: Self.displayExpression(from: url.lastPathComponent),
                    sizeBytes: values?.fileSize ?? 0,
                    sendState: states[url.lastPathComponent] ?? .notSent
                )
            )
        }
        return items.sorted { $0.capturedAt > $1.capturedAt }
    }

    public func delete(_ item: CaptureItem) throws {
        if fileManager.fileExists(atPath: item.url.path) {
            try fileManager.removeItem(at: item.url)
        }
        states.removeValue(forKey: item.url.lastPathComponent)
        try persistStates()
    }

    @discardableResult
    public func mark(_ item: CaptureItem, as state: SendState) throws -> CaptureItem {
        states[item.url.lastPathComponent] = state
        try persistStates()
        return CaptureItem(
            url: item.url,
            capturedAt: item.capturedAt,
            expression: item.expression,
            sizeBytes: item.sizeBytes,
            sendState: state
        )
    }

    // MARK: - Names

    public static func sanitise(_ expression: String) -> String {
        var output = ""
        var lastWasHyphen = false
        for scalar in expression.lowercased().unicodeScalars {
            let isLetter = scalar.value >= 97 && scalar.value <= 122
            let isDigit = scalar.value >= 48 && scalar.value <= 57
            if isLetter || isDigit {
                output.unicodeScalars.append(scalar)
                lastWasHyphen = false
            } else if !lastWasHyphen {
                output.append("-")
                lastWasHyphen = true
            }
        }
        let trimmed = output.trimmingCharacters(
            in: CharacterSet(charactersIn: "-")
        )
        return trimmed.isEmpty ? "capture" : trimmed
    }

    public static func fileName(for date: Date, expression: String) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        return "\(formatter.string(from: date))-\(sanitise(expression)).cscn"
    }

    public static func displayExpression(from fileName: String) -> String {
        let stem = (fileName as NSString).deletingPathExtension
        let parts = stem.split(separator: "-", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2, !parts[1].isEmpty else { return "capture" }
        return String(parts[1])
    }

    private static func date(from text: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: text)
    }

    private static func date(fromFileName fileName: String) -> Date? {
        let stem = (fileName as NSString).deletingPathExtension
        guard let datePart = stem.split(separator: "-", maxSplits: 1).first else {
            return nil
        }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        return formatter.date(from: String(datePart))
    }

    // MARK: - Send state sidecar

    private var stateURL: URL {
        directory.appendingPathComponent("send-state.json")
    }

    private func loadStates() {
        guard let data = try? Data(contentsOf: stateURL),
              let object = try? JSONSerialization.jsonObject(with: data),
              let raw = object as? [String: String] else {
            return
        }
        states = raw.compactMapValues(SendState.init(rawValue:))
    }

    private func persistStates() throws {
        let raw = states.mapValues { $0.rawValue }
        let data = try JSONSerialization.data(withJSONObject: raw, options: [.sortedKeys])
        try data.write(to: stateURL, options: .atomic)
        applyFileAttributes(to: stateURL)
    }

    private func applyFileAttributes(to url: URL) {
        #if os(iOS)
        try? fileManager.setAttributes(
            [.protectionKey: FileProtectionType.complete],
            ofItemAtPath: url.path
        )
        #endif
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var mutable = url
        try? mutable.setResourceValues(values)
    }
}
