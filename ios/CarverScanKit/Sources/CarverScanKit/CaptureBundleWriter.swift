import Foundation
import simd

/// Serialises a capture into the `CSCN` version 1 container.
///
/// Every limit the Python reader enforces is checked in ``init`` before any
/// file is touched, so a refused write leaves nothing behind. Metadata is
/// encoded compactly with sorted keys, unescaped slashes and raw UTF-8, which
/// is what makes the byte-parity test with Python possible.
public struct CaptureBundleWriter {
    public static let maxFrameCount = 60
    public static let minFrameSide = 16
    public static let maxFrameSide = 1_024
    public static let minReferenceSide = 16
    public static let maxReferenceSide = 8_192
    public static let maxVertices = 4_096
    public static let maxMetadataBytes = 65_536
    public static let maxBundleBytes = 50 * 1024 * 1024

    public let frames: [CandidateFrame]
    public let vertices: [SIMD3<Float>]
    public let metadata: CaptureMetadata

    private let metadataData: Data
    private let totalSize: Int

    public init(
        frames: [CandidateFrame],
        vertices: [SIMD3<Float>],
        metadata: CaptureMetadata
    ) throws {
        guard metadata.consent else {
            throw CaptureBundleError.consentRequired
        }
        guard !frames.isEmpty, frames.count <= Self.maxFrameCount else {
            throw CaptureBundleError.badFrameCount(frames.count)
        }
        guard vertices.count <= Self.maxVertices else {
            throw CaptureBundleError.tooManyVertices(vertices.count)
        }

        var subject = metadata.subject
        if subject.isEmpty {
            throw CaptureBundleError.badMetadata("subject must be 1-64 characters")
        }
        if subject.count > 64 {
            throw CaptureBundleError.badMetadata("subject must be 1-64 characters")
        }
        var expression = metadata.expression
        if expression?.isEmpty == true { expression = nil }
        if let expression, expression.count > 32 {
            throw CaptureBundleError.badMetadata("expression must be at most 32 characters")
        }
        var device = metadata.device
        if device?.isEmpty == true { device = nil }
        if let device, device.count > 64 {
            throw CaptureBundleError.badMetadata("device must be at most 64 characters")
        }
        guard !metadata.capturedAt.isEmpty else {
            throw CaptureBundleError.badMetadata("captured_at must be an ISO-8601 string")
        }
        subject = String(subject.prefix(64))

        let payload = MetadataPayload(
            captured_at: metadata.capturedAt,
            consent: metadata.consent,
            depth_mirrored: metadata.depthMirrored,
            subject: subject,
            expression: expression,
            device: device
        )
        let encoded: Data
        do {
            encoded = try Self.encodeMetadata(payload)
        } catch {
            throw CaptureBundleError.badMetadata(error.localizedDescription)
        }
        guard encoded.count <= Self.maxMetadataBytes else {
            throw CaptureBundleError.metadataTooLarge(encoded.count)
        }

        var size = 4 + 2 + 2 + 4 + encoded.count + 4 + vertices.count * 12 + 4 + 4
        for (index, frame) in frames.enumerated() {
            try Self.validate(frame: frame, index: index)
            size += 8 + 36 + 4 + 64 + 64
            size += frame.width * frame.height * frame.dtype.bytesPerSample
        }
        guard size <= Self.maxBundleBytes else {
            throw CaptureBundleError.bundleTooLarge(size)
        }

        self.frames = frames
        self.vertices = vertices
        self.metadata = metadata
        self.metadataData = encoded
        self.totalSize = size
    }

    /// The full bundle in memory, used by tests and the parity check.
    public func data() throws -> Data {
        var out = Data(capacity: totalSize)
        out.append(contentsOf: prefixData())
        for frame in frames {
            out.append(headerData(for: frame))
            out.append(payloadData(for: frame))
        }
        out.appendLittleEndian(CRC32.checksum(of: out))
        return out
    }

    /// Streams the bundle to disk, updating the CRC as it goes.
    ///
    /// The temporary file is renamed only after the trailer is written, so a
    /// failure (including a validation failure for a later frame, which the
    /// initialiser already caught) cannot leave a partial bundle.
    public func write(to url: URL) throws {
        let directory = url.deletingLastPathComponent()
        let temporary = directory.appendingPathComponent(
            ".\(UUID().uuidString).cscn.tmp"
        )
        let manager = FileManager.default
        guard manager.createFile(atPath: temporary.path, contents: nil) else {
            throw CaptureBundleError.writeFailed("cannot create a temporary file")
        }
        // `FileHandle(forWritingTo:)` throws; it is not a failable initialiser.
        let handle: FileHandle
        do {
            handle = try FileHandle(forWritingTo: temporary)
        } catch {
            try? manager.removeItem(at: temporary)
            throw CaptureBundleError.writeFailed("cannot open the temporary file")
        }

        var crc = CRC32()
        do {
            func emit(_ data: Data) throws {
                try handle.write(contentsOf: data)
                crc.update(data)
            }
            try emit(prefixData())
            for frame in frames {
                try emit(headerData(for: frame))
                try emit(payloadData(for: frame))
            }
            var trailer = Data(capacity: 4)
            trailer.appendLittleEndian(crc.checksum)
            try handle.write(contentsOf: trailer)
            try handle.close()

            if manager.fileExists(atPath: url.path) {
                try manager.removeItem(at: url)
            }
            try manager.moveItem(at: temporary, to: url)
            applyFileAttributes(to: url)
        } catch {
            try? handle.close()
            try? manager.removeItem(at: temporary)
            throw CaptureBundleError.writeFailed(error.localizedDescription)
        }
    }

    // MARK: - Encoding

    private struct MetadataPayload: Encodable {
        let captured_at: String
        let consent: Bool
        let depth_mirrored: Bool
        let subject: String
        let expression: String?
        let device: String?
    }

    private static func encodeMetadata(_ payload: MetadataPayload) throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(payload)
    }

    private func prefixData() -> Data {
        var out = Data()
        out.append(contentsOf: Array("CSCN".utf8))
        out.appendLittleEndian(UInt16(1)) // version
        out.appendLittleEndian(UInt16(0)) // reserved
        out.appendLittleEndian(UInt32(metadataData.count))
        out.append(metadataData)
        out.appendLittleEndian(UInt32(vertices.count))
        for vertex in vertices {
            out.appendFloat32(vertex.x)
            out.appendFloat32(vertex.y)
            out.appendFloat32(vertex.z)
        }
        out.appendLittleEndian(UInt32(frames.count))
        return out
    }

    private func headerData(for frame: CandidateFrame) -> Data {
        var out = Data(capacity: 176)
        out.appendLittleEndian(UInt16(frame.width))
        out.appendLittleEndian(UInt16(frame.height))
        out.append(frame.dtype.rawValue)
        out.append(0) // flags
        out.appendLittleEndian(UInt16(0)) // reserved
        if let intrinsics = frame.intrinsics {
            // `simd_float3x3` is stored by column; the wire format is row-major.
            for row in 0..<3 {
                for column in 0..<3 {
                    out.appendFloat32(intrinsics[column][row])
                }
            }
        } else {
            // The initialiser refuses this; writing zeros keeps the helper total.
            for _ in 0..<9 { out.appendFloat32(0) }
        }
        out.appendLittleEndian(UInt16(frame.referenceWidth ?? 0))
        out.appendLittleEndian(UInt16(frame.referenceHeight ?? 0))
        appendPose(frame.anchorWorldFromFace, to: &out)
        appendPose(frame.cameraWorldFromCamera, to: &out)
        return out
    }

    private func appendPose(_ matrix: simd_float4x4, to out: inout Data) {
        // Column-major: the translation lands in floats 12-14.
        for column in 0..<4 {
            for row in 0..<4 {
                out.appendFloat32(matrix[column][row])
            }
        }
    }

    private func payloadData(for frame: CandidateFrame) -> Data {
        let samples = frame.depth ?? []
        var out = Data(capacity: samples.count * frame.dtype.bytesPerSample)
        switch frame.dtype {
        case .float32:
            for sample in samples { out.appendFloat32(sample) }
        case .float16:
            for sample in samples { out.appendFloat16(sample) }
        }
        return out
    }

    // MARK: - Validation

    private static func validate(frame: CandidateFrame, index: Int) throws {
        guard (minFrameSide...maxFrameSide).contains(frame.width),
              (minFrameSide...maxFrameSide).contains(frame.height) else {
            throw CaptureBundleError.badDimensions(
                frame: index, width: frame.width, height: frame.height
            )
        }
        guard let referenceWidth = frame.referenceWidth,
              let referenceHeight = frame.referenceHeight,
              (minReferenceSide...maxReferenceSide).contains(referenceWidth),
              (minReferenceSide...maxReferenceSide).contains(referenceHeight) else {
            throw CaptureBundleError.badReferenceDimensions(frame: index)
        }
        guard let intrinsics = frame.intrinsics,
              validIntrinsics(intrinsics) else {
            throw CaptureBundleError.badIntrinsics(frame: index)
        }
        guard validPose(frame.anchorWorldFromFace),
              validPose(frame.cameraWorldFromCamera) else {
            throw CaptureBundleError.badPose(frame: index)
        }
        let expected = frame.width * frame.height
        guard frame.depth?.count == expected else {
            throw CaptureBundleError.badDepthCount(
                frame: index, expected: expected, got: frame.depth?.count ?? 0
            )
        }
    }

    private static func validIntrinsics(_ matrix: simd_float3x3) -> Bool {
        for column in 0..<3 {
            for row in 0..<3 where !matrix[column][row].isFinite {
                return false
            }
        }
        let fx = matrix[0][0]
        let fy = matrix[1][1]
        let skew = matrix[1][0]
        let skewOther = matrix[0][1]
        let lastRow = SIMD3<Float>(matrix[0][2], matrix[1][2], matrix[2][2])
        return fx > 0 && fy > 0
            && abs(skew) <= 1e-9 && abs(skewOther) <= 1e-9
            && abs(lastRow.x) <= 1e-9 && abs(lastRow.y) <= 1e-9
            && abs(lastRow.z - 1) <= 1e-9
    }

    private static func validPose(_ matrix: simd_float4x4) -> Bool {
        for column in 0..<4 {
            for row in 0..<4 where !matrix[column][row].isFinite {
                return false
            }
        }
        let bottom = SIMD4<Float>(matrix[0][3], matrix[1][3], matrix[2][3], matrix[3][3])
        guard abs(bottom.x) <= 1e-9, abs(bottom.y) <= 1e-9,
              abs(bottom.z) <= 1e-9, abs(bottom.w - 1) <= 1e-9 else {
            return false
        }
        let rotation = simd_float3x3(
            columns: (
                SIMD3<Float>(matrix[0][0], matrix[0][1], matrix[0][2]),
                SIMD3<Float>(matrix[1][0], matrix[1][1], matrix[1][2]),
                SIMD3<Float>(matrix[2][0], matrix[2][1], matrix[2][2])
            )
        )
        let tolerance: Float = 1e-3
        let c0 = rotation.columns.0
        let c1 = rotation.columns.1
        let c2 = rotation.columns.2
        guard abs(simd_length(c0) - 1) <= tolerance,
              abs(simd_length(c1) - 1) <= tolerance,
              abs(simd_length(c2) - 1) <= tolerance else {
            return false
        }
        guard abs(simd_dot(c0, c1)) <= tolerance,
              abs(simd_dot(c0, c2)) <= tolerance,
              abs(simd_dot(c1, c2)) <= tolerance else {
            return false
        }
        return abs(simd_determinant(rotation) - 1) <= tolerance
    }

    private func applyFileAttributes(to url: URL) {
        #if os(iOS)
        try? FileManager.default.setAttributes(
            [.protectionKey: FileProtectionType.complete],
            ofItemAtPath: url.path
        )
        #endif
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var mutable = url
        try? mutable.setResourceValues(values)
    }
}
