import Foundation
import XCTest

@testable import CarverScanKit

final class AlignmentCheckTests: XCTestCase {
    func testMirroredDepthIsFlagged() {
        let state = AlignmentCheck.evaluate(unmirrored: 0.30, mirrored: 0.95)
        XCTAssertEqual(state, .probablyMirrored)
        XCTAssertTrue(state.message.contains("Depth is mirrored"))
    }

    func testCentredFaceIsInconclusiveAndAsksToMove() {
        let state = AlignmentCheck.evaluate(unmirrored: 0.92, mirrored: 0.92)
        XCTAssertEqual(state, .inconclusive)
        XCTAssertTrue(state.message.lowercased().contains("move"))
    }

    func testAlignedWhenUnmirroredWins() {
        XCTAssertEqual(
            AlignmentCheck.evaluate(unmirrored: 0.90, mirrored: 0.20),
            .aligned
        )
    }

    func testNoFramesMeansNoDepth() {
        XCTAssertEqual(AlignmentCheck.evaluate(frames: []), .noDepth)
    }

    func testDiagnosticNeverEditsTheSettingOrTheBundle() throws {
        let suite = "CarverScanKitTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let settings = Settings(defaults: defaults)
        XCTAssertFalse(settings.depthMirrored)

        let state = AlignmentCheck.evaluate(unmirrored: 0.10, mirrored: 0.90)
        XCTAssertEqual(state, .probablyMirrored)
        XCTAssertFalse(settings.depthMirrored)

        let metadata = settings.metadata(capturedAt: Date(timeIntervalSince1970: 0))
        XCTAssertFalse(metadata.depthMirrored)
    }
}
