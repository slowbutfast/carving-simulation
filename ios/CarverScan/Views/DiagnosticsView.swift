import CarverScanKit
import SwiftUI

struct DiagnosticsView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        List {
            if let snapshot = model.diagnostics {
                Section("Hardware and gate") {
                    ForEach(Array(snapshot.lines.enumerated()), id: \.offset) { _, line in
                        Text(line)
                            .font(.callout.monospaced())
                    }
                }
                Section("Alignment") {
                    Text(model.alignment.chipTitle)
                        .font(.headline)
                    Text(model.alignment.message)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            } else {
                Section {
                    Text("No depth frame yet. Start a capture to fill this screen.")
                        .foregroundStyle(.secondary)
                }
            }

            Section {
                Text("No token, host or subject value is shown here, and this screen writes nothing to disk.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .navigationTitle("Diagnostics")
    }
}
