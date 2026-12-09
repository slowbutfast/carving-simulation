import XCTest

@testable import CarverScanKit

final class FrameGateTests: XCTestCase {
    func testConstantsAreNamedAndExposed() {
        XCTAssertEqual(FrameGate.minimumDistance, 0.25)
        XCTAssertEqual(FrameGate.maximumDistance, 0.60)
        XCTAssertEqual(FrameGate.maximumAngleDegrees, 20)
        XCTAssertEqual(FrameGate.minimumAgreement, 0.60)
        XCTAssertEqual(FrameGate.agreementTolerance, 0.025)
    }

    func testTrackedFrontalFrameAtThirtyFiveCentimetresIsAdmitted() {
        let gate = FrameGate()
        let decision = gate.evaluate(
            isTracked: true,
            hasDepth: true,
            hasCalibration: true,
            medianVertexDepth: 0.35,
            faceAngleDegrees: 5,
            agreement: 0.9
        )
        XCTAssertEqual(decision, .admitted)
    }

    func testTooFarIsRejected() {
        let decision = FrameGate().evaluate(
            isTracked: true,
            hasDepth: true,
            hasCalibration: true,
            medianVertexDepth: 0.70,
            faceAngleDegrees: 5,
            agreement: 0.9
        )
        XCTAssertEqual(decision, .rejected(.tooFar))
    }

    func testTooCloseIsRejected() {
        let decision = FrameGate().evaluate(
            isTracked: true,
            hasDepth: true,
            hasCalibration: true,
            medianVertexDepth: 0.15,
            faceAngleDegrees: 5,
            agreement: 0.9
        )
        XCTAssertEqual(decision, .rejected(.tooClose))
    }

    func testTurnedAwayIsRejected() {
        let decision = FrameGate().evaluate(
            isTracked: true,
            hasDepth: true,
            hasCalibration: true,
            medianVertexDepth: 0.35,
            faceAngleDegrees: 35,
            agreement: 0.9
        )
        XCTAssertEqual(decision, .rejected(.turnedAway))
    }

    func testMissingInputsAreCheckedInOrder() {
        let gate = FrameGate()
        XCTAssertEqual(
            gate.evaluate(
                isTracked: false, hasDepth: false, hasCalibration: false,
                medianVertexDepth: 0.35, faceAngleDegrees: 5, agreement: 0.9
            ),
            .rejected(.notTracked)
        )
        XCTAssertEqual(
            gate.evaluate(
                isTracked: true, hasDepth: false, hasCalibration: false,
                medianVertexDepth: 0.35, faceAngleDegrees: 5, agreement: 0.9
            ),
            .rejected(.noDepth)
        )
        XCTAssertEqual(
            gate.evaluate(
                isTracked: true, hasDepth: true, hasCalibration: false,
                medianVertexDepth: 0.35, faceAngleDegrees: 5, agreement: 0.9
            ),
            .rejected(.noCalibration)
        )
    }

    func testLowAgreementIsRejected() {
        let decision = FrameGate().evaluate(
            isTracked: true,
            hasDepth: true,
            hasCalibration: true,
            medianVertexDepth: 0.35,
            faceAngleDegrees: 5,
            agreement: 0.40
        )
        XCTAssertEqual(decision, .rejected(.lowAgreement))
    }

    func testTheFrameConvenienceAdmitsATrackedFrame() {
        let frame = TestSupport.admissibleFrame()
        XCTAssertEqual(FrameGate().evaluate(frame), .admitted)
    }
}
