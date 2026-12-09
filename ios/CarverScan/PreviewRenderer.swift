import CarverScanKit
import CoreImage
import CoreVideo
import SwiftUI

/// Renders the front camera image for the capture screen.
///
/// It is display-only: mirroring and orientation here never touch a value that
/// goes into the capture bundle. Updates are throttled to ten per second.
final class PreviewRenderer {
    private let context = CIContext()
    private var lastRendered = Date.distantPast

    func image(from pixelBuffer: CVPixelBuffer) -> Image? {
        let now = Date()
        guard now.timeIntervalSince(lastRendered) >= 0.1 else { return nil }
        lastRendered = now

        let source = CIImage(cvPixelBuffer: pixelBuffer)
        guard let cgImage = context.createCGImage(source, from: source.extent) else {
            return nil
        }
        // Selfie-style presentation only; the bundle gets the unmirrored data.
        return Image(decorative: cgImage, scale: 1, orientation: .leftMirrored)
    }
}
