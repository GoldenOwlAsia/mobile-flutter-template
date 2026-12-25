# Layout Migration Patterns (Before -> After)

Use these patterns when migrating a Flutter app built only for slab phones. Every example uses only `flutter/widgets.dart`, `flutter/material.dart`, `flutter/services.dart`, `foldable_core.dart`, and `foldable_layouts.dart`.

**Contents**: 1 Root & routes · 2 Navigation shell · 3 Single-pane & forms · 4 Two columns, grids, sticky bars · 5 Canvas + controls · 6 Scaling & images · 7 Dialogs, sheets, overlays · 8 Short windows & keyboard

---

## 1. App Root, Routes & Legacy Screen Helpers (`main.dart` / `app.dart` / router)

```dart
// ❌ BEFORE: locked portrait, no edge-to-edge, no iOS fold bridge
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setPreferredOrientations(<DeviceOrientation>[
    DeviceOrientation.portraitUp,
  ]);
  runApp(const MyApp());
}

// ✅ AFTER: dynamic orientation policy + edge-to-edge + iOS DisplayFeature bridge
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  FoldableOrientationPolicy.applyForCurrentDisplay();
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
  runApp(const MyApp());
}

// MaterialApp / MaterialApp.router:
builder: (BuildContext context, Widget? child) => FoldableRoot(child: child!),
```

`FoldableRoot` feeds the iOS bridge into `displayFeatures` and re-applies the orientation policy when the window moves to another display. It does **not** inset anything, so dialogs and the navigation shell still see the real window.

### One frame for every route

Put `FoldablePage` in the router's page builder. One edit then covers every full-screen route, including ones added later:

```dart
Page<void> buildPage(GoRouterState state, Widget child, {bool spansHinge = false}) =>
    MaterialPage<void>(
      key: state.pageKey,
      child: FoldablePage(spansHinge: spansHinge, child: child),
    );
```

`FoldablePage` moves side insets (Duo status strip, landscape notch, rail) into real layout space, keeps the whole page **including its app bar** on one side of a separating hinge, and paints the strips around it in the page's own colour. On a portrait phone it adds no padding and leaves `MediaQuery` unchanged.

| Page | Use |
|---|---|
| Form, detail, reading, list, settings | `FoldablePage(child: page)` |
| Places its own columns on both sides of the hinge | `FoldablePage(spansHinge: true, child: page)` + section 4 |
| Full-bleed camera, map, media, game canvas | No `FoldablePage`; confine only the controls with `FoldPaneConfiner` |

**Check every branch of the page builder.** A route that returns `NoTransitionPage` when animations are off, or builds its own `MaterialPageRoute`, skips `FoldablePage`, so the page breaks only for people who use Reduce Motion. Turn the animation off inside the shared builder's transition instead.

**Frame a `ShellRoute` or its pages, never both.** A nested `Navigator` clips to its own box. If the shell is inside `FoldablePage`, that box is already one pane wide, so the header colour of every page in it stops at the crease. Leave the shell unframed and let each nested page frame itself.

**Give the `Scaffold` the page's real colour.** `FoldablePage` paints the strips with the first opaque page-high colour it finds. `Scaffold(body: ColoredBox(...))` shows the theme's default colour in the strips, beside a page of another colour.

Wrapping only the `body` leaves the `AppBar` title across the crease. Do not nest a second `SafeArea` for the sides inside: `padding.left/right` is already zero there.

### Legacy screen helpers

If migrating a codebase with a legacy static `AppScreens` / `wp()` / `hp()` helper:
- Never use `late MediaQueryData mediaQuery;` (crashes if read before the first build). Provide a fallback getter that reads `PlatformDispatcher.instance.views`.
- Sync `AppScreens.mediaQuery = mediaQuery;` in the root widget's `didChangeDependencies` during transition, while replacing call sites with `context.windowSize`, `context.referenceMobileWidth`, and `LayoutBuilder`.
- **Forbidden layout triggers**: never branch layout on `OrientationBuilder`, `MediaQuery.orientationOf(context)`, `Platform.isIOS` / `isTablet`, or hardcoded thresholds like `height > 770`, `height > 800`, or `width / 393`.

---

## 2. Adaptive Navigation Shell (`BottomNavigationBar` <-> `NavigationRail`)

| Device & Posture | Bar vs. Rail | Edge / Width / Alignment |
|---|---|---|
| iPhone Duo outer portrait (`466×678`, side status strip) | Vertical `NavigationRail` | Inside status-bar column (`max(72, inset)`), `Alignment.bottomCenter` |
| iPhone Duo outer landscape (`678×466`, side status strip + corner camera) | Vertical `NavigationRail` | Inside status-bar column, `Alignment.bottomCenter`, padded clear of corner camera (`railTopInset`/`railBottomInset`) |
| iPhone Duo inner landscape (`951×669`, side status strip) | Vertical `NavigationRail` | Inside status-bar column (`max(72, inset)`), `Alignment.bottomCenter`, padded clear of active occlusions |
| iPhone Duo inner unfolded portrait (`669×951`, side status strip) | Horizontal `BottomNavigationBar` | `FoldPaneConfiner` -> `SafeArea(top: false, bottom: false)` -> `Alignment.bottomCenter` (clear of hinge & `85dp` status strip) |
| Slab iPhone portrait (`393×852`) | Horizontal `BottomNavigationBar` | `FoldPaneConfiner` -> `SafeArea(top: false, bottom: false)` -> `Alignment.bottomCenter` |
| Slab iPhone landscape (`852×393`) | Vertical `NavigationRail` | Camera-free side (`cameraCutoutEdge` opposite), `Alignment.center` |
| Compact Android landscape (`640×360`, `width >= 480`) | Vertical `NavigationRail` | Trailing edge (or camera-free side), `Alignment.center` |
| Book-style foldable, half-opened and rotated (`883×852`, horizontal crease) | Vertical `NavigationRail` | Trailing edge, **lower half only**: starts at the crease |

```dart
// ✅ AFTER: use granular sizeOf/paddingOf in shell, isolate MediaQuery.of(ctx).copyWith
//    inside a thin Builder around navigationShell so keyboard animations never rebuild nav chrome.
final Size windowSize = MediaQuery.sizeOf(context);
final EdgeInsets padding = MediaQuery.paddingOf(context);
final NavigationRailEdge? railEdge = context.navigationRailEdge;
final bool usesRail = railEdge != null;
final bool railOnLeft = railEdge == NavigationRailEdge.left;

final NavigationRailEdge? cameraEdge = context.cameraCutoutEdge;
final bool isSymmetricCutout =
    context.foldGeometry?.verticalBarEdge == null &&
    (cameraEdge == null || cameraEdge == railEdge) &&
    FoldableBreakpoints.isSymmetricHorizontalCutout(
      leftInset: padding.left,
      rightInset: padding.right,
    );
final double edgeSideInset = railOnLeft ? padding.left : padding.right;

final double railEdgeOffset = (usesRail && isSymmetricCutout) ? edgeSideInset : 0;
final double railWidth = (usesRail && isSymmetricCutout)
    ? FoldableBreakpoints.navigationRailWidth
    : math.max(FoldableBreakpoints.navigationRailWidth, edgeSideInset);
final double reservedRailSpace = railEdgeOffset + railWidth;

final FoldGeometry? foldGeometry = context.foldGeometry;
final bool usesStatusStripRail = usesRail &&
    FoldableBreakpoints.usesStatusStripRailOf(
      windowSize,
      leftInset: padding.left,
      rightInset: padding.right,
      preferredEdge: foldGeometry?.verticalBarEdgeFor(
        Directionality.maybeOf(context) ?? TextDirection.ltr,
      ),
      hasFold: context.hasFold,
    );

double railTopInset = padding.top;
double railBottomInset = padding.bottom;
bool hasVerticalOcclusion = false;
if (usesRail) {
  if (usesStatusStripRail && context.isCompactHeight) {
    if (railOnLeft) {
      railTopInset = math.max(railTopInset, edgeSideInset);
    } else {
      railBottomInset = math.max(railBottomInset, edgeSideInset);
    }
  }
  if (foldGeometry != null) {
    final double railLeft = railOnLeft
        ? railEdgeOffset
        : windowSize.width - railEdgeOffset - railWidth;
    final double railRight = railLeft + railWidth;
    for (final FoldRegion region in foldGeometry.regions) {
      if (region.isDivision || !region.isUsable) continue;
      if (region.rect.right <= railLeft || region.rect.left >= railRight) continue;
      hasVerticalOcclusion = true;
      if (region.rect.center.dy < windowSize.height / 2) {
        railTopInset = math.max(railTopInset, region.rect.bottom);
      } else {
        railBottomInset = math.max(
          railBottomInset,
          windowSize.height - region.rect.top,
        );
      }
    }
  }
  if (!usesStatusStripRail &&
      !hasVerticalOcclusion &&
      context.navigationRailAlignment == Alignment.center) {
    final double symmetricVertical = math.max(railTopInset, railBottomInset);
    railTopInset = symmetricVertical;
    railBottomInset = symmetricVertical;
  }
}

// 1) Update BOTH padding and viewPadding inside a thin Builder so only the branch
//    sees keyboard viewInsets ticks while NavigationRail/BottomBar stay idle.
final Widget content = Builder(
  builder: (BuildContext ctx) {
    final MediaQueryData mq = MediaQuery.of(ctx);
    final MediaQueryData contentMq = usesRail
        ? mq.copyWith(
            padding: mq.padding.copyWith(
              bottom: mq.padding.bottom,
              left: railOnLeft ? math.max(mq.padding.left, reservedRailSpace) : mq.padding.left,
              right: railOnLeft ? mq.padding.right : math.max(mq.padding.right, reservedRailSpace),
            ),
            viewPadding: mq.viewPadding.copyWith(
              left: railOnLeft
                  ? math.max(mq.viewPadding.left, reservedRailSpace)
                  : mq.viewPadding.left,
              right: railOnLeft
                  ? mq.viewPadding.right
                  : math.max(mq.viewPadding.right, reservedRailSpace),
            ),
          )
        : mq.copyWith(
            padding: mq.padding.copyWith(bottom: math.max(mq.padding.bottom, 85)),
          );
    return MediaQuery(data: contentMq, child: navigationShell);
  },
);

// 2) Render rail or confined bottom bar with stable keys.
final Widget chrome = usesRail
    ? KeyedSubtree(
        key: ValueKey<String>(railOnLeft ? 'nav-rail-left' : 'nav-rail-right'),
        child: Align(
          alignment: railOnLeft ? Alignment.centerLeft : Alignment.centerRight,
          child: AnimatedPadding(
            duration: FoldableMotion.durationOf(context),
            curve: FoldableMotion.layoutCurve,
            padding: EdgeInsets.only(
              left: railOnLeft ? railEdgeOffset : 0,
              right: railOnLeft ? 0 : railEdgeOffset,
              top: railTopInset,
              bottom: railBottomInset,
            ),
            child: RepaintBoundary(
              child: MyNavigationRail(
                width: railWidth,
                alignment: context.navigationRailAlignment, // bottomCenter on Duo, center on slab
              ),
            ),
          ),
        ),
      )
    : KeyedSubtree(
        key: const ValueKey<String>('nav-bottom-bar'),
        child: FoldPaneConfiner(
          child: SafeArea(
            top: false,
            bottom: false,
            child: Align(
              alignment: Platform.isIOS ? Alignment.bottomCenter : const Alignment(0.0, 0.98),
              child: ConstrainedBox(
                constraints: const BoxConstraints(
                  maxWidth: FoldableBreakpoints.maxNavigationBarWidth,
                ),
                child: RepaintBoundary(child: MyBottomBar()),
              ),
            ),
          ),
        ),
      );

// 3) Wrap chrome swap in AnimatedSwitcher (bypass when reduceMotion is on) inside a
//    Scaffold(resizeToAvoidBottomInset: false, body: Stack(...)).
final bool reduceMotion = FoldableMotion.reduceMotionOf(context);
final Widget animatedChrome = reduceMotion
    ? chrome
    : AnimatedSwitcher(
        duration: FoldableMotion.chromeDuration,
        switchInCurve: FoldableMotion.switchInCurve,
        switchOutCurve: FoldableMotion.switchOutCurve,
        layoutBuilder: (Widget? currentChild, List<Widget> previousChildren) {
          return Stack(
            alignment: Alignment.center,
            fit: StackFit.expand,
            children: <Widget>[
              ...previousChildren,
              if (currentChild != null) currentChild,
            ],
          );
        },
        transitionBuilder: (Widget child, Animation<double> animation) {
          final Offset begin = switch (child.key) {
            const ValueKey<String>('nav-rail-left') => const Offset(-0.35, 0),
            const ValueKey<String>('nav-rail-right') => const Offset(0.35, 0),
            _ => const Offset(0, 0.35),
          };
          return IgnorePointer(
            ignoring: animation.status == AnimationStatus.reverse,
            child: FadeTransition(
              opacity: animation,
              child: SlideTransition(
                position: Tween<Offset>(begin: begin, end: Offset.zero)
                    .animate(animation),
                child: child,
              ),
            ),
          );
        },
        child: chrome,
      );
```

### Shell pitfalls

- **Keep the content as wide as the window** and report the rail through `padding` **and** `viewPadding`, as above. A narrower `Positioned` or `Row` child looks equivalent, but the nested `Navigator` clips to it, so page backdrops end in a hard edge beside the rail.
- **Decide once, in the shell.** Tabs below it see a size without the rail, so asking `context.navigationRailEdge` again there gives another answer. Pass the result down (an `InheritedWidget`) when a tab needs it, for example to drop its bottom-bar clearance.
- **A rail does not remove the home indicator.** A helper such as `bottomBarClearance(context)` that returns `0` in rail mode leaves the last list item under it. Return `MediaQuery.paddingOf(context).bottom`.
- **Keep the rail below a horizontal crease.** A centred rail on a half-opened, rotated Fold crosses the hinge. Start it there: `Positioned(top: context.separatingHorizontalFeature?.bounds.bottom ?? 0, bottom: 0, ...)`, with `SafeArea(top: false)` in that case because the status bar is in the other half.
- **Make the rail scrollable.** Five destinations with labels do not fit a 390dp-high landscape phone at text scale 1.3.
- **Same branch widget in both states.** Only the chrome is swapped; `navigationShell` keeps its place in the tree, or every tab reloads on rotation.
- Selected-item sizes that animate need a fixed outer box, or neighbours shift and a tight row overflows mid-animation.

---

## 3. Single-Pane, Reading, Lists & Auth Screens

### Standard Single-Pane (Settings, Reading, Detail)

```dart
// The route is already in FoldablePage (section 1).
Scaffold(
  appBar: AppBar(title: const Text('Settings')),
  body: SafeArea(
    child: ResponsiveContentBody(
      maxWidth: FoldableBreakpoints.maxListWidth, // 560 reading, 640 lists, 720 wide
      builder: (BuildContext context, double availableHeight) => Padding(
        padding: EdgeInsets.symmetric(horizontal: context.isCompactWidth ? 16 : 24),
        child: Column(children: <Widget>[/* ... */]),
      ),
    ),
  ),
  bottomNavigationBar: MyActionBar(),
);
```

Without `FoldablePage`, wrap `body` and `bottomNavigationBar` in `FoldPaneConfiner` separately.

### Auth / Form Screens (Compact Landscape & Flip Cover Safe)

```dart
// Adaptive spacing & logo height so forms stay usable on 678×466 and 340×420.
double authLogoHeightOf(BuildContext context) {
  if (context.isCompactHeight) return 56;
  if (context.isExpandedHeight) return 80;
  return 68;
}

double authTopGapOf(WindowHeightClass heightClass) {
  return switch (heightClass) {
    WindowHeightClass.compact => 16,
    WindowHeightClass.medium => 32,
    WindowHeightClass.expanded => 48,
  };
}

// Body: SafeArea(top: false) -> LayoutBuilder ->
//       SingleChildScrollView -> ConstrainedBox(minHeight) -> Center ->
//       ConstrainedBox(maxWidth: 440) -> child.
// Bottom action link: SafeArea(top: false) ->
//       Center(heightFactor: 1, child: ConstrainedBox(maxWidth: 440, child: child)).
```

### Edge-to-Edge Lists & Horizontal Chip Bars

Use `FoldableBreakpoints.centeredInsetOf(constraints.maxWidth, cap: FoldableBreakpoints.maxContentWidth)` so the scroll viewport extends edge-to-edge (smooth trackpad/touch scrolling in the gutters) while content aligns to a readable centered column. In a `CustomScrollView`, `SliverCenteredInset` does the same for one sliver.

Use `CenteredPane` instead of a `LayoutBuilder` for centring under `IntrinsicHeight` or `SliverFillRemaining(hasScrollBody: false)`: `LayoutBuilder` throws there.

---

## 4. Two-Column Portrait Rule, Responsive Grids & Full-Bleed Sticky Action Bars

### Portrait Tablet / Unfolded Rule (`context.isTwoColumn`)

Keep portrait tablets, iPads, and unfolded foldables (`669×951`, `740×840`, `1024×1366`) as **one centered column** (`maxReadingWidth = 560`). Switch to **two columns** only in landscape when usable width (minus `safePadding.horizontal`) is `>= 720dp`:

```dart
final bool twoColumns = FoldableBreakpoints.isTwoColumnOf(
  Size(constraints.maxWidth, viewportHeight),
  horizontalInset: safePadding.horizontal,
);
final double contentWidth = twoColumns
    ? FoldableBreakpoints.maxPaneWidth * 2 + FoldableBreakpoints.paneGap
    : FoldableBreakpoints.maxReadingWidth;
```

### What to split, and what to leave alone

| Split into two columns | Keep one centred column |
|---|---|
| Dashboard: summary + feed | Forms and multi-step flows |
| Hero or chart + list | Detail and reading pages |
| Calendar + the day's events | Settings |
| List + selected item | Drag-and-drop or game canvases |

A split needs two groups that are useful side by side. In book posture a single-column page leaves the other pane empty on purpose; that beats a form cut in half.

```dart
// On a FoldablePage(spansHinge: true). The gap lands on the hinge when there is one.
SingleChildScrollView(
  child: Center(
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: TwoColumnBody.capOf(context)),
      child: TwoColumnBody(
        single: <Widget>[summary, const SizedBox(height: 24), history],
        start: <Widget>[summary],
        end: <Widget>[history],
      ),
    ),
  ),
)
```

- Give `TwoColumnBody` the **same widget instances** in both arrangements (local variables, as here). It keeps their State when they move. Building a second copy for the other arrangement loses scroll offsets, reloads data and replays count-up animations on each rotation.
- **State dies at every place where the tree changes shape**, not only here. Search for these and give the moved child a `GlobalKey` held in a `State` (a key made in `build` is new each time):
  - `twoColumns ? Row(...) : Column(...)`, and list items that become columns. A native map or video is torn down and reloaded each time.
  - A wrapper that is there only sometimes: `if (fits) return child; return SingleChildScrollView(child: child);`. Always build the wrapper and let it do nothing. Otherwise a text field loses focus, a recording stops, and an awaited `showDialog` returns to a dead `context`, so its result is dropped.
  - A sliver list drops keyed items beyond its cache area anyway. State that must survive belongs above the list.
- Start it at the page's left edge and put padding inside the sections, or the gap misses the hinge.
- `TwoColumnRow` pairs sibling cards, `HingeHeader` keeps a heading off the crease, `LeadingSplitScrollView` pins a hero beside a scrolling column, `CreaseSplit` splits at a horizontal crease.
- Fall back to `single` while one column is empty or loading.
- A **side panel over a canvas** needs a rule that includes the short windows, measured on the width left after side strips: the Duo cover on its side is `678dp` wide but only `593dp` usable, so `width >= 600` stacks the panel over the whole map. Use `isLandscape && (isSidePane || isCompactHeight)` and cap the panel at half the window.
- A bubble or card that is a **fraction of the window** (`sizeOf(context).width * 0.7`) overflows inside a capped list or a pane. Use a fraction of `math.min(width, FoldableBreakpoints.maxListWidth)`, or a `LayoutBuilder`.

### Adaptive Metric / Card Grid

Derive column count from the bounded `contentWidth`. `AdaptiveLayoutTransition` fades the change; it does **not** keep the State of widgets that move to another parent, so give stateful tiles a `GlobalKey` or hold their state above the grid:

```dart
final double contentWidth = math.max(
  0,
  math.min(
    constraints.maxWidth - horizontalInset * 2,
    FoldableBreakpoints.maxContentWidth,
  ),
);
final int tilesPerRow = contentWidth >= 660
    ? 3
    : contentWidth < 300
        ? 1
        : 2;

return AdaptiveLayoutTransition(
  layoutKey: tilesPerRow,
  child: Column(children: buildTileRows(tiles, tilesPerRow)),
);
```

### Full-Bleed Sticky Bottom Action Bar

Inside a `FoldablePage`, use `SideBleedBox` for the bar's decoration so its colour reaches the window edge, and center the CTA. Outside one, wrap `bottomNavigationBar` in `FoldPaneConfiner`, paint the bar background full-bleed across the pane, and center the CTA inside a matching `maxWidth`:

```dart
bottomNavigationBar: FoldPaneConfiner(
  child: LayoutBuilder(
    builder: (BuildContext context, BoxConstraints constraints) {
      final bool twoColumns = FoldableBreakpoints.isTwoColumnOf(
        Size(constraints.maxWidth, viewportHeight),
        horizontalInset: MediaQuery.paddingOf(context).horizontal,
      );
      final double maxBarWidth = twoColumns
          ? FoldableBreakpoints.maxContentWidth
          : FoldableBreakpoints.maxReadingWidth;
      return Container(
        decoration: const BoxDecoration(
          color: barColor,
          borderRadius: BorderRadius.vertical(top: Radius.circular(30)),
        ),
        child: SafeArea(
          top: false,
          bottom: false,
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              twoColumns || !context.isCompactWidth ? 24 : 16,
              16,
              twoColumns || !context.isCompactWidth ? 24 : 16,
              16 + MediaQuery.paddingOf(context).bottom,
            ),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: maxBarWidth),
                child: actionColumn,
              ),
            ),
          ),
        ),
      );
    },
  ),
),
```

If the body scrolls behind the bar (`extendBody: true`), wrap the bar in `NotificationListener<SizeChangedLayoutNotification>` + `SizeChangedLayoutNotifier` and feed the measured height as the body's bottom scroll padding.

---

## 5. Unified Dual-Pane Canvas + Controls (Book, Tabletop, Side-Pane)

Keep a **single widget tree** (`LayoutBuilder` -> `Stack` -> `AnimatedPositioned`) so stateful children (maps, video players, scrollables) never lose state when folding, unfolding, or rotating. Resolve geometry in this exact priority order:

1. **Tabletop** (`final DisplayFeature? tabletopHinge = context.separatingHorizontalFeature;`):
   - Visual pane occupies top (`0 .. mapHeight`).
   - Controls pane occupies bottom (`mapHeight .. windowHeight`), clamped to `0.22..0.62` of `windowHeight`, with scoped `MediaQuery`:
     ```dart
     controlsMq = mq.copyWith(
       size: Size(mq.size.width, safeControlsHeight),
       padding: mq.padding.copyWith(top: 0),
       viewPadding: mq.viewPadding.copyWith(top: 0),
     );
     ```
   - **Critical guard**: guard any side-pane width clamping with `context.separatingHorizontalFeature == null` so a wide tabletop bottom pane is never squeezed to `300dp`.
   - **Performance**: resolve geometry using granular `sizeOf` / `paddingOf` / `displayFeaturesOf` and isolate `MediaQuery.of(ctx).copyWith(...)` inside a thin `Builder` wrapping the controls pane so keyboard animations never rebuild the outer `Stack` or canvas.

2. **Side-pane + vertical separating hinge** (`useSidePane && hinge != null`):
   - Controls pane occupies the left side up to `hinge.bounds.left` (when `hingeLeft >= minControlPaneWidth && rightUsableWidth >= 200`), stripping right padding and filtering `displayFeatures` with `FoldPaneConfiner.remainingFeaturesFor`.
   - Visual pane occupies the right side starting at `hinge.bounds.right`.

3. **Side-pane flat** (`useSidePane && hinge == null`):
   - Controls pane clamped to `(baseWidth * 0.44).clamp(300, isExpanded ? 480 : 420)` on the left; visual pane fills the remaining right space.

4. **Compact / portrait book posture** (`!useSidePane && hinge != null`):
   - Visual pane renders full-bleed behind; controls confine to the larger usable side (`useRightPane = rightWidth > leftWidth`) with scoped `MediaQuery` (`size`, stripped hinge-side `padding`/`viewPadding`, `remainingFeaturesFor`).

5. **Compact flat**:
   - Visual pane full-bleed behind; controls full-width.

### Sliver / Detail Tabletop Banner Clamping

On detail screens with a collapsible hero banner, clamp banner height above the horizontal crease:

```dart
double tabletopBannerHeight(BuildContext context, {required double minHeight}) {
  final DisplayFeature? hinge = context.separatingHorizontalFeature;
  if (hinge == null) return double.infinity;
  final double topInset = MediaQuery.paddingOf(context).top;
  return math.max(minHeight, hinge.bounds.top - topInset);
}
```

### After the canvas changes size

A map, chart or canvas that was positioned for the old size is wrong after a rotation, with no error:

- **Re-fit the camera** when the size changes, unless the user has moved it or selected something.
- **Re-project overlay markers** (widgets placed from map coordinates). Resizing a native map may not send a camera event. Project on the next frame and again once the native view has settled (~400ms); listen to the canvas's own size, which also covers half-folding in an unchanged window.
- **Targets captured at the start of an animation** (a coin flying to a jar) move as well: read the target each frame rather than once.
- **Snap heights** (a panel resting at 40% or 80%) are stale after a rotation: move to the matching new level, or the panel covers the input row.

---

## 6. Bounded Scaling, Height-Density Compression, Stable AppBars & Image Cache Quantization

### Replace `flutter_screenutil` & Global `wp()` / `hp()`

```dart
// ❌ BEFORE: width / 375 blows up buttons and fonts 2.4x on an 880dp unfolded screen
Text('Connect', style: TextStyle(fontSize: 16.sp));
SizedBox(width: 200.w);

// ✅ AFTER: bounded reference width (300..420dp) + height-class spacing density
final double scale = context.contentScale; // referenceMobileWidth / 393
SizedBox(width: 200 * scale);

double spacingUnit(BuildContext context) {
  final double base = context.referenceMobileWidth * 0.1;
  return switch (context.heightClass) {
    WindowHeightClass.compact => base * 0.45,
    WindowHeightClass.medium => base * 0.7,
    WindowHeightClass.expanded => base,
  };
}

// Cap hero buttons/illustrations by available height too:
final double available = context.windowHeight - context.safePadding.vertical;
final double heroSize = math.min(base, available * (context.isShortScreen ? 0.30 : 0.48));
final Size bounded = context.boundedIllustrationOf(desired: desiredSize, availableHeight: available);
```

### Quantize Image Cache Dimensions During Resize

```dart
final int? cacheWidth = FoldableMotion.quantizedCacheExtent(
  imageWidth,
  MediaQuery.devicePixelRatioOf(context),
  step: 64, // or 128 for large backgrounds
);
Image.asset(path, width: imageWidth, cacheWidth: cacheWidth, gaplessPlayback: true);
```

### Full-Bleed Media & Stable AppBars

- **Full-bleed media**: use `BoxFit.cover` with an intentional focal `Alignment` (or `BoxFit.contain` if aspect ratios shift drastically across postures).
- **Stable AppBar**: paint the background full-width (`ColoredBox`) and center its contents inside `ConstrainedBox(maxWidth: maxContentWidth)`. Keep **one consistent widget order and padding** across all window sizes—never reorder or hide logo/actions abruptly across breakpoints.

---

## 7. Dialogs, Bottom Sheets, Tabletop Modals & Raw `OverlayEntry` Popups

### Standard `showDialog` / `showModalBottomSheet`

Flutter already wraps these routes in `DisplayFeatureSubScreen`, which handles the hinge but **not** side insets.
- **Pass both `isScrollControlled: true` and `useSafeArea: true` to `showModalBottomSheet`**, and make the body scroll. Without the first, Flutter caps the sheet at 9/16 of the height: 220dp on a landscape phone, where a three-row menu is cut off with no way to reach the rest. Without the second, its content runs under the `85dp` strip of the Duo cover and a tall sheet slides under the status bar.
- **Never put `SafeArea(top: false, bottom: false)` inside a width-capped sheet.** The sheet is centred, so its margin already clears part of the side inset, and the `SafeArea` adds the whole inset again: a 480dp sheet on an `852dp` landscape phone loses 118dp for nothing. `useSafeArea: true` pads outside the cap.
- **Exception: `DraggableScrollableSheet`** takes its height as a fraction of the space left, so `useSafeArea` makes it shorter on portrait phones too. Leave it off and wrap the content in `SheetSideInsets`.
- **Never decide layout before opening** (`final wide = context.isTwoColumn; showModalBottomSheet(...)`): the sheet can be rotated or folded while open. The same goes for `constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * .9)`, which is computed once and keeps the portrait height after rotating. Keep only `maxWidth` in `constraints` and put the height in a `ConstrainedBox` inside the builder.
- `DisplayFeatureSubScreen` uses the left pane in LTR. `FoldPaneConfiner` picks the larger one, and the left one when both are equal, so a page and its sheets open in the same half. On an uneven split, pass `anchorPoint: const Offset(double.maxFinite, 0)` when the page is in the right pane.
- **A pinned button plus the keyboard** leaves a short sheet no room for the field being typed in. Put `TypingSpace` around the sheet's content and `HideWhileTyping` around the button: a sheet is not inside `FoldablePage`, so it has no `TypingSpace` of its own.
- Set widths once in the theme (`BottomSheetThemeData.constraints`) rather than at each call.
- Cap width (`FoldableBreakpoints.maxDialogWidth = 440` / `FoldableBreakpoints.maxBottomSheetWidth = 480`).
- Tighten vertical `insetPadding` on short screens (`context.isCompactHeight ? 12 : 24`).
- Make bodies scrollable (`Flexible(child: SingleChildScrollView(...))`) and pad bottom sheets for `MediaQuery.viewInsetsOf(context).bottom`.
- Wrapping a dialog widget in `FoldPaneConfiner` is idempotent (no-op when already confined by `DisplayFeatureSubScreen`, protective if reused in a custom route).

### Raw `OverlayEntry` / `showGeneralDialog`

`showGeneralDialog` avoids the hinge (its route uses `DisplayFeatureSubScreen`) but runs under side strips: wrap its content in `FoldableOverlay` or `SafeArea`. `OverlayEntry` and `OverlayPortal` avoid **neither**.

**Never use `showGeneralDialog` for a full-screen overlay** (celebration, photo viewer, onboarding scrim). The route confines it to one half and removes the hinge from `displayFeatures`, so `separatingHorizontalFeature` is always null inside: the crease code you wrote never runs, the scrim covers half the screen, and a layout sized from the window loses its Close button below the crease. Push a route that spans the window, and confine only the content:

```dart
Navigator.of(context, rootNavigator: true).push(
  PageRouteBuilder<void>(
    opaque: false,
    transitionDuration: duration,
    reverseTransitionDuration: duration,
    pageBuilder: (_, _, _) => ColoredBox(
      color: scrim, // both halves
      child: DisplayFeatureSubScreen( // one half, beside or above the crease
        child: SafeArea(child: content),
      ),
    ),
    transitionsBuilder: (_, Animation<double> animation, _, Widget child) =>
        FadeTransition(opacity: animation, child: child),
  ),
);
```

The new route no longer keeps content off a **horizontal** crease for you, as the dialog route did, and `FoldableOverlay` handles only vertical hinges and side strips. Check the card in tabletop posture after the change. To let the content use the taller half instead, read `separatingHorizontalFeature` yourself.

**Keep Close visible in a short pane.** "Scrolls when it does not fit" is not enough for a celebration or an onboarding card: on a landscape phone, a flip cover or a tabletop half, a Close button under the content is off screen and the overlay looks like a dead end. When `FoldableBreakpoints.heightClassOf(paneHeight)` is `compact`, move the same button to the pane's top corner, outside the scroll view.

**Toasts and loading indicators** from an overlay package are centred in the window, which is exactly where the crease is. Wrap them in Flutter's own `DisplayFeatureSubScreen`, in the package's one builder hook.

**An anchored `showGeneralDialog`** (long-press menu, spotlight) has a second trap: the anchor from `localToGlobal` is in window coordinates, but beside a hinge the dialog's own origin is its pane. Pass `anchorPoint: anchor.center` so it opens in the anchor's pane, and shift the anchor by that pane's origin (`hinge.bounds.right` for the right pane) before using it in `Positioned`. The anchor was measured before opening, so also rebuild from a `LayoutBuilder` and clamp the lifted widget on **both** axes: after landscape to portrait its old `left` is off screen.

For `OverlayEntry`: pure decoration (confetti, a flying coin, a drag ghost) needs nothing. Always confine anchored popups to the anchor's side of `context.separatingVerticalFeature`:

```dart
final Size size = MediaQuery.sizeOf(context);
final EdgeInsets padding = MediaQuery.paddingOf(context);
final DisplayFeature? hinge = context.separatingVerticalFeature;
double leftInset = 16 + padding.left;
double rightInset = 16 + padding.right;

if (hinge != null) {
  final double leftPane = math.max(0, hinge.bounds.left - padding.left);
  final double rightPane = math.max(0, size.width - padding.right - hinge.bounds.right);
  final bool useRight = anchorRect != null
      ? anchorRect.center.dx >= hinge.bounds.center.dx
      : rightPane > leftPane;
  if (useRight && rightPane >= FoldableBreakpoints.minPaneWidth) {
    leftInset = hinge.bounds.right + 16;
  } else if (!useRight && leftPane >= FoldableBreakpoints.minPaneWidth) {
    rightInset = (size.width - hinge.bounds.left) + 16;
  }
}

// Clamp top on short landscape screens so top + bottomInset never exceeds height:
const double minPopupHeight = 160;
final double minTop = padding.top + 8;
final double bottomInset = 16 + padding.bottom;
final double availableHeight = math.max(0.0, size.height - minTop - bottomInset);
final double maxTop = math.max(
  minTop,
  size.height - bottomInset - math.min(minPopupHeight, availableHeight),
);
final double? anchorTop = anchorRect != null ? anchorRect.bottom + 8 : null;
final double top = (anchorTop ?? size.height * 0.2).clamp(minTop, maxTop);
final double maxHeight = math.max(
  math.min(minPopupHeight, availableHeight),
  size.height - top - bottomInset,
);
```

### `OverlayPortal` Anchored Dropdowns

`OverlayPortal` menus also bypass `DisplayFeatureSubScreen`. Read `paddingOf`, `viewInsetsOf`, and `separatingVerticalFeature`, then clamp horizontal bounds `[minX, maxX]` and vertical flip space:
- Start from `minX = margin + padding.left`, `maxX = size.width - margin - padding.right`.
- If `verticalHinge != null`, clamp `minX` or `maxX` to the anchor's side of the hinge (when that side fits `min(menuWidth, minPaneWidth)`).
- Compute `spaceBelow` against `size.height - margin - math.max(padding.bottom, viewInsets.bottom)` so menus flip above the anchor when the keyboard or home indicator is active.

### Tabletop Modal / Media Stack Adaptation

When `final DisplayFeature? tabletopHinge = context.separatingHorizontalFeature;` is non-null inside a full-screen card/banner modal:
- Calculate `final double hingeTop = math.max(0, tabletopHinge.bounds.top - insets.top);`
- If `hingeTop` gives enough height for the card (e.g. `>= 160dp`) and room below for chrome (step indicator / close button), place the primary visual above the crease and the dismiss/action controls below it.

---

## 8. Short Windows & the Keyboard

Landscape phones (`852×393`), the Duo cover on its side (`678×466`) and flip covers (`340×420`) fail differently from wide screens. Nothing is too narrow; there is no height.

### Keyboard open

`Scaffold` removes the keyboard inset from its body's `MediaQuery`. Inside a body, `MediaQuery.viewInsetsOf(context).bottom > 0` is therefore always false, and code that hides a logo or button that way never runs. Read it above the `Scaffold`; `FoldablePage` already does:

```dart
Scaffold(
  body: Column(children: <Widget>[
    const HideWhileTyping(child: BrandHeader()),
    Expanded(child: SingleChildScrollView(child: fields)),
  ]),
  bottomNavigationBar: HideWhileTyping(child: SubmitBar()),
)
```

`HideWhileTyping` acts only when fewer than 320dp remain above the keyboard, so tall portrait phones keep their layout. Keep a submit action reachable from the keyboard (`textInputAction`), and never wrap the field itself.

### Overflow and exceptions

| Symptom | Fix |
|---|---|
| Loading skeleton or empty state overflows | Put its `Column` in a `SingleChildScrollView` with `NeverScrollableScrollPhysics` |
| Centred content overflows | `ResponsiveContentBody`, or `SingleChildScrollView` + `ConstrainedBox(minHeight: constraints.maxHeight)` |
| `Invalid argument` from `clamp` | `clamp(min, max)` throws when `max < min`, which narrow panes reach: `value.clamp(min, math.max(min, max))` |
| `LayoutBuilder does not support returning intrinsic dimensions` | `CenteredPane`, or read `MediaQuery.sizeOf` |
| Overflow for a few frames while folding | A pane slides or animates its width through sizes no device has. Switch panes at once (`FoldPaneConfiner(duration: Duration.zero)`) |
| Hero fills the whole landscape screen | Cap it by height: `math.min(width * 0.6, height * 0.4)` |
| Tabletop posture shows a form cut in two | Use `CreaseSplit` only when there is a visual for the top half; otherwise let the page scroll |
