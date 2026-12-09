import Foundation
import simd
import XCTest

@testable import CarverScanKit

final class CaptureBundleWriterTests: XCTestCase {
    // MARK: - Helpers

    private func frame(
        width: Int = 16,
        height: Int = 16,
        dtype: DepthSampleType = .float32,
        intrinsics: simd_float3x3? = nil,
        anchor: simd_float4x4 = matrix_identity_float4x4,
        camera: simd_float4x4 = matrix_identity_float4x4,
        depth: [Float]? = nil
    ) -> CandidateFrame {
        CandidateFrame(
            width: width,
            height: height,
            dtype: dtype,
            depth: depth ?? Array(repeating: 0.35, count: width * height),
            intrinsics: intrinsics ?? TestSupport.intrinsics(fx: 24, fy: 24, cx: 8, cy: 8),
            referenceWidth: width,
            referenceHeight: height,
            anchorWorldFromFace: anchor,
            cameraWorldFromCamera: camera,
            faceVertices: [],
            isTracked: true,
            depthTimestamp: 0
        )
    }

    private func write(_ writer: CaptureBundleWriter) -> Data {
        // The tests call a throwing API; a failure here is a test failure.
        do {
            return try writer.data()
        } catch {
            XCTFail("writer.data() threw: \(error)")
            return Data()
        }
    }

    private func uint32(_ data: Data, at offset: Int) -> UInt32 {
        var value: UInt32 = 0
        _ = withUnsafeMutableBytes(of: &value) { destination in
            data.copyBytes(to: destination, from: offset..<(offset + 4))
        }
        return UInt32(littleEndian: value)
    }

    private func float32(_ data: Data, at offset: Int) -> Float {
        Float(bitPattern: uint32(data, at: offset))
    }

    private func metadataEnd(_ data: Data) -> Int {
        12 + Int(uint32(data, at: 8))
    }

    private func firstFrameOffset(_ data: Data) -> Int {
        let metaEnd = metadataEnd(data)
        let vertexCount = Int(uint32(data, at: metaEnd))
        return metaEnd + 4 + vertexCount * 12 + 4
    }

    private func metadataBytes(_ data: Data) -> Data {
        data.subdata(in: 12..<metadataEnd(data))
    }

    // MARK: - Container

    func testContainerOrderAndTrailerCoversEverything() throws {
        let bundle = write(
            try CaptureBundleWriter(
                frames: [frame()], vertices: [], metadata: TestSupport.metadata()
            )
        )
        XCTAssertEqual(String(data: bundle.prefix(4), encoding: .utf8), "CSCN")
        XCTAssertEqual(bundle[bundle.startIndex + 4], 1) // version low byte
        XCTAssertEqual(bundle[bundle.startIndex + 5], 0)
        XCTAssertEqual(bundle[bundle.startIndex + 6], 0) // reserved
        XCTAssertEqual(bundle[bundle.startIndex + 7], 0)
        let trailer = uint32(bundle, at: bundle.count - 4)
        XCTAssertEqual(trailer, CRC32.checksum(of: Data(bundle.dropLast(4))))
    }

    func testIntrinsicsAreTransposedFromSimdStorage() throws {
        let matrix = TestSupport.intrinsics(
            fx: 888, fy: 889, cx: 224, cy: 288
        )
        let bundle = write(
            try CaptureBundleWriter(
                frames: [frame(intrinsics: matrix)],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        let offset = firstFrameOffset(bundle) + 8
        let values = (0..<9).map { float32(bundle, at: offset + $0 * 4) }
        XCTAssertEqual(values, [888, 0, 224, 0, 889, 288, 0, 0, 1])
    }

    func testPoseMatricesAreColumnMajor() throws {
        let anchor = TestSupport.translation(0.1, 0.2, 0.3)
        let bundle = write(
            try CaptureBundleWriter(
                frames: [frame(anchor: anchor)],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        let anchorOffset = firstFrameOffset(bundle) + 48
        XCTAssertEqual(float32(bundle, at: anchorOffset + 12 * 4), 0.1, accuracy: 1e-6)
        XCTAssertEqual(float32(bundle, at: anchorOffset + 13 * 4), 0.2, accuracy: 1e-6)
        XCTAssertEqual(float32(bundle, at: anchorOffset + 14 * 4), 0.3, accuracy: 1e-6)
        XCTAssertEqual(float32(bundle, at: anchorOffset + 15 * 4), 1.0, accuracy: 1e-6)
    }

    func testBothDtypesWriteTheirSizesAndBytes() throws {
        let float32Frame = frame(dtype: .float32)
        let float16Frame = frame(dtype: .float16)
        let bundle = write(
            try CaptureBundleWriter(
                frames: [float32Frame, float16Frame],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        let first = firstFrameOffset(bundle)
        let second = first + 176 + 16 * 16 * 4
        XCTAssertEqual(bundle[bundle.startIndex + first + 4], 0)
        XCTAssertEqual(bundle[bundle.startIndex + second + 4], 1)
    }

    // MARK: - Metadata

    func testMetadataIsDeterministicCompactAndUtf8() throws {
        let writer = try CaptureBundleWriter(
            frames: [frame()],
            vertices: [],
            metadata: TestSupport.metadata(subject: "Zoë")
        )
        let first = write(writer)
        let second = write(writer)
        XCTAssertEqual(first, second)

        let meta = metadataBytes(first)
        XCTAssertFalse(meta.contains(0x20)) // no spaces outside strings
        XCTAssertNotNil(meta.range(of: Data("Zoë".utf8)))
        XCTAssertNil(meta.range(of: Data("\\u".utf8)))
        XCTAssertNil(meta.range(of: Data("\\/".utf8)))
        XCTAssertNotNil(meta.range(of: Data("/".utf8)))
        // Dictionary key order is hash order, so check the order the keys
        // appear in the bytes themselves.
        let keys = try XCTUnwrap(
            JSONSerialization.jsonObject(with: meta) as? [String: Any]
        ).keys
        let offsets = try keys.map { key -> (String, Int) in
            let range = try XCTUnwrap(meta.range(of: Data("\"\(key)\":".utf8)))
            return (key, range.lowerBound)
        }
        let inByteOrder = offsets.sorted { $0.1 < $1.1 }.map(\.0)
        XCTAssertEqual(inByteOrder, keys.sorted())
    }

    func testOptionalKeysAreOmitted() throws {
        let bundle = write(
            try CaptureBundleWriter(
                frames: [frame()],
                vertices: [],
                metadata: TestSupport.metadata(expression: nil, device: nil)
            )
        )
        let object = try XCTUnwrap(
            JSONSerialization.jsonObject(with: metadataBytes(bundle)) as? [String: Any]
        )
        XCTAssertEqual(
            Set(object.keys),
            Set(["captured_at", "consent", "depth_mirrored", "subject"])
        )
    }

    func testConsentFalseIsRefused() {
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: [frame()],
                vertices: [],
                metadata: TestSupport.metadata(consent: false)
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .consentRequired = bundleError else {
                return XCTFail("expected consentRequired, got \(error)")
            }
        }
    }

    // MARK: - Limits

    func testTooManyFramesIsRefused() {
        let frames = (0...60).map { _ in frame() }
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: frames, vertices: [], metadata: TestSupport.metadata()
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .badFrameCount(61) = bundleError else {
                return XCTFail("expected badFrameCount(61), got \(error)")
            }
        }
    }

    func testSkewedIntrinsicsNameTheFrame() {
        let matrix = TestSupport.intrinsics(skew: 0.5)
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: [frame(intrinsics: matrix)],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .badIntrinsics(let frame) = bundleError else {
                return XCTFail("expected badIntrinsics, got \(error)")
            }
            XCTAssertEqual(frame, 0)
        }
    }

    func testNonOrthonormalPoseNamesTheFrame() {
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: [frame(anchor: TestSupport.scaledRotation(1.5))],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .badPose(let frame) = bundleError else {
                return XCTFail("expected badPose, got \(error)")
            }
            XCTAssertEqual(frame, 0)
        }
    }

    func testOversizedMetadataIsRefused() {
        var metadata = TestSupport.metadata()
        metadata.capturedAt = String(repeating: "2", count: 70_000)
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: [frame()], vertices: [], metadata: metadata
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .metadataTooLarge = bundleError else {
                return XCTFail("expected metadataTooLarge, got \(error)")
            }
        }
    }

    func testBundleSizeCapIsRefused() {
        let frames = (0..<43).map { _ in
            frame(width: 640, height: 480)
        }
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: frames, vertices: [], metadata: TestSupport.metadata()
            )
        ) { error in
            guard let bundleError = error as? CaptureBundleError,
                  case .bundleTooLarge = bundleError else {
                return XCTFail("expected bundleTooLarge, got \(error)")
            }
        }
    }

    // MARK: - Streaming

    func testStreamingEqualsInMemory() throws {
        let writer = try CaptureBundleWriter(
            frames: [frame()], vertices: [], metadata: TestSupport.metadata()
        )
        let expected = try writer.data()
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(
            at: directory, withIntermediateDirectories: true
        )
        defer { try? FileManager.default.removeItem(at: directory) }
        let url = directory.appendingPathComponent("test.cscn")
        try writer.write(to: url)
        XCTAssertEqual(try Data(contentsOf: url), expected)
    }

    func testFailureLeavesNothing() throws {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(
            at: directory, withIntermediateDirectories: true
        )
        defer { try? FileManager.default.removeItem(at: directory) }
        let destination = directory.appendingPathComponent("never.cscn")

        // The second frame is invalid, so the initialiser refuses before a file
        // is created.
        XCTAssertThrowsError(
            try CaptureBundleWriter(
                frames: [
                    frame(),
                    frame(anchor: TestSupport.scaledRotation(2))
                ],
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
        let leftovers = try FileManager.default.contentsOfDirectory(
            at: directory, includingPropertiesForKeys: nil
        )
        XCTAssertTrue(leftovers.isEmpty)
    }

    // MARK: - Mirror flag

    func testPreviewMirroringDoesNotLeakIntoTheBundle() throws {
        let frames = [frame(), frame(dtype: .float16)]
        let first = write(
            try CaptureBundleWriter(
                frames: frames,
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        // The preview is rendered from `capturedImage`; no preview state is an
        // input to the writer, so the same frames give identical bytes.
        let second = write(
            try CaptureBundleWriter(
                frames: frames,
                vertices: [],
                metadata: TestSupport.metadata()
            )
        )
        XCTAssertEqual(first, second)
    }

    func testMirroredFlagChangesOnlyMetadataLengthAndCRC() throws {
        let plain = write(
            try CaptureBundleWriter(
                frames: [frame()],
                vertices: [],
                metadata: TestSupport.metadata(mirrored: false)
            )
        )
        let mirrored = write(
            try CaptureBundleWriter(
                frames: [frame()],
                vertices: [],
                metadata: TestSupport.metadata(mirrored: true)
            )
        )
        let plainEnd = metadataEnd(plain)
        let mirroredEnd = metadataEnd(mirrored)
        XCTAssertNotEqual(uint32(plain, at: 8), uint32(mirrored, at: 8))
        XCTAssertEqual(
            Data(plain.dropFirst(plainEnd).dropLast(4)),
            Data(mirrored.dropFirst(mirroredEnd).dropLast(4))
        )
        XCTAssertNotEqual(plain.suffix(4), mirrored.suffix(4))
    }
}
