import XCTest

@testable import CarverScanKit

final class CRC32Tests: XCTestCase {
    func testKnownAnswerFor123456789() {
        XCTAssertEqual(
            CRC32.checksum(of: Data("123456789".utf8)),
            CRC32.knownAnswer
        )
        XCTAssertEqual(CRC32.knownAnswer, 0xCBF4_3926)
    }

    func testEmptyInputIsZero() {
        XCTAssertEqual(CRC32.checksum(of: Data()), 0)
    }

    func testIncrementalUpdatesEqualOneShot() {
        let data = Data("the quick brown fox".utf8)
        var incremental = CRC32()
        incremental.update(data.prefix(4))
        incremental.update(data.dropFirst(4))
        XCTAssertEqual(incremental.checksum, CRC32.checksum(of: data))
    }
}
