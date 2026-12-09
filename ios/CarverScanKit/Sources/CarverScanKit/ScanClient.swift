import Foundation

public enum ScanClientError: Error, LocalizedError {
    case cannotBuildRequest

    public var errorDescription: String? {
        switch self {
        case .cannotBuildRequest: return "The upload request could not be built."
        }
    }
}

/// Builds and runs the one upload the app makes.
///
/// `uploadTask(with:fromFile:)` streams the saved file, the request timeout is
/// 180 seconds because the Mac takes 10-30 s, and there is no automatic retry:
/// a 429 is the user's cue to press Send again.
public final class ScanClient {
    public static let timeout: TimeInterval = 180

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

    public func send(
        fileURL: URL,
        completion: @escaping (ScanResult) -> Void
    ) {
        let request: URLRequest
        do {
            request = try makeRequest(fileURL: fileURL)
        } catch {
            completion(
                ScanResult(kind: .failure, message: error.localizedDescription)
            )
            return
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
    }
}
