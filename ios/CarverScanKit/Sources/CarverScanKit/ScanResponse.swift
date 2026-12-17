import Foundation

/// A concrete, displayable result of one send.
public enum ScanResultKind: Equatable {
    case success
    case failure
    case retry
}

public struct ScanResult: Equatable {
    public let kind: ScanResultKind
    public let message: String
    public let id: String?
    public let label: String?
    public let path: String?
    public let code: String?
    public let metrics: ScanMetrics?

    public init(
        kind: ScanResultKind,
        message: String,
        id: String? = nil,
        label: String? = nil,
        path: String? = nil,
        code: String? = nil,
        metrics: ScanMetrics? = nil
    ) {
        self.kind = kind
        self.message = message
        self.id = id
        self.label = label
        self.path = path
        self.code = code
        self.metrics = metrics
    }

    public var isSuccess: Bool { kind == .success }
}

public struct ScanMetrics: Equatable {
    public let coverage: Double?
    public let reliefMM: Double?
    public let frames: Int?
    public let faces: Int?
    public let hausdorffMaxMM: Double?

    public init(
        coverage: Double? = nil,
        reliefMM: Double? = nil,
        frames: Int? = nil,
        faces: Int? = nil,
        hausdorffMaxMM: Double? = nil
    ) {
        self.coverage = coverage
        self.reliefMM = reliefMM
        self.frames = frames
        self.faces = faces
        self.hausdorffMaxMM = hausdorffMaxMM
    }
}

/// Maps every HTTP status and network error to a plain message.
///
/// The token is never passed in here, so it cannot appear in a message.
public enum ScanResponse {
    public static func interpret(
        status: Int,
        body: Data,
        headers: [String: String] = [:]
    ) -> ScanResult {
        let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
        let code = string(object, "code")
        let lowerHeaders = Dictionary(
            uniqueKeysWithValues: headers.map { ($0.key.lowercased(), $0.value) }
        )

        switch status {
        case 201:
            let metricsObject = object?["metrics"] as? [String: Any]
            let metrics = ScanMetrics(
                coverage: number(metricsObject, "coverage"),
                reliefMM: number(metricsObject, "relief_mm"),
                frames: integer(metricsObject, "frames"),
                faces: integer(metricsObject, "faces"),
                hausdorffMaxMM: number(metricsObject, "hausdorff_max_mm")
            )
            return ScanResult(
                kind: .success,
                message: "Sent. If Auto-carve is on in the studio, carving starts automatically; otherwise reload the studio to see the new preset.",
                id: string(object, "id"),
                label: string(object, "label"),
                path: string(object, "path"),
                metrics: metrics
            )

        case 401:
            return ScanResult(
                kind: .failure,
                message: "Token rejected: check Settings."
            )

        case 404:
            if code == "disabled" || code == nil {
                return ScanResult(
                    kind: .failure,
                    message: "The scan endpoint is disabled. Start the Mac server with CARVER_ALLOW_SCAN_UPLOAD=1."
                )
            }
            return ScanResult(
                kind: .failure,
                message: "The Mac server did not find that endpoint (\(code ?? "unknown"))."
            )

        case 413:
            return ScanResult(
                kind: .failure,
                message: "The capture is too large for the server. Capture fewer frames or use a smaller depth map."
            )

        case 429:
            if code == "carve_in_progress" {
                return ScanResult(
                    kind: .retry,
                    message: "The studio is still carving the previous scan. Wait until it finishes, then try again.",
                    code: code
                )
            }
            let wait = lowerHeaders["retry-after"] ?? "1"
            return ScanResult(
                kind: .retry,
                message: "The Mac is busy; try again in \(wait) seconds.",
                code: code
            )

        case 422:
            return ScanResult(
                kind: .failure,
                message: qualityMessage(code: code, object: object)
            )

        case 500:
            return ScanResult(
                kind: .failure,
                message: "The Mac reported an internal error; check its log and try again."
            )

        case 503:
            if code == "token_not_configured" || code == nil {
                return ScanResult(
                    kind: .failure,
                    message: "The server has no scan token. Start it with CARVER_SCAN_TOKEN."
                )
            }
            return ScanResult(
                kind: .failure,
                message: "The Mac is not ready (\(code ?? "unknown")); try again shortly."
            )

        default:
            return ScanResult(
                kind: .failure,
                message: "The server returned an unexpected status \(status)."
            )
        }
    }

    public static func interpret(error: Error) -> ScanResult {
        guard let urlError = error as? URLError else {
            return ScanResult(
                kind: .failure,
                message: "The send failed: \(error.localizedDescription)"
            )
        }
        switch urlError.code {
        case .cancelled:
            return ScanResult(
                kind: .retry,
                message: "Send cancelled.",
                code: "cancelled"
            )
        case .cannotFindHost:
            return ScanResult(
                kind: .failure,
                message: "Cannot find the Mac by that host name. Check the address in Settings."
            )
        case .cannotConnectToHost, .timedOut:
            return ScanResult(
                kind: .retry,
                message: "Cannot reach the Mac. Is the server running and on the same Wi-Fi?"
            )
        case .notConnectedToInternet:
            return ScanResult(
                kind: .retry,
                message: "The phone is offline. Check Wi-Fi, and allow Local Network access in Settings."
            )
        case .appTransportSecurityRequiresSecureConnection:
            return ScanResult(
                kind: .failure,
                message: "iOS blocked the connection. Use an http:// local address, or serve the Mac over HTTPS."
            )
        default:
            return ScanResult(
                kind: .failure,
                message: "Network error \(urlError.code.rawValue)."
            )
        }
    }

    // MARK: - Parsing helpers

    private static func string(_ object: [String: Any]?, _ key: String) -> String? {
        object?[key] as? String
    }

    private static func number(_ object: [String: Any]?, _ key: String) -> Double? {
        (object?[key] as? NSNumber)?.doubleValue
    }

    private static func integer(_ object: [String: Any]?, _ key: String) -> Int? {
        (object?[key] as? NSNumber)?.intValue
    }

    private static func format(_ value: Double) -> String {
        String(format: "%.2f", value)
    }

    private static func qualityMessage(
        code: String?,
        object: [String: Any]?
    ) -> String {
        let value = number(object, "value")
        let threshold = number(object, "threshold")
        switch code {
        case "coverage_low":
            let measured = value.map(format) ?? "low"
            let needed = threshold.map(format) ?? "0.60"
            return "Coverage \(measured) is below the required \(needed). Move closer and hold still."
        case "relief_flat":
            return "The face came out too flat. Hold still, fill more of the preview and try again."
        case "relief_extreme":
            return "The face came out with an extreme bump. Move slightly further away and try again."
        case "crc_mismatch":
            return "The capture failed its checksum in transit. Try the send again."
        case "truncated":
            return "The capture arrived incomplete. Try the send again."
        case "consent_required":
            return "The capture did not record consent. Turn consent on in Settings and capture again."
        case "bad_pose", "bad_intrinsics", "bad_frame_header", "bad_frame_count":
            return "The Mac could not use the geometry in this capture. Capture again, holding the phone steadier."
        case "unsupported_version":
            return "This app and the Mac disagree about the bundle version. Update the slower side."
        default:
            if let value, let threshold {
                return "The Mac rejected the capture (\(code ?? "unknown")): \(format(value)) against \(format(threshold)). Try again."
            }
            return "The Mac rejected the capture (\(code ?? "unknown"))."
        }
    }
}
