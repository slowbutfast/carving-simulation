import CarverScanKit
import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var showToken = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Mac") {
                    TextField("http://192.168.1.20:8000", text: $model.host)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                        .font(.callout.monospaced())
                    if let error = model.hostError {
                        Label(error, systemImage: "exclamationmark.triangle.fill")
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }

                    Button {
                        model.testConnection()
                    } label: {
                        HStack(spacing: 8) {
                            if model.isTestingConnection {
                                ProgressView()
                                Text("Testing connection...")
                            } else {
                                Label("Test connection", systemImage: "network")
                            }
                        }
                    }
                    .disabled(
                        model.isTestingConnection
                            || model.host.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                            || model.hostError != nil
                    )

                    if let status = model.connectionStatus {
                        Label(status.message, systemImage: connectionSymbol(for: status.kind))
                            .font(.footnote)
                            .foregroundStyle(connectionTint(for: status.kind))
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    if showToken {
                        TextField("Scan token", text: $model.token)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .font(.callout.monospaced())
                    } else {
                        SecureField("Scan token", text: $model.token)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .font(.callout.monospaced())
                    }
                    Toggle("Show token", isOn: $showToken)
                    if let feedback = model.tokenFeedback {
                        Label(
                            feedback,
                            systemImage: model.tokenFeedbackIsError
                                ? "exclamationmark.triangle.fill"
                                : "checkmark.circle.fill"
                        )
                        .font(.footnote)
                        .foregroundStyle(
                            model.tokenFeedbackIsError
                                ? Color("StatusError")
                                : Color("StatusSuccess")
                        )
                    }
                    if model.tokenFeedbackIsError {
                        Button("Retry saving token") { model.saveToken() }
                    }
                    Toggle("Auto-send after capture", isOn: $model.autoSend)
                    Text("When on, finished captures save locally first and then upload immediately. Sends are rejected if the studio is still carving a previous scan.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Subject") {
                    TextField("Name", text: $model.subject)
                    TextField("Expression (optional)", text: $model.expression)
                }

                Section("Consent") {
                    Toggle(
                        "The subject of this scan is me, or has given permission",
                        isOn: $model.consent
                    )
                    Text("Consent must be on before Start is enabled. It is written into every capture bundle as true.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section {
                    Toggle("Depth is mirrored", isOn: $model.depthMirrored)
                    Text("Leave this off for the first capture. Turn it on only if the sticker check shows the depth map is mirrored; the app never changes it by itself.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                } header: {
                    Text("Depth")
                }

                Section("Diagnostics") {
                    NavigationLink("Measured values") {
                        DiagnosticsView()
                    }
                }

                Section("About") {
                    Text("Captures stay in this app's Documents folder, protected and excluded from backup, until you delete them. The app asks for Camera and Local Network only and makes no network request except the send you start.")
                        .font(.footnote)
                }
            }
            .navigationTitle("Settings")
        }
    }

    private func connectionSymbol(for kind: HealthCheckResult.Kind) -> String {
        switch kind {
        case .ready: return "checkmark.circle.fill"
        case .uploadDisabled: return "exclamationmark.triangle.fill"
        case .unreachable: return "xmark.octagon.fill"
        }
    }

    private func connectionTint(for kind: HealthCheckResult.Kind) -> Color {
        switch kind {
        case .ready: return Color("StatusSuccess")
        case .uploadDisabled: return Color("StatusWarning")
        case .unreachable: return Color("StatusError")
        }
    }
}
