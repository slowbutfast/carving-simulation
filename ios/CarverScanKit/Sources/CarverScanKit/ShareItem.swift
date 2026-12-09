import Foundation

/// The item handed to the system share sheet.
///
/// It is the saved file itself, so AirDrop and Files move exactly the bytes the
/// Mac's CLI imports; nothing is re-encoded or copied.
public struct CaptureShareItem {
    public let url: URL

    public init(capture: CaptureItem) {
        self.url = capture.url
    }

    public init(url: URL) {
        self.url = url
    }

    public var activityItems: [Any] {
        [url]
    }
}
