import Foundation
import XCTest

@testable import CarverScanKit

final class AutoSendPolicyTests: XCTestCase {
    func testSkipsWhenAutoSendIsOff() {
        let decision = AutoSendPolicy.evaluate(
            autoSend: false,
            host: "http://192.168.1.20:8000",
            token: "secret",
            isSending: false
        )
        guard case .skip = decision else {
            XCTFail("Expected skip when autoSend is off")
            return
        }
    }

    func testSkipsWhileAnotherSendIsInProgress() {
        let decision = AutoSendPolicy.evaluate(
            autoSend: true,
            host: "http://192.168.1.20:8000",
            token: "secret",
            isSending: true
        )
        guard case .skip = decision else {
            XCTFail("Expected skip when a send is already running")
            return
        }
    }

    func testSkipsWhenHostOrTokenMissing() {
        for (host, token) in [
            ("", "secret"),
            ("not a url", "secret"),
            ("http://192.168.1.20:8000", "")
        ] {
            let decision = AutoSendPolicy.evaluate(
                autoSend: true,
                host: host,
                token: token,
                isSending: false
            )
            guard case .skip(let reason) = decision else {
                XCTFail("Expected skip for host=\(host), token=\(token)")
                return
            }
            XCTAssertTrue(reason.contains("Settings"))
        }
    }

    func testApprovesSendWhenConfiguredAndIdle() {
        let decision = AutoSendPolicy.evaluate(
            autoSend: true,
            host: "http://192.168.1.20:8000",
            token: "secret",
            isSending: false
        )
        XCTAssertEqual(decision, .send)
    }

    func testSettingsPersistsAutoSendDefaultFalse() {
        let suiteName = "AutoSendPolicyTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let first = Settings(defaults: defaults)
        XCTAssertFalse(first.autoSend)
        first.autoSend = true

        let second = Settings(defaults: defaults)
        XCTAssertTrue(second.autoSend)
    }
}
