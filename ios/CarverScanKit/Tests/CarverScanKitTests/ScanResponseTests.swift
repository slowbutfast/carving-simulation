import Foundation
import XCTest

@testable import CarverScanKit

final class ScanResponseTests: XCTestCase {
    private func json(_ text: String) -> Data {
        Data(text.utf8)
    }

    func testSuccessCarriesIdPathAndMetrics() {
        let body = json(
            #"""
            {"id":"scan_20261208_153012_ab12cd","slug":"scan_20261208_153012_ab12cd","label":"Scan 20261208 153012 Ab12Cd","path":"/presets/scan_20261208_153012_ab12cd.stl","metrics":{"coverage":0.9948,"relief_mm":47.5,"frames":8,"faces":10000,"hausdorff_max_mm":0.197}}
            """#
        )
        let result = ScanResponse.interpret(status: 201, body: body)
        XCTAssertTrue(result.isSuccess)
        XCTAssertEqual(result.id, "scan_20261208_153012_ab12cd")
        XCTAssertEqual(result.path, "/presets/scan_20261208_153012_ab12cd.stl")
        XCTAssertEqual(result.metrics?.coverage, 0.9948)
        XCTAssertEqual(result.metrics?.reliefMM, 47.5)
        XCTAssertEqual(result.metrics?.frames, 8)
        XCTAssertEqual(result.metrics?.faces, 10_000)
        XCTAssertEqual(result.metrics?.hausdorffMaxMM, 0.197)
        XCTAssertTrue(result.message.lowercased().contains("reload"))
    }

    func testLowCoverageShowsBothNumbersAndAdvice() {
        let result = ScanResponse.interpret(
            status: 422,
            body: json(
                #"{"code":"coverage_low","message":"...","value":0.52,"threshold":0.6}"#
            )
        )
        XCTAssertTrue(result.message.contains("0.52"))
        XCTAssertTrue(result.message.contains("0.60"))
        XCTAssertTrue(result.message.lowercased().contains("closer"))
        XCTAssertTrue(result.message.lowercased().contains("hold still"))
    }

    func testGateClosedAndWrongToken() {
        let disabled = ScanResponse.interpret(
            status: 404, body: json(#"{"code":"disabled"}"#)
        )
        XCTAssertTrue(disabled.message.contains("CARVER_ALLOW_SCAN_UPLOAD=1"))

        let unauthorized = ScanResponse.interpret(
            status: 401, body: json(#"{"code":"unauthorized"}"#)
        )
        XCTAssertTrue(unauthorized.message.lowercased().contains("token"))
    }

    func testTokenNotConfigured() {
        let result = ScanResponse.interpret(
            status: 503, body: json(#"{"code":"token_not_configured"}"#)
        )
        XCTAssertTrue(result.message.contains("CARVER_SCAN_TOKEN"))
    }

    func testTooLargeBusyAndServerError() {
        XCTAssertEqual(
            ScanResponse.interpret(status: 413, body: json("{}")).kind,
            .failure
        )
        let busy = ScanResponse.interpret(
            status: 429,
            body: json(#"{"code":"busy"}"#),
            headers: ["Retry-After": "7"]
        )
        XCTAssertEqual(busy.kind, .retry)
        XCTAssertEqual(busy.code, "busy")
        XCTAssertTrue(busy.message.contains("7"))

        let carving = ScanResponse.interpret(
            status: 429,
            body: json(#"{"code":"carve_in_progress","message":"busy"}"#),
            headers: ["Retry-After": "5"]
        )
        XCTAssertEqual(carving.kind, .retry)
        XCTAssertEqual(carving.code, "carve_in_progress")
        XCTAssertTrue(carving.message.lowercased().contains("carving"))
        XCTAssertTrue(
            ScanResponse.interpret(status: 500, body: json("{}"))
                .message.lowercased().contains("log")
        )
    }

    func testUnknownStatusWithNonJSONDoesNotCrash() {
        let result = ScanResponse.interpret(
            status: 418, body: json("not json at all")
        )
        XCTAssertTrue(result.message.contains("418"))
    }

    func testBundleAndQualityCodes() {
        let crc = ScanResponse.interpret(
            status: 422, body: json(#"{"code":"crc_mismatch"}"#)
        )
        XCTAssertTrue(crc.message.lowercased().contains("checksum"))

        let flat = ScanResponse.interpret(
            status: 422, body: json(#"{"code":"relief_flat"}"#)
        )
        XCTAssertFalse(flat.message.isEmpty)

        let consent = ScanResponse.interpret(
            status: 422, body: json(#"{"code":"consent_required"}"#)
        )
        XCTAssertTrue(consent.message.lowercased().contains("consent"))
    }

    func testNetworkErrorMappings() {
        XCTAssertTrue(
            ScanResponse.interpret(error: URLError(.cannotFindHost))
                .message.lowercased().contains("host")
        )
        XCTAssertTrue(
            ScanResponse.interpret(error: URLError(.cannotConnectToHost))
                .message.lowercased().contains("same wi-fi")
        )
        XCTAssertEqual(
            ScanResponse.interpret(error: URLError(.timedOut)).kind,
            .retry
        )
        let offline = ScanResponse.interpret(error: URLError(.notConnectedToInternet))
        XCTAssertTrue(offline.message.contains("Settings"))
        XCTAssertTrue(offline.message.contains("Local Network"))
        XCTAssertTrue(
            ScanResponse.interpret(
                error: URLError(.appTransportSecurityRequiresSecureConnection)
            ).message.lowercased().contains("https")
        )
        XCTAssertTrue(
            ScanResponse.interpret(error: URLError(.badURL))
                .message.contains(String(URLError(.badURL).code.rawValue))
        )
    }

    func testTheTokenNeverAppearsInAnyMessage() {
        let token = "s3cret-token"
        var results: [ScanResult] = []
        results.append(ScanResponse.interpret(status: 201, body: json("{}")))
        for status in [401, 404, 413, 429, 422, 500, 503, 418] {
            results.append(ScanResponse.interpret(status: status, body: json("{}")))
        }
        for code in [
            URLError.Code.cannotFindHost,
            .cannotConnectToHost,
            .timedOut,
            .notConnectedToInternet,
            .appTransportSecurityRequiresSecureConnection,
            .badURL
        ] {
            results.append(ScanResponse.interpret(error: URLError(code)))
        }
        for result in results {
            XCTAssertFalse(result.message.contains(token))
        }
    }
}
