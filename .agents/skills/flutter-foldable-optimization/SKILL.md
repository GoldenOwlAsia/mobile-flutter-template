---
name: flutter-foldable-optimization
description: >-
  Audits, migrates, and optimizes Flutter apps for foldable, dual-screen, and
  large-screen devices (Galaxy Z Fold/Flip/Tri-Fold, Pixel Fold, Surface Duo,
  iPhone Duo, iPad, Android tablets, and Split View). Use when adapting an
  existing Flutter project for foldables, handling DisplayFeature hinges and
  book/tabletop postures, replacing static sizing with responsive breakpoints,
  implementing adaptive NavigationRail/BottomNavigationBar shells, or bridging
  iOS fold geometry natively.
---

# Flutter Foldable & Dual-Screen Optimization

End-to-end migration workflow to audit any Flutter app, unlock native Android/iOS foldable and large-screen support, install zero-dependency core primitives, and refactor layouts without breaking slab phones or tablets.

Paths below are relative to this skill's folder (`<skill dir>`, for example `.claude/skills/flutter-foldable-optimization` or `.agents/skills/flutter-foldable-optimization`).

## Resource Guide

| Resource | Purpose | Load / Run When |
|---|---|---|
| [scripts/audit_foldable.sh](./scripts/audit_foldable.sh) | 10-point scanner for manifest, plist, `pbxproj`, sizing, hinges, nav, overlays, cache sizing, motion, and tests | Phase 1 & Phase 5 |
| [references/android_platform_setup.md](./references/android_platform_setup.md) | `AndroidManifest.xml`, Android 16/17 (API 36/37) mandate, emulator posture commands | Phase 2 (Android) |
| [references/ios_fold_bridge.md](./references/ios_fold_bridge.md) | `Info.plist`, `project.pbxproj`, `FoldGeometryChannel.swift`, `AppDelegate`, simulator & store assets | Phase 2 (iOS / iPhone Duo) |
| [references/foldable_core.dart](./references/foldable_core.dart) | Zero-dependency core: `FoldableRoot`, `FoldablePage`, `FoldableOverlay`, `FoldPaneConfiner`, `FoldGeometry`, `FoldableOrientationPolicy`, `FoldableBreakpoints`, `FoldableContext`, `FoldableMotion`, `SideBleed`, `HideWhileTyping`, `SheetSideInsets`, `ResponsiveContentBody` | Phase 3 |
| [references/foldable_layouts.dart](./references/foldable_layouts.dart) | Layouts on top of the core: `TwoColumnBody`, `TwoColumnRow`, `HingeHeader`, `LeadingSplitScrollView`, `CreaseSplit`, `CenteredPane`, `SliverCenteredInset` | Phase 3, if any screen splits |
| [references/layout_migration_patterns.md](./references/layout_migration_patterns.md) | 8 recipes: root & routes, nav shell, single-pane, two-column, canvas + controls, scaling/images, dialogs/sheets, short windows & keyboard | Phase 4 |
| [references/visual_matrix_testing.md](./references/visual_matrix_testing.md) | Render the real app in every posture, contact sheets, portrait before/after diff | Phase 5 |
| [examples/viewport_matrix_main.dart](./examples/viewport_matrix_main.dart) + [scripts/viewport_sheet.py](./scripts/viewport_sheet.py) | The harness and image script for that guide (Python needs Pillow) | Phase 5 |
| [examples/foldable_widget_test_template.dart](./examples/foldable_widget_test_template.dart) | Widget tests: 18-viewport matrix, bridge, orientation policy, state preservation, layouts | Phase 5 |

---

## Migration Workflow

### Phase 0 — Agree on the Target
1. Read the project's own instructions first. If they restrict tests, commits or generated files, follow them; report the tests you would add instead of adding them.
2. Settle with the user what may change. A good default: **portrait phones stay pixel-identical, everything else adapts.** Get there with changes that do nothing at portrait phone sizes, never by keeping a portrait lock "to protect the UI". A locked app does not adapt when it is rotated or unfolded, which is the point of this work.
3. Look for existing breakpoints, page builders and sheet helpers, and extend those. Format only the files you touch.

### Phase 1 — Audit & Classify Screens
1. Run from the target project root: `bash <skill dir>/scripts/audit_foldable.sh .`
2. Inventory every route and modal in `lib/` into 5 buckets:
   - **Navigation shell**: `BottomNavigationBar` <-> vertical `NavigationRail`
   - **Single column** (forms, auth, detail, reading, settings): `FoldablePage` + width cap
   - **Two groups worth seeing side by side** (dashboard, hero + list, calendar + events): `FoldablePage(spansHinge: true)` + `TwoColumnBody`
   - **Canvas + controls** (map, player, game): unified `LayoutBuilder` + `Stack` + `AnimatedPositioned`
   - **Overlays**: dialogs, sheets, `OverlayEntry` / `OverlayPortal`
3. **Verify**: Every route and every flagged file has a bucket.

### Phase 2 — Unlock Native Platforms
1. **Android**: Follow [references/android_platform_setup.md](./references/android_platform_setup.md) (`resizeableActivity="true"` on both `<application>` and `<activity>`, full `configChanges`, `windowSoftInputMode="adjustResize"`, remove `screenOrientation` and aspect-ratio locks, Android 16/17 readiness).
2. **iOS / iPhone Duo**: Follow [references/ios_fold_bridge.md](./references/ios_fold_bridge.md) (4 orientations in the **iPhone** array, not only `~ipad`; remove `UIRequiresFullScreen`; verify `UIScene` / `SceneDelegate.swift`; set `TARGETED_DEVICE_FAMILY = "1,2"`; add **and register** `FoldGeometryChannel.swift` in `project.pbxproj`; wire `AppDelegate.swift`; remove deprecated `UIScreen.main`).
3. **Verify**:
   ```bash
   plutil -lint ios/*/Info.plist
   grep -n "FoldGeometryChannel" ios/*.xcodeproj/project.pbxproj
   ```

### Phase 3 — Install Core Dart Infrastructure
1. Copy `foldable_core.dart` (and `foldable_layouts.dart` if any screen splits) into one folder, for example `lib/core/foldable/`. No third-party dependencies.
2. In `main()`: `FoldableOrientationPolicy.applyForCurrentDisplay()` and `SystemUiMode.edgeToEdge`. Remove every other `setPreferredOrientations` call, including ones in helpers and screen `initState`.
3. In `MaterialApp.builder`: `FoldableRoot(child: child!)`.
4. In the router's page builder: `FoldablePage(child: page)`, so one edit covers every full-screen route.
5. **Verify**: `flutter analyze`, then open the app once in portrait and check that nothing moved.

### Phase 4 — Refactor Navigation, Screens, & Overlays
Apply [references/layout_migration_patterns.md](./references/layout_migration_patterns.md), in this order:
1. **Shell** (section 2): rail or bottom bar from `context.navigationRailEdge`. Keep the content window-wide and report the rail as `padding` + `viewPadding`.
2. **Sizing** (section 6): replace `ScreenUtil`, `wp()`/`hp()`, `OrientationBuilder`, `MediaQuery.of(context).size` and phone ratios with `context.windowSize`, `context.referenceMobileWidth`, `context.contentScale` and height classes.
3. **Single-column pages** (section 3): width cap (`440–720dp`), scrollable when short.
4. **Pages that split** (section 4): `TwoColumnBody` with the same widget instances in both arrangements.
5. **Canvas + controls** (section 5): one tree for tabletop, side pane, book and flat.
6. **Overlays** (section 7): `isScrollControlled: true` + `useSafeArea: true`, width caps, scrollable bodies, no decisions before opening, no full-screen `showGeneralDialog`, toasts off the crease.
7. **Short windows and keyboard** (section 8): landscape phones, Duo cover, flip cover.
8. **Backdrops**: `SideBleed` for gradients, `SideBleedBox` for coloured bars.
9. **Verify**: `flutter analyze lib`.

### Phase 5 — Verify
A green analyzer is not evidence that a layout is right. Do both of these:
1. **Pictures**: follow [references/visual_matrix_testing.md](./references/visual_matrix_testing.md) for every screen, dialog and sheet, with text scale `1.6` and with the keyboard open, plus the before/after diff for portrait phones.
2. **Tests** (if the project allows them): copy [examples/foldable_widget_test_template.dart](./examples/foldable_widget_test_template.dart) to `test/foldable_layout_test.dart`, update the two import paths, and add screen-level tests across `kFoldableTestViewports`.
3. Re-run the audit script. Explain each remaining warning rather than silencing it.
4. Try real postures on an Android foldable emulator and the iPhone Duo simulator (open, close, rotate, fold, Split View). Include: open a dialog or sheet in portrait and rotate; scroll, then unfold; type, then rotate; open a menu, then fold; rotate a screen with a map or video and check that it does not reload.
5. Report what was checked, on what, and what was not.

### Reviewing a Branch That Was Already Adapted

Screens that render well at rest hide the remaining defects, which are nearly all about **change while something is open**. Work in this order:
1. **Shrink the diff.** Format both trees with the same formatter version and diff again, so only real changes remain. Check that non-UI files (network, state, storage) hold none.
2. Run the audit script on the branch **and** on its base commit; compare the warnings.
3. Read every sheet, dialog, custom route, toast and `if (wide) A else B` against sections 4, 5 and 7 of the patterns file. Render each sheet at `852×393`, `340×420` and in tabletop posture; page-only checks miss them.
4. Confirm a suspected platform bug with a small probe before fixing it. Some "obvious" ones are not real: on iOS 27, for example, a 180° landscape turn does run `layoutSubviews`, with the new orientation already set.

---

## Golden Architectural Rules

### MUST DO
- **Use `isSeparatingFeature`**: `state == postureHalfOpened || (type == hinge && !bounds.isEmpty)` so flat physical hinges (Surface Duo) also split.
- **Require >= 50% axis span** before treating a `DisplayFeature` as a vertical or horizontal split.
- **Scope child `MediaQuery`**: update `size`, strip hinge-side `padding`/`viewPadding`, and shift/filter `displayFeatures` (`FoldPaneConfiner.remainingFeaturesFor`) for confined panes; scope `height` and `padding.top: 0` / `viewPadding.top: 0` for tabletop bottom panes.
- **Guard side-pane clamping with `context.separatingHorizontalFeature == null`** so wide tabletop bottom panes are never squeezed into a narrow column.
- **Keep portrait tablets & unfolded foldables single-column** (`context.isTwoColumn` requires `width > height && usableWidth >= 720`).
- **Keep a stable widget tree** across postures (`LayoutBuilder` / `AnimatedPositioned`). A widget that moves to another parent loses its State unless it has a `GlobalKey`: `TwoColumnBody` handles that, `AdaptiveLayoutTransition` only fades. Check that data loads once and count-up animations do not replay on rotation.
- **Put `FoldablePage` around the whole route**, app bar included, not around `body`, and in every branch of the page builder, reduce-motion included.
- **Open every bottom sheet with `isScrollControlled: true` and `useSafeArea: true`**, a width cap, and a body that scrolls.
- **Open full-screen overlays with a `PageRouteBuilder`**, scrim on both halves and content in `DisplayFeatureSubScreen` (it clears both crease directions; `FoldableOverlay` clears only vertical ones).
- **Recompute after a resize** whatever was measured before it: map camera, overlay markers, panel snap heights, menu anchors.
- **Read the keyboard above the `Scaffold`** (`HideWhileTyping`); its body always sees `viewInsets.bottom == 0`.
- **Treat edges as physical**: hinge bounds, rail edge and side strips do not mirror in RTL. Use `left`/`right`, not `start`/`end`, for them.
- **Quantize image cache dimensions** with `FoldableMotion.quantizedCacheExtent` during resize animations.
- **Drive `FoldableOrientationPolicy` from `view.display`** (physical display), never window size, so Split View / Stage Manager never locks rotation.
- **Use granular `MediaQuery` aspects** (`sizeOf`, `paddingOf`, `viewPaddingOf`, `viewInsetsOf`, `displayFeaturesOf`) in consumers. Isolate `MediaQuery.of(ctx).copyWith(...)` inside a thin inner `Builder` wrapping only the child subtree so 60–120Hz keyboard animations never rebuild root/nav/confiner chrome.
- **Check `usablePaneWidth >= minPaneWidth`** (after subtracting safe-area insets) before confining across a vertical hinge, and keep `OverlayPortal` dropdowns clear of both safe-area strips and separating hinges.
- **Register `FoldGeometryChannel.swift` in `project.pbxproj`** when adding it on iOS, override `safeAreaInsetsDidChange()` / `didMoveToWindow()`, and filter centered cutouts (`abs(frame.midX - view.bounds.midX) > view.bounds.width * 0.15`).

### MUST NOT DO
- **Never stream continuous `hinge.angle` from iOS**: only emit when discrete `hinge.status` or layout regions change, and cache `toDisplayFeatures()` in `FoldBridgeScope`.
- **Never branch layout on `OrientationBuilder`, `MediaQuery.orientationOf`, or `Platform.isIOS`/`isTablet`**.
- **Never leave a centered `BottomNavigationBar`, `OverlayPortal` dropdown, or raw `OverlayEntry` unconfined** in book posture or under an `85dp` side status strip.
- **Never decide a dialog's or sheet's layout before opening it**, its `maxHeight` included: it can be rotated or folded while open.
- **Never read the hinge inside `showGeneralDialog` / `showDialog`**: their route removes it from `displayFeatures`, so it is always null there.
- **Never add or remove a wrapper depending on the size** (`fits ? child : SingleChildScrollView(child: child)`): the child loses its State. Always build the wrapper.
- **Never read `MediaQuery.of(context)` above `MaterialApp`**: the whole app rebuilds on every frame of the keyboard animation. `getInheritedWidgetOfExactType` is the opposite trap: it registers no dependency, so nothing rebuilds on rotation.
- **Never slide or resize a page between panes**: mid-animation widths are narrower than any device and overflow.
- **Never split a form or a page with one group of content** just because it is wide.
- **Never double-confine `showDialog` / `showModalBottomSheet`** as a substitute for width capping & scrolling (Flutter already wraps them in `DisplayFeatureSubScreen`). They still need `useSafeArea: true` or `SafeArea` for side strips.
- **Never lock `SystemChrome.setPreferredOrientations` to portrait**, on phones or on large displays. `FoldableOrientationPolicy` only drops upside-down on phones.

---

## Device & Posture Reference Matrix

| Form Factor | Logical Size (approx.) | DisplayFeature / Padding |
|---|---|---|
| Flip cover / tiny Split View | `340 × 420` | none |
| Slab iPhone / iPhone Pro | `393 × 852` / `402 × 874` | `top: 59–62, bottom: 34` |
| Slab iPhone Pro Max | `440 × 956` | `top: 62, bottom: 34` |
| Galaxy Z Flip (tabletop) | `412 × 915` | `Rect.fromLTWH(0, 457, 412, 0)`, `fold`, `postureHalfOpened` |
| Galaxy Z Fold (book half-opened) | `740 × 840` | `Rect.fromLTWH(370, 0, 0, 840)`, `fold`, `postureHalfOpened` |
| Landscape foldable (Pixel Fold, Galaxy Z Fold8), half-opened | `880 × 660` | `Rect.fromLTWH(440, 0, 0, 660)`, `fold`, `postureHalfOpened` |
| Tri-fold (Galaxy Z TriFold), open | `1080 × 792` | none: tri-folds do not report `postureHalfOpened` |
| Small split-screen window | `412 × 400` | none |
| Surface Duo (flat spanned) | `700 × 840` | `Rect.fromLTWH(340, 0, 20, 840)`, `hinge`, `postureFlat` |
| iPhone Duo (outer portrait / landscape) | `466 × 678` / `678 × 466` | `padding: right 85` (side status strip / corner camera) |
| iPhone Duo (inner portrait / landscape) | `669 × 951` / `951 × 669` | `Rect.fromLTWH(455, 0, 40, 669)`, `fold`, `postureHalfOpened`, `padding: right 85` |
| iPhone Duo (Split View half-window) | `475 × 669` | asymmetric `padding: right 84` (or `left 84`) |
| Slab iPhone landscape / Android compact | `852 × 393` / `640 × 360` | symmetric `left/right 59, bottom 21` / none |
| iPad Pro 13" / Android Tablet / DeX | `1032 × 1376` / `1280 × 800` | none (`isLargeScreen == true` at `>= 1200dp`) |

### Navigation Bar vs. Navigation Rail Matrix

| State | Chrome Type | Placement & Alignment |
|---|---|---|
| iPhone Duo outer portrait (`466×678`) | `NavigationRail` | Inside status-bar column (`max(72, inset)`), `Alignment.bottomCenter` |
| iPhone Duo outer landscape (`678×466`) | `NavigationRail` | Inside status-bar column, `Alignment.bottomCenter`, padded clear of corner camera |
| iPhone Duo inner landscape (`951×669`) | `NavigationRail` | Inside status-bar column, `Alignment.bottomCenter`, padded clear of occlusions |
| iPhone Duo inner unfolded portrait (`669×951`) | `BottomNavigationBar` | `FoldPaneConfiner` -> `SafeArea(top: false, bottom: false)` -> `Alignment.bottomCenter` |
| Slab iPhone portrait (`393×852`) | `BottomNavigationBar` | `FoldPaneConfiner` -> `SafeArea(top: false, bottom: false)` -> `Alignment.bottomCenter` |
| Slab iPhone landscape (`852×393`) | `NavigationRail` | Camera-free edge (`cameraCutoutEdge` opposite), `Alignment.center` |
| Compact Android landscape (`640×360`, `>= 480dp`) | `NavigationRail` | Trailing edge (or camera-free side), `Alignment.center` |
| Half-opened Fold, rotated (`883×852`, horizontal crease) | `NavigationRail` | Trailing edge, lower half only |

---

## Installing in Another Project

This skill is self-contained: copy the `flutter-foldable-optimization` folder into your project's `.agents/skills/` or `.claude/skills/` directory (project-scoped, recommended for team sharing), or into your agent's global skills directory. For alternative installation methods, refer to the repository's README.
