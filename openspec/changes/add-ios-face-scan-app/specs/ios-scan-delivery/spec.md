## ADDED Requirements

Scenarios tagged **[Kit]** run with `swift test` on a Mac (network scenarios use a `URLProtocol` stub, never a real server). Scenarios tagged **[Device]** need the iPhone and a running Mac server.

### Requirement: Save first, send second
A finished capture SHALL be written to `Documents/Captures/<UTC yyyyMMdd'T'HHmmss'Z'>-<expression>.cscn` (expression sanitised to `[a-z0-9-]`, `capture` when empty) before any network activity. The file SHALL use complete file protection and be excluded from backup. The app SHALL list saved captures newest first with date, expression, size and send state, SHALL let the user delete any of them, and SHALL NOT delete any automatically.

#### Scenario: Name sanitising **[Kit]**
- **WHEN** the expression is `Very Happy!`
- **THEN** the file name is `20261208T153012Z-very-happy.cscn` for that capture time

#### Scenario: Capture survives a failed send **[Kit]**
- **WHEN** a send fails with any error
- **THEN** the saved file still exists and the list shows it as not sent

#### Scenario: Protection and backup flags **[Device]**
- **WHEN** a capture is saved
- **THEN** its resource values report `isExcludedFromBackup == true` and file protection `.complete`

### Requirement: Host and token settings
The settings SHALL hold the host URL, the token, the subject, the expression, a consent toggle and the "Depth is mirrored" toggle. `HostURL.parse` SHALL accept only `http` or `https` URLs with a host, SHALL strip a trailing slash and any path, and SHALL reject anything else with a message. The token SHALL be stored in the Keychain with accessibility `WhenUnlockedThisDeviceOnly`, never in `UserDefaults`, and SHALL never be written to a log, a file or an error message.

#### Scenario: Valid hosts **[Kit]**
- **WHEN** `http://my-mac.local:8000/`, `http://192.168.1.20:8000` and `https://scan.example.com` are parsed
- **THEN** each is accepted and normalised without a trailing slash

#### Scenario: Invalid hosts **[Kit]**
- **WHEN** `my-mac.local:8000`, `ftp://host`, an empty string and `http://` are parsed
- **THEN** each is rejected with a specific message

#### Scenario: Token round trip **[Device]**
- **WHEN** a token is saved, the app is relaunched, and the token is read
- **THEN** the value is returned from the Keychain and `UserDefaults` contains no copy

### Requirement: Consent gate
Capture SHALL be disabled until the consent toggle is on, and the toggle's wording SHALL state that the subject of the scan is the user or has given permission. `consent: true` SHALL be written only from this toggle. The app SHALL NOT access the photo library or microphone, SHALL NOT store colour images, and SHALL make no network request except the explicit send to the user-entered host.

#### Scenario: Consent off **[Kit]**
- **WHEN** the consent toggle is off
- **THEN** `CaptureReadiness.canStart(consent:permission:supported:)` is false and the Start button is disabled

#### Scenario: No other privacy keys **[Kit]**
- **WHEN** the app's `Info.plist` source is parsed
- **THEN** its usage-description keys are exactly `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription`

### Requirement: Upload request
Sending a saved capture SHALL issue `POST <host>/api/scans` with `Content-Type: application/octet-stream`, the header `X-Scan-Token`, and the file as the body streamed from disk (`uploadTask(with:fromFile:)`), with a 180-second timeout. It SHALL not retry automatically.

#### Scenario: Request shape **[Kit]**
- **WHEN** a send is made against the stubbed session with host `http://my-mac.local:8000`
- **THEN** the request is a `POST` to `http://my-mac.local:8000/api/scans`, its content type is `application/octet-stream`, `X-Scan-Token` equals the stored token, and the body is the file's bytes

#### Scenario: No automatic retry **[Kit]**
- **WHEN** the stub answers 429 once
- **THEN** exactly one request was made

### Requirement: Every server response is mapped to a message
`ScanResponse.interpret(status:body:headers:)` SHALL map: 201 to success carrying `id`, `path` and the metrics; 401 `unauthorized` to "token rejected: check Settings"; 404 `disabled` to a message that the server must be started with `CARVER_ALLOW_SCAN_UPLOAD=1`; 503 `token_not_configured` to a message that the server needs `CARVER_SCAN_TOKEN`; 413 `too_large` to a size message; 429 `busy` to "try again" using `Retry-After`; 422 with a bundle code or quality code to a specific message, using `value` and `threshold` when present (for example `coverage_low` shows both numbers and advice to move closer and hold still); 500 to a server-log message; and any other status to a generic message with the status number. The token SHALL never appear in any message.

#### Scenario: Success **[Kit]**
- **WHEN** the body is `{"id":"scan_20261208_153012_ab12cd","slug":"scan_20261208_153012_ab12cd","label":"Scan 20261208 153012 Ab12Cd","path":"/presets/scan_20261208_153012_ab12cd.stl","metrics":{"coverage":0.9948,"relief_mm":47.5,"frames":8,"faces":10000,"hausdorff_max_mm":0.197}}` with status 201
- **THEN** the result is success with that id, path and metrics, and the message tells the user to reload the studio

#### Scenario: Low coverage **[Kit]**
- **WHEN** the status is 422 and the body is `{"code":"coverage_low","message":"...","value":0.52,"threshold":0.6}`
- **THEN** the message contains 0.52 and 0.60 and advice to move closer and hold still

#### Scenario: Gate closed and wrong token **[Kit]**
- **WHEN** the status is 404 `disabled`, then 401 `unauthorized`
- **THEN** the messages mention `CARVER_ALLOW_SCAN_UPLOAD=1` and the token respectively

#### Scenario: Unknown status **[Kit]**
- **WHEN** the status is 418 with a non-JSON body
- **THEN** the message names status 418 and does not crash

#### Scenario: Token never echoed **[Kit]**
- **WHEN** any response from this requirement is interpreted with the token `s3cret-token` in scope
- **THEN** no resulting message contains `s3cret-token`

### Requirement: Network failures are explained
`ScanResponse.interpret(error:)` SHALL map `URLError` codes: `cannotFindHost` to a host-name message; `cannotConnectToHost` and `timedOut` to "is the server running and on this Wi-Fi?"; `notConnectedToInternet` to a check-Wi-Fi message that also mentions the Local Network permission in iOS Settings; `appTransportSecurityRequiresSecureConnection` to a message that names the host form used; any other code to a generic message with the code.

#### Scenario: Unreachable host **[Kit]**
- **WHEN** the error is `URLError(.cannotConnectToHost)`
- **THEN** the message asks whether the server is running and on the same Wi-Fi

#### Scenario: Local network permission hint **[Kit]**
- **WHEN** the error is `URLError(.notConnectedToInternet)`
- **THEN** the message mentions Settings and Local Network

#### Scenario: First send on a real LAN **[Device]**
- **WHEN** the server runs with `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<token>` and the phone sends a capture
- **THEN** iOS shows the local-network permission prompt once, the send succeeds with 201, and the scan appears in the studio's preset list after a reload

### Requirement: The result is shown wherever Send was tapped
The sheet that reports a send result SHALL be attached to the app's root `TabView`, not to a single tab, because Send is tapped on the Captures tab and a sheet attached to an off-screen tab never presents. Send and Share in a saved-capture row SHALL each be a separate tap target (`.buttonStyle(.borderless)`), because several default-style buttons in one `List` row fire together.

#### Scenario: Result from the Captures tab **[Device]**
- **WHEN** Send is tapped on a saved capture in the Captures tab and the server answers with any status
- **THEN** the result sheet appears on that tab with the mapped message, and the share sheet does not open

#### Scenario: Send and Share are independent **[Device]**
- **WHEN** Send is tapped in a row that also has a Share control
- **THEN** only the upload starts, and the Local Network prompt appears on the first send

### Requirement: Share a saved capture
Each saved capture SHALL be shareable through the system share sheet as a file, so it can be moved to a Mac by AirDrop or Files and imported with `scripts/scan_to_preset.py` without any network connection.

#### Scenario: Shared file is the saved file **[Kit]**
- **WHEN** the share item for a capture is created
- **THEN** it refers to the same file URL as the saved capture and the file's bytes are unchanged

#### Scenario: Offline import **[Device]**
- **WHEN** a capture is AirDropped to the Mac and `scripts/scan_to_preset.py <file>` is run
- **THEN** it exits 0 and writes a scan preset
