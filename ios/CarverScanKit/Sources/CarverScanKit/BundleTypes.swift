import Foundation
import simd

/// The dtype byte in a frame record.
public enum DepthSampleType: UInt8 {
    case float32 = 0
    case float16 = 1

    public var bytesPerSample: Int {
        switch self {
        case .float32: return 4
        case .float16: return 2
        }
    }
}

/// One depth map copied out of an `ARFrame`.
///
/// `depth` is nil when ARKit had no depth for the frame; `intrinsics` is nil
/// when `cameraCalibrationData` was missing. The app never substitutes colour
/// intrinsics for the depth map.
public struct CandidateFrame {
    public var width: Int
    public var height: Int
    public var dtype: DepthSampleType
    /// Row-major, top row first, metres. Invalid samples are passed through.
    public var depth: [Float]?
    /// `AVCameraCalibrationData.intrinsicMatrix`, at the reference dimensions.
    public var intrinsics: simd_float3x3?
    public var referenceWidth: Int?
    public var referenceHeight: Int?
    /// `ARFaceAnchor.transform`.
    public var anchorWorldFromFace: simd_float4x4
    /// `ARFrame.camera.transform`.
    public var cameraWorldFromCamera: simd_float4x4
    /// `ARFaceGeometry.vertices`, face space, metres.
    public var faceVertices: [SIMD3<Float>]
    public var isTracked: Bool
    /// `ARFrame.capturedDepthDataTimestamp`; consecutive frames can repeat it.
    public var depthTimestamp: TimeInterval

    public init(
        width: Int,
        height: Int,
        dtype: DepthSampleType = .float32,
        depth: [Float]?,
        intrinsics: simd_float3x3?,
        referenceWidth: Int?,
        referenceHeight: Int?,
        anchorWorldFromFace: simd_float4x4,
        cameraWorldFromCamera: simd_float4x4,
        faceVertices: [SIMD3<Float>],
        isTracked: Bool,
        depthTimestamp: TimeInterval
    ) {
        self.width = width
        self.height = height
        self.dtype = dtype
        self.depth = depth
        self.intrinsics = intrinsics
        self.referenceWidth = referenceWidth
        self.referenceHeight = referenceHeight
        self.anchorWorldFromFace = anchorWorldFromFace
        self.cameraWorldFromCamera = cameraWorldFromCamera
        self.faceVertices = faceVertices
        self.isTracked = isTracked
        self.depthTimestamp = depthTimestamp
    }
}

/// The face geometry that travelled with a candidate frame.
public struct FaceGeometrySnapshot {
    public var vertices: [SIMD3<Float>]

    public init(vertices: [SIMD3<Float>]) {
        self.vertices = vertices
    }
}

/// The metadata object written into the bundle.
///
/// `capturedAt` is a string because the wire format requires deterministic
/// ISO-8601 text; use ``CaptureMetadata/timestamp(for:)`` to make one.
public struct CaptureMetadata {
    public var capturedAt: String
    public var consent: Bool
    public var depthMirrored: Bool
    public var subject: String
    public var expression: String?
    public var device: String?

    public init(
        capturedAt: String,
        consent: Bool,
        depthMirrored: Bool = false,
        subject: String,
        expression: String? = nil,
        device: String? = nil
    ) {
        self.capturedAt = capturedAt
        self.consent = consent
        self.depthMirrored = depthMirrored
        self.subject = subject
        self.expression = expression
        self.device = device
    }

    /// ISO-8601 UTC, whole seconds, the form the format pins.
    public static func timestamp(for date: Date) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        return formatter.string(from: date)
    }
}

/// Typed failures; each names the frame index where it applies.
public enum CaptureBundleError: Error, Equatable, LocalizedError {
    case consentRequired
    case badFrameCount(Int)
    case badDimensions(frame: Int, width: Int, height: Int)
    case badReferenceDimensions(frame: Int)
    case badIntrinsics(frame: Int)
    case badPose(frame: Int)
    case badDepthCount(frame: Int, expected: Int, got: Int)
    case tooManyVertices(Int)
    case badMetadata(String)
    case metadataTooLarge(Int)
    case bundleTooLarge(Int)
    case writeFailed(String)

    public var errorDescription: String? {
        switch self {
        case .consentRequired:
            return "Consent must be recorded before a bundle can be written."
        case .badFrameCount(let count):
            return "A bundle needs 1-60 frames, got \(count)."
        case .badDimensions(let frame, let width, let height):
            return "Frame \(frame) is \(width)x\(height); each side must be 16-1024."
        case .badReferenceDimensions(let frame):
            return "Frame \(frame) has reference dimensions outside 16-8192."
        case .badIntrinsics(let frame):
            return "Frame \(frame) has invalid intrinsics (finite, positive focal lengths, zero skew, last row 0,0,1)."
        case .badPose(let frame):
            return "Frame \(frame) has a pose that is not a finite rigid transform."
        case .badDepthCount(let frame, let expected, let got):
            return "Frame \(frame) has \(got) depth samples, expected \(expected)."
        case .tooManyVertices(let count):
            return "A bundle holds at most 4096 face vertices, got \(count)."
        case .badMetadata(let message):
            return "Metadata is invalid: \(message)"
        case .metadataTooLarge(let size):
            return "Metadata is \(size) bytes; the cap is 65,536."
        case .bundleTooLarge(let size):
            return "The bundle would be \(size) bytes; the cap is 50 MiB."
        case .writeFailed(let message):
            return "The bundle could not be written: \(message)"
        }
    }
}

// MARK: - Little-endian append helpers

extension Data {
    mutating func appendLittleEndian(_ value: UInt16) {
        var little = value.littleEndian
        Swift.withUnsafeBytes(of: &little) { append(contentsOf: $0) }
    }

    mutating func appendLittleEndian(_ value: UInt32) {
        var little = value.littleEndian
        Swift.withUnsafeBytes(of: &little) { append(contentsOf: $0) }
    }

    mutating func appendLittleEndian(_ value: Int16) {
        appendLittleEndian(UInt16(bitPattern: value))
    }

    /// Appends the little-endian IEEE-754 bit pattern of a `Float`.
    mutating func appendFloat32(_ value: Float) {
        var bits = value.bitPattern.littleEndian
        Swift.withUnsafeBytes(of: &bits) { append(contentsOf: $0) }
    }

    /// Appends a value converted to IEEE-754 binary16.
    mutating func appendFloat16(_ value: Float) {
        let half = Float16(value)
        var bits = half.bitPattern.littleEndian
        Swift.withUnsafeBytes(of: &bits) { append(contentsOf: $0) }
    }
}
