import Foundation
import XCTest

@testable import CarverScanKit

final class StubURLProtocol: URLProtocol {
    static var handler: ((URLRequest) -> (HTTPURLResponse, Data?))?
    static var requests: [URLRequest] = []

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    override func startLoading() {
        StubURLProtocol.requests.append(request)
        guard let handler = StubURLProtocol.handler else {
            client?.urlProtocol(
                self,
                didFailWithError: URLError(.cannotConnectToHost)
            )
            return
        }
        let (response, data) = handler(request)
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        if let data {
            client?.urlProtocol(self, didLoad: data)
        }
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

final class ScanClientTests: XCTestCase {
    private var session: URLSession!

    override func setUp() {
        super.setUp()
        StubURLProtocol.requests = []
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        session = URLSession(configuration: configuration)
    }

    override func tearDown() {
        session.invalidateAndCancel()
        StubURLProtocol.handler = nil
        StubURLProtocol.requests = []
        super.tearDown()
    }

    private func temporaryCapture() throws -> URL {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(
            at: directory, withIntermediateDirectories: true
        )
        let url = directory.appendingPathComponent("capture.cscn")
        try Data("bundle-bytes".utf8).write(to: url)
        return url
    }

    private func bodyData(_ request: URLRequest) -> Data? {
        if let body = request.httpBody { return body }
        guard let stream = request.httpBodyStream else { return nil }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 1_024)
        while stream.hasBytesAvailable {
            let read = buffer.withUnsafeMutableBytes { raw -> Int in
                guard let pointer = raw.bindMemory(to: UInt8.self).baseAddress else {
                    return 0
                }
                return stream.read(pointer, maxLength: 1_024)
            }
            if read <= 0 { break }
            data.append(contentsOf: buffer[0..<read])
        }
        return data
    }

    func testRequestShape() throws {
        let fileURL = try temporaryCapture()
        let token = "s3cret-token"
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: token, session: session)

        StubURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertEqual(
                request.url?.absoluteString,
                "http://my-mac.local:8000/api/scans"
            )
            XCTAssertEqual(
                request.value(forHTTPHeaderField: "Content-Type"),
                "application/octet-stream"
            )
            XCTAssertEqual(
                request.value(forHTTPHeaderField: "X-Scan-Token"),
                token
            )
            XCTAssertEqual(request.timeoutInterval, 180, accuracy: 0.001)
            if let body = self.bodyData(request) {
                XCTAssertEqual(body, Data("bundle-bytes".utf8))
            }
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 201,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            let payload = Data(
                #"{"id":"scan_1","path":"/presets/scan_1.stl","metrics":{}}"#.utf8
            )
            return (response, payload)
        }

        let expectation = expectation(description: "send")
        client.send(fileURL: fileURL) { result in
            XCTAssertTrue(result.isSuccess)
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
    }

    func testNoAutomaticRetryOn429() throws {
        let fileURL = try temporaryCapture()
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: "s3cret-token", session: session)

        StubURLProtocol.handler = { request in
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 429,
                httpVersion: "HTTP/1.1",
                headerFields: ["Retry-After": "1"]
            )!
            return (response, Data(#"{"code":"busy"}"#.utf8))
        }

        let expectation = expectation(description: "one attempt")
        client.send(fileURL: fileURL) { result in
            XCTAssertEqual(result.kind, .retry)
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
        XCTAssertEqual(StubURLProtocol.requests.count, 1)
    }

    func testHealthCheckReadyWhenUploadEnabled() throws {
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: "should-not-be-sent", session: session)

        StubURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "GET")
            XCTAssertEqual(
                request.url?.absoluteString,
                "http://my-mac.local:8000/api/health"
            )
            XCTAssertEqual(request.timeoutInterval, 5, accuracy: 0.001)
            XCTAssertNil(request.value(forHTTPHeaderField: "X-Scan-Token"))
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 200,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            let payload = Data(#"{"status":"ok","scan_upload_enabled":true}"#.utf8)
            return (response, payload)
        }

        let expectation = expectation(description: "health ready")
        client.checkHealth { result in
            XCTAssertEqual(result.kind, .ready)
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
    }

    func testHealthCheckWarnsWhenUploadDisabled() throws {
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: "", session: session)

        StubURLProtocol.handler = { request in
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 200,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            let payload = Data(#"{"status":"ok","scan_upload_enabled":false}"#.utf8)
            return (response, payload)
        }

        let expectation = expectation(description: "health upload disabled")
        client.checkHealth { result in
            XCTAssertEqual(result.kind, .uploadDisabled)
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
    }

    func testHealthCheckUnreachableOnNetworkError() throws {
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: "", session: session)
        StubURLProtocol.handler = nil

        let expectation = expectation(description: "health unreachable")
        client.checkHealth { result in
            XCTAssertEqual(result.kind, .unreachable)
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
    }

    func testHealthCheckUnreachableOnNon200() throws {
        let host = try XCTUnwrap(URL(string: "http://my-mac.local:8000"))
        let client = ScanClient(host: host, token: "", session: session)

        StubURLProtocol.handler = { request in
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 502,
                httpVersion: "HTTP/1.1",
                headerFields: nil
            )!
            return (response, Data())
        }

        let expectation = expectation(description: "health non-200")
        client.checkHealth { result in
            XCTAssertEqual(result.kind, .unreachable)
            XCTAssertTrue(result.message.contains("502"))
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 5)
    }

    func testCancelledErrorMapsToCancelledRetry() {
        let result = ScanResponse.interpret(error: URLError(.cancelled))
        XCTAssertEqual(result.kind, .retry)
        XCTAssertEqual(result.code, "cancelled")
        XCTAssertEqual(result.message, "Send cancelled.")
    }
}
