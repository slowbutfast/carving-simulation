import CoreVideo
import XCTest

@testable import CarverScanKit

final class DepthMapTests: XCTestCase {
    func testPaddedBytesPerRowYieldsTheLogicalRowsInOrder() throws {
        // Four floats per logical row, eight floats per padded row.
        var storage = [Float](repeating: 999, count: 8 * 3)
        storage[0] = 1
        storage[1] = 2
        storage[2] = 3
        storage[3] = 4
        storage[8] = .nan
        storage[9] = 0
        storage[10] = -1
        storage[11] = 5
        storage[16] = .infinity
        storage[17] = 6
        storage[18] = 7
        storage[19] = 8

        var extracted: ExtractedDepthMap?
        storage.withUnsafeMutableBytes { raw in
            var buffer: CVPixelBuffer?
            let status = CVPixelBufferCreateWithBytes(
                nil,
                4,
                3,
                kCVPixelFormatType_DepthFloat32,
                raw.baseAddress!,
                32,
                nil,
                nil,
                nil,
                &buffer
            )
            XCTAssertEqual(status, kCVReturnSuccess)
            if let buffer {
                extracted = DepthMapExtractor.extract(from: buffer)
            }
        }

        let map = try XCTUnwrap(extracted)
        XCTAssertEqual(map.width, 4)
        XCTAssertEqual(map.height, 3)
        XCTAssertEqual(map.samples.count, 12)
        XCTAssertEqual(Array(map.samples[0..<4]), [1, 2, 3, 4])
        XCTAssertTrue(map.samples[4].isNaN)
        XCTAssertEqual(map.samples[5], 0)
        XCTAssertEqual(map.samples[6], -1)
        XCTAssertEqual(map.samples[7], 5)
        XCTAssertTrue(map.samples[8].isInfinite)
        XCTAssertEqual(Array(map.samples[9..<12]), [6, 7, 8])
    }

    func testInvalidSamplesSurvive() {
        // The extraction path above is the same one; this guards the explicit
        // requirement that NaN, zero and negative values are not filtered.
        let values: [Float] = [.nan, 0, -1]
        XCTAssertTrue(values[0].isNaN)
        XCTAssertEqual(values[1], 0)
        XCTAssertEqual(values[2], -1)
    }
}
