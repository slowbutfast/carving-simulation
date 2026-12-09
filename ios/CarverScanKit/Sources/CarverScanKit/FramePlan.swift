import Foundation

public enum FramePlanError: Error, Equatable, LocalizedError {
    case budgetExceeded(requiredBytes: Int)

    public var errorDescription: String? {
        switch self {
        case .budgetExceeded(let bytes):
            return "Even 12 float16 frames would need \(bytes) bytes, over the 48 MiB depth budget."
        }
    }
}

/// Chooses the depth dtype and frame count that fit the depth budget.
///
/// Preference: float32 at the requested count, then float16, then fewer counts
/// down to 12. The budget applies to depth payload only; the container overhead
/// is small and the writer still enforces the 50 MiB hard cap.
public struct FramePlan: Equatable {
    public static let budgetBytes = 48 * 1024 * 1024
    public static let minimumFrameCount = 12
    public static let maximumFrameCount = CaptureBundleWriter.maxFrameCount

    public let dtype: DepthSampleType
    public let frameCount: Int
    public let width: Int
    public let height: Int

    public var depthBytes: Int {
        frameCount * width * height * dtype.bytesPerSample
    }

    public static func make(
        width: Int,
        height: Int,
        requestedFrames: Int
    ) throws -> FramePlan {
        let requested = min(max(1, requestedFrames), maximumFrameCount)
        let float32Bytes = width * height * DepthSampleType.float32.bytesPerSample
        if requested * float32Bytes <= budgetBytes {
            return FramePlan(
                dtype: .float32, frameCount: requested, width: width, height: height
            )
        }

        let float16Bytes = width * height * DepthSampleType.float16.bytesPerSample
        if requested * float16Bytes <= budgetBytes {
            return FramePlan(
                dtype: .float16, frameCount: requested, width: width, height: height
            )
        }

        var count = requested
        while count >= minimumFrameCount {
            if count * float16Bytes <= budgetBytes {
                return FramePlan(
                    dtype: .float16, frameCount: count, width: width, height: height
                )
            }
            count -= 1
        }
        throw FramePlanError.budgetExceeded(
            requiredBytes: minimumFrameCount * float16Bytes
        )
    }
}
