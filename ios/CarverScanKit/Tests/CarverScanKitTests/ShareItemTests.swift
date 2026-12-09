import Foundation
import XCTest

@testable import CarverScanKit

final class ShareItemTests: XCTestCase {
    func testSharedFileIsTheSavedFileUnchanged() throws {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        let store = try CaptureStore(directory: directory)
        defer { try? FileManager.default.removeItem(at: directory) }

        let bytes = Data("the saved bundle".utf8)
        let metadata = CaptureMetadata(
            capturedAt: "2026-12-08T15:30:12Z",
            consent: true,
            depthMirrored: false,
            subject: "tester",
            expression: "neutral",
            device: "iPhone/test"
        )
        let item = try store.save(bytes, metadata: metadata)
        let before = try Data(contentsOf: item.url)

        let shareItem = CaptureShareItem(capture: item)
        XCTAssertEqual(shareItem.url, item.url)
        XCTAssertEqual(shareItem.activityItems.count, 1)
        XCTAssertEqual(try Data(contentsOf: item.url), before)
        XCTAssertEqual(before, bytes)
    }
}
