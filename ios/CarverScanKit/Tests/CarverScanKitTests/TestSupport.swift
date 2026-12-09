import Foundation
import simd
import XCTest

@testable import CarverScanKit

/// Small deterministic inputs shared by the Kit tests.
enum TestSupport {
    static let side = 64

    static var identity: simd_float4x4 { matrix_identity_float4x4 }

    static func translation(
        _ x: Float, _ y: Float, _ z: Float
    ) -> simd_float4x4 {
        var matrix = matrix_identity_float4x4
        matrix.columns.3 = SIMD4<Float>(x, y, z, 1)
        return matrix
    }

    static func scaledRotation(_ scale: Float) -> simd_float4x4 {
        var matrix = matrix_identity_float4x4
        matrix.columns.0 = SIMD4<Float>(scale, 0, 0, 0)
        matrix.columns.1 = SIMD4<Float>(0, scale, 0, 0)
        matrix.columns.2 = SIMD4<Float>(0, 0, scale, 0)
        return matrix
    }

    /// Row-major intrinsics; simd stores columns.
    static func intrinsics(
        fx: Float = 50,
        fy: Float = 50,
        cx: Float = 32,
        cy: Float = 32,
        skew: Float = 0
    ) -> simd_float3x3 {
        simd_float3x3(
            columns: (
                SIMD3<Float>(fx, 0, 0),
                SIMD3<Float>(skew, fy, 0),
                SIMD3<Float>(cx, cy, 1)
            )
        )
    }

    static func vertices(
        z: Float = 0,
        xOffset: Float = 0
    ) -> [SIMD3<Float>] {
        [
            SIMD3<Float>(xOffset - 0.03, -0.04, z),
            SIMD3<Float>(xOffset + 0.03, -0.04, z),
            SIMD3<Float>(xOffset + 0.03, 0.04, z),
            SIMD3<Float>(xOffset - 0.03, 0.04, z)
        ]
    }

    static func constantDepth(
        width: Int = 64,
        height: Int = 64,
        value: Float = 0.35
    ) -> [Float] {
        Array(repeating: value, count: width * height)
    }

    /// A frame that the gate admits: face at 0.35 m, camera on the outward axis.
    static func admissibleFrame(
        timestamp: TimeInterval = 0,
        distance: Float = 0.35,
        xOffset: Float = 0
    ) -> CandidateFrame {
        CandidateFrame(
            width: side,
            height: side,
            dtype: .float32,
            depth: constantDepth(value: distance),
            intrinsics: intrinsics(),
            referenceWidth: side,
            referenceHeight: side,
            anchorWorldFromFace: identity,
            cameraWorldFromCamera: translation(0, 0, distance),
            faceVertices: vertices(z: 0, xOffset: xOffset),
            isTracked: true,
            depthTimestamp: timestamp
        )
    }

    static func frameWithoutCalibration(
        timestamp: TimeInterval = 0
    ) -> CandidateFrame {
        CandidateFrame(
            width: side,
            height: side,
            dtype: .float32,
            depth: constantDepth(),
            intrinsics: nil,
            referenceWidth: nil,
            referenceHeight: nil,
            anchorWorldFromFace: identity,
            cameraWorldFromCamera: translation(0, 0, 0.35),
            faceVertices: vertices(),
            isTracked: true,
            depthTimestamp: timestamp
        )
    }

    static func metadata(
        consent: Bool = true,
        subject: String = "tester",
        expression: String? = "neutral",
        device: String? = "iPhone/test",
        mirrored: Bool = false
    ) -> CaptureMetadata {
        CaptureMetadata(
            capturedAt: "2026-12-08T15:30:12Z",
            consent: consent,
            depthMirrored: mirrored,
            subject: subject,
            expression: expression,
            device: device
        )
    }

    /// An off-centre face projecting ~120 px left of centre.
    static func offCentreFrame(flipped: Bool) -> CandidateFrame {
        let width = 320
        let height = 240
        let cx: Float = 160
        let cy: Float = 120
        let fx: Float = 300
        let fy: Float = 300
        let z: Float = 0.35
        let column = 40
        var depth = [Float](repeating: 1.0, count: width * height)
        for row in 0..<height {
            for col in (column - 4)...(column + 4) {
                if col >= 0 && col < width {
                    depth[row * width + col] = z
                }
            }
        }
        if flipped {
            var flippedDepth = [Float](repeating: 0, count: width * height)
            for row in 0..<height {
                for col in 0..<width {
                    flippedDepth[row * width + col] =
                        depth[row * width + (width - 1 - col)]
                }
            }
            depth = flippedDepth
        }
        let matrix = simd_float3x3(
            columns: (
                SIMD3<Float>(fx, 0, 0),
                SIMD3<Float>(0, fy, 0),
                SIMD3<Float>(cx, cy, 1)
            )
        )
        let x = (Float(column) - cx) * z / fx
        let vertices = [
            SIMD3<Float>(x, -0.03, 0),
            SIMD3<Float>(x + 0.004, -0.03, 0),
            SIMD3<Float>(x + 0.004, 0.03, 0),
            SIMD3<Float>(x, 0.03, 0)
        ]
        return CandidateFrame(
            width: width,
            height: height,
            dtype: .float32,
            depth: depth,
            intrinsics: matrix,
            referenceWidth: width,
            referenceHeight: height,
            anchorWorldFromFace: identity,
            cameraWorldFromCamera: translation(0, 0, z),
            faceVertices: vertices,
            isTracked: true,
            depthTimestamp: 0
        )
    }

    static func frameDebugDescription(_ frame: CandidateFrame) -> String {
        "\(frame.width)x\(frame.height) depth=\(frame.depth?.count ?? 0)"
    }
}
