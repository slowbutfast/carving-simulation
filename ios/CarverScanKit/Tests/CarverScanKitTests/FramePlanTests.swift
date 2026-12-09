import XCTest

@testable import CarverScanKit

final class FramePlanTests: XCTestCase {
    func testTypical640x480BurstIsFloat32AtThirty() throws {
        let plan = try FramePlan.make(width: 640, height: 480, requestedFrames: 30)
        XCTAssertEqual(plan.dtype, .float32)
        XCTAssertEqual(plan.frameCount, 30)
        XCTAssertEqual(plan.depthBytes, 36_864_000)
    }

    func testOversized1024x1024BurstIsFloat16AtTwentyFour() throws {
        let plan = try FramePlan.make(width: 1_024, height: 1_024, requestedFrames: 30)
        XCTAssertEqual(plan.dtype, .float16)
        XCTAssertEqual(plan.frameCount, 24)
        XCTAssertEqual(plan.depthBytes, 48 * 1024 * 1024)
    }

    func testNeverGoesBelowTwelveFrames() throws {
        let plan = try FramePlan.make(width: 1_400, height: 1_400, requestedFrames: 30)
        XCTAssertEqual(plan.dtype, .float16)
        XCTAssertEqual(plan.frameCount, 12)
        XCTAssertLessThanOrEqual(plan.depthBytes, FramePlan.budgetBytes)
    }

    func testNothingFitsIsABudgetError() {
        XCTAssertThrowsError(
            try FramePlan.make(width: 4_096, height: 4_096, requestedFrames: 30)
        ) { error in
            guard let planError = error as? FramePlanError,
                  case .budgetExceeded = planError else {
                return XCTFail("expected budgetExceeded, got \(error)")
            }
        }
    }
}
