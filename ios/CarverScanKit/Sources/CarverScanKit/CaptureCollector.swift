import Foundation

public enum CollectorFailure: Equatable {
    case tooFewFrames(dominantReason: GateReason?)
    case calibrationUnavailable

    public var message: String {
        switch self {
        case .tooFewFrames(let dominant):
            if let dominant {
                return "Too few frames. The gate rejected most frames for \(dominant.rawValue)."
            }
            return "Too few frames were admitted."
        case .calibrationUnavailable:
            return "Depth calibration is unavailable on this device, so a capture cannot be made safely."
        }
    }
}

public enum CollectorEvent {
    case collecting
    case finished([CandidateFrame])
    case failed(CollectorFailure)

    public var message: String {
        switch self {
        case .collecting:
            return "Capturing"
        case .finished(let frames):
            return "\(frames.count) frames"
        case .failed(let failure):
            return failure.message
        }
    }
}

/// Collects a de-duplicated burst of admitted depth frames.
///
/// Depth arrives more slowly than video, so several `ARFrame`s can carry the
/// same depth map. A frame is skipped when its `capturedDepthDataTimestamp`
/// equals the previous admitted frame's. The session finishes at 30 frames, or
/// after 20 seconds with at least 12; with fewer it fails and names the gate
/// reason that rejected the most frames. Calibration missing for 3 consecutive
/// seconds aborts instead of falling back to colour intrinsics.
public final class CaptureCollector {
    public static let targetFrameCount = 30
    public static let minimumFrameCount = 12
    public static let timeWindow: TimeInterval = 20
    public static let calibrationAbortTime: TimeInterval = 3

    public private(set) var frames: [CandidateFrame] = []
    public private(set) var rejectionCounts: [GateReason: Int] = [:]
    public let gate: FrameGate

    private var startedAt: TimeInterval?
    private var lastDepthTimestamp: TimeInterval?
    private var calibrationMissingSince: TimeInterval?

    public init(gate: FrameGate = FrameGate()) {
        self.gate = gate
    }

    public var dominantRejectionReason: GateReason? {
        rejectionCounts.max { left, right in
            left.value < right.value
        }?.key
    }

    public func start(at time: TimeInterval) {
        reset()
        startedAt = time
    }

    public func reset() {
        frames.removeAll()
        rejectionCounts.removeAll()
        startedAt = nil
        lastDepthTimestamp = nil
        calibrationMissingSince = nil
    }

    @discardableResult
    public func offer(_ frame: CandidateFrame, at time: TimeInterval) -> CollectorEvent {
        if startedAt == nil {
            startedAt = time
        }

        let decision = gate.evaluate(frame)
        switch decision {
        case .rejected(.noCalibration):
            if calibrationMissingSince == nil {
                calibrationMissingSince = time
            }
            if let since = calibrationMissingSince,
               time - since >= Self.calibrationAbortTime {
                return .failed(.calibrationUnavailable)
            }
            noteRejection(.noCalibration)
        case .rejected(let reason):
            calibrationMissingSince = nil
            noteRejection(reason)
        case .admitted:
            calibrationMissingSince = nil
            if let previous = lastDepthTimestamp, previous == frame.depthTimestamp {
                // The same depth map arrived again; it is not another frame.
                return timeoutIfNeeded(at: time)
            }
            lastDepthTimestamp = frame.depthTimestamp
            frames.append(frame)
            if frames.count >= Self.targetFrameCount {
                return .finished(frames)
            }
        }
        return timeoutIfNeeded(at: time)
    }

    /// Call on a timer so the window closes even when frames stop arriving.
    @discardableResult
    public func tick(at time: TimeInterval) -> CollectorEvent {
        timeoutIfNeeded(at: time)
    }

    private func noteRejection(_ reason: GateReason) {
        rejectionCounts[reason, default: 0] += 1
    }

    private func timeoutIfNeeded(at time: TimeInterval) -> CollectorEvent {
        guard let startedAt else { return .collecting }
        guard time - startedAt >= Self.timeWindow else { return .collecting }
        if frames.count >= Self.minimumFrameCount {
            return .finished(frames)
        }
        return .failed(.tooFewFrames(dominantReason: dominantRejectionReason))
    }
}
