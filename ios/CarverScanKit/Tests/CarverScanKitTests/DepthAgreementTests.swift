import XCTest

@testable import CarverScanKit

final class DepthAgreementTests: XCTestCase {
    func testSyntheticSurfaceAgrees() {
        let frame = TestSupport.admissibleFrame()
        XCTAssertGreaterThanOrEqual(
            DepthAgreement.measure(frame: frame, mirrored: false), 0.99
        )
    }

    func testOffCentreFaceDistinguishesTheFlip() {
        let unflipped = TestSupport.offCentreFrame(flipped: false)
        XCTAssertGreaterThanOrEqual(
            DepthAgreement.measure(frame: unflipped, mirrored: false), 0.99
        )
        XCTAssertLessThan(
            DepthAgreement.measure(frame: unflipped, mirrored: true), 0.4
        )

        let flipped = TestSupport.offCentreFrame(flipped: true)
        XCTAssertLessThan(
            DepthAgreement.measure(frame: flipped, mirrored: false), 0.4
        )
        XCTAssertGreaterThanOrEqual(
            DepthAgreement.measure(frame: flipped, mirrored: true), 0.99
        )
    }

    func testVerticesOutsideTheImageScoreZero() {
        let frame = TestSupport.admissibleFrame(xOffset: 5)
        XCTAssertEqual(
            DepthAgreement.measure(frame: frame, mirrored: false), 0
        )
    }

    func testMissingDepthOrCalibrationScoresZero() {
        var frame = TestSupport.admissibleFrame()
        frame.depth = nil
        XCTAssertEqual(DepthAgreement.measure(frame: frame, mirrored: false), 0)
    }
}
