import ARKit
import AVFoundation
import CarverScanKit
import CoreVideo
import Foundation
import simd

/// Drives one `ARFaceTrackingConfiguration` session and copies each frame into
/// a `CandidateFrame` immediately. The `ARFrame` is never stored.
final class ARSessionDriver: NSObject, ARSessionDelegate {
    static var isSupported: Bool {
        ARFaceTrackingConfiguration.isSupported
    }

    let session = ARSession()
    var onFrame: ((CandidateFrame, CVPixelBuffer?) -> Void)?
    private(set) var lastDepthWasFiltered: Bool?

    var hasCameraPermission: Bool {
        AVCaptureDevice.authorizationStatus(for: .video) == .authorized
    }

    override init() {
        super.init()
        session.delegate = self
        session.delegateQueue = .main
    }

    func start() {
        guard Self.isSupported else { return }
        let configuration = ARFaceTrackingConfiguration()
        configuration.isLightEstimationEnabled = false
        session.run(
            configuration,
            options: [.resetTracking, .removeExistingAnchors]
        )
    }

    func stop() {
        session.pause()
    }

    func session(_ session: ARSession, didUpdate frame: ARFrame) {
        let faceAnchor = frame.anchors.compactMap { $0 as? ARFaceAnchor }.first
        let anchor = faceAnchor?.transform ?? matrix_identity_float4x4
        let tracked = faceAnchor?.isTracked ?? false
        let vertices = faceAnchor.map { Array($0.geometry.vertices) } ?? []

        guard let depthData = frame.capturedDepthData else {
            let candidate = CandidateFrame(
                width: 0,
                height: 0,
                depth: nil,
                intrinsics: nil,
                referenceWidth: nil,
                referenceHeight: nil,
                anchorWorldFromFace: anchor,
                cameraWorldFromCamera: frame.camera.transform,
                faceVertices: vertices,
                isTracked: tracked,
                depthTimestamp: frame.capturedDepthDataTimestamp
            )
            onFrame?(candidate, nil)
            return
        }

        let converted = DepthMapExtractor.float32DepthData(from: depthData)
        lastDepthWasFiltered = DepthMapExtractor.isFiltered(converted)
        guard let extracted = DepthMapExtractor.extract(from: converted.depthDataMap) else {
            return
        }
        let calibration = converted.cameraCalibrationData
        let reference = calibration?.intrinsicMatrixReferenceDimensions
        let candidate = CandidateFrame(
            width: extracted.width,
            height: extracted.height,
            dtype: .float32,
            depth: extracted.samples,
            intrinsics: calibration?.intrinsicMatrix,
            referenceWidth: reference.map { Int($0.width) },
            referenceHeight: reference.map { Int($0.height) },
            anchorWorldFromFace: anchor,
            cameraWorldFromCamera: frame.camera.transform,
            faceVertices: vertices,
            isTracked: tracked,
            depthTimestamp: frame.capturedDepthDataTimestamp
        )
        // `frame.capturedImage` is a pixel buffer, not the ARFrame; the preview
        // consumes it synchronously. Nothing below retains `frame`.
        onFrame?(candidate, frame.capturedImage)
    }
}
