// swift-tools-version: 5.9
//
// CarverScanKit holds every decision that does not need a camera or a screen.
// It imports Foundation, simd, CoreVideo, AVFoundation, CoreGraphics and
// Security only, so `swift test` runs on a Mac with no phone and no Simulator.
// There are no package dependencies by design.

import PackageDescription

let package = Package(
    name: "CarverScanKit",
    platforms: [
        .iOS(.v17),
        .macOS(.v14)
    ],
    products: [
        .library(name: "CarverScanKit", targets: ["CarverScanKit"])
    ],
    targets: [
        .target(name: "CarverScanKit"),
        .testTarget(
            name: "CarverScanKitTests",
            dependencies: ["CarverScanKit"]
        )
    ]
)
