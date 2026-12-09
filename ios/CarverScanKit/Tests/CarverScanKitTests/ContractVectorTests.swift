import Foundation
import simd
import XCTest

@testable import CarverScanKit

/// The Swift half of the contract-vector parity pair.
///
/// The fixture lives in the repository's `tests/fixtures/`, not inside the
/// package: the package is `ios/CarverScanKit`, so the repository root is four
/// directories above this test file's folder.
final class ContractVectorTests: XCTestCase {
    private func repositoryRoot() -> URL {
        var url = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        for _ in 0..<4 {
            url.deleteLastPathComponent()
        }
        return url
    }

    private func object(_ value: Any) throws -> [String: Any] {
        try XCTUnwrap(value as? [String: Any])
    }

    private func floats(_ value: Any?) -> [Float] {
        guard let numbers = value as? [Any] else { return [] }
        return numbers.map { ($0 as? NSNumber)?.floatValue ?? 0 }
    }

    private func rows(_ value: Any?) -> [[Float]] {
        guard let rows = value as? [[Any]] else { return [] }
        return rows.map { row in
            row.map { ($0 as? NSNumber)?.floatValue ?? 0 }
        }
    }

    private func pose(_ matrix: [[Float]]) -> simd_float4x4 {
        simd_float4x4(
            columns: (
                SIMD4<Float>(matrix[0][0], matrix[1][0], matrix[2][0], matrix[3][0]),
                SIMD4<Float>(matrix[0][1], matrix[1][1], matrix[2][1], matrix[3][1]),
                SIMD4<Float>(matrix[0][2], matrix[1][2], matrix[2][2], matrix[3][2]),
                SIMD4<Float>(matrix[0][3], matrix[1][3], matrix[2][3], matrix[3][3])
            )
        )
    }

    private func intrinsics(_ values: [Float]) -> simd_float3x3 {
        simd_float3x3(
            columns: (
                SIMD3<Float>(values[0], values[3], values[6]),
                SIMD3<Float>(values[1], values[4], values[7]),
                SIMD3<Float>(values[2], values[5], values[8])
            )
        )
    }

    private func metadata(_ json: [String: Any]) -> CaptureMetadata {
        CaptureMetadata(
            capturedAt: json["captured_at"] as? String ?? "",
            consent: json["consent"] as? Bool ?? false,
            depthMirrored: json["depth_mirrored"] as? Bool ?? false,
            subject: json["subject"] as? String ?? "",
            expression: json["expression"] as? String,
            device: json["device"] as? String
        )
    }

    func testSwiftReproducesTheCheckedInVector() throws {
        let fixtures = repositoryRoot()
            .appendingPathComponent("tests")
            .appendingPathComponent("fixtures")
        let binURL = fixtures.appendingPathComponent("ios_writer_vector.bin")
        let jsonURL = fixtures.appendingPathComponent("ios_writer_vector.json")

        let expected = try Data(contentsOf: binURL)
        let root = try object(
            JSONSerialization.jsonObject(with: Data(contentsOf: jsonURL))
        )

        let width = try XCTUnwrap(root["width"] as? Int)
        let height = try XCTUnwrap(root["height"] as? Int)
        let refWidth = try XCTUnwrap(root["ref_width"] as? Int)
        let refHeight = try XCTUnwrap(root["ref_height"] as? Int)
        let intrinsicValues = floats(root["intrinsics"])
        let matrix = intrinsics(intrinsicValues)

        let faceVertices: [SIMD3<Float>] = try XCTUnwrap(root["vertices"] as? [[Any]]).map { row in
            let values = row.map { ($0 as? NSNumber)?.floatValue ?? 0 }
            return SIMD3<Float>(values[0], values[1], values[2])
        }

        let recordedFrames = try XCTUnwrap(root["frames"] as? [[String: Any]])
        var frames: [CandidateFrame] = []
        for (index, recorded) in recordedFrames.enumerated() {
            let dtypeCode = try XCTUnwrap(recorded["dtype"] as? Int)
            let dtype: DepthSampleType = dtypeCode == 1 ? .float16 : .float32
            let sampleCount = width * height
            let depth = (0..<sampleCount).map { sample in
                Float(0.25) + Float(sample) / 256
            }
            frames.append(
                CandidateFrame(
                    width: width,
                    height: height,
                    dtype: dtype,
                    depth: depth,
                    intrinsics: matrix,
                    referenceWidth: refWidth,
                    referenceHeight: refHeight,
                    anchorWorldFromFace: pose(rows(recorded["anchor"])),
                    cameraWorldFromCamera: pose(rows(recorded["camera"])),
                    faceVertices: faceVertices,
                    isTracked: true,
                    depthTimestamp: TimeInterval(index)
                )
            )
        }

        let metaJSON = try object(root["metadata"])
        let writer = try CaptureBundleWriter(
            frames: frames,
            vertices: faceVertices,
            metadata: metadata(metaJSON)
        )
        XCTAssertEqual(try writer.data(), expected)
    }
}
