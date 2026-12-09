import XCTest

@testable import CarverScanKit

final class DiagnosticsSnapshotTests: XCTestCase {
    func testFieldsAreFormattedFromTheRecordedValues() {
        let snapshot = DiagnosticsSnapshot(
            depthWidth: 640,
            depthHeight: 480,
            referenceWidth: 1_920,
            referenceHeight: 1_440,
            isDepthDataFiltered: false,
            depthFrameRate: 12.5,
            medianDepth: 0.352,
            faceAngleDegrees: 6.4,
            unmirroredAgreement: 0.91,
            mirroredAgreement: 0.34,
            gate: .admitted
        )
        let lines = snapshot.lines
        XCTAssertTrue(lines.contains("640x480"))
        XCTAssertTrue(lines.contains("1920x1440"))
        XCTAssertTrue(lines.contains("0.352 m"))
        XCTAssertTrue(lines.contains("6.4 deg"))
        XCTAssertTrue(lines.contains("0.91"))
        XCTAssertTrue(lines.contains("0.34"))
    }

    func testMissingCalibrationIsExplicit() {
        let snapshot = DiagnosticsSnapshot.make(
            frame: TestSupport.frameWithoutCalibration()
        )
        XCTAssertEqual(snapshot.referenceText, "missing")
        XCTAssertEqual(snapshot.gate.text, "noCalibration")
        XCTAssertTrue(snapshot.lines.contains("missing"))
    }

    func testNoTokenHostOrSubjectIsIncluded() {
        let snapshot = DiagnosticsSnapshot.make(
            frame: TestSupport.admissibleFrame()
        )
        let text = snapshot.lines.joined(separator: "\n").lowercased()
        XCTAssertFalse(text.contains("token"))
        XCTAssertFalse(text.contains("subject"))
        XCTAssertFalse(text.contains("host"))
    }
}
