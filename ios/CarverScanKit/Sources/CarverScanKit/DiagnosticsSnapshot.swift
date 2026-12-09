import Foundation

/// The text shown on the Diagnostics screen.
///
/// It contains measured numbers only: no token, no host and no subject. It
/// writes nothing to disk and never changes a frame or a setting.
public struct DiagnosticsSnapshot: Equatable {
    public let depthWidth: Int
    public let depthHeight: Int
    public let referenceWidth: Int?
    public let referenceHeight: Int?
    public let isDepthDataFiltered: Bool?
    public let depthFrameRate: Double
    public let medianDepth: Float?
    public let faceAngleDegrees: Float?
    public let unmirroredAgreement: Double
    public let mirroredAgreement: Double
    public let gate: GateDecision

    public init(
        depthWidth: Int,
        depthHeight: Int,
        referenceWidth: Int?,
        referenceHeight: Int?,
        isDepthDataFiltered: Bool?,
        depthFrameRate: Double,
        medianDepth: Float?,
        faceAngleDegrees: Float?,
        unmirroredAgreement: Double,
        mirroredAgreement: Double,
        gate: GateDecision
    ) {
        self.depthWidth = depthWidth
        self.depthHeight = depthHeight
        self.referenceWidth = referenceWidth
        self.referenceHeight = referenceHeight
        self.isDepthDataFiltered = isDepthDataFiltered
        self.depthFrameRate = depthFrameRate
        self.medianDepth = medianDepth
        self.faceAngleDegrees = faceAngleDegrees
        self.unmirroredAgreement = unmirroredAgreement
        self.mirroredAgreement = mirroredAgreement
        self.gate = gate
    }

    public static func make(
        frame: CandidateFrame,
        gate: FrameGate = FrameGate(),
        isDepthDataFiltered: Bool? = nil,
        depthFrameRate: Double = 0
    ) -> DiagnosticsSnapshot {
        DiagnosticsSnapshot(
            depthWidth: frame.width,
            depthHeight: frame.height,
            referenceWidth: frame.referenceWidth,
            referenceHeight: frame.referenceHeight,
            isDepthDataFiltered: isDepthDataFiltered,
            depthFrameRate: depthFrameRate,
            medianDepth: CaptureGeometry.medianVertexDepth(frame),
            faceAngleDegrees: CaptureGeometry.faceAngleDegrees(frame),
            unmirroredAgreement: DepthAgreement.measure(frame: frame, mirrored: false),
            mirroredAgreement: DepthAgreement.measure(frame: frame, mirrored: true),
            gate: gate.evaluate(frame)
        )
    }

    public var referenceText: String {
        guard let width = referenceWidth, let height = referenceHeight else {
            return "missing"
        }
        return "\(width)x\(height)"
    }

    public var medianDepthText: String {
        guard let medianDepth else { return "missing" }
        return String(format: "%.3f m", medianDepth)
    }

    public var angleText: String {
        guard let faceAngleDegrees else { return "missing" }
        return String(format: "%.1f deg", faceAngleDegrees)
    }

    public var unmirroredAgreementText: String {
        String(format: "%.2f", unmirroredAgreement)
    }

    public var mirroredAgreementText: String {
        String(format: "%.2f", mirroredAgreement)
    }

    public var lines: [String] {
        var lines = [
            "\(depthWidth)x\(depthHeight)",
            referenceText,
            "fps " + String(format: "%.1f", depthFrameRate),
            medianDepthText,
            angleText,
            unmirroredAgreementText,
            mirroredAgreementText,
            "gate " + gate.text
        ]
        if let isDepthDataFiltered {
            lines.insert(isDepthDataFiltered ? "filtered" : "unfiltered", at: 2)
        }
        return lines
    }
}
