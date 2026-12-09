import XCTest

@testable import CarverScanKit

final class HostURLTests: XCTestCase {
    func testValidHostsAreAcceptedAndNormalised() throws {
        XCTAssertEqual(
            try HostURL.parse("http://my-mac.local:8000/").absoluteString,
            "http://my-mac.local:8000"
        )
        XCTAssertEqual(
            try HostURL.parse("http://192.168.1.20:8000").absoluteString,
            "http://192.168.1.20:8000"
        )
        XCTAssertEqual(
            try HostURL.parse("https://scan.example.com").absoluteString,
            "https://scan.example.com"
        )
    }

    func testPathAndTrailingSlashAreStripped() throws {
        let url = try HostURL.parse("http://my-mac.local:8000/some/path/?a=1")
        XCTAssertEqual(url.absoluteString, "http://my-mac.local:8000")
    }

    func testInvalidHostsAreRejectedWithAMessage() {
        for raw in [
            "my-mac.local:8000",
            "ftp://host",
            "",
            "http://",
            "   "
        ] {
            XCTAssertThrowsError(try HostURL.parse(raw)) { error in
                let message = (error as? LocalizedError)?.errorDescription ?? ""
                XCTAssertFalse(message.isEmpty, raw)
            }
        }
    }

    func testSchemeMustBeHTTPOrHTTPS() {
        XCTAssertThrowsError(try HostURL.parse("file:///tmp/server"))
    }
}
