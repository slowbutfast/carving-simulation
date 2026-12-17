import CarverScanKit
import SwiftUI
import UIKit

struct CaptureScreen: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        CaptureScreenContent(
            previewImage: model.previewImage,
            diagnosticsPresent: model.diagnostics != nil,
            alignment: model.alignment,
            banner: model.banner,
            statusText: model.statusText,
            frameCount: model.frameCount,
            isCapturing: model.isCapturing,
            isSending: model.sendingURL != nil,
            canStart: model.readiness.canStart,
            autoSend: $model.autoSend,
            autoSendWarning: model.autoSendWarning,
            startDisabledReason: model.startDisabledReason,
            onStart: { model.startCapture() },
            onCancel: { model.cancelCapture() },
            onCancelSend: { model.cancelSend() },
            onRetryBanner: { model.retryBannerSend() },
            onDismissBanner: { model.dismissBanner() }
        )
    }
}

struct CaptureScreenContent: View {
    let previewImage: Image?
    let diagnosticsPresent: Bool
    let alignment: AlignmentState
    let banner: AutoSendBanner?
    let statusText: String
    let frameCount: Int
    let isCapturing: Bool
    let isSending: Bool
    let canStart: Bool
    @Binding var autoSend: Bool
    let autoSendWarning: String?
    let startDisabledReason: String?
    let onStart: () -> Void
    let onCancel: () -> Void
    let onCancelSend: () -> Void
    let onRetryBanner: () -> Void
    let onDismissBanner: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var progress: Double {
        min(1, Double(frameCount) / Double(CaptureCollector.targetFrameCount))
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                preview
                panel
                    .layoutPriority(1)
            }
            .navigationTitle("Capture")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var preview: some View {
        // Color.clear takes strictly the remaining space above `panel`. Keeping
        // `.scaledToFill()` inside `.overlay` prevents a portrait camera frame
        // from reporting its aspect-filled height back to the VStack and pushing
        // `panel` underneath the tab bar.
        Color.clear
            .overlay {
                if let image = previewImage {
                    image
                        .resizable()
                        .scaledToFill()
                } else {
                    ZStack {
                        Color(uiColor: .secondarySystemBackground)
                        VStack(spacing: 8) {
                            Image(systemName: "faceid")
                                .font(.largeTitle)
                            Text("The front camera preview appears here")
                                .font(.footnote)
                                .multilineTextAlignment(.center)
                        }
                        .foregroundStyle(.secondary)
                        .padding()
                    }
                }
            }
            .clipped()
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Front camera preview")
            .overlay(alignment: .topLeading) {
                if diagnosticsPresent {
                    AlignmentChip(state: alignment)
                        .padding(12)
                }
            }
            .overlay(alignment: .bottom) {
                if let banner {
                    AutoSendBannerView(
                        banner: banner,
                        onRetry: banner.retryItem != nil ? onRetryBanner : nil,
                        onDismiss: onDismissBanner
                    )
                    .padding(12)
                }
            }
    }

    private var panel: some View {
        VStack(spacing: 0) {
            Divider()
            ViewThatFits(in: .vertical) {
                panelContent
                ScrollView {
                    panelContent
                }
            }
        }
        .background(.regularMaterial, ignoresSafeAreaEdges: .bottom)
    }

    private var panelContent: some View {
        VStack(spacing: 10) {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    statusLabel
                    Spacer(minLength: 8)
                    frameCounterLabel
                }
                VStack(alignment: .leading, spacing: 4) {
                    statusLabel
                    frameCounterLabel
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }

            ProgressView(value: progress)
                .animation(reduceMotion ? nil : .default, value: progress)
                .accessibilityLabel("Capture progress")

            Toggle("Auto-send to studio", isOn: $autoSend)
                .font(.subheadline)
                .disabled(isCapturing || isSending)

            if let warning = autoSendWarning {
                Text(warning)
                    .font(.footnote)
                    .foregroundStyle(Color("StatusWarning"))
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }

            captureButton

            if let reason = startDisabledReason {
                Text(reason)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
    }

    private var statusLabel: some View {
        Text(statusText)
            .font(.headline)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.updatesFrequently)
            .accessibilityLabel("Capture status: \(statusText)")
    }

    private var frameCounterLabel: some View {
        Text("\(frameCount) / \(CaptureCollector.targetFrameCount)")
            .font(.callout.monospaced())
            .foregroundStyle(.secondary)
            .fixedSize()
            .accessibilityLabel("\(frameCount) of \(CaptureCollector.targetFrameCount) frames")
    }

    @ViewBuilder
    private var captureButton: some View {
        if isCapturing {
            Button(action: onCancel) {
                Text("Cancel")
                    .font(.headline)
                    .frame(maxWidth: .infinity, minHeight: 28)
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.roundedRectangle(radius: 12))
            .controlSize(.large)
            .accessibilityHint("Stops the current capture")
        } else if isSending {
            HStack(spacing: 10) {
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Sending...")
                        .font(.headline)
                }
                .frame(maxWidth: .infinity, minHeight: 50)
                .background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
                .accessibilityLabel("Sending capture to Mac")

                Button(action: onCancelSend) {
                    Text("Cancel")
                        .font(.headline)
                        .frame(minHeight: 28)
                }
                .buttonStyle(.bordered)
                .buttonBorderShape(.roundedRectangle(radius: 12))
                .controlSize(.large)
                .accessibilityHint("Cancels the active upload")
            }
        } else {
            Button(action: onStart) {
                Text("Start")
                    .font(.headline)
                    .frame(maxWidth: .infinity, minHeight: 28)
            }
            .buttonStyle(.borderedProminent)
            .buttonBorderShape(.roundedRectangle(radius: 12))
            .controlSize(.large)
            .disabled(!canStart)
            .accessibilityHint("Starts a face capture")
        }
    }
}

struct AutoSendBannerView: View {
    let banner: AutoSendBanner
    let onRetry: (() -> Void)?
    let onDismiss: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: symbol)
                .foregroundStyle(tint)
                .font(.title3)
                .padding(.top, 2)

            VStack(alignment: .leading, spacing: 4) {
                Text(banner.title)
                    .font(.subheadline.weight(.semibold))
                Text(banner.message)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let onRetry {
                    Button("Retry Send", action: onRetry)
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .padding(.top, 2)
                }
            }

            Spacer(minLength: 4)

            Button(action: onDismiss) {
                Image(systemName: "xmark")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Dismiss banner")
        }
        .padding(.leading, 12)
        .padding(.trailing, 4)
        .padding(.vertical, 10)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
        .overlay(
            RoundedRectangle(cornerRadius: 14)
                .strokeBorder(Color("Border").opacity(0.45), lineWidth: 0.5)
        )
        .shadow(color: .black.opacity(0.22), radius: 8, y: 4)
        .accessibilityElement(children: .contain)
    }

    private var tint: Color {
        switch banner.kind {
        case .success: return Color("StatusSuccess")
        case .rejected: return Color("StatusWarning")
        case .failure: return Color("StatusError")
        }
    }

    private var symbol: String {
        switch banner.kind {
        case .success: return "checkmark.circle.fill"
        case .rejected: return "exclamationmark.triangle.fill"
        case .failure: return "xmark.octagon.fill"
        }
    }
}

struct AlignmentChip: View {
    let state: AlignmentState

    var body: some View {
        Label {
            Text(state.chipTitle)
        } icon: {
            // Only the symbol is tinted: the label sits on a translucent material
            // over live video, where a status colour's contrast is not guaranteed.
            Image(systemName: symbol).foregroundStyle(tint)
        }
        .font(.footnote.weight(.semibold))
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(.ultraThinMaterial, in: Capsule())
        .accessibilityLabel(state.message)
    }

    private var tint: Color {
        switch state {
        case .aligned: return Color("StatusSuccess")
        case .probablyMirrored, .inconclusive: return Color("StatusWarning")
        case .noDepth: return Color("StatusError")
        }
    }

    private var symbol: String {
        switch state {
        case .aligned: return "checkmark.circle.fill"
        case .probablyMirrored: return "exclamationmark.triangle.fill"
        case .inconclusive: return "questionmark.circle.fill"
        case .noDepth: return "camera.metering.unknown"
        }
    }
}

#if DEBUG
private enum CaptureScreenPreviewFixtures {
    /// Generates a portrait 9:16 image matching ARKit TrueDepth preview proportions
    /// so Xcode Canvas exercises the exact `.scaledToFill()` layout path.
    static var portraitPreviewImage: Image {
        let size = CGSize(width: 540, height: 960)
        let renderer = UIGraphicsImageRenderer(size: size)
        let uiImage = renderer.image { context in
            let cgContext = context.cgContext
            let colors = [
                UIColor(red: 0.08, green: 0.10, blue: 0.16, alpha: 1).cgColor,
                UIColor(red: 0.16, green: 0.18, blue: 0.24, alpha: 1).cgColor,
            ] as CFArray
            if let gradient = CGGradient(
                colorsSpace: CGColorSpaceCreateDeviceRGB(),
                colors: colors,
                locations: [0, 1]
            ) {
                cgContext.drawLinearGradient(
                    gradient,
                    start: .zero,
                    end: CGPoint(x: 0, y: size.height),
                    options: []
                )
            }
            UIColor.white.withAlphaComponent(0.14).setFill()
            cgContext.fillEllipse(in: CGRect(x: 150, y: 240, width: 240, height: 320))
        }
        return Image(uiImage: uiImage)
    }

    static var sampleItem: CaptureItem {
        CaptureItem(
            url: URL(fileURLWithPath: "/tmp/sample.cscn"),
            capturedAt: Date(),
            expression: "neutral",
            sizeBytes: 1_240_000,
            sendState: .failed
        )
    }
}

#Preview("Idle") {
    TabView {
        CaptureScreenContent(
            previewImage: nil,
            diagnosticsPresent: false,
            alignment: .noDepth,
            banner: nil,
            statusText: "Ready",
            frameCount: 0,
            isCapturing: false,
            isSending: false,
            canStart: true,
            autoSend: .constant(true),
            autoSendWarning: nil,
            startDisabledReason: nil,
            onStart: {},
            onCancel: {},
            onCancelSend: {},
            onRetryBanner: {},
            onDismissBanner: {}
        )
        .tabItem { Label("Capture", systemImage: "camera") }
    }
}

#Preview("Capturing") {
    TabView {
        CaptureScreenContent(
            previewImage: CaptureScreenPreviewFixtures.portraitPreviewImage,
            diagnosticsPresent: true,
            alignment: .aligned,
            banner: nil,
            statusText: "Hold steady",
            frameCount: 18,
            isCapturing: true,
            isSending: false,
            canStart: true,
            autoSend: .constant(true),
            autoSendWarning: nil,
            startDisabledReason: nil,
            onStart: {},
            onCancel: {},
            onCancelSend: {},
            onRetryBanner: {},
            onDismissBanner: {}
        )
        .tabItem { Label("Capture", systemImage: "camera") }
    }
}

#Preview("Auto-send Success") {
    TabView {
        CaptureScreenContent(
            previewImage: CaptureScreenPreviewFixtures.portraitPreviewImage,
            diagnosticsPresent: true,
            alignment: .aligned,
            banner: AutoSendBanner(
                kind: .success,
                title: "Sent to studio",
                message: "scan_20261211_neutral sent. Carving starts automatically when Auto-carve is on.",
                retryItem: nil
            ),
            statusText: "Ready",
            frameCount: 30,
            isCapturing: false,
            isSending: false,
            canStart: true,
            autoSend: .constant(true),
            autoSendWarning: nil,
            startDisabledReason: nil,
            onStart: {},
            onCancel: {},
            onCancelSend: {},
            onRetryBanner: {},
            onDismissBanner: {}
        )
        .tabItem { Label("Capture", systemImage: "camera") }
    }
}

#Preview("Auto-send Failed (Retry)") {
    TabView {
        CaptureScreenContent(
            previewImage: CaptureScreenPreviewFixtures.portraitPreviewImage,
            diagnosticsPresent: true,
            alignment: .aligned,
            banner: AutoSendBanner(
                kind: .failure,
                title: "Auto-send failed",
                message: "Cannot find the Mac by that host name. Check the address in Settings.",
                retryItem: CaptureScreenPreviewFixtures.sampleItem
            ),
            statusText: "Send failed",
            frameCount: 30,
            isCapturing: false,
            isSending: false,
            canStart: true,
            autoSend: .constant(true),
            autoSendWarning: nil,
            startDisabledReason: nil,
            onStart: {},
            onCancel: {},
            onCancelSend: {},
            onRetryBanner: {},
            onDismissBanner: {}
        )
        .tabItem { Label("Capture", systemImage: "camera") }
    }
}

#Preview("Disabled & Warnings") {
    TabView {
        CaptureScreenContent(
            previewImage: nil,
            diagnosticsPresent: false,
            alignment: .noDepth,
            banner: nil,
            statusText: "Ready",
            frameCount: 0,
            isCapturing: false,
            isSending: false,
            canStart: false,
            autoSend: .constant(true),
            autoSendWarning: "Enter a valid Mac address in Settings to auto-send.",
            startDisabledReason: "Turn on consent in Settings before capturing.",
            onStart: {},
            onCancel: {},
            onCancelSend: {},
            onRetryBanner: {},
            onDismissBanner: {}
        )
        .tabItem { Label("Capture", systemImage: "camera") }
    }
}
#endif
