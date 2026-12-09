import Foundation

/// The four states of the on-device alignment check.
public enum AlignmentState: String, CaseIterable {
    case aligned
    case probablyMirrored
    case inconclusive
    case noDepth

    public var chipTitle: String {
        switch self {
        case .aligned: return "Depth matches"
        case .probablyMirrored: return "Probably mirrored"
        case .inconclusive: return "Move off centre"
        case .noDepth: return "No depth"
        }
    }

    public var message: String {
        switch self {
        case .aligned:
            return "The face geometry and the depth map agree. Keep the face where it is."
        case .probablyMirrored:
            return "The depth map looks mirrored. Turn on \"Depth is mirrored\" in Settings and capture again."
        case .inconclusive:
            return "A centred face is symmetric, so this check cannot tell. Move the face to one side of the preview and look again."
        case .noDepth:
            return "No usable depth frame yet."
        }
    }
}

/// Compares the two agreement hypotheses. Display-only by construction: it
/// returns a state and never writes a setting.
public enum AlignmentCheck {
    /// One hypothesis must lead by this much to be called.
    public static let margin: Double = 0.15

    public static func evaluate(
        unmirrored: Double,
        mirrored: Double
    ) -> AlignmentState {
        if unmirrored - mirrored >= margin {
            return .aligned
        }
        if mirrored - unmirrored >= margin {
            return .probablyMirrored
        }
        return .inconclusive
    }

    /// Uses the first frame that has a depth map, so a burst gets an answer early.
    public static func evaluate(frames: [CandidateFrame]) -> AlignmentState {
        guard let frame = frames.first(where: { $0.depth != nil && $0.intrinsics != nil }) else {
            return .noDepth
        }
        return evaluate(
            unmirrored: DepthAgreement.measure(frame: frame, mirrored: false),
            mirrored: DepthAgreement.measure(frame: frame, mirrored: true)
        )
    }
}
