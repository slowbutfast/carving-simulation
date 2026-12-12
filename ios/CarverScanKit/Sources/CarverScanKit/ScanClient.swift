import Foundation

public enum ScanClientError: Error, LocalizedError {
    case cannotBuildRequest

    public var errorDescription: String? {
        switch self {
        case .cannotBuildRequest: return "The upload request could not be built."
        }
    }
}

public struct HealthCheckResult: Equatable {
    public enum Kind: Equatable {
        case ready
        case uploadDisabled
        case unreachable
    }

    public let kind: Kind
    public let message: String

    public init(kind: Kind, message: String) {
        self.kind = kind
        self.message = message
    }
}

/// Builds and runs the uploads and health checks the app makes.
///
/// `uploadTask(with:fromFile:)` streams the saved file, the request timeout is
/// 180 seconds because the Mac takes 10-30 s, and there is no automatic retry:
/// a 429 is the user's cue to press Send again.
public final class ScanClient {
    public static let timeout: TimeInterval = 180
    public static let healthTimeout: TimeInterval = 5

    public let host: URL
    public let token: String
    public let session: URLSession

    public init(
        host: URL,
        token: String,
        session: URLSession = .shared
    ) {
        self.host = host
        self.token = token
        self.session = session
    }

    public func makeRequest(fileURL: URL) throws -> URLRequest {
        let url = host.appendingPathComponent("api/scans")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = Self.timeout
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        request.setValue(token, forHTTPHeaderField: "X-Scan-Token")
        return request
    }

    public func makeHealthRequest() -> URLRequest {
        let url = host.appendingPathComponent("api/health")
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.timeoutInterval = Self.healthTimeout
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        return request
    }

    @discardableResult
    public func checkHealth(
        completion: @escaping (HealthCheckResult) -> Void
    ) -> URLSessionDataTask {
        let request = makeHealthRequest()
        let task = session.dataTask(with: request) { [host] data, response, error in
            if let error {
                let interpreted = ScanResponse.interpret(error: error)
                completion(HealthCheckResult(kind: .unreachable, message: interpreted.message))
                return
            }
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard status == 200 else {
                let label = host.host ?? "that address"
                completion(
                    HealthCheckResult(
                        kind: .unreachable,
                        message: "The server at \(label) answered HTTP \(status) instead of Carver Studio."
                    )
                )
                return
            }
            let object = (try? JSONSerialization.jsonObject(with: data ?? Data())) as? [String: Any]
            guard (object?["status"] as? String) == "ok" else {
                completion(
                    HealthCheckResult(
                        kind: .unreachable,
                        message: "That address answered, but it does not look like Carver Studio."
                    )
                )
                return
            }
            if (object?["scan_upload_enabled"] as? Bool) == true {
                completion(
                    HealthCheckResult(
                        kind: .ready,
                        message: "Connected to Carver Studio. Scan upload is enabled."
                    )
                )
            } else {
                completion(
                    HealthCheckResult(
                        kind: .uploadDisabled,
                        message: "Reached Carver Studio, but scan upload is off. Start uvicorn with CARVER_ALLOW_SCAN_UPLOAD=1 and CARVER_SCAN_TOKEN."
                    )
                )
            }
        }
        task.resume()
        return task
    }

    @discardableResult
    public func send(
        fileURL: URL,
        completion: @escaping (ScanResult) -> Void
    ) -> URLSessionUploadTask? {
        let request: URLRequest
        do {
            request = try makeRequest(fileURL: fileURL)
        } catch {
            completion(
                ScanResult(kind: .failure, message: error.localizedDescription)
            )
            return nil
        }

        let task = session.uploadTask(with: request, fromFile: fileURL) {
            data, response, error in
            if let error {
                completion(ScanResponse.interpret(error: error))
                return
            }
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            var headers: [String: String] = [:]
            if let http = response as? HTTPURLResponse {
                for (key, value) in http.allHeaderFields {
                    headers[String(describing: key)] = String(describing: value)
                }
            }
            completion(
                ScanResponse.interpret(
                    status: status,
                    body: data ?? Data(),
                    headers: headers
                )
            )
        }
        task.resume()
        return task
    }
}
