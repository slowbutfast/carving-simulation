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
            .sheet(
                isPresented: Binding(
                    get: { model.result != nil },
                    set: { if !$0 { model.result = nil } }
                )
            ) {
                if let result = model.result {
                    ResultSheet(result: result)
                }
            }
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
