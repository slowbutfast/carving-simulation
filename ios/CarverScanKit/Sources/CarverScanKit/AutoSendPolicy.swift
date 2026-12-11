import Foundation

/// Outcome of deciding whether a finished capture should be sent automatically.
public enum AutoSendDecision: Equatable {
    case send
    case skip(reason: String)
}

/// Pure gating rules for Auto-send after capture.
///
/// Kept in `CarverScanKit` (importing `Foundation` only) so every edge case is
/// unit-tested without ARKit or UIKit.
public enum AutoSendPolicy {
    public static func evaluate(
        autoSend: Bool,
        host: String,
        token: String,
        isSending: Bool
    ) -> AutoSendDecision {
        guard autoSend else {
            return .skip(reason: "Auto-send is off.")
        }
        guard !isSending else {
            return .skip(reason: "Another send is already in progress.")
        }
        let trimmedHost = host.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmedHost.isEmpty, (try? HostURL.parse(trimmedHost)) != nil else {
            return .skip(reason: "Enter a valid Mac address in Settings to auto-send.")
        }
        guard !token.isEmpty else {
            return .skip(reason: "Enter the scan token in Settings to auto-send.")
        }
        return .send
    }
}
