import Foundation

/// Whether Start may be enabled, and why not when it may not.
public struct CaptureReadiness: Equatable {
    public let canStart: Bool
    public let reason: String?

    public init(canStart: Bool, reason: String?) {
        self.canStart = canStart
        self.reason = reason
    }

    public static func check(
        consent: Bool,
        permission: Bool,
        supported: Bool
    ) -> CaptureReadiness {
        if !supported {
            return CaptureReadiness(
                canStart: false,
                reason: "This device does not support face tracking."
            )
        }
        if !permission {
            return CaptureReadiness(
                canStart: false,
                reason: "Camera access is denied. Allow it in Settings."
            )
        }
        if !consent {
            return CaptureReadiness(
                canStart: false,
                reason: "Turn on consent in Settings before capturing."
            )
        }
        return CaptureReadiness(canStart: true, reason: nil)
    }

    public static func canStart(
        consent: Bool,
        permission: Bool,
        supported: Bool
    ) -> Bool {
        check(consent: consent, permission: permission, supported: supported).canStart
    }
}
