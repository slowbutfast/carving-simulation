import CarverScanKit
import SwiftUI

@main
struct CarverScanApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            TabView {
                CaptureScreen()
                    .tabItem { Label("Capture", systemImage: "camera") }
                CapturesList()
                    .tabItem { Label("Captures", systemImage: "square.stack.3d.up") }
                SettingsView()
                    .tabItem { Label("Settings", systemImage: "gearshape") }
            }
            // The result sheet lives on the TabView, not on one tab: Send is
            // tapped on the Captures tab, and a sheet attached to an
            // off-screen tab never presents.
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
            .environmentObject(model)
        }
    }
}
