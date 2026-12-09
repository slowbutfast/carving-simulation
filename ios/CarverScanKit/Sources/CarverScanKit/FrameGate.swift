import Foundation
import simd

/// Why a candidate frame was not admitted.
public enum GateReason: String, CaseIterable {
    case notTracked
    case noDepth
    case noCalibration
    case tooClose
    case tooFar
    case turnedAway
    case lowAgreement
}

public enum GateDecision: Equatable {
    case admitted
    case rejected(GateReason)

    public var isAdmitted: Bool {
        if case .admitted = self { return true }
        return false
    }

    public var reason: GateReason? {
        if case .rejected(let reason) = self { return reason }
        return nil
    }

    public var text: String {
        switch self {
        case .admitted: return "admitted"
        case .rejected(let reason): return reason.rawValue
        }
    }
}

/// Pure admission decision for one candidate frame.
///
/// The distance band, angle and agreement floor are **unverified defaults** to
/// be tuned from the Diagnostics output on the first real device, not measured
/// facts.
public struct FrameGate {
    public static let minimumDistance: Float = 0.25
    public static let maximumDistance: Float = 0.60
    public static let maximumAngleDegrees: Float = 20
    public static let minimumAgreement: Double = 0.60
    public static let agreementTolerance: Float = DepthAgreement.tolerance

    public let minAgreement: Double

    public init(minAgreement: Double = FrameGate.minimumAgreement) {
        self.minAgreement = minAgreement
    }

    /// The plain-values form, which the unit tests drive directly.
    public func evaluate(
        isTracked: Bool,
        hasDepth: Bool,
        hasCalibration: Bool,
        medianVertexDepth: Float,
        faceAngleDegrees: Float,
        agreement: Double
    ) -> GateDecision {
        guard isTracked else { return .rejected(.notTracked) }
        guard hasDepth else { return .rejected(.noDepth) }
        guard hasCalibration else { return .rejected(.noCalibration) }
        if medianVertexDepth < Self.minimumDistance {
            return .rejected(.tooClose)
        }
        if medianVertexDepth > Self.maximumDistance {
            return .rejected(.tooFar)
        }
        if faceAngleDegrees > Self.maximumAngleDegrees {
            return .rejected(.turnedAway)
        }
        if agreement < minAgreement {
            return .rejected(.lowAgreement)
        }
        return .admitted
    }

    /// Convenience for a copied frame: measures the values it can.
    public func evaluate(_ frame: CandidateFrame) -> GateDecision {
        let hasDepth = frame.depth != nil
        let hasCalibration = frame.intrinsics != nil
            && frame.referenceWidth != nil
            && frame.referenceHeight != nil
        let median = CaptureGeometry.medianVertexDepth(frame) ?? 0
        let angle = CaptureGeometry.faceAngleDegrees(frame) ?? 180
        let agreement = hasDepth && hasCalibration
            ? DepthAgreement.measure(frame: frame, mirrored: false)
            : 0
        return evaluate(
            isTracked: frame.isTracked,
            hasDepth: hasDepth,
            hasCalibration: hasCalibration,
            medianVertexDepth: median,
            faceAngleDegrees: angle,
            agreement: agreement
        )
    }
}
