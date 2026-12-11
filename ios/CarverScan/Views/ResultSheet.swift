import CarverScanKit
import SwiftUI
import UIKit

struct ResultSheet: View {
    let result: ScanResult

    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Label(
                        result.isSuccess ? "Sent" : "Not sent",
                        systemImage: result.isSuccess
                            ? "checkmark.circle.fill"
                            : "xmark.octagon.fill"
                    )
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(
                        result.isSuccess ? Color("StatusSuccess") : Color("StatusError")
                    )

                    Text(result.message)
                        .font(.body)
                        .fixedSize(horizontal: false, vertical: true)

                    if let metrics = result.metrics {
                        metricsGrid(metrics)
                    }

                    if let id = result.id {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Preset id")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text(id)
                                .font(.callout.monospaced())
                                .textSelection(.enabled)
                        }
                    }

                    if result.isSuccess {
                        Text("If Auto-carve is on in the studio, carving starts automatically; otherwise reload the studio to see the new preset.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    } else if result.kind != .retry {
                        Button("Open Settings") {
                            if let url = URL(string: UIApplication.openSettingsURLString) {
                                openURL(url)
                            }
                        }
                        .buttonStyle(.bordered)
                    }

                    Button("Done") { dismiss() }
                        .buttonStyle(.borderedProminent)
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .padding(20)
            }
            .navigationTitle("Result")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private func metricsGrid(_ metrics: ScanMetrics) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 20, verticalSpacing: 8) {
            metricRow("Coverage", metrics.coverage.map { String(format: "%.2f", $0) })
            metricRow("Relief", metrics.reliefMM.map { String(format: "%.1f mm", $0) })
            metricRow("Frames", metrics.frames.map(String.init))
            metricRow("Faces", metrics.faces.map { $0.formatted() })
            metricRow("Hausdorff", metrics.hausdorffMaxMM.map { String(format: "%.2f mm", $0) })
        }
        .padding(12)
        .background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
    }

    private func metricRow(_ label: String, _ value: String?) -> some View {
        GridRow {
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(value ?? "—")
                .font(.callout.monospaced())
        }
    }
}
