import XCTest

@testable import CarverScanKit

final class CaptureCollectorTests: XCTestCase {
    func testRepeatedDepthTimestampsAreDeDuplicated() {
        let collector = CaptureCollector()
        collector.start(at: 0)
        var finished: [CandidateFrame] = []
        outer: for index in 0..<90 {
            let frame = TestSupport.admissibleFrame(
                timestamp: TimeInterval(index % 30)
            )
            switch collector.offer(frame, at: TimeInterval(index) * 0.1) {
            case .finished(let frames):
                finished = frames
                break outer
            case .failed(let failure):
                XCTFail("unexpected failure: \(failure)")
                break outer
            case .collecting:
                break
            }
        }
        XCTAssertEqual(collector.frames.count, 30)
        XCTAssertEqual(finished.count, 30)
        let timestamps = Set(collector.frames.map(\.depthTimestamp))
        XCTAssertEqual(timestamps.count, 30)
    }

    func testTimeoutWithEnoughFramesFinishesWithTheCount() {
        let collector = CaptureCollector()
        collector.start(at: 0)
        for index in 0..<15 {
            _ = collector.offer(
                TestSupport.admissibleFrame(timestamp: TimeInterval(index)),
                at: TimeInterval(index) * 0.5
            )
        }
        let event = collector.tick(at: 20)
        guard case .finished(let frames) = event else {
            return XCTFail("expected finished, got \(event)")
        }
        XCTAssertEqual(frames.count, 15)
        XCTAssertTrue(event.message.contains("15 frames"))
    }

    func testTimeoutWithTooFewFramesNamesTheDominantReason() {
        let collector = CaptureCollector()
        collector.start(at: 0)
        for index in 0..<8 {
            _ = collector.offer(
                TestSupport.admissibleFrame(timestamp: TimeInterval(index)),
                at: TimeInterval(index) * 0.1
            )
        }
        for index in 0..<60 {
            _ = collector.offer(
                TestSupport.admissibleFrame(
                    timestamp: TimeInterval(100 + index), distance: 0.70
                ),
                at: 2 + TimeInterval(index) * 0.01
            )
        }
        let event = collector.tick(at: 20)
        guard case .failed(.tooFewFrames(let dominant)) = event else {
            return XCTFail("expected tooFewFrames, got \(event)")
        }
        XCTAssertEqual(dominant, .tooFar)
        XCTAssertTrue(event.message.contains("tooFar"))
        XCTAssertLessThan(collector.frames.count, 12)
    }

    func testCalibrationMissingForThreeSecondsAbortsAndKeepsNothing() {
        let collector = CaptureCollector()
        collector.start(at: 0)
        var last: CollectorEvent = .collecting
        for step in 0...6 {
            last = collector.offer(
                TestSupport.frameWithoutCalibration(
                    timestamp: TimeInterval(step)
                ),
                at: TimeInterval(step) * 0.5
            )
        }
        guard case .failed(.calibrationUnavailable) = last else {
            return XCTFail("expected calibrationUnavailable, got \(last)")
        }
        XCTAssertTrue(last.message.contains("calibration"))
        XCTAssertTrue(collector.frames.isEmpty)
    }
}
