import CarverScanKit
import SwiftUI

struct CaptureScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var progress: Double {
        min(1, Double(model.frameCount) / Double(CaptureCollector.targetFrameCount))
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                preview
                panel
            }
            .navigationTitle("Capture")
        }
    }

    private var preview: some View {
        ZStack(alignment: .topLeading) {
            Group {
                if let image = model.previewImage {
                    image
                        .resizable()
                        .scaledToFill()
                } else {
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
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .clipped()
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Front camera preview")

            if model.diagnostics != nil {
                AlignmentChip(state: model.alignment)
                    .padding()
            }
        }
    }

    private var panel: some View {
        VStack(spacing: 12) {
            if let banner = model.banner {
                AutoSendBannerView(
                    banner: banner,
                    onRetry: banner.retryItem != nil ? { model.retryBannerSend() } : nil,
                    onDismiss: { model.dismissBanner() }
                )
            }

            Text(model.statusText)
                .font(.headline)
                .multilineTextAlignment(.center)
                .accessibilityAddTraits(.updatesFrequently)
                .accessibilityLabel("Capture status: \(model.statusText)")

            Text("\(model.frameCount) / \(CaptureCollector.targetFrameCount)")
                .font(.callout.monospaced())
                .accessibilityLabel("\(model.frameCount) of \(CaptureCollector.targetFrameCount) frames")

            ProgressView(value: progress)
                .animation(reduceMotion ? nil : .default, value: progress)
                .accessibilityLabel("Capture progress")

            Toggle("Auto-send to studio", isOn: $model.autoSend)
                .font(.subheadline)
                .disabled(model.isCapturing || model.sendingURL != nil)
            if let warning = model.autoSendWarning {
                Text(warning)
                    .font(.footnote)
                    .foregroundStyle(Color("StatusWarning"))
                    .multilineTextAlignment(.center)
            }

            captureButton
            if let reason = model.startDisabledReason {
                Text(reason)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
        }
        .padding(16)
        .background(.regularMaterial)
    }

    @ViewBuilder
    private var captureButton: some View {
        if model.isCapturing {
            Button("Cancel") {
                model.cancelCapture()
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
            .frame(maxWidth: .infinity, minHeight: 50)
            .accessibilityHint("Stops the current capture")
        } else if model.sendingURL != nil {
            HStack(spacing: 10) {
                ProgressView()
                Text("Sending...")
            }
            .frame(maxWidth: .infinity, minHeight: 50)
            .background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
            .accessibilityLabel("Sending capture to Mac")
        } else {
            Button("Start") {
                model.startCapture()
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .frame(maxWidth: .infinity, minHeight: 50)
            .disabled(!model.readiness.canStart)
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
                    .frame(minWidth: 32, minHeight: 32)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Dismiss banner")
        }
        .padding(12)
        .background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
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
