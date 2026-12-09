import AVFoundation
import CoreVideo
import Foundation

public struct ExtractedDepthMap {
    public let width: Int
    public let height: Int
    /// Row-major, top row first, metres. Invalid samples are preserved.
    public let samples: [Float]

    public init(width: Int, height: Int, samples: [Float]) {
        self.width = width
        self.height = height
        self.samples = samples
    }
}

/// Copies a Float32 depth `CVPixelBuffer` into a Swift array.
///
/// `bytesPerRow` is honoured: the buffer can be padded, and the logical rows
/// are the first `width` floats of each row. NaN, infinity, zero and negative
/// values are copied unchanged because the Mac decides what is usable.
public enum DepthMapExtractor {
    public static func extract(from pixelBuffer: CVPixelBuffer) -> ExtractedDepthMap? {
        let width = CVPixelBufferGetWidth(pixelBuffer)
        let height = CVPixelBufferGetHeight(pixelBuffer)
        let bytesPerRow = CVPixelBufferGetBytesPerRow(pixelBuffer)
        guard width > 0, height > 0 else { return nil }

        CVPixelBufferLockBaseAddress(pixelBuffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pixelBuffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(pixelBuffer) else {
            return nil
        }

        let basePointer = base.assumingMemoryBound(to: UInt8.self)
        var samples: [Float] = []
        samples.reserveCapacity(width * height)
        for row in 0..<height {
            let rowPointer = basePointer.advanced(by: row * bytesPerRow)
                .assumingMemoryBound(to: Float.self)
            for column in 0..<width {
                samples.append(rowPointer[column])
            }
        }
        return ExtractedDepthMap(width: width, height: height, samples: samples)
    }

    /// Converts any depth type to Float32 metres, as ARKit supplies it.
    ///
    /// The real conversion is exercised on a device; the unit test covers the
    /// padded-buffer extraction above with a synthetic buffer.
    public static func float32DepthData(from depthData: AVDepthData) -> AVDepthData {
        depthData.converting(toDepthDataType: kCVPixelFormatType_DepthFloat32)
    }

    public static func isFiltered(_ depthData: AVDepthData) -> Bool {
        depthData.isDepthDataFiltered
    }
}
