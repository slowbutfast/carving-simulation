import Foundation
import XCTest

@testable import CarverScanKit

final class CaptureStoreTests: XCTestCase {
    private var directory: URL!
    private var store: CaptureStore!

    override func setUpWithError() throws {
        directory = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        store = try CaptureStore(directory: directory)
    }

    override func tearDownWithError() throws {
        if let directory {
            try? FileManager.default.removeItem(at: directory)
        }
        store = nil
        directory = nil
    }

    private func metadata(
        capturedAt: String = "2026-12-08T15:30:12Z",
        expression: String? = "Very Happy!"
    ) -> CaptureMetadata {
        CaptureMetadata(
            capturedAt: capturedAt,
            consent: true,
            depthMirrored: false,
            subject: "tester",
            expression: expression,
            device: "iPhone/test"
        )
    }

    func testNameSanitising() throws {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        let date = try XCTUnwrap(formatter.date(from: "2026-12-08T15:30:12Z"))
        XCTAssertEqual(
            CaptureStore.fileName(for: date, expression: "Very Happy!"),
            "20261208T153012Z-very-happy.cscn"
        )
        XCTAssertEqual(
            CaptureStore.fileName(for: date, expression: ""),
            "20261208T153012Z-capture.cscn"
        )
        XCTAssertEqual(CaptureStore.sanitise("a  b!!c"), "a-b-c")
    }

    func testSaveWritesTheSanitisedFile() throws {
        let item = try store.save(Data([1, 2, 3]), metadata: metadata())
        XCTAssertEqual(item.url.lastPathComponent, "20261208T153012Z-very-happy.cscn")
        XCTAssertEqual(item.expression, "very-happy")
        XCTAssertEqual(item.sizeBytes, 3)
        XCTAssertEqual(item.sendState, .notSent)
        XCTAssertTrue(FileManager.default.fileExists(atPath: item.url.path))
    }

    func testListIsNewestFirst() throws {
        _ = try store.save(
            Data([1]), metadata: metadata(capturedAt: "2026-12-08T15:30:12Z")
        )
        _ = try store.save(
            Data([2]), metadata: metadata(capturedAt: "2026-12-08T16:30:12Z")
        )
        let items = try store.list()
        XCTAssertEqual(items.count, 2)
        XCTAssertGreaterThan(items[0].capturedAt, items[1].capturedAt)
        XCTAssertTrue(items[0].url.lastPathComponent.contains("163012"))
    }

    func testDeleteRemovesTheFileAndTheEntry() throws {
        let item = try store.save(Data([1]), metadata: metadata())
        try store.delete(item)
        XCTAssertFalse(FileManager.default.fileExists(atPath: item.url.path))
        XCTAssertTrue(try store.list().isEmpty)
    }

    func testAFailedSendLeavesTheFileAndDoesNotMarkItSent() throws {
        let item = try store.save(Data([1]), metadata: metadata())
        let failed = try store.mark(item, as: .failed)
        XCTAssertNotEqual(failed.sendState, .sent)
        XCTAssertTrue(FileManager.default.fileExists(atPath: item.url.path))
        let listed = try store.list().first
        XCTAssertEqual(listed?.sendState, .failed)
    }

    func testSendStateSurvivesANewStoreInstance() throws {
        let item = try store.save(Data([1]), metadata: metadata())
        _ = try store.mark(item, as: .sent)
        let reopened = try CaptureStore(directory: directory)
        XCTAssertEqual(try reopened.list().first?.sendState, .sent)
    }
}
