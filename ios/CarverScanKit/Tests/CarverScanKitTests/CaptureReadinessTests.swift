import XCTest

@testable import CarverScanKit

final class CaptureReadinessTests: XCTestCase {
    func testConsentOffDisablesStartWithAReason() {
        let readiness = CaptureReadiness.check(
            consent: false, permission: true, supported: true
        )
        XCTAssertFalse(readiness.canStart)
        XCTAssertNotNil(readiness.reason)
        XCTAssertFalse(
            CaptureReadiness.canStart(
                consent: false, permission: true, supported: true
            )
        )
    }

    func testPermissionDeniedDisablesStart() {
        let readiness = CaptureReadiness.check(
            consent: true, permission: false, supported: true
        )
        XCTAssertFalse(readiness.canStart)
        XCTAssertTrue(readiness.reason?.lowercased().contains("settings") ?? false)
    }

    func testUnsupportedDeviceDisablesStart() {
        let readiness = CaptureReadiness.check(
            consent: true, permission: true, supported: false
        )
        XCTAssertFalse(readiness.canStart)
        XCTAssertTrue(readiness.reason?.lowercased().contains("support") ?? false)
    }

    func testEverythingOnAllowsStart() {
        let readiness = CaptureReadiness.check(
            consent: true, permission: true, supported: true
        )
        XCTAssertTrue(readiness.canStart)
        XCTAssertNil(readiness.reason)
    }
}
