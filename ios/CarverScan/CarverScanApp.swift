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
            .environmentObject(model)
        }
    }
}
