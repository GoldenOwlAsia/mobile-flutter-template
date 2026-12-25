import 'dart:async';
import 'dart:math' as math;
import 'dart:ui'
    show
        DisplayFeature,
        DisplayFeatureState,
        DisplayFeatureType,
        FlutterView,
        PlatformDispatcher;

import 'package:flutter/foundation.dart'
    show
        TargetPlatform,
        defaultTargetPlatform,
        kIsWeb,
        listEquals,
        visibleForTesting;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

enum WindowWidthClass { compact, medium, expanded }

enum WindowHeightClass { compact, medium, expanded }

enum DeviceFoldPosture { flat, bookHalfOpened, tabletopHalfOpened }

enum NavigationRailEdge { left, right }

enum HingeStatus { unknown, closed, partiallyOpen, fullyOpen }

@immutable
class FoldRegion {
  const FoldRegion({
    required this.isDivision,
    required this.isActive,
    required this.rect,
  });

  static const FoldRegion empty = FoldRegion(
    isDivision: false,
    isActive: false,
    rect: Rect.zero,
  );

  final bool isDivision;
  final bool isActive;
  final Rect rect;

  bool get isUsable => isActive && rect.width > 0 && rect.height > 0;

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is FoldRegion &&
          isDivision == other.isDivision &&
          isActive == other.isActive &&
          rect == other.rect;

  @override
  int get hashCode => Object.hash(isDivision, isActive, rect);
}

@immutable
class FoldGeometry {
  const FoldGeometry({
    this.hingeStatus = HingeStatus.unknown,
    this.regions = const <FoldRegion>[],
    this.verticalBarEdge,
    this.isLogicalBarEdge = true,
    this.cameraEdge,
  });

  static const FoldGeometry empty = FoldGeometry();

  final HingeStatus hingeStatus;
  final List<FoldRegion> regions;
  final NavigationRailEdge? verticalBarEdge;
  final bool isLogicalBarEdge;
  final NavigationRailEdge? cameraEdge;

  bool get isSupported => hingeStatus != HingeStatus.unknown;

  NavigationRailEdge? verticalBarEdgeFor(TextDirection textDirection) {
    final NavigationRailEdge? edge = verticalBarEdge;
    if (edge == null) return null;
    if (!isLogicalBarEdge || textDirection == TextDirection.ltr) return edge;
    return edge == NavigationRailEdge.left
        ? NavigationRailEdge.right
        : NavigationRailEdge.left;
  }

  FoldGeometry copyWith({
    HingeStatus? hingeStatus,
    List<FoldRegion>? regions,
    NavigationRailEdge? verticalBarEdge,
    bool? isLogicalBarEdge,
    NavigationRailEdge? cameraEdge,
  }) {
    return FoldGeometry(
      hingeStatus: hingeStatus ?? this.hingeStatus,
      regions: regions ?? this.regions,
      verticalBarEdge: verticalBarEdge ?? this.verticalBarEdge,
      isLogicalBarEdge: isLogicalBarEdge ?? this.isLogicalBarEdge,
      cameraEdge: cameraEdge ?? this.cameraEdge,
    );
  }

  List<DisplayFeature> toDisplayFeatures() {
    if (!isSupported) return const <DisplayFeature>[];
    final List<DisplayFeature> features = <DisplayFeature>[];
    if (hingeStatus == HingeStatus.partiallyOpen) {
      for (final FoldRegion region in regions) {
        if (!region.isDivision || !region.isUsable) continue;
        features.add(
          DisplayFeature(
            bounds: region.rect,
            type: DisplayFeatureType.fold,
            state: DisplayFeatureState.postureHalfOpened,
          ),
        );
      }
    }
    if (hingeStatus != HingeStatus.closed) {
      for (final FoldRegion region in regions) {
        if (region.isDivision || !region.isUsable) continue;
        features.add(
          DisplayFeature(
            bounds: region.rect,
            type: DisplayFeatureType.cutout,
            state: DisplayFeatureState.unknown,
          ),
        );
      }
    }
    return List<DisplayFeature>.unmodifiable(features);
  }

  static FoldGeometry fromEvent(Object? event) {
    if (event is! Map) return FoldGeometry.empty;
    final HingeStatus status = _hingeStatusOf(event['hingeStatus']);
    final List<FoldRegion> regions = <FoldRegion>[];
    final Object? rawRegions = event['regions'];
    if (rawRegions is List) {
      for (final Object? raw in rawRegions) {
        final FoldRegion? region = _regionOf(raw);
        if (region != null) regions.add(region);
      }
    }
    final Object? rawEdge = event['verticalBarEdge'];
    final bool isLogical = rawEdge == 'leading' || rawEdge == 'trailing';
    return FoldGeometry(
      hingeStatus: status,
      regions: List<FoldRegion>.unmodifiable(regions),
      verticalBarEdge: _edgeOf(rawEdge),
      isLogicalBarEdge: isLogical,
      cameraEdge: _edgeOf(event['cameraEdge']),
    );
  }

  static HingeStatus _hingeStatusOf(Object? raw) {
    switch (raw) {
      case 'closed':
        return HingeStatus.closed;
      case 'partiallyOpen':
        return HingeStatus.partiallyOpen;
      case 'fullyOpen':
        return HingeStatus.fullyOpen;
      default:
        return HingeStatus.unknown;
    }
  }

  static FoldRegion? _regionOf(Object? raw) {
    if (raw is! Map) return null;
    final Object? x = raw['x'];
    final Object? y = raw['y'];
    final Object? width = raw['width'];
    final Object? height = raw['height'];
    if (x is! num || y is! num || width is! num || height is! num) return null;
    return FoldRegion(
      isDivision: raw['division'] == true,
      isActive: raw['active'] != false,
      rect: Rect.fromLTWH(
        x.toDouble(),
        y.toDouble(),
        width.toDouble(),
        height.toDouble(),
      ),
    );
  }

  static NavigationRailEdge? _edgeOf(Object? raw) {
    switch (raw) {
      case 'leading':
      case 'left':
        return NavigationRailEdge.left;
      case 'trailing':
      case 'right':
        return NavigationRailEdge.right;
      default:
        return null;
    }
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is FoldGeometry &&
          hingeStatus == other.hingeStatus &&
          listEquals(regions, other.regions) &&
          verticalBarEdge == other.verticalBarEdge &&
          isLogicalBarEdge == other.isLogicalBarEdge &&
          cameraEdge == other.cameraEdge;

  @override
  int get hashCode => Object.hash(
    hingeStatus,
    Object.hashAll(regions),
    verticalBarEdge,
    isLogicalBarEdge,
    cameraEdge,
  );
}

abstract interface class FoldGeometrySource {
  FoldGeometry get current;
  Stream<FoldGeometry> get changes;
}

class PlatformFoldGeometrySource implements FoldGeometrySource {
  PlatformFoldGeometrySource({
    String channelName = defaultChannelName,
    EventChannel? channel,
    FoldGeometry initial = FoldGeometry.empty,
  }) : _channel = channel ?? EventChannel(channelName),
       _current = initial;

  static const String defaultChannelName = 'app/fold_geometry';

  final EventChannel _channel;
  FoldGeometry _current;
  StreamController<FoldGeometry>? _controller;
  StreamSubscription<dynamic>? _subscription;

  @override
  FoldGeometry get current => _current;

  @override
  Stream<FoldGeometry> get changes {
    final StreamController<FoldGeometry> controller = _controller ??=
        StreamController<FoldGeometry>.broadcast(
          onListen: _start,
          onCancel: _stop,
        );
    return controller.stream;
  }

  void _start() {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.iOS) return;
    _subscription ??= _channel.receiveBroadcastStream().listen(
      _handleEvent,
      onError: (Object _) {},
    );
  }

  void _handleEvent(Object? event) {
    final FoldGeometry geometry = FoldGeometry.fromEvent(event);
    if (geometry == _current) return;
    _current = geometry;
    _controller?.add(geometry);
  }

  void _stop() {
    _subscription?.cancel();
    _subscription = null;
  }

  Future<void> dispose() async {
    _stop();
    await _controller?.close();
    _controller = null;
  }
}

class StaticFoldGeometrySource implements FoldGeometrySource {
  const StaticFoldGeometrySource([this.current = FoldGeometry.empty]);

  @override
  final FoldGeometry current;

  @override
  Stream<FoldGeometry> get changes => const Stream<FoldGeometry>.empty();
}

class FoldGeometryScope extends InheritedWidget {
  const FoldGeometryScope({
    super.key,
    required this.geometry,
    required super.child,
  });

  final FoldGeometry geometry;

  static FoldGeometry? maybeOf(BuildContext context) {
    return context
        .dependOnInheritedWidgetOfExactType<FoldGeometryScope>()
        ?.geometry;
  }

  @override
  bool updateShouldNotify(FoldGeometryScope oldWidget) =>
      oldWidget.geometry != geometry;
}

class FoldBridgeScope extends StatefulWidget {
  const FoldBridgeScope({super.key, this.source, required this.child});

  final FoldGeometrySource? source;
  final Widget child;

  @override
  State<FoldBridgeScope> createState() => _FoldBridgeScopeState();
}

class _FoldBridgeScopeState extends State<FoldBridgeScope> {
  StreamSubscription<FoldGeometry>? _subscription;
  PlatformFoldGeometrySource? _ownedSource;
  FoldGeometry _geometry = FoldGeometry.empty;
  List<DisplayFeature> _displayFeatures = const <DisplayFeature>[];

  @override
  void initState() {
    super.initState();
    _subscribe();
  }

  @override
  void didUpdateWidget(FoldBridgeScope oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.source != widget.source) _subscribe();
  }

  bool get _isInactivePlatform =>
      widget.source == null &&
      (kIsWeb || defaultTargetPlatform != TargetPlatform.iOS);

  void _subscribe() {
    _subscription?.cancel();
    _subscription = null;
    unawaited(_ownedSource?.dispose());
    _ownedSource = null;

    if (_isInactivePlatform) {
      _geometry = FoldGeometry.empty;
      _displayFeatures = const <DisplayFeature>[];
      return;
    }

    final FoldGeometrySource source =
        widget.source ?? (_ownedSource = PlatformFoldGeometrySource());
    _geometry = source.current;
    _displayFeatures = _geometry.toDisplayFeatures();
    _subscription = source.changes.listen((FoldGeometry geometry) {
      if (!mounted || geometry == _geometry) return;
      setState(() {
        _geometry = geometry;
        _displayFeatures = geometry.toDisplayFeatures();
      });
    });
  }

  @override
  void dispose() {
    _subscription?.cancel();
    _subscription = null;
    unawaited(_ownedSource?.dispose());
    _ownedSource = null;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_isInactivePlatform) {
      return FoldGeometryScope(
        geometry: FoldGeometry.empty,
        child: widget.child,
      );
    }
    final MediaQueryData mediaQuery = MediaQuery.of(context);
    final MediaQueryData resolved =
        _displayFeatures.isNotEmpty && mediaQuery.displayFeatures.isEmpty
        ? mediaQuery.copyWith(displayFeatures: _displayFeatures)
        : mediaQuery;
    return FoldGeometryScope(
      geometry: _geometry,
      child: MediaQuery(data: resolved, child: widget.child),
    );
  }
}

/// Rotation follows the physical display: phones and folded cover screens
/// (shortest side < 600dp) rotate between portrait and both landscapes;
/// unfolded foldables and tablets also allow upside-down portrait.
abstract final class FoldableOrientationPolicy {
  static const List<DeviceOrientation> freeRotation = <DeviceOrientation>[
    DeviceOrientation.portraitUp,
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ];

  static const List<DeviceOrientation> allOrientations = <DeviceOrientation>[
    DeviceOrientation.portraitUp,
    DeviceOrientation.portraitDown,
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ];

  static const Size _fallbackDisplaySize = Size(
    FoldableBreakpoints.phoneReferenceWidth,
    844,
  );

  static bool? _upsideDownApplied;

  static Future<void> apply(Size displaySize) async {
    final bool allowUpsideDown =
        FoldableBreakpoints.supportsUpsideDownRotationOf(displaySize);
    if (_upsideDownApplied == allowUpsideDown) return;
    _upsideDownApplied = allowUpsideDown;
    await SystemChrome.setPreferredOrientations(
      allowUpsideDown ? allOrientations : freeRotation,
    );
  }

  /// Reads the physical display (`view.display`), not the window, so Split View
  /// or Stage Manager does not falsely lock rotation on tablets and foldables.
  static Size displaySizeOf(FlutterView view) {
    final display = view.display;
    final double ratio = display.devicePixelRatio;
    if (ratio <= 0) return _fallbackDisplaySize;
    final Size logical = display.size / ratio;
    if (logical.width <= 0 || logical.height <= 0) {
      return _fallbackDisplaySize;
    }
    return logical;
  }

  static Future<void> applyForView(FlutterView view) =>
      apply(displaySizeOf(view));

  static Future<void> applyForCurrentDisplay() {
    final views = PlatformDispatcher.instance.views;
    final view =
        PlatformDispatcher.instance.implicitView ??
        (views.isEmpty ? null : views.first);
    if (view == null) return apply(_fallbackDisplaySize);
    return applyForView(view);
  }

  @visibleForTesting
  static void reset() => _upsideDownApplied = null;
}

abstract final class FoldableMotion {
  static const Duration layoutDuration = Duration(milliseconds: 280);
  static const Duration chromeDuration = Duration(milliseconds: 240);
  static const Duration contentSwitchDuration = Duration(milliseconds: 220);

  static const Curve layoutCurve = Curves.easeOutCubic;
  static const Curve switchInCurve = Curves.easeOutCubic;
  static const Curve switchOutCurve = Curves.easeInCubic;

  static bool reduceMotionOf(BuildContext context) =>
      MediaQuery.maybeDisableAnimationsOf(context) ?? false;

  static Duration durationOf(
    BuildContext context, [
    Duration normal = layoutDuration,
  ]) => reduceMotionOf(context) ? Duration.zero : normal;

  /// Quantizes image cache dimensions into buckets to avoid cache thrashing
  /// during fold/unfold and window-resize animations.
  static int? quantizedCacheExtent(
    double logicalSize,
    double devicePixelRatio, {
    int step = 128,
    int? maxExtent,
  }) {
    if (!logicalSize.isFinite ||
        logicalSize <= 0 ||
        !devicePixelRatio.isFinite ||
        devicePixelRatio <= 0) {
      return null;
    }
    final int safeStep = math.max(1, step);
    final int raw = (logicalSize * devicePixelRatio).ceil();
    final int bucket = ((raw + safeStep - 1) ~/ safeStep) * safeStep;
    final int clamped = maxExtent != null
        ? math.min(bucket, maxExtent)
        : bucket;
    return math.max(1, clamped);
  }
}

abstract final class FoldableBreakpoints {
  static const double compactWidthMax = 600;
  static const double mediumWidthMax = 840;
  static const double largeWidthMin = 1200;
  static const double extraLargeWidthMin = 1600;
  static const double compactHeightMax = 500;
  static const double maxSlabLandscapeHeight = 450;
  static const double expandedHeightMin = 780;
  static const double minRailLandscapeWidth = 480;
  static const double minStatusStripWidth = 24;
  static const double symmetricInsetTolerance = 4;

  static const double phoneReferenceWidth = 393;
  static const double minReferenceWidth = 300;
  static const double maxReferenceWidth = 420;

  static const double tallSafeHeightMin = 640;

  static const double maxContentWidth = 720;
  static const double maxReadingWidth = 560;
  static const double maxListWidth = 640;
  static const double maxDialogWidth = 440;
  static const double maxBottomSheetWidth = 480;
  static const double maxPaneWidth = 440;
  static const double paneGap = 24;
  static const double twoColumnMinWidth = 720;
  static const double twoPaneMinWidth = compactWidthMax;
  static const double maxNavigationBarWidth = 420;
  static const double navigationRailWidth = 72;
  static const double masterPaneWidth = 400;
  static const double minPaneWidth = 240;

  static const double minControlPaneWidth = 300;
  static const double maxControlPaneWidth = 420;
  static const double wideControlPaneWidth = 480;
  static const double controlPaneWidthFactor = 0.44;

  static const double maxIllustrationHeightRatio = 0.3;

  static WindowWidthClass widthClassOf(double width) {
    if (width < compactWidthMax) return WindowWidthClass.compact;
    if (width < mediumWidthMax) return WindowWidthClass.medium;
    return WindowWidthClass.expanded;
  }

  static WindowHeightClass heightClassOf(double height) {
    if (height < compactHeightMax) return WindowHeightClass.compact;
    if (height < expandedHeightMin) return WindowHeightClass.medium;
    return WindowHeightClass.expanded;
  }

  static double referenceMobileWidthOf(Size size) => math
      .min(size.width, size.height * 0.62)
      .clamp(minReferenceWidth, maxReferenceWidth);

  static double scaleOf(Size size) =>
      referenceMobileWidthOf(size) / phoneReferenceWidth;

  static bool isTallWindowOf(
    Size size, {
    double safeTop = 0,
    double safeBottom = 0,
  }) => size.height - safeTop - safeBottom >= tallSafeHeightMin;

  static double centeredInsetOf(
    double width, {
    required double cap,
    double minInset = 16,
  }) => math.max(minInset, (width - cap) / 2);

  static bool isTwoPaneOf(Size size) => size.width >= twoPaneMinWidth;

  static bool isSidePaneOf(Size size) =>
      size.width >= mediumWidthMax ||
      (size.width >= twoPaneMinWidth && size.width > size.height);

  static bool isTwoColumnOf(Size size, {double horizontalInset = 0}) {
    final double usableWidth = math.max(0.0, size.width - horizontalInset);
    return size.width > size.height && usableWidth >= twoColumnMinWidth;
  }

  static bool supportsUpsideDownRotationOf(Size size) =>
      size.shortestSide >= compactWidthMax;

  static bool isSymmetricHorizontalCutout({
    required double leftInset,
    required double rightInset,
  }) =>
      leftInset >= minStatusStripWidth &&
      rightInset >= minStatusStripWidth &&
      (leftInset - rightInset).abs() < symmetricInsetTolerance;

  static bool isSlabPhoneOf(Size size) =>
      size.shortestSide < maxSlabLandscapeHeight;

  static bool _isSlabPhoneLandscapeOf(Size size, {required bool hasFold}) =>
      size.width > size.height &&
      heightClassOf(size.height) == WindowHeightClass.compact &&
      size.height < maxSlabLandscapeHeight &&
      size.width >= minRailLandscapeWidth &&
      !hasFold;

  static bool usesStatusStripRailOf(
    Size size, {
    double leftInset = 0,
    double rightInset = 0,
    NavigationRailEdge? preferredEdge,
    bool hasFold = false,
  }) {
    if (_isSlabPhoneLandscapeOf(size, hasFold: hasFold)) {
      return false;
    }
    final NavigationRailEdge? stripEdge = _statusStripEdgeOf(
      leftInset: leftInset,
      rightInset: rightInset,
    );
    if (size.width <= size.height &&
        (size.width < maxSlabLandscapeHeight ||
            heightClassOf(size.height) == WindowHeightClass.expanded)) {
      return false;
    }
    return (preferredEdge ?? stripEdge) != null;
  }

  static NavigationRailEdge? navigationRailEdgeOf(
    Size size, {
    double leftInset = 0,
    double rightInset = 0,
    NavigationRailEdge? preferredEdge,
    bool hasFold = false,
    NavigationRailEdge? cameraEdge,
  }) {
    final NavigationRailEdge? stripEdge = _statusStripEdgeOf(
      leftInset: leftInset,
      rightInset: rightInset,
    );
    final bool isCompactLandscape =
        size.width > size.height &&
        heightClassOf(size.height) == WindowHeightClass.compact &&
        size.width >= minRailLandscapeWidth;
    final bool isLandscapeRail =
        size.width > size.height &&
        (size.width >= compactWidthMax || isCompactLandscape);

    if (isLandscapeRail) {
      if (_isSlabPhoneLandscapeOf(size, hasFold: hasFold)) {
        final NavigationRailEdge? camera =
            cameraEdge ??
            _cameraEdgeFromInsets(leftInset: leftInset, rightInset: rightInset);
        if (camera == null) return NavigationRailEdge.right;
        return camera == NavigationRailEdge.left
            ? NavigationRailEdge.right
            : NavigationRailEdge.left;
      }
      final NavigationRailEdge? statusColumnEdge = preferredEdge ?? stripEdge;
      if (statusColumnEdge != null) return statusColumnEdge;
      const NavigationRailEdge defaultEdge = NavigationRailEdge.right;
      if (cameraEdge == defaultEdge) return NavigationRailEdge.left;
      return defaultEdge;
    }

    if (size.width < maxSlabLandscapeHeight ||
        heightClassOf(size.height) == WindowHeightClass.expanded) {
      return null;
    }
    return preferredEdge ?? stripEdge;
  }

  static NavigationRailEdge? _cameraEdgeFromInsets({
    required double leftInset,
    required double rightInset,
  }) {
    if ((leftInset - rightInset).abs() < symmetricInsetTolerance) return null;
    return leftInset > rightInset
        ? NavigationRailEdge.left
        : NavigationRailEdge.right;
  }

  static NavigationRailEdge? _statusStripEdgeOf({
    required double leftInset,
    required double rightInset,
  }) {
    final bool hasLeft = leftInset >= minStatusStripWidth;
    final bool hasRight = rightInset >= minStatusStripWidth;
    if (hasLeft && !hasRight) return NavigationRailEdge.left;
    if (hasRight && !hasLeft) return NavigationRailEdge.right;
    if (hasLeft && hasRight) {
      if ((leftInset - rightInset).abs() < symmetricInsetTolerance) {
        return null;
      }
      return leftInset > rightInset
          ? NavigationRailEdge.left
          : NavigationRailEdge.right;
    }
    return null;
  }

  static bool usesNavigationRailOf(
    Size size, {
    double leftInset = 0,
    double rightInset = 0,
    NavigationRailEdge? preferredEdge,
    bool hasFold = false,
    NavigationRailEdge? cameraEdge,
  }) =>
      navigationRailEdgeOf(
        size,
        leftInset: leftInset,
        rightInset: rightInset,
        preferredEdge: preferredEdge,
        hasFold: hasFold,
        cameraEdge: cameraEdge,
      ) !=
      null;

  static Size boundedIllustrationOf({
    required Size desired,
    required double availableHeight,
  }) {
    final double maxHeight = availableHeight * maxIllustrationHeightRatio;
    if (maxHeight <= 0 || desired.height <= maxHeight) return desired;
    return desired * (maxHeight / desired.height);
  }

  static bool isFoldingFeature(DisplayFeature feature) =>
      feature.type == DisplayFeatureType.hinge ||
      feature.type == DisplayFeatureType.fold;

  /// Mirrors Jetpack FoldingFeature.isSeparating: a half-opened fold, or a
  /// physical hinge that occludes content even when flat (Surface Duo class).
  static bool isSeparatingFeature(DisplayFeature feature) =>
      feature.state == DisplayFeatureState.postureHalfOpened ||
      (feature.type == DisplayFeatureType.hinge && !feature.bounds.isEmpty);

  static DisplayFeature? verticalDisplayFeatureOf(
    List<DisplayFeature> features,
    Size size,
  ) => _splitFeatureOf(features, size, vertical: true);

  static DisplayFeature? horizontalDisplayFeatureOf(
    List<DisplayFeature> features,
    Size size,
  ) => _splitFeatureOf(features, size, vertical: false);

  static DisplayFeature? _splitFeatureOf(
    List<DisplayFeature> features,
    Size size, {
    required bool vertical,
  }) {
    for (final DisplayFeature feature in features) {
      if (!isFoldingFeature(feature)) continue;
      if (feature.bounds.isEmpty &&
          feature.state != DisplayFeatureState.postureHalfOpened) {
        continue;
      }
      final bool isVertical = feature.bounds.width < feature.bounds.height;
      if (isVertical != vertical) continue;
      final double span = vertical
          ? feature.bounds.height
          : feature.bounds.width;
      final double axis = vertical ? size.height : size.width;
      if (axis <= 0 || span < axis * 0.5) continue;
      return feature;
    }
    return null;
  }

  static DeviceFoldPosture postureOf(List<DisplayFeature> features, Size size) {
    final DisplayFeature? vertical = verticalDisplayFeatureOf(features, size);
    if (vertical != null &&
        vertical.state == DisplayFeatureState.postureHalfOpened) {
      return DeviceFoldPosture.bookHalfOpened;
    }
    final DisplayFeature? horizontal = horizontalDisplayFeatureOf(
      features,
      size,
    );
    if (horizontal != null &&
        horizontal.state == DisplayFeatureState.postureHalfOpened) {
      return DeviceFoldPosture.tabletopHalfOpened;
    }
    return DeviceFoldPosture.flat;
  }
}

extension FoldableContext on BuildContext {
  Size get windowSize => MediaQuery.sizeOf(this);
  double get windowWidth => windowSize.width;
  double get windowHeight => windowSize.height;
  EdgeInsets get safePadding => MediaQuery.paddingOf(this);

  WindowWidthClass get widthClass =>
      FoldableBreakpoints.widthClassOf(windowWidth);
  WindowHeightClass get heightClass =>
      FoldableBreakpoints.heightClassOf(windowHeight);

  bool get isCompactWidth => widthClass == WindowWidthClass.compact;
  bool get isMediumWidth => widthClass == WindowWidthClass.medium;
  bool get isExpandedWidth => widthClass == WindowWidthClass.expanded;
  bool get isCompactHeight => heightClass == WindowHeightClass.compact;
  bool get isExpandedHeight => heightClass == WindowHeightClass.expanded;
  bool get isLandscape => windowWidth > windowHeight;
  bool get isWideScreen => !isCompactWidth;
  bool get isLargeScreen => windowWidth >= FoldableBreakpoints.largeWidthMin;
  bool get isShortScreen => isCompactHeight;
  bool get isTallWindow => FoldableBreakpoints.isTallWindowOf(
    windowSize,
    safeTop: safePadding.top,
    safeBottom: safePadding.bottom,
  );
  bool get isTwoPane => FoldableBreakpoints.isTwoPaneOf(windowSize);
  bool get isSidePane => FoldableBreakpoints.isSidePaneOf(windowSize);
  bool get isTwoColumn => FoldableBreakpoints.isTwoColumnOf(
    windowSize,
    horizontalInset: safePadding.horizontal,
  );

  double get referenceMobileWidth =>
      FoldableBreakpoints.referenceMobileWidthOf(windowSize);
  double get contentScale => FoldableBreakpoints.scaleOf(windowSize);
  double get maxContentWidth => FoldableBreakpoints.maxContentWidth;

  /// Side gutter that centres a 560dp column; 16 on phones.
  double get centeredInset => FoldableBreakpoints.centeredInsetOf(
    windowWidth,
    cap: FoldableBreakpoints.maxReadingWidth,
  );

  Widget constrained({required Widget child, double? maxWidth}) {
    return Center(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: maxWidth ?? maxContentWidth),
        child: child,
      ),
    );
  }

  Size boundedIllustrationOf({
    required Size desired,
    required double availableHeight,
  }) {
    return FoldableBreakpoints.boundedIllustrationOf(
      desired: desired,
      availableHeight: availableHeight,
    );
  }

  List<DisplayFeature> get displayFeatures =>
      MediaQuery.displayFeaturesOf(this);
  FoldGeometry? get foldGeometry => FoldGeometryScope.maybeOf(this);

  DisplayFeature? get verticalDisplayFeature =>
      FoldableBreakpoints.verticalDisplayFeatureOf(displayFeatures, windowSize);

  DisplayFeature? get horizontalDisplayFeature =>
      FoldableBreakpoints.horizontalDisplayFeatureOf(
        displayFeatures,
        windowSize,
      );

  DeviceFoldPosture get foldPosture =>
      FoldableBreakpoints.postureOf(displayFeatures, windowSize);

  bool get isBookPosture => foldPosture == DeviceFoldPosture.bookHalfOpened;
  bool get isTabletopPosture =>
      foldPosture == DeviceFoldPosture.tabletopHalfOpened;

  DisplayFeature? get separatingVerticalFeature {
    final DisplayFeature? feature = verticalDisplayFeature;
    return feature != null && FoldableBreakpoints.isSeparatingFeature(feature)
        ? feature
        : null;
  }

  DisplayFeature? get separatingHorizontalFeature {
    final DisplayFeature? feature = horizontalDisplayFeature;
    return feature != null && FoldableBreakpoints.isSeparatingFeature(feature)
        ? feature
        : null;
  }

  bool get hasFold {
    if (FoldableBreakpoints.isSlabPhoneOf(windowSize)) {
      return displayFeatures.any(FoldableBreakpoints.isFoldingFeature);
    }
    return (foldGeometry?.isSupported ?? false) ||
        (foldGeometry?.regions.isNotEmpty ?? false) ||
        (foldGeometry?.verticalBarEdge != null) ||
        displayFeatures.any(FoldableBreakpoints.isFoldingFeature);
  }

  NavigationRailEdge? get cameraCutoutEdge {
    final NavigationRailEdge? nativeEdge = foldGeometry?.cameraEdge;
    if (nativeEdge != null) return nativeEdge;
    if (foldGeometry != null &&
        (foldGeometry!.verticalBarEdge != null ||
            foldGeometry!.regions.isNotEmpty)) {
      return null;
    }
    final Size size = windowSize;
    final double half = size.width / 2;
    final double leftZone = math.max(
      FoldableBreakpoints.navigationRailWidth,
      safePadding.left,
    );
    final double rightZone = math.max(
      FoldableBreakpoints.navigationRailWidth,
      safePadding.right,
    );
    NavigationRailEdge? edge;
    for (final DisplayFeature feature in displayFeatures) {
      if (feature.type != DisplayFeatureType.cutout) continue;
      if (feature.bounds.height >= size.height * 0.85) continue;
      final bool touchesLeft =
          feature.bounds.left <= leftZone && feature.bounds.center.dx <= half;
      final bool touchesRight =
          feature.bounds.right >= size.width - rightZone &&
          feature.bounds.center.dx > half;
      if (!touchesLeft && !touchesRight) continue;
      final NavigationRailEdge side = touchesLeft
          ? NavigationRailEdge.left
          : NavigationRailEdge.right;
      if (edge != null && edge != side) return null;
      edge = side;
    }
    return edge;
  }

  NavigationRailEdge? get navigationRailEdge =>
      FoldableBreakpoints.navigationRailEdgeOf(
        windowSize,
        leftInset: safePadding.left,
        rightInset: safePadding.right,
        preferredEdge: foldGeometry?.verticalBarEdgeFor(
          Directionality.maybeOf(this) ?? TextDirection.ltr,
        ),
        hasFold: hasFold,
        cameraEdge: cameraCutoutEdge,
      );

  Alignment get navigationRailAlignment {
    if (FoldableBreakpoints.isSlabPhoneOf(windowSize)) {
      return Alignment.center;
    }
    final FoldGeometry? geometry = foldGeometry;
    final bool hasDuoOcclusion =
        geometry?.regions.any((FoldRegion r) => !r.isDivision && r.isUsable) ??
        false;
    final bool isStatusStripRail = FoldableBreakpoints.usesStatusStripRailOf(
      windowSize,
      leftInset: safePadding.left,
      rightInset: safePadding.right,
      preferredEdge: geometry?.verticalBarEdgeFor(
        Directionality.maybeOf(this) ?? TextDirection.ltr,
      ),
      hasFold: hasFold,
    );
    if (!isLandscape || isStatusStripRail || hasDuoOcclusion) {
      return Alignment.bottomCenter;
    }
    return Alignment.center;
  }

  bool get prefersNavigationRail => navigationRailEdge != null;
}

/// Confines a single-pane child to the larger usable side of a vertical
/// separating hinge/fold, updating child MediaQuery and animating safely.
class FoldPaneConfiner extends StatefulWidget {
  const FoldPaneConfiner({
    super.key,
    required this.child,
    this.duration = FoldableMotion.layoutDuration,
    this.curve = FoldableMotion.layoutCurve,
  });

  final Widget child;
  final Duration duration;
  final Curve curve;

  static List<DisplayFeature> remainingFeaturesFor(
    List<DisplayFeature> features, {
    required DisplayFeature consumed,
    required double shiftX,
    required double paneWidth,
  }) {
    final List<DisplayFeature> remaining = <DisplayFeature>[];
    for (final DisplayFeature feature in features) {
      if (feature.type == consumed.type &&
          feature.state == consumed.state &&
          feature.bounds == consumed.bounds) {
        continue;
      }
      final Rect shifted = shiftX == 0
          ? feature.bounds
          : feature.bounds.shift(Offset(-shiftX, 0));
      if (shifted.right < 0 || shifted.left > paneWidth) continue;
      remaining.add(
        DisplayFeature(
          bounds: shifted,
          type: feature.type,
          state: feature.state,
        ),
      );
    }
    return remaining;
  }

  @override
  State<FoldPaneConfiner> createState() => _FoldPaneConfinerState();
}

class _FoldPaneConfinerState extends State<FoldPaneConfiner>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: widget.duration,
    value: 1.0,
  );
  late final CurvedAnimation _curved = CurvedAnimation(
    parent: _controller,
    curve: widget.curve,
  );

  bool _hasInitialized = false;
  EdgeInsets _fromPadding = EdgeInsets.zero;
  EdgeInsets _targetPadding = EdgeInsets.zero;
  double _lastWindowWidth = 0;

  @override
  void dispose() {
    _curved.dispose();
    _controller.dispose();
    super.dispose();
  }

  void _syncAnimation(
    BuildContext context,
    EdgeInsets targetPadding,
    double windowWidth,
  ) {
    if (!_hasInitialized) {
      _hasInitialized = true;
      _fromPadding = targetPadding;
      _targetPadding = targetPadding;
      _lastWindowWidth = windowWidth;
      _controller.value = 1.0;
      return;
    }
    if (targetPadding != _targetPadding) {
      _fromPadding = _effectivePadding(
        _lastWindowWidth > 0 ? _lastWindowWidth : windowWidth,
      );
      _targetPadding = targetPadding;
      final Duration effectiveDuration = FoldableMotion.durationOf(
        context,
        widget.duration,
      );
      if (effectiveDuration == Duration.zero) {
        _fromPadding = targetPadding;
        _controller.value = 1.0;
      } else {
        _controller
          ..duration = effectiveDuration
          ..forward(from: 0.0);
      }
    }
    _lastWindowWidth = windowWidth;
  }

  EdgeInsets _effectivePadding(double windowWidth) {
    final EdgeInsets raw =
        EdgeInsets.lerp(_fromPadding, _targetPadding, _curved.value) ??
        _targetPadding;
    final double minChildWidth = math.min(
      windowWidth,
      FoldableBreakpoints.minPaneWidth,
    );
    final double maxAllowedHorizontal = math.max(
      0.0,
      windowWidth - minChildWidth,
    );
    if (raw.horizontal <= maxAllowedHorizontal || raw.horizontal <= 0) {
      return raw;
    }
    final double scale = maxAllowedHorizontal / raw.horizontal;
    return EdgeInsets.fromLTRB(
      raw.left * scale,
      raw.top,
      raw.right * scale,
      raw.bottom,
    );
  }

  @override
  Widget build(BuildContext context) {
    final Size windowSize = MediaQuery.sizeOf(context);
    final EdgeInsets padding = MediaQuery.paddingOf(context);
    final List<DisplayFeature> displayFeatures = MediaQuery.displayFeaturesOf(
      context,
    );
    final DisplayFeature? feature = context.separatingVerticalFeature;

    EdgeInsets targetPadding = EdgeInsets.zero;
    Size? overrideSize;
    bool stripLeft = false;
    bool stripRight = false;
    List<DisplayFeature>? overrideDisplayFeatures;

    if (feature != null) {
      final double windowWidth = windowSize.width;
      final double rightWidth = math.max(0, windowWidth - feature.bounds.right);
      final double leftWidth = math.max(0, feature.bounds.left);
      final double rightUsable = math.max(0, rightWidth - padding.right);
      final double leftUsable = math.max(0, leftWidth - padding.left);
      // An even split goes left, where Flutter opens dialogs and sheets in LTR.
      final bool useRightPane = rightUsable > leftUsable;
      final double paneWidth = useRightPane ? rightWidth : leftWidth;
      final double usablePaneWidth = useRightPane ? rightUsable : leftUsable;
      if (usablePaneWidth >= FoldableBreakpoints.minPaneWidth) {
        final double paneLeft = useRightPane ? feature.bounds.right : 0;
        overrideDisplayFeatures = FoldPaneConfiner.remainingFeaturesFor(
          displayFeatures,
          consumed: feature,
          shiftX: paneLeft,
          paneWidth: paneWidth,
        );
        targetPadding = useRightPane
            ? EdgeInsets.only(left: feature.bounds.right)
            : EdgeInsets.only(
                right: math.max(0, windowWidth - feature.bounds.left),
              );
        overrideSize = Size(paneWidth, windowSize.height);
        stripLeft = useRightPane;
        stripRight = !useRightPane;
      }
    }

    _syncAnimation(context, targetPadding, windowSize.width);

    return AnimatedBuilder(
      animation: _curved,
      child: Builder(
        builder: (BuildContext ctx) {
          final MediaQueryData mq = MediaQuery.of(ctx);
          final MediaQueryData resolved = overrideSize == null
              ? mq
              : mq.copyWith(
                  size: overrideSize,
                  padding: mq.padding.copyWith(
                    left: stripLeft ? 0 : mq.padding.left,
                    right: stripRight ? 0 : mq.padding.right,
                  ),
                  viewPadding: mq.viewPadding.copyWith(
                    left: stripLeft ? 0 : mq.viewPadding.left,
                    right: stripRight ? 0 : mq.viewPadding.right,
                  ),
                  displayFeatures: overrideDisplayFeatures,
                );
          return MediaQuery(data: resolved, child: widget.child);
        },
      ),
      builder: (context, child) {
        final EdgeInsets padding = _effectivePadding(windowSize.width);
        return Padding(
          padding: padding,
          child: PageBleed.add(context, padding, child!),
        );
      },
    );
  }
}

/// Applies a subtle fade when discrete layout modes change (for example,
/// `twoColumns`, `isCompactHeight`, or `tilesPerRow`).
///
/// It keeps its own subtree mounted, but a widget that moves to a different
/// parent inside [child] still loses its State. Give such widgets a GlobalKey,
/// as `TwoColumnBody` in foldable_layouts.dart does.
class AdaptiveLayoutTransition extends StatefulWidget {
  const AdaptiveLayoutTransition({
    super.key,
    required this.layoutKey,
    required this.child,
    this.duration = FoldableMotion.contentSwitchDuration,
    this.curve = FoldableMotion.layoutCurve,
    this.beginOpacity = 0.72,
  });

  final Object layoutKey;
  final Widget child;
  final Duration duration;
  final Curve curve;
  final double beginOpacity;

  @override
  State<AdaptiveLayoutTransition> createState() =>
      _AdaptiveLayoutTransitionState();
}

class _AdaptiveLayoutTransitionState extends State<AdaptiveLayoutTransition>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: widget.duration,
    value: 1.0,
  );
  late CurvedAnimation _curvedAnimation = CurvedAnimation(
    parent: _controller,
    curve: widget.curve,
  );
  late Animation<double> _opacity = Tween<double>(
    begin: widget.beginOpacity,
    end: 1.0,
  ).animate(_curvedAnimation);

  @override
  void didUpdateWidget(AdaptiveLayoutTransition oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.curve != widget.curve ||
        oldWidget.beginOpacity != widget.beginOpacity) {
      _curvedAnimation.dispose();
      _curvedAnimation = CurvedAnimation(
        parent: _controller,
        curve: widget.curve,
      );
      _opacity = Tween<double>(
        begin: widget.beginOpacity,
        end: 1.0,
      ).animate(_curvedAnimation);
    }
    if (oldWidget.layoutKey != widget.layoutKey) {
      final Duration effectiveDuration = FoldableMotion.durationOf(
        context,
        widget.duration,
      );
      if (effectiveDuration == Duration.zero) {
        _controller.value = 1.0;
      } else {
        _controller
          ..duration = effectiveDuration
          ..forward(from: 0.0);
      }
    }
  }

  @override
  void dispose() {
    _curvedAnimation.dispose();
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: _opacity,
      child: RepaintBoundary(child: widget.child),
    );
  }
}

/// Scrollable, width-capped single-pane body that centers vertically on tall
/// windows and scrolls cleanly on short clamshell/landscape viewports.
class ResponsiveContentBody extends StatelessWidget {
  const ResponsiveContentBody({
    super.key,
    required this.builder,
    this.maxWidth = FoldableBreakpoints.maxReadingWidth,
  });

  final Widget Function(BuildContext context, double availableHeight) builder;
  final double maxWidth;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        return SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: constraints.maxHeight),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: maxWidth),
                child: builder(context, constraints.maxHeight),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// App root wrapper for `MaterialApp.builder`: feeds iOS fold geometry into
/// `MediaQuery.displayFeatures` and keeps rotation in step with the physical
/// display. Hinges and side insets are handled per route by [FoldablePage], so
/// dialogs and the navigation shell still see the real window.
class FoldableRoot extends StatefulWidget {
  const FoldableRoot({super.key, this.source, required this.child});

  final FoldGeometrySource? source;
  final Widget child;

  @override
  State<FoldableRoot> createState() => _FoldableRootState();
}

class _FoldableRootState extends State<FoldableRoot> {
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Depend on size so moving between the cover and inner display
    // re-evaluates; the policy dedupes, so repeats never reach the platform.
    MediaQuery.sizeOf(context);
    FoldableOrientationPolicy.applyForView(View.of(context));
  }

  @override
  Widget build(BuildContext context) =>
      FoldBridgeScope(source: widget.source, child: widget.child);
}

/// Frame of every full-screen route. Turns side insets (iPhone Duo status
/// strip, landscape notch, a navigation rail) into real layout space and,
/// unless [spansHinge], keeps the page on one side of a separating hinge.
///
/// Portrait phones get zero padding and an unchanged `MediaQuery`. Put it in the
/// router's page builder so one edit covers every route.
class FoldablePage extends StatelessWidget {
  const FoldablePage({
    super.key,
    required this.child,
    this.spansHinge = false,
    this.background,
  });

  final Widget child;

  /// For pages that place their own columns on either side of the hinge.
  final bool spansHinge;

  /// Colour of the strips around the page. By default the page's own `Scaffold`
  /// colour is used; set it for pages without an opaque `Material`.
  final Color? background;

  @override
  Widget build(BuildContext context) {
    final Widget page = TypingSpace(child: child);
    return _PageFrame(
      background: background,
      isFramed:
          MediaQuery.paddingOf(context).horizontal > 0 ||
          context.separatingVerticalFeature != null,
      child: spansHinge
          ? _SideInsets(child: page)
          : FoldableOverlay(child: page),
    );
  }
}

/// [FoldablePage] without a frame colour, for full-screen `showGeneralDialog`
/// content and other custom routes.
class FoldableOverlay extends StatelessWidget {
  const FoldableOverlay({super.key, required this.child});

  final Widget child;

  // No slide between panes: mid-animation widths are narrower than any device
  // and overflow content that fits both the start and the end state.
  @override
  Widget build(BuildContext context) => FoldPaneConfiner(
    duration: Duration.zero,
    child: _SideInsets(child: child),
  );
}

/// Moves side insets out of `MediaQuery.padding` into real layout space.
/// Side insets for a width-capped bottom sheet that cannot use `useSafeArea`
/// (a `DraggableScrollableSheet` would shrink by the top inset). The centred
/// sheet already clears part of the inset; this adds only the rest.
class SheetSideInsets extends StatelessWidget {
  const SheetSideInsets({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final double window = MediaQuery.sizeOf(context).width;
    final EdgeInsets insets = MediaQuery.paddingOf(context);
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final double margin = (window - constraints.maxWidth) / 2;
        return Padding(
          padding: EdgeInsets.only(
            left: math.max(0, insets.left - margin),
            right: math.max(0, insets.right - margin),
          ),
          child: child,
        );
      },
    );
  }
}

class _SideInsets extends StatelessWidget {
  const _SideInsets({required this.child});

  final Widget child;

  static MediaQueryData _trimmed(MediaQueryData mq, double left, double right) {
    if (left == 0 && right == 0) return mq;
    EdgeInsets trim(EdgeInsets e) => e.copyWith(
      left: math.max(0, e.left - left),
      right: math.max(0, e.right - right),
    );
    return mq.copyWith(
      size: Size(math.max(0, mq.size.width - left - right), mq.size.height),
      padding: trim(mq.padding),
      viewPadding: trim(mq.viewPadding),
      displayFeatures: <DisplayFeature>[
        for (final DisplayFeature f in mq.displayFeatures)
          DisplayFeature(
            bounds: f.bounds.shift(Offset(-left, 0)),
            type: f.type,
            state: f.state,
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final EdgeInsets padding = MediaQuery.paddingOf(context);
    return Padding(
      padding: EdgeInsets.only(left: padding.left, right: padding.right),
      child: PageBleed.add(
        context,
        padding,
        Builder(
          builder: (BuildContext context) => MediaQuery(
            data: _trimmed(MediaQuery.of(context), padding.left, padding.right),
            child: child,
          ),
        ),
      ),
    );
  }
}

/// Fills the frame around an inset page with that page's own `Scaffold` colour,
/// so side strips and the empty hinge pane do not read as a second surface.
class _PageFrame extends SingleChildRenderObjectWidget {
  const _PageFrame({
    required this.background,
    required this.isFramed,
    required super.child,
  });

  final Color? background;
  final bool isFramed;

  @override
  _RenderPageFrame createRenderObject(BuildContext context) =>
      _RenderPageFrame(background, isFramed);

  @override
  void updateRenderObject(BuildContext context, _RenderPageFrame renderObject) {
    renderObject
      ..background = background
      ..isFramed = isFramed
      ..markNeedsPaint();
  }
}

class _RenderPageFrame extends RenderProxyBox {
  _RenderPageFrame(this.background, this.isFramed);

  Color? background;
  bool isFramed;

  /// The outermost opaque `Material` as tall as the page. Read while painting:
  /// a colour change inside the page repaints up to the route's boundary, which
  /// is above this box.
  Color? _pageColor(RenderObject node) {
    if (node is RenderBox &&
        (!node.hasSize || node.size.height < size.height)) {
      return null;
    }
    if (node is RenderPhysicalModel && node.color.a == 1) return node.color;
    Color? found;
    node.visitChildren((RenderObject child) => found ??= _pageColor(child));
    return found;
  }

  @override
  void paint(PaintingContext context, Offset offset) {
    final RenderBox? child = this.child;
    if (isFramed && child != null) {
      final Color? color = background ?? _pageColor(child);
      if (color != null) {
        context.canvas.drawRect(offset & size, Paint()..color = color);
      }
    }
    super.paint(context, offset);
  }
}

/// How far the page frame reaches past the content on either side, once hinge
/// panes and side insets are taken off. [SideBleed] paints into it.
class PageBleed extends InheritedWidget {
  const PageBleed({super.key, required this.insets, required super.child});

  final EdgeInsets insets;

  static EdgeInsets of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<PageBleed>()?.insets ??
      EdgeInsets.zero;

  static Widget add(BuildContext context, EdgeInsets extra, Widget child) =>
      PageBleed(
        insets:
            of(context) + EdgeInsets.only(left: extra.left, right: extra.right),
        child: child,
      );

  @override
  bool updateShouldNotify(PageBleed oldWidget) => insets != oldWidget.insets;
}

/// Widens a page backdrop to the full page frame, so a gradient is not cut off
/// along a notch, a navigation rail or a hinge. A plain pass-through where
/// nothing was taken off.
///
/// An ancestor that clips to the page (a nested `Navigator`, a scroll view)
/// still cuts it, so keep such ancestors as wide as the window.
class SideBleed extends StatelessWidget {
  const SideBleed({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final EdgeInsets bleed = PageBleed.of(context);
    if (bleed.horizontal == 0) return child;
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final double width = constraints.maxWidth + bleed.horizontal;
        // A backdrop taller than its page (landscape, keyboard open) would make
        // the Stack clip, sides included, so it reports no height of its own.
        return SizedBox(
          height: constraints.hasTightHeight ? null : 0,
          child: OverflowBox(
            alignment: Alignment(2 * bleed.left / bleed.horizontal - 1, -1),
            minWidth: width,
            maxWidth: width,
            maxHeight: constraints.hasTightHeight ? null : double.infinity,
            child: child,
          ),
        );
      },
    );
  }
}

/// A [DecoratedBox] for bars whose colour differs from the page: the decoration
/// reaches the page frame like [SideBleed], the child keeps its own width.
class SideBleedBox extends StatelessWidget {
  const SideBleedBox({
    super.key,
    required this.decoration,
    required this.child,
  });

  final Decoration decoration;
  final Widget child;

  @override
  Widget build(BuildContext context) => Stack(
    clipBehavior: Clip.none,
    fit: StackFit.passthrough,
    children: <Widget>[
      Positioned.fill(
        child: SideBleed(child: DecoratedBox(decoration: decoration)),
      ),
      child,
    ],
  );
}

/// Tells a page that the open keyboard leaves it too little height for its
/// field and its pinned chrome together: a phone held sideways, a flip cover.
///
/// Must sit above the page's `Scaffold`, which removes the keyboard inset from
/// its body's `MediaQuery`; [FoldablePage] already includes it.
class TypingSpace extends StatelessWidget {
  const TypingSpace({super.key, required this.child});

  final Widget child;

  static const double minHeight = 320;

  static bool isCramped(BuildContext context) =>
      context
          .dependOnInheritedWidgetOfExactType<_TypingSpaceScope>()
          ?.isCramped ??
      false;

  @override
  Widget build(BuildContext context) {
    final double keyboard = MediaQuery.viewInsetsOf(context).bottom;
    return _TypingSpaceScope(
      isCramped:
          keyboard > 0 &&
          MediaQuery.sizeOf(context).height - keyboard < minHeight,
      child: child,
    );
  }
}

class _TypingSpaceScope extends InheritedWidget {
  const _TypingSpaceScope({required this.isCramped, required super.child});

  final bool isCramped;

  @override
  bool updateShouldNotify(_TypingSpaceScope oldWidget) =>
      isCramped != oldWidget.isCramped;
}

/// Gives a pinned bar's or heading's height to the field while [TypingSpace] is
/// cramped. Never wrap the field itself.
class HideWhileTyping extends StatelessWidget {
  const HideWhileTyping({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) =>
      Offstage(offstage: TypingSpace.isCramped(context), child: child);
}
