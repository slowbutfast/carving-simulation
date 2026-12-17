import CarverScanKit
import SwiftUI

struct CapturesList: View {
    @EnvironmentObject private var model: AppModel
    @State private var pendingDelete: CaptureItem?

    var body: some View {
        NavigationStack {
            List {
                if model.captures.isEmpty {
                    Section {
                        Text("No captures yet. Capture a face and it will appear here.")
                            .foregroundStyle(.secondary)
                    }
                } else if let reason = sendDisabledReason {
                    Section {
                        HStack(spacing: 12) {
                            Label(reason, systemImage: "info.circle")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                            if model.sendingURL != nil {
                                Spacer()
                                Button("Cancel") {
                                    model.cancelSend()
                                }
                                .buttonStyle(.borderless)
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(Color("StatusError"))
                            }
                        }
                    }
                }
                ForEach(model.captures, id: \.url) { item in
                    row(item)
                        .swipeActions(edge: .trailing) {
                            Button(role: .destructive) {
                                pendingDelete = item
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                }
            }
            .navigationTitle("Captures")
            .refreshable { model.refreshCaptures() }
            .confirmationDialog(
                "Delete this capture?",
                isPresented: Binding(
                    get: { pendingDelete != nil },
                    set: { if !$0 { pendingDelete = nil } }
                ),
                titleVisibility: .visible
            ) {
                Button("Delete", role: .destructive) {
                    if let item = pendingDelete {
                        model.delete(item)
                        pendingDelete = nil
                    }
                }
                Button("Cancel", role: .cancel) { pendingDelete = nil }
            } message: {
                Text("A capture cannot be recreated once the face is gone.")
            }
        }
    }

    private func row(_ item: CaptureItem) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 6) {
                ViewThatFits(in: .horizontal) {
                    HStack {
                        Text(item.capturedAt.formatted(date: .abbreviated, time: .shortened))
                            .font(.body)
                        Spacer()
                        Text(item.sendState.label)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.capturedAt.formatted(date: .abbreviated, time: .shortened))
                            .font(.body)
                        Text(item.sendState.label)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                HStack {
                    Text(item.expression)
                        .font(.callout)
                    Spacer()
                    Text(sizeText(item.sizeBytes))
                        .font(.caption.monospaced())
                        .foregroundStyle(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel(
                "\(item.capturedAt.formatted(date: .abbreviated, time: .shortened)), \(item.expression), \(sizeText(item.sizeBytes)), \(item.sendState.label)"
            )

            HStack(spacing: 16) {
                if model.sendingURL == item.url {
                    HStack(spacing: 8) {
                        ProgressView()
                        Button("Cancel") {
                            model.cancelSend()
                        }
                        .buttonStyle(.borderless)
                        .foregroundStyle(Color("StatusError"))
                        .frame(minWidth: 44, minHeight: 44, alignment: .leading)
                    }
                } else {
                    Button {
                        model.send(item)
                    } label: {
                        Label("Send", systemImage: "paperplane")
                            .frame(minWidth: 44, minHeight: 44, alignment: .leading)
                    }
                    // Borderless keeps each control's tap to itself: with the
                    // default style a List row fires every button in it at once,
                    // so Send would also open the share sheet.
                    .buttonStyle(.borderless)
                    .disabled(model.sendingURL != nil || sendDisabledReason != nil)
                }

                ShareLink(item: item.url) {
                    Label("Share", systemImage: "square.and.arrow.up")
                        .frame(minWidth: 44, minHeight: 44, alignment: .leading)
                }
                .buttonStyle(.borderless)
            }
        }
        .padding(.vertical, 4)
    }

    private var sendDisabledReason: String? {
        if model.sendingURL != nil {
            return "Another send is in progress."
        }
        if let hostError = model.hostError {
            return hostError
        }
        if model.host.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return "Enter the Mac's address in Settings."
        }
        if model.token.isEmpty {
            return "Enter the scan token in Settings."
        }
        return nil
    }

    private func sizeText(_ bytes: Int) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
    }
}
