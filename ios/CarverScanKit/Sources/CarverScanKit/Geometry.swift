import Foundation
import simd

/// Geometry that the gate and the alignment diagnostic share.
///
/// The bundle stores both poses and the depth intrinsics at a reference size.
/// These helpers convert one face-space vertex at a time and never retain an
/// `ARFrame`.
public enum CaptureGeometry {
    /// `(fx, fy, cx, cy)` rescaled from the reference size to the depth map.
    public static func effectiveIntrinsics(
        for frame: CandidateFrame
    ) -> (fx: Float, fy: Float, cx: Float, cy: Float)? {
        guard let intrinsics = frame.intrinsics,
              let referenceWidth = frame.referenceWidth,
              let referenceHeight = frame.referenceHeight,
              referenceWidth > 0, referenceHeight > 0 else {
            return nil
        }
        let sx = Float(frame.width) / Float(referenceWidth)
        let sy = Float(frame.height) / Float(referenceHeight)
        return (
            fx: intrinsics[0][0] * sx,
            fy: intrinsics[1][1] * sy,
            cx: intrinsics[2][0] * sx,
            cy: intrinsics[2][1] * sy
        )
    }

    /// `camera_world_from_face`, the transform from face space to ARKit camera space.
    public static func faceToCamera(
        anchor: simd_float4x4,
        camera: simd_float4x4
    ) -> simd_float4x4 {
        simd_mul(simd_inverse(camera), anchor)
    }

    /// A face-space point in ARKit camera space.
    public static func cameraPoint(
        facePoint: SIMD3<Float>,
        anchor: simd_float4x4,
        camera: simd_float4x4
    ) -> SIMD3<Float> {
        let world = anchor * SIMD4<Float>(facePoint, 1)
        let cameraPoint = simd_inverse(camera) * world
        return SIMD3<Float>(cameraPoint.x, cameraPoint.y, cameraPoint.z)
    }

    /// Depth along the depth camera's optical axis, in metres.
    ///
    /// ARKit camera space has +Z toward the viewer, so a point at depth `d`
    /// sits at `-d`; the CV-style depth space the bundle declares is `+Z`
    /// forward. This is the one conversion the reader also applies.
    public static func cameraDepth(
        facePoint: SIMD3<Float>,
        anchor: simd_float4x4,
        camera: simd_float4x4
    ) -> Float {
        -cameraPoint(facePoint: facePoint, anchor: anchor, camera: camera).z
    }

    /// Per-vertex camera-space depths, finite and positive only.
    public static func vertexDepths(_ frame: CandidateFrame) -> [Float] {
        var depths: [Float] = []
        depths.reserveCapacity(frame.faceVertices.count)
        for vertex in frame.faceVertices {
            let depth = cameraDepth(
                facePoint: vertex,
                anchor: frame.anchorWorldFromFace,
                camera: frame.cameraWorldFromCamera
            )
            if depth.isFinite && depth > 0 {
                depths.append(depth)
            }
        }
        return depths
    }

    public static func medianVertexDepth(_ frame: CandidateFrame) -> Float? {
        median(vertexDepths(frame))
    }

    public static func median(_ values: [Float]) -> Float? {
        guard !values.isEmpty else { return nil }
        let sorted = values.sorted()
        let middle = sorted.count / 2
        if sorted.count % 2 == 0 {
            return (sorted[middle - 1] + sorted[middle]) / 2
        }
        return sorted[middle]
    }

    /// Angle in degrees between the face's outward axis and the line to the camera.
    public static func faceAngleDegrees(_ frame: CandidateFrame) -> Float? {
        let anchor = frame.anchorWorldFromFace
        let faceOrigin = SIMD3<Float>(anchor[3][0], anchor[3][1], anchor[3][2])
        let faceOutward = simd_normalize(
            SIMD3<Float>(anchor[2][0], anchor[2][1], anchor[2][2])
        )
        let cameraMatrix = frame.cameraWorldFromCamera
        let cameraOrigin = SIMD3<Float>(
            cameraMatrix[3][0], cameraMatrix[3][1], cameraMatrix[3][2]
        )
        let toCamera = cameraOrigin - faceOrigin
        let length = simd_length(toCamera)
        guard length > 0, length.isFinite else { return nil }
        let cosine = simd_dot(faceOutward, toCamera / length)
        let clamped = min(1, max(-1, cosine))
        return acos(clamped) * 180 / .pi
    }
}
