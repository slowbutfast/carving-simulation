import Foundation
import simd

/// Projects face-geometry vertices into the depth map and counts matches.
///
/// The same measure is computed for the map as-is and horizontally flipped,
/// which exposes a mirrored depth map on a face held off centre. It is
/// diagnostic only: it never changes the `depth_mirrored` setting or a frame.
public enum DepthAgreement {
    /// A vertex agrees when the nearest depth sample is within this many metres.
    public static let tolerance: Float = 0.025

    public static func measure(frame: CandidateFrame, mirrored: Bool) -> Double {
        guard let depth = frame.depth,
              depth.count == frame.width * frame.height,
              let intrinsics = CaptureGeometry.effectiveIntrinsics(for: frame),
              !frame.faceVertices.isEmpty else {
            return 0
        }

        var agreeing = 0
        for vertex in frame.faceVertices {
            let camera = CaptureGeometry.cameraPoint(
                facePoint: vertex,
                anchor: frame.anchorWorldFromFace,
                camera: frame.cameraWorldFromCamera
            )
            // CV-style depth space: +X right, +Y down, +Z forward.
            let x = camera.x
            let y = -camera.y
            let z = -camera.z
            guard z.isFinite, z > 0 else { continue }

            let u = intrinsics.fx * x / z + intrinsics.cx
            let v = intrinsics.fy * y / z + intrinsics.cy
            // Bound before converting: `Int(_:)` traps on a huge finite float.
            guard u.isFinite, v.isFinite, abs(u) < 1e6, abs(v) < 1e6 else { continue }
            var column = Int(floor(u))
            let row = Int(floor(v))
            guard row >= 0, row < frame.height,
                  column >= 0, column < frame.width else {
                continue
            }
            if mirrored {
                column = frame.width - 1 - column
            }
            let sample = depth[row * frame.width + column]
            guard sample.isFinite, sample > 0 else { continue }
            if abs(sample - z) <= tolerance {
                agreeing += 1
            }
        }
        return Double(agreeing) / Double(frame.faceVertices.count)
    }
}
