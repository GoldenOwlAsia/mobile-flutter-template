# iOS Foldable Platform & Bridge Setup

UIKit does not populate Flutter's `MediaQuery.displayFeatures` natively. Use a lightweight `EventChannel` (`FoldGeometryChannel.swift`) to stream discrete fold geometry from `FlutterViewController.view` to Dart (`FoldBridgeScope`).

## 1. `Info.plist` & Xcode Target Configuration (`project.pbxproj`)

Note: The iOS target directory may be `ios/Runner/` or a custom target name (e.g., `ios/<AppName>/`).

### `Info.plist`

Foldable iPhones (e.g. iPhone Duo) report `UIDevice.current.userInterfaceIdiom == .phone`, and the inner display ignores portrait-only locks in `UISupportedInterfaceOrientations`. UIKit intersects `SystemChrome.setPreferredOrientations` with `UISupportedInterfaceOrientations`.

In `ios/<Target>/Info.plist`:
- Include all 4 orientations in `UISupportedInterfaceOrientations`. iPhones, iPhone Duo included, read this array; only iPads read `UISupportedInterfaceOrientations~ipad`. Apps locked to portrait often still list all four under `~ipad`, which is easy to miss when searching the file. Then let `FoldableOrientationPolicy.applyForView(View.of(context))` dynamically restrict slab phones and folded outer screens (`shortestSide < 600dp`) to 3-way rotation:
  ```xml
  <key>UISupportedInterfaceOrientations</key>
  <array>
      <string>UIInterfaceOrientationPortrait</string>
      <string>UIInterfaceOrientationPortraitUpsideDown</string>
      <string>UIInterfaceOrientationLandscapeLeft</string>
      <string>UIInterfaceOrientationLandscapeRight</string>
  </array>
  ```
- Remove or avoid `<key>UIRequiresFullScreen</key><true/>` so Split View, Stage Manager, and multi-window resizing work cleanly.
- Verify `UIScene` lifecycle is configured (required on iOS 27+ SDK / Flutter 3.41+): `UIApplicationSceneManifest` in `Info.plist` pointing to `SceneDelegate.swift`:
  ```swift
  import Flutter
  import UIKit

  class SceneDelegate: FlutterSceneDelegate {}
  ```

### Xcode Project (`ios/<Target>.xcodeproj/project.pbxproj`)

- Update `TARGETED_DEVICE_FAMILY = "1,2";` across Debug, Release, and Profile build configurations (if previously `1` / iPhone-only) so large-screen / iPad / Duo inner display scaling does not letterbox.
- **CRITICAL**: Register `FoldGeometryChannel.swift` in `ios/<Target>.xcodeproj/project.pbxproj` (`PBXBuildFile`, `PBXFileReference`, `PBXGroup`, and `PBXSourcesBuildPhase`). Creating the `.swift` file on disk alone will **not** compile it in Xcode.
- Replace deprecated `UIScreen.main` in custom `AppDelegate.swift` code with `UIApplication.shared.connectedScenes`:
  ```swift
  private var activeScreen: UIScreen? {
      let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
      return (scenes.first { $0.activationState == .foregroundActive } ?? scenes.first)?.screen
  }
  ```

## 2. Native Bridge (`ios/<Target>/FoldGeometryChannel.swift`)

Key rules:
1. Attach a transparent `FoldGeometryObserverView` (`isUserInteractionEnabled = false`) to `FlutterViewController.view` and emit on `layoutSubviews()`.
2. Guard iOS 27.1+ APIs (`UIHingeInteraction`, `reservedRegions`, `verticalBarEdge`) with `#if compiler(>=6.4)` and `if #available(iOS 27.1, *)` so the file compiles cleanly on both Xcode 27.1+ (verified against Xcode 27.3 / Swift 6.4.4 / iOS 27.3 SDK) and older Xcode toolchains. Check your local toolchain with `swift --version && xcrun --show-sdk-version --sdk iphoneos`; omit `#if compiler(>=6.4)` only if an Xcode 27.1 toolchain pairs Swift < 6.4 with the iOS 27.1+ SDK.
3. **Never stream continuous `hinge.angle`**: guard `guard status != self.hingeStatus else { return }` and deduplicate `lastPayload` so folding does not trigger ~60Hz `setState` rebuilds in Dart.
4. Keep `channelName` (`"app/fold_geometry"`) identical to `PlatformFoldGeometrySource.defaultChannelName` in Dart (optionally namespaced per app, e.g., `"<app>/fold_geometry"`).

Detection behaviors in `snapshot()`:
- **Slab phone filter**: `shortestSide < 450 || (longestSide / shortestSide) > 1.7` separates even Pro Max (`440×956`) from iPhone Duo (`466×678`, `669×951`).
- **`verticalBarEdge` precedence**: `statusStripEdge ?? occlusionEdge ?? traitEdge` (`"left"` / `"right"` are physical edges; `"leading"` / `"trailing"` are logical edges that Dart flips in RTL via `verticalBarEdgeFor`).
- **Centered occlusion filter**: ignore `.occlusion` regions within `15%` of horizontal center (`abs(frame.midX - view.bounds.midX) <= view.bounds.width * 0.15`) so a centered Dynamic Island or notch is never misclassified as `"right"`.
- **Safe-area & window observer hooks**: override `safeAreaInsetsDidChange()` and `didMoveToWindow()` on `FoldGeometryObserverView` so iPhone Duo status-strip shifts, Split View inset changes, or late window attachment always emit. Assign `observerView = observer` **before** `view.addSubview(observer)` and set `observer.onLayout` **after** `addSubview` and hinge/trait registration so synchronous UIKit callbacks cannot recurse back into `attachIfNeeded()`.
- **Landscape slab iPhone `cameraEdge`**: maps `.landscapeLeft` → `"right"` and `.landscapeRight` → `"left"` (falling back to `occlusionEdge`) so `NavigationRail` stays on the camera-free edge.

```swift
import Flutter
import UIKit

@MainActor
private final class FoldGeometryObserverView: UIView {
    var onLayout: (() -> Void)?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        backgroundColor = .clear
        isOpaque = false
        autoresizingMask = [.flexibleWidth, .flexibleHeight]
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        onLayout?()
    }

    override func safeAreaInsetsDidChange() {
        super.safeAreaInsetsDidChange()
        onLayout?()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        onLayout?()
    }
}

@MainActor
final class FoldGeometryChannel {
    nonisolated static let channelName = "app/fold_geometry"

    nonisolated(unsafe) private let channel: FlutterEventChannel
    nonisolated(unsafe) private let sinkBridge: SinkBridge
    private var eventSink: FlutterEventSink?
    private weak var observedView: UIView?
    private var observerView: FoldGeometryObserverView?
    private var hingeInteraction: AnyObject?
    private var traitRegistration: Any?
    private var sceneObserverTokens: [NSObjectProtocol] = []
    private var lastPayload: [String: Any]?
    private var hingeStatus: String = "unknown"

    nonisolated init(messenger: FlutterBinaryMessenger) {
        let channel = FlutterEventChannel(
            name: Self.channelName,
            binaryMessenger: messenger
        )
        let bridge = SinkBridge()
        self.channel = channel
        self.sinkBridge = bridge
        bridge.owner = self
        channel.setStreamHandler(bridge)
    }

    fileprivate func start(_ sink: @escaping FlutterEventSink) {
        eventSink = sink
        attachIfNeeded()
        if lastPayload == nil { emit(force: true) }
    }

    fileprivate func stop() {
        eventSink = nil
        lastPayload = nil
        detach()
    }

    private func attachIfNeeded(retry: Bool = true) {
        guard let view = Self.flutterView() else {
            registerSceneObserversIfNeeded()
            guard retry else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self, self.eventSink != nil, self.observerView == nil else { return }
                self.attachIfNeeded(retry: false)
            }
            return
        }
        if let current = observedView, current === view, observerView != nil {
            clearSceneObservers()
            return
        }
        detach()
        clearSceneObservers()
        observedView = view

        let observer = FoldGeometryObserverView(frame: view.bounds)
        observerView = observer
        view.addSubview(observer)

        #if compiler(>=6.4)
        if #available(iOS 27.1, *) {
            let interaction = UIHingeInteraction { [weak self] _, update in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    let status = update.hinge.map { Self.statusName($0.status) } ?? "unknown"
                    guard status != self.hingeStatus else { return }
                    self.hingeStatus = status
                    self.observerView?.setNeedsLayout()
                    self.emit()
                }
            }
            observer.addInteraction(interaction)
            hingeInteraction = interaction

            traitRegistration = observer.registerForTraitChanges(
                UITraitCollection.systemTraitsAffectingVerticalBarEdge
            ) { [weak self] (_: FoldGeometryObserverView, _) in
                MainActor.assumeIsolated { self?.emit() }
            }
        }
        #endif

        observer.onLayout = { [weak self] in self?.emit() }
        observer.setNeedsLayout()
        emit(force: true)
    }

    private func registerSceneObserversIfNeeded() {
        guard sceneObserverTokens.isEmpty else { return }
        let center = NotificationCenter.default
        let names: [Notification.Name] = [
            UIScene.didActivateNotification,
            UIWindow.didBecomeKeyNotification,
        ]
        sceneObserverTokens = names.map { name in
            center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self, self.eventSink != nil else { return }
                    self.attachIfNeeded()
                }
            }
        }
    }

    private func clearSceneObservers() {
        let center = NotificationCenter.default
        for token in sceneObserverTokens { center.removeObserver(token) }
        sceneObserverTokens.removeAll()
    }

    private func detach() {
        clearSceneObservers()
        if let observer = observerView {
            if let interaction = hingeInteraction as? UIInteraction {
                observer.removeInteraction(interaction)
            }
            if #available(iOS 17.0, *),
               let registration = traitRegistration as? UITraitChangeRegistration {
                observer.unregisterForTraitChanges(registration)
            }
            observer.onLayout = nil
            observer.removeFromSuperview()
        }
        hingeInteraction = nil
        traitRegistration = nil
        observerView = nil
        observedView = nil
        hingeStatus = "unknown"
    }

    private func emit(force: Bool = false) {
        guard eventSink != nil else { return }
        if observerView == nil { attachIfNeeded() }
        let payload = snapshot()
        if !force, let lastPayload, NSDictionary(dictionary: lastPayload).isEqual(to: payload) {
            return
        }
        lastPayload = payload
        eventSink?(payload)
    }

    private func snapshot() -> [String: Any] {
        var payload: [String: Any] = [
            "hingeStatus": hingeStatus,
            "regions": [[String: Any]](),
        ]
        guard let view = observerView else { return payload }

        var regions: [[String: Any]] = []
        var hasDivisionRegion = false
        var occlusionEdge: String?
        var traitEdge: String?

        #if compiler(>=6.4)
        if #available(iOS 27.1, *) {
            traitEdge = Self.edgeName(view.traitCollection.verticalBarEdge)
            let kinds: [(UIView.ReservedRegion.Kind, Bool)] = [(.division, true), (.occlusion, false)]
            for (kind, isDivision) in kinds {
                for region in view.reservedRegions(kind: kind, options: [.includeInactive]) {
                    let frame = region.frame
                    if isDivision, frame.width > 0 || frame.height > 0 {
                        hasDivisionRegion = true
                    } else if !isDivision, region.isActive, frame.width > 0, frame.height > 0, view.bounds.width > 0 {
                        let centerOffset = abs(frame.midX - view.bounds.midX)
                        if centerOffset > view.bounds.width * 0.15, occlusionEdge == nil {
                            occlusionEdge = frame.midX >= view.bounds.midX ? "right" : "left"
                        }
                    }
                    regions.append([
                        "division": isDivision,
                        "active": region.isActive,
                        "x": Double(frame.origin.x),
                        "y": Double(frame.origin.y),
                        "width": Double(frame.width),
                        "height": Double(frame.height),
                    ])
                }
            }
        }
        #endif

        let insets = view.safeAreaInsets
        let minStripWidth: CGFloat = 24
        let symmetricTolerance: CGFloat = 4
        let hasLeft = insets.left >= minStripWidth
        let hasRight = insets.right >= minStripWidth
        let isSymmetric = hasLeft && hasRight && abs(insets.left - insets.right) < symmetricTolerance
        let statusStripEdge: String? = (hasLeft && !hasRight) ? "left"
            : (hasRight && !hasLeft) ? "right"
            : (hasLeft && hasRight && !isSymmetric) ? (insets.left > insets.right ? "left" : "right")
            : nil

        let shortestSide = min(view.bounds.width, view.bounds.height)
        let longestSide = max(view.bounds.width, view.bounds.height)
        let isSlabPhone = shortestSide > 0 && (shortestSide < 450 || (longestSide / shortestSide) > 1.7)
        let isDuoDevice = UIDevice.current.userInterfaceIdiom == .phone &&
            !isSlabPhone &&
            (hingeStatus != "unknown" || hasDivisionRegion || statusStripEdge != nil || shortestSide >= 450)

        if isDuoDevice {
            payload["regions"] = regions
            if let barEdge = statusStripEdge ?? occlusionEdge ?? traitEdge {
                payload["verticalBarEdge"] = barEdge
            }
        } else if UIDevice.current.userInterfaceIdiom == .phone, view.bounds.width > view.bounds.height {
            if let orientation = view.window?.windowScene?.interfaceOrientation {
                switch orientation {
                case .landscapeLeft: payload["cameraEdge"] = "right"
                case .landscapeRight: payload["cameraEdge"] = "left"
                default: if let occlusionEdge { payload["cameraEdge"] = occlusionEdge }
                }
            } else if let occlusionEdge {
                payload["cameraEdge"] = occlusionEdge
            }
        }
        return payload
    }

    #if compiler(>=6.4)
    @available(iOS 27.1, *)
    private static func statusName(_ status: UIHinge.Status) -> String {
        switch status {
        case .closed: return "closed"
        case .partiallyOpen: return "partiallyOpen"
        case .fullyOpen: return "fullyOpen"
        default: return "unknown"
        }
    }

    @available(iOS 27.1, *)
    private static func edgeName(_ edge: UIVerticalBarEdge) -> String? {
        switch edge {
        case .leading: return "leading"
        case .trailing: return "trailing"
        default: return nil
        }
    }
    #endif

    private static func flutterView() -> UIView? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        let ordered = scenes.filter { $0.activationState == .foregroundActive } +
            scenes.filter { $0.activationState != .foregroundActive }
        for scene in ordered {
            for window in scene.windows {
                if let vc = window.rootViewController as? FlutterViewController { return vc.view }
                if let vc = window.rootViewController?.children.compactMap({ $0 as? FlutterViewController }).first {
                    return vc.view
                }
            }
        }
        return nil
    }
}

private final class SinkBridge: NSObject, FlutterStreamHandler {
    weak var owner: FoldGeometryChannel?
    func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
        MainActor.assumeIsolated { owner?.start(events) }
        return nil
    }
    func onCancel(withArguments arguments: Any?) -> FlutterError? {
        MainActor.assumeIsolated { owner?.stop() }
        return nil
    }
}
```

## 3. Registering in `AppDelegate.swift`

- **Modern `UIScene` / `FlutterImplicitEngineDelegate`**:
  ```swift
  private var foldGeometryChannel: FoldGeometryChannel?

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
      GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
      foldGeometryChannel = FoldGeometryChannel(
          messenger: engineBridge.applicationRegistrar.messenger()
      )
  }
  ```
- **Classic `FlutterAppDelegate`**:
  ```swift
  private var foldGeometryChannel: FoldGeometryChannel?

  override func application(
      _ application: UIApplication,
      didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
      GeneratedPluginRegistrant.register(with: self)
      if let controller = window?.rootViewController as? FlutterViewController {
          foldGeometryChannel = FoldGeometryChannel(messenger: controller.binaryMessenger)
      }
      return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }
  ```

### Verify Native iOS Wiring

```bash
plutil -lint ios/*/Info.plist
grep -n "FoldGeometryChannel" ios/*.xcodeproj/project.pbxproj
grep -n "TARGETED_DEVICE_FAMILY" ios/*.xcodeproj/project.pbxproj
```

## 4. Simulator Testing & App Store Connect Assets (iPhone Duo)

- **Xcode 27.1+ / Device Hub**:
  - **iPhone Duo Simulator**: use *Open / Close / Rotate / Fold* controls; drag the Home Indicator to either side to test **Split View** asymmetric insets (e.g., `left: 0, right: 84` and reversed).
  - **iOS Resizable Simulator** & **iPhone Mirroring (macOS 27)**: resize continuously between min/max widths and heights.
  - Apple's **App Resizability** check (`xcrun agent skills export`) inspects **native** Swift/ObjC/`Info.plist` only—it does not analyze Dart code.
- **App Store Connect iPhone Duo Screenshots** (PNG/JPEG, **no alpha channel** — flatten RGBA exports from Figma before uploading):

| Display | Portrait | Landscape |
|---|---|---|
| Outer (folded) | `1398 × 2034 px` | `2034 × 1398 px` |
| Inner (unfolded) | `2007 × 2853 px` | `2853 × 2007 px` |
