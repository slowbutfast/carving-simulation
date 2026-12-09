import Foundation

public enum HostURLError: Error, Equatable, LocalizedError {
    case invalid(String)

    public var errorDescription: String? {
        switch self {
        case .invalid(let message): return message
        }
    }
}

/// The Mac server's base URL.
///
/// Accepts only `http` or `https` addresses with a host, strips a trailing
/// slash and any path, and otherwise returns a message that says what to fix.
public enum HostURL {
    public static func parse(_ raw: String) throws -> URL {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            throw HostURLError.invalid(
                "Enter the Mac's address, for example http://192.168.1.20:8000"
            )
        }
        guard var components = URLComponents(string: trimmed) else {
            throw HostURLError.invalid("That is not a valid address.")
        }
        guard let scheme = components.scheme?.lowercased(),
              scheme == "http" || scheme == "https" else {
            throw HostURLError.invalid(
                "The address must start with http:// or https://"
            )
        }
        guard let host = components.host, !host.isEmpty else {
            throw HostURLError.invalid("The address is missing a host name.")
        }

        components.scheme = scheme
        components.host = host
        components.path = ""
        components.query = nil
        components.fragment = nil
        components.user = nil
        components.password = nil
        guard let url = components.url else {
            throw HostURLError.invalid("That address could not be normalised.")
        }
        return url
    }
}
