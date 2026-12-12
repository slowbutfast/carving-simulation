import Foundation
import Security

/// Non-secret settings, persisted in `UserDefaults`.
///
/// The token is deliberately absent: it belongs in the Keychain. `onChange` is
/// a plain callback so the Kit needs no `Combine` import; the app wraps this in
/// its own observable model.
public final class Settings {
    private enum Key {
        static let host = "carver.host"
        static let subject = "carver.subject"
        static let expression = "carver.expression"
        static let consent = "carver.consent"
        static let depthMirrored = "carver.depthMirrored"
        static let autoSend = "carver.autoSend"
    }

    private let defaults: UserDefaults
    public var onChange: (() -> Void)?

    public var host: String {
        didSet { defaults.set(host, forKey: Key.host); notify() }
    }

    public var subject: String {
        didSet { defaults.set(subject, forKey: Key.subject); notify() }
    }

    public var expression: String {
        didSet { defaults.set(expression, forKey: Key.expression); notify() }
    }

    public var consent: Bool {
        didSet { defaults.set(consent, forKey: Key.consent); notify() }
    }

    public var depthMirrored: Bool {
        didSet { defaults.set(depthMirrored, forKey: Key.depthMirrored); notify() }
    }

    public var autoSend: Bool {
        didSet { defaults.set(autoSend, forKey: Key.autoSend); notify() }
    }

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        self.host = defaults.string(forKey: Key.host) ?? ""
        self.subject = defaults.string(forKey: Key.subject) ?? "me"
        self.expression = defaults.string(forKey: Key.expression) ?? ""
        self.consent = defaults.bool(forKey: Key.consent)
        self.depthMirrored = defaults.bool(forKey: Key.depthMirrored)
        self.autoSend = defaults.bool(forKey: Key.autoSend)
    }

    public func metadata(capturedAt: Date, device: String? = nil) -> CaptureMetadata {
        CaptureMetadata(
            capturedAt: CaptureMetadata.timestamp(for: capturedAt),
            consent: consent,
            depthMirrored: depthMirrored,
            subject: subject,
            expression: expression.isEmpty ? nil : expression,
            device: device
        )
    }

    private func notify() {
        onChange?()
    }
}

public enum TokenStoreError: Error, Equatable, LocalizedError {
    case keychain(OSStatus)

    public var errorDescription: String? {
        switch self {
        case .keychain(let status):
            return "The token could not be saved or read in the Keychain (status \(status))."
        }
    }
}

public protocol TokenStore {
    func load() -> String?
    func save(_ token: String) throws
    func delete() throws
}

/// The token in the Keychain, readable only while the device is unlocked and
/// never restored to another device.
public struct KeychainTokenStore: TokenStore {
    private let service: String
    private let account: String

    public init(
        service: String = "com.example.carverscan",
        account: String = "scan-token"
    ) {
        self.service = service
        self.account = account
    }

    private var query: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
    }

    public func load() -> String? {
        var lookup = query
        lookup[kSecReturnData as String] = true
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(lookup as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else {
            return nil
        }
        return String(data: data, encoding: .utf8)
    }

    public func save(_ token: String) throws {
        guard !token.isEmpty else {
            try delete()
            return
        }
        let data = Data(token.utf8)
        let update: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String:
                kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        ]
        let updateStatus = SecItemUpdate(query as CFDictionary, update as CFDictionary)
        if updateStatus == errSecSuccess {
            return
        }
        if updateStatus != errSecItemNotFound {
            try delete()
        }
        var attributes = query
        attributes[kSecValueData as String] = data
        attributes[kSecAttrAccessible as String] =
            kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        let addStatus = SecItemAdd(attributes as CFDictionary, nil)
        guard addStatus == errSecSuccess else {
            throw TokenStoreError.keychain(addStatus)
        }
    }

    public func delete() throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw TokenStoreError.keychain(status)
        }
    }
}

/// Test double; never used by the app.
public final class InMemoryTokenStore: TokenStore {
    public private(set) var token: String?

    public init(token: String? = nil) {
        self.token = token
    }

    public func load() -> String? { token }

    public func save(_ token: String) throws { self.token = token }

    public func delete() throws { token = nil }
}
