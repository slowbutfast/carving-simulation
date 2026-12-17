import AVFoundation
import CarverScanKit
import Combine
import Foundation
import SwiftUI
import UIKit
import os

/// Non-blocking status banner shown on the Capture screen after an auto-send.
struct AutoSendBanner: Equatable {
    enum Kind: Equatable {
        case success
        case rejected
        case failure
    }

    let kind: Kind
    let title: String
    let message: String
    let retryItem: CaptureItem?
}

/// The app's glue: it owns the settings, the session driver, the collector and
/// the saved captures, and exposes plain values to the SwiftUI views.
final class AppModel: ObservableObject {
    let settings: Settings
    let tokenStore: TokenStore

    private let captureStore: CaptureStore?
    private let driver = ARSessionDriver()
    private let previewRenderer = PreviewRenderer()
    private let urlSession = URLSession(configuration: .default)
    private let logger = Logger(subsystem: "com.example.carverscan", category: "capture")

    private var collector: CaptureCollector?
    private var latestFrame: CandidateFrame?
    private var activeSendTask: URLSessionUploadTask?
    private var activeHealthTask: URLSessionDataTask?
    /// Capture timestamps of the last 60 *distinct* depth maps, recorded for every
    /// frame (not throttled) so the measured depth rate reflects the sensor.
    private var depthTimestamps: [TimeInterval] = []
    private var lastDepthSeenAt = Date.distantPast
    private var lastDiagnosticsAt = Date.distantPast

    @Published var host: String {
        didSet {
            settings.host = host
            hostError = Self.validationMessage(for: host)
            if host != oldValue {
                activeHealthTask?.cancel()
                activeHealthTask = nil
                isTestingConnection = false
                connectionStatus = nil
            }
        }
    }
    @Published var subject: String {
        didSet { settings.subject = subject }
    }
    @Published var expression: String {
        didSet { settings.expression = expression }
    }
    @Published var consent: Bool {
        didSet { settings.consent = consent }
    }
    @Published var depthMirrored: Bool {
        didSet { settings.depthMirrored = depthMirrored }
    }
    @Published var autoSend: Bool {
        didSet { settings.autoSend = autoSend }
    }
    @Published var token: String {
        didSet {
            guard token != oldValue else { return }
            saveToken()
        }
    }

    @Published var hostError: String?
    @Published var isTestingConnection = false
    @Published var connectionStatus: HealthCheckResult?
    @Published var tokenFeedback: String?
    @Published var tokenFeedbackIsError = false
    @Published var statusText = "Ready"
    @Published var frameCount = 0
    @Published var isCapturing = false
    @Published var captures: [CaptureItem] = []
    @Published var diagnostics: DiagnosticsSnapshot?
    @Published var alignment: AlignmentState = .noDepth
    @Published var previewImage: Image?
    @Published var result: ScanResult?
    @Published var banner: AutoSendBanner?
    @Published var sendingURL: URL?

    init() {
        let settings = Settings()
        self.settings = settings
        let tokenStore = KeychainTokenStore()
        self.tokenStore = tokenStore
        self.host = settings.host
        self.subject = settings.subject
        self.expression = settings.expression
        self.consent = settings.consent
        self.depthMirrored = settings.depthMirrored
        self.autoSend = settings.autoSend
        let loadedToken = tokenStore.load() ?? ""
        self.token = loadedToken
        self.tokenFeedback = loadedToken.isEmpty ? nil : "Saved in the Keychain."
        self.captureStore = try? CaptureStore()
        self.hostError = Self.validationMessage(for: settings.host)

        driver.onFrame = { [weak self] frame, pixelBuffer in
            self?.receive(frame: frame, pixelBuffer: pixelBuffer)
        }
        refreshCaptures()
    }

    // MARK: - Readiness

    var readiness: CaptureReadiness {
        let status = AVCaptureDevice.authorizationStatus(for: .video)
        let permission = status != .denied && status != .restricted
        return CaptureReadiness.check(
            consent: consent,
            permission: permission,
            supported: ARSessionDriver.isSupported
        )
    }

    var startDisabledReason: String? {
        if sendingURL != nil { return "Sending capture to Mac..." }
        return isCapturing ? nil : readiness.reason
    }

    var autoSendWarning: String? {
        guard autoSend else { return nil }
        switch AutoSendPolicy.evaluate(
            autoSend: true,
            host: host,
            token: token,
            isSending: false
        ) {
        case .send:
            return nil
        case .skip(let reason):
            return reason
        }
    }

    // MARK: - Capture

    func startCapture() {
        guard !isCapturing else { return }
        let readiness = readiness
        guard readiness.canStart else {
            statusText = readiness.reason ?? "Cannot start."
            return
        }
        requestCameraPermission { [weak self] granted in
            guard let self else { return }
            guard granted else {
                self.statusText = "Camera access is denied. Allow it in Settings."
                return
            }
            self.beginCapture()
        }
    }

    func cancelCapture() {
        stopCapture(message: "Cancelled")
    }

    private func beginCapture() {
        let collector = CaptureCollector()
        collector.start(at: Date.timeIntervalSinceReferenceDate)
        self.collector = collector
        latestFrame = nil
        frameCount = 0
        isCapturing = true
        banner = nil
        alignment = .noDepth
        diagnostics = nil
        depthTimestamps.removeAll()
        lastDepthSeenAt = Date()
        statusText = "Hold steady"
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        driver.start()
    }

    private func stopCapture(message: String) {
        driver.stop()
        isCapturing = false
        collector = nil
        statusText = message
    }

    private func receive(frame: CandidateFrame, pixelBuffer: CVPixelBuffer?) {
        latestFrame = frame
        if let depth = frame.depth, !depth.isEmpty,
           frame.depthTimestamp != depthTimestamps.last {
            depthTimestamps.append(frame.depthTimestamp)
            if depthTimestamps.count > 60 {
                depthTimestamps.removeFirst(depthTimestamps.count - 60)
            }
            lastDepthSeenAt = Date()
        }
        if let depth = frame.depth, !depth.isEmpty, frame.isTracked {
            let unmirrored = DepthAgreement.measure(frame: frame, mirrored: false)
            let mirrored = DepthAgreement.measure(frame: frame, mirrored: true)
            alignment = AlignmentCheck.evaluate(
                unmirrored: unmirrored, mirrored: mirrored
            )
            updateDiagnostics(for: frame)
        }
        if let pixelBuffer, let image = previewRenderer.image(from: pixelBuffer) {
            previewImage = image
        }

        guard isCapturing, let collector else { return }
        let event = collector.offer(
            frame, at: Date.timeIntervalSinceReferenceDate
        )
        frameCount = collector.frames.count
        switch event {
        case .collecting:
            // Video frames without a fresh depth map would flip the line to
            // "No depth yet" many times a second; only show that after a pause.
            if frame.depth != nil || Date().timeIntervalSince(lastDepthSeenAt) > 1 {
                statusText = gateAdvice(frame)
            }
        case .finished(let frames):
            finishCapture(frames)
        case .failed(let failure):
            stopCapture(message: failure.message)
            UINotificationFeedbackGenerator().notificationOccurred(.error)
        }
    }

    private func finishCapture(_ frames: [CandidateFrame]) {
        driver.stop()
        isCapturing = false
        collector = nil
        guard let last = frames.last else {
            statusText = "No usable frames were collected."
            return
        }
        guard let captureStore else {
            statusText = "The app's Documents directory is unavailable."
            return
        }
        do {
            let plan = try FramePlan.make(
                width: last.width,
                height: last.height,
                requestedFrames: frames.count
            )
            var planned = Array(frames.prefix(plan.frameCount))
            for index in planned.indices {
                planned[index].dtype = plan.dtype
            }
            let metadata = settings.metadata(
                capturedAt: Date(),
                device: "\(UIDevice.current.model)/TrueDepth"
            )
            let writer = try CaptureBundleWriter(
                frames: planned,
                vertices: last.faceVertices,
                metadata: metadata
            )
            let data = try writer.data()
            let item = try captureStore.save(data, metadata: metadata)
            refreshCaptures()
            logger.info("capture finished")
            switch AutoSendPolicy.evaluate(
                autoSend: autoSend,
                host: host,
                token: token,
                isSending: sendingURL != nil
            ) {
            case .send:
                statusText = "Sending to Mac..."
                send(item, isAutoSend: true)
            case .skip:
                statusText = "Saved \(planned.count) frames as \(item.expression)"
                UINotificationFeedbackGenerator().notificationOccurred(.success)
            }
        } catch {
            statusText = error.localizedDescription
            UINotificationFeedbackGenerator().notificationOccurred(.error)
        }
    }

    private func updateDiagnostics(for frame: CandidateFrame) {
        let now = Date()
        guard now.timeIntervalSince(lastDiagnosticsAt) >= 0.25 else { return }
        lastDiagnosticsAt = now
        diagnostics = DiagnosticsSnapshot.make(
            frame: frame,
            isDepthDataFiltered: driver.lastDepthWasFiltered,
            depthFrameRate: measuredFrameRate()
        )
    }

    private func measuredFrameRate() -> Double {
        guard let first = depthTimestamps.first,
              let last = depthTimestamps.last,
              depthTimestamps.count >= 2,
              last > first else {
            return 0
        }
        return Double(depthTimestamps.count - 1) / (last - first)
    }

    private func gateAdvice(_ frame: CandidateFrame) -> String {
        switch FrameGate().evaluate(frame) {
        case .admitted:
            return "Hold steady"
        case .rejected(let reason):
            return reason.advice
        }
    }

    private func requestCameraPermission(completion: @escaping (Bool) -> Void) {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            completion(true)
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { granted in
                DispatchQueue.main.async { completion(granted) }
            }
        default:
            completion(false)
        }
    }

    // MARK: - Captures and delivery

    func refreshCaptures() {
        if let captureStore {
            captures = (try? captureStore.list()) ?? []
        } else {
            captures = []
        }
    }

    func dismissBanner() {
        banner = nil
    }

    func retryBannerSend() {
        guard let item = banner?.retryItem else { return }
        banner = nil
        statusText = "Sending to Mac..."
        send(item, isAutoSend: true)
    }

    func cancelSend() {
        guard sendingURL != nil else { return }
        activeSendTask?.cancel()
        activeSendTask = nil
        sendingURL = nil
        statusText = "Send cancelled"
    }

    func testConnection() {
        activeHealthTask?.cancel()
        activeHealthTask = nil
        let trimmed = host.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, let hostURL = try? HostURL.parse(trimmed) else {
            isTestingConnection = false
            connectionStatus = HealthCheckResult(
                kind: .unreachable,
                message: hostError ?? "Enter the Mac's address first."
            )
            return
        }

        isTestingConnection = true
        connectionStatus = nil
        let client = ScanClient(host: hostURL, token: "", session: urlSession)
        var taskRef: URLSessionDataTask?
        taskRef = client.checkHealth { [weak self] outcome in
            DispatchQueue.main.async {
                guard let self, let task = taskRef, self.activeHealthTask === task else {
                    return
                }
                self.activeHealthTask = nil
                self.isTestingConnection = false
                self.connectionStatus = outcome
            }
        }
        activeHealthTask = taskRef
    }

    func send(_ item: CaptureItem, isAutoSend: Bool = false) {
        guard sendingURL == nil else { return }
        guard let hostURL = try? HostURL.parse(host) else {
            let message = hostError ?? "Enter the Mac's address in Settings."
            if isAutoSend {
                banner = AutoSendBanner(
                    kind: .failure,
                    title: "Auto-send failed",
                    message: message,
                    retryItem: item
                )
            } else {
                result = ScanResult(kind: .failure, message: message)
            }
            return
        }
        guard !token.isEmpty else {
            let message = "Enter the scan token in Settings."
            if isAutoSend {
                banner = AutoSendBanner(
                    kind: .failure,
                    title: "Auto-send failed",
                    message: message,
                    retryItem: item
                )
            } else {
                result = ScanResult(kind: .failure, message: message)
            }
            return
        }

        sendingURL = item.url
        let client = ScanClient(
            host: hostURL,
            token: token,
            session: urlSession
        )
        var taskRef: URLSessionUploadTask?
        taskRef = client.send(fileURL: item.url) { [weak self] outcome in
            DispatchQueue.main.async {
                guard let self, let task = taskRef, self.activeSendTask === task else {
                    return
                }
                self.activeSendTask = nil
                self.sendingURL = nil
                var updatedItem = item
                if let captureStore = self.captureStore,
                   let marked = try? captureStore.mark(
                       item, as: outcome.isSuccess ? .sent : .failed
                   ) {
                    updatedItem = marked
                }
                self.refreshCaptures()
                if isAutoSend {
                    if outcome.isSuccess {
                        let summary = outcome.label ?? outcome.id ?? "New scan preset"
                        self.statusText = "Ready"
                        self.banner = AutoSendBanner(
                            kind: .success,
                            title: "Sent to studio",
                            message: "\(summary) sent. Carving starts automatically when Auto-carve is on.",
                            retryItem: nil
                        )
                    } else if outcome.code == "carve_in_progress" {
                        self.statusText = "Studio busy"
                        self.banner = AutoSendBanner(
                            kind: .rejected,
                            title: "Carve already in progress",
                            message: outcome.message,
                            retryItem: updatedItem
                        )
                    } else {
                        self.statusText = "Send failed"
                        self.banner = AutoSendBanner(
                            kind: .failure,
                            title: "Auto-send failed",
                            message: outcome.message,
                            retryItem: updatedItem
                        )
                    }
                } else {
                    self.result = outcome
                }
                UINotificationFeedbackGenerator().notificationOccurred(
                    outcome.isSuccess ? .success : .error
                )
            }
        }
        activeSendTask = taskRef
    }

    func delete(_ item: CaptureItem) {
        do {
            try captureStore?.delete(item)
            refreshCaptures()
        } catch {
            statusText = error.localizedDescription
        }
    }

    func saveToken() {
        do {
            if token.isEmpty {
                try tokenStore.delete()
                tokenFeedback = nil
            } else {
                try tokenStore.save(token)
                tokenFeedback = "Saved in the Keychain."
            }
            tokenFeedbackIsError = false
        } catch {
            tokenFeedback = error.localizedDescription
            tokenFeedbackIsError = true
        }
    }

    // MARK: - Validation

    private static func validationMessage(for host: String) -> String? {
        guard !host.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return nil
        }
        do {
            _ = try HostURL.parse(host)
            return nil
        } catch {
            return (error as? LocalizedError)?.errorDescription
                ?? "That address is not valid."
        }
    }
}

extension GateReason {
    /// Words for the capture screen, paired with a symbol in the view.
    var advice: String {
        switch self {
        case .notTracked: return "Face not tracked"
        case .noDepth: return "No depth yet"
        case .noCalibration: return "Depth calibration missing"
        case .tooClose: return "Too close"
        case .tooFar: return "Too far"
        case .turnedAway: return "Turn toward the camera"
        case .lowAgreement: return "Depth does not match the face"
        }
    }
}

extension SendState {
    var label: String {
        switch self {
        case .notSent: return "Not sent"
        case .sent: return "Sent"
        case .failed: return "Failed"
        }
    }
}
