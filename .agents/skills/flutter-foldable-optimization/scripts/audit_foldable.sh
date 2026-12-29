#!/usr/bin/env bash
set -uo pipefail

PROJECT_ROOT="${1:-.}"
if [ ! -d "$PROJECT_ROOT" ]; then
  echo "Error: directory not found: $PROJECT_ROOT" >&2
  exit 1
fi

cd "$PROJECT_ROOT" || exit 1

WARN_COUNT=0

warn() {
  WARN_COUNT=$((WARN_COUNT + 1))
  echo "  [WARN] $1"
}

print_hits() {
  local label="$1"
  local hits="$2"
  local is_warn="${3:-0}"
  if [ -n "$hits" ]; then
    if [ "$is_warn" = "1" ]; then
      warn "$label"
    else
      echo "  [INFO] $label"
    fi
    echo "$hits" | head -n 15 | sed 's/^/    /'
    local total
    total=$(echo "$hits" | wc -l | tr -d ' ')
    if [ "$total" -gt 15 ]; then echo "    ... and $((total - 15)) more"; fi
  fi
}

# Prints one plist array. iPhones (iPhone Duo included) read the base key and
# only iPads read `~ipad`, so searching the whole file hides a locked iPhone.
plist_array() {
  awk -v key="<key>$2</key>" '
    index($0, key) { on = 1; next }
    on && /<\/array>|<array\/>/ { exit }
    on { print }
  ' "$1"
}

# check_orientations <label> <text holding the orientation names>
check_orientations() {
  local missing="" o
  for o in Portrait PortraitUpsideDown LandscapeLeft LandscapeRight; do
    if ! echo "$2" | grep -qE "UIInterfaceOrientation${o}([^A-Za-z]|\$)"; then missing="$missing $o"; fi
  done
  if [ -n "$missing" ]; then
    warn "$1 is missing:$missing"
  else
    echo "    [OK] $1 has all 4 orientations"
  fi
}

# check_plist_orientations <plist> <pbxproj files>
check_plist_orientations() {
  local key="UISupportedInterfaceOrientations" base ipad generated
  base=$(plist_array "$1" "$key")
  ipad=$(plist_array "$1" "$key~ipad")
  if [ -n "$base" ]; then
    check_orientations "iPhone array $key in $1" "$base"
  else
    # Projects that generate their Info.plist keep the list in build settings.
    generated=$(grep -hE "INFOPLIST_KEY_${key}(_iPhone)? =" $2 /dev/null 2>/dev/null | sort -u || true)
    if [ -n "$generated" ]; then
      while IFS= read -r line; do
        check_orientations "iPhone build setting INFOPLIST_KEY_$key" "$line"
      done <<< "$generated"
    else
      warn "No $key for iPhone in $1 or in the build settings"
    fi
  fi
  if [ -n "$ipad" ]; then check_orientations "iPad array $key~ipad in $1" "$ipad"; fi
}

# Drops `file:line:text` hits whose file also matches the pattern.
without_files_matching() {
  local hit
  while IFS= read -r hit; do
    if ! grep -qE "$1" "${hit%%:*}"; then echo "$hit"; fi
  done
}

# Keeps only the hits whose file matches the pattern.
files_matching() {
  local hit
  while IFS= read -r hit; do
    if grep -qE "$1" "${hit%%:*}"; then echo "$hit"; fi
  done
}

echo "============================================================"
echo " Flutter Foldable & Dual-Screen Audit: $(pwd)"
echo "============================================================"

echo ""
echo "[1/10] Android Manifest (android/app/src/main/AndroidManifest.xml)"
MANIFEST="android/app/src/main/AndroidManifest.xml"
if [ -f "$MANIFEST" ]; then
  SCREEN_ORIENT=$(grep -n "screenOrientation" "$MANIFEST" || true)
  if [ -n "$SCREEN_ORIENT" ]; then
    print_hits "screenOrientation lock found (blocks unfolding/rotation on foldables):" "$SCREEN_ORIENT" 1
  else
    echo "  [OK] No screenOrientation lock found"
  fi

  RESIZE_COUNT=$(grep -c 'resizeableActivity="true"' "$MANIFEST" || true)
  if [ "$RESIZE_COUNT" -ge 2 ]; then
    echo "  [OK] resizeableActivity=\"true\" present on application and activity ($RESIZE_COUNT hits)"
  elif [ "$RESIZE_COUNT" -eq 1 ]; then
    warn "resizeableActivity=\"true\" found only once (add to both <application> and <activity>)"
  else
    warn "Missing android:resizeableActivity=\"true\" on <application> and <activity>"
  fi

  CONFIG_CHANGES=$(grep -n "configChanges" "$MANIFEST" || true)
  if [ -n "$CONFIG_CHANGES" ]; then
    MISSING=""
    for flag in orientation screenSize smallestScreenSize screenLayout density uiMode; do
      if ! echo "$CONFIG_CHANGES" | grep -q "$flag"; then
        MISSING="$MISSING $flag"
      fi
    done
    if [ -n "$MISSING" ]; then
      warn "android:configChanges missing:$MISSING"
    else
      echo "  [OK] android:configChanges includes all fold/resize flags"
    fi
  else
    warn "No android:configChanges found"
  fi

  if grep -q 'windowSoftInputMode="adjustResize"' "$MANIFEST"; then
    echo "  [OK] windowSoftInputMode=\"adjustResize\" present"
  else
    warn "Missing android:windowSoftInputMode=\"adjustResize\" on main <activity>"
  fi

  ASPECT_LOCK=$(grep -nE "maxAspectRatio|minAspectRatio" "$MANIFEST" || true)
  if [ -n "$ASPECT_LOCK" ]; then
    print_hits "Aspect ratio restriction found:" "$ASPECT_LOCK" 1
  fi
else
  echo "  [SKIP] $MANIFEST not found"
fi

echo ""
echo "[2/10] iOS Info.plist, Xcode Project & Native Fold Bridge"
PLISTS=$(find ios -maxdepth 3 -name "Info.plist" 2>/dev/null || true)
PBXPROJS=$(find ios -maxdepth 2 -name "project.pbxproj" 2>/dev/null || true)
if [ -n "$PLISTS" ]; then
  for plist in $PLISTS; do
    if grep -q "NSExtension" "$plist"; then
      continue
    fi
    echo "  Checking $plist:"
    check_plist_orientations "$plist" "$PBXPROJS"
    if grep -A1 "UIRequiresFullScreen" "$plist" | grep -q "<true/>"; then
      warn "UIRequiresFullScreen is true in $plist (blocks Split View / multi-window)"
    fi
    if grep -q "UIApplicationSceneManifest" "$plist" ||
      grep -q "INFOPLIST_KEY_UIApplicationSceneManifest_Generation = YES" $PBXPROJS /dev/null 2>/dev/null; then
      echo "    [OK] UIApplicationSceneManifest present (UIScene lifecycle)"
    else
      warn "Missing UIApplicationSceneManifest in $plist (required on iOS 27+ / Flutter 3.41+)"
    fi
  done

  for pbx in $PBXPROJS; do
    if grep -qE 'TARGETED_DEVICE_FAMILY = 1;|TARGETED_DEVICE_FAMILY = "1";' "$pbx"; then
      warn "TARGETED_DEVICE_FAMILY is iPhone-only (1) in $pbx; set \"1,2\" for large-screen/iPad support"
    else
      echo "  [OK] TARGETED_DEVICE_FAMILY allows iPad/large-screen in $pbx"
    fi
  done

  SWIFT_BRIDGE=$(find ios -maxdepth 3 -name "*FoldGeometry*.swift" 2>/dev/null || true)
  if [ -n "$SWIFT_BRIDGE" ]; then
    echo "  [OK] iOS fold bridge found: $SWIFT_BRIDGE"
    BRIDGE_BASE=$(basename "$(echo "$SWIFT_BRIDGE" | head -n 1)")
    REGISTERED=0
    for pbx in $PBXPROJS; do
      if grep -q "$BRIDGE_BASE" "$pbx"; then
        REGISTERED=1
      fi
    done
    if [ "$REGISTERED" -eq 1 ]; then
      echo "  [OK] $BRIDGE_BASE is registered in project.pbxproj"
    else
      warn "$BRIDGE_BASE exists on disk but is NOT registered in project.pbxproj"
    fi
  else
    warn "No FoldGeometryChannel.swift found (iOS foldables will not report DisplayFeatures)"
  fi

  UISCREEN_MAIN=$(grep -rn --include='*.swift' "UIScreen\.main" ios/ 2>/dev/null || true)
  if [ -n "$UISCREEN_MAIN" ]; then
    print_hits "Deprecated UIScreen.main usage in Swift (use connectedScenes activeScreen):" "$UISCREEN_MAIN" 1
  fi
else
  echo "  [SKIP] No ios/*/Info.plist found"
fi

echo ""
echo "[3/10] Dart Orientation Locks & Layout Anti-Patterns (lib/)"
if [ -d "lib" ]; then
  ORIENT_CALLS=$(grep -rn --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "setPreferredOrientations" lib/ 2>/dev/null | without_files_matching "FoldableOrientationPolicy|shortestSide" || true)
  if [ -n "$ORIENT_CALLS" ]; then
    print_hits "setPreferredOrientations calls (verify dynamic shortestSide >= 600 policy):" "$ORIENT_CALLS" 1
  else
    echo "  [OK] No setPreferredOrientations call outside a display-size policy"
  fi

  ORIENT_BUILDER=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\bOrientationBuilder\b|MediaQuery\.orientationOf" lib/ 2>/dev/null || true)
  if [ -n "$ORIENT_BUILDER" ]; then
    print_hits "OrientationBuilder / MediaQuery.orientationOf found (prefer width/height classes or LayoutBuilder):" "$ORIENT_BUILDER" 1
  else
    echo "  [OK] No OrientationBuilder or MediaQuery.orientationOf layout switches"
  fi
fi

echo ""
echo "[4/10] Static / Non-Reactive Sizing & Device Assumptions (lib/)"
if [ -d "lib" ]; then
  SCREENUTIL=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "ScreenUtilInit|ScreenUtil\(\)|[0-9]\.(w|h|sp|r)\b" lib/ 2>/dev/null | grep -v "\.g\.dart" | grep -v "\.freezed\.dart" || true)
  WPHP=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(wp|hp)\(" lib/ 2>/dev/null | grep -v "\.g\.dart" || true)
  MQ_SIZE=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "MediaQuery\.of\([^)]*\)\.(size|viewInsets)|window\.physicalSize" lib/ 2>/dev/null || true)
  HARD_RATIO=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "width\s*/\s*(375|390|393|414|430)\b|height\s*>\s*(7[0-9]{2}|8[0-9]{2})\b" lib/ 2>/dev/null || true)
  if [ -n "$SCREENUTIL" ]; then
    print_hits "flutter_screenutil usage (can over-scale 2x+ on unfolded screens unless clamped):" "$SCREENUTIL" 1
  fi
  if [ -n "$WPHP" ]; then
    print_hits "Global wp()/hp() helpers (prefer context.referenceMobileWidth / LayoutBuilder):" "$WPHP" 1
  fi
  if [ -n "$MQ_SIZE" ]; then
    print_hits "MediaQuery.of(...).size / window.physicalSize (prefer MediaQuery.sizeOf(context)):" "$MQ_SIZE" 1
  fi
  if [ -n "$HARD_RATIO" ]; then
    print_hits "Hardcoded phone ratio/height check (breaks on Duo 466x678 / 951x669):" "$HARD_RATIO" 1
  fi
  if [ -z "$SCREENUTIL" ] && [ -z "$WPHP" ] && [ -z "$MQ_SIZE" ] && [ -z "$HARD_RATIO" ]; then
    echo "  [OK] No static sizing or hardcoded phone-ratio anti-patterns detected"
  fi
fi

if [ -d "lib" ]; then
  KEYBOARD=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "viewInsetsOf\(|\.viewInsets\b" lib/ 2>/dev/null || true)
  print_hits "viewInsets reads (always 0 inside the body of a Scaffold that resizes for the keyboard):" "$KEYBOARD" 0
fi

echo ""
echo "[5/10] DisplayFeature, Separating Hinge & iOS Bridge Handling (lib/)"
if [ -d "lib" ]; then
  DF_HITS=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "displayFeatures|DisplayFeature|isSeparatingFeature|FoldPaneConfiner|FoldBridgeScope" lib/ 2>/dev/null || true)
  if [ -n "$DF_HITS" ]; then
    echo "  [OK] DisplayFeature handling present ($(echo "$DF_HITS" | wc -l | tr -d ' ') references)"
    if ! grep -rnq --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "isSeparatingFeature" lib/ 2>/dev/null; then
      warn "isSeparatingFeature not found: flat DisplayFeatureType.hinge (Surface Duo) may be ignored"
    fi
    if ! grep -rnq --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "FoldBridgeScope" lib/ 2>/dev/null; then
      warn "FoldBridgeScope not found: iOS fold geometry will not be injected into MediaQuery.displayFeatures"
    fi
    POSTURE_ONLY=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\.(isBookPosture|isTabletopPosture)\b" lib/ 2>/dev/null || true)
    if [ -n "$POSTURE_ONLY" ] && ! grep -rnq --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "separating(Vertical|Horizontal)Feature" lib/ 2>/dev/null; then
      print_hits "isBookPosture/isTabletopPosture used without separatingVertical/HorizontalFeature:" "$POSTURE_ONLY" 1
    fi
  else
    warn "No DisplayFeature / hinge handling found in lib/"
  fi
fi

echo ""
echo "[6/10] Navigation Chrome (lib/)"
if [ -d "lib" ]; then
  NAV_BARS=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(BottomNavigationBar|NavigationBar|CupertinoTabBar)\(|bottomNavigationBar:" lib/ 2>/dev/null || true)
  NAV_RAILS=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(NavigationRail|navigationRailEdge|XNavigationRail)\b" lib/ 2>/dev/null || true)
  if [ -n "$NAV_BARS" ] && [ -z "$NAV_RAILS" ]; then
    print_hits "Bottom navigation bars found without NavigationRail adaptation:" "$NAV_BARS" 1
  else
    print_hits "Bottom navigation bars:" "$NAV_BARS" 0
    print_hits "NavigationRail / adaptive rail references:" "$NAV_RAILS" 0
  fi
  if grep -rqE --include='*.dart' "\bFoldablePage\(" lib/ 2>/dev/null; then
    BARE_ROUTES=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(NoTransitionPage|MaterialPageRoute|CupertinoPageRoute|PageRouteBuilder)(<[^(]*>)?\(" lib/ 2>/dev/null | without_files_matching "FoldablePage\(|FoldableOverlay\(" || true)
    print_hits "Routes built in files without FoldablePage (check that each page is framed; shell tabs are fine):" "$BARE_ROUTES" 0
  fi
fi

echo ""
echo "[7/10] Raw Overlays, Dialogs & Bottom Sheets (lib/)"
if [ -d "lib" ]; then
  OVERLAYS=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(OverlayEntry|OverlayPortal)\b" lib/ 2>/dev/null | without_files_matching "DisplayFeatureSubScreen|FoldPaneConfiner|FoldableOverlay|separatingVerticalFeature" || true)
  if [ -n "$OVERLAYS" ]; then
    print_hits "OverlayEntry / OverlayPortal in files with no hinge handling (fine for pure decoration):" "$OVERLAYS" 1
  else
    echo "  [OK] Every raw overlay is in a file that handles hinges"
  fi
  GENERAL_DIALOGS=$(grep -rn --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "showGeneralDialog" lib/ 2>/dev/null | grep -vE '^[^:]*:[0-9]+: *//' | without_files_matching "SafeArea\\(|FoldableOverlay|FoldPaneConfiner" || true)
  print_hits "showGeneralDialog in files with no SafeArea (content runs under a side status strip):" "$GENERAL_DIALOGS" 1
  # The dialog route removes the hinge from displayFeatures, so this code never runs.
  DEAD_CREASE=$(grep -rn --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "showGeneralDialog" lib/ 2>/dev/null | grep -vE '^[^:]*:[0-9]+: *//' | files_matching "separating(Horizontal|Vertical)Feature|FoldPaneConfiner|CreaseSplit" || true)
  print_hits "showGeneralDialog in files that also read the hinge (it is always null inside that route; use a PageRouteBuilder for full-screen overlays):" "$DEAD_CREASE" 1
  # One line per problem: <kind> <file:line: call>.
  SHEETS=$(find lib -name '*.dart' ! -path '*/build/*' ! -path '*/.dart_tool/*' -print0 | xargs -0 awk '
    function finish() {
      if (block != "") {
        where = file ":" start ": " head
        if (block !~ /useSafeArea: *true/) {
          if (block !~ /SafeArea\(|SheetSideInsets\(/) print "UNSAFE " where
          else if (block ~ /maxWidth/ && block ~ /SafeArea\( *top: false, *bottom: false/) print "DOUBLE " where
        }
        if (block !~ /isScrollControlled: *true/) print "SHORT " where
        before = block; sub(/builder:.*/, "", before)
        if (before ~ /maxHeight:[^,]*(MediaQuery|indowHeight|creenHeight|sizeOf)/) print "FROZEN " where
      }
      block = ""; depth = 0
    }
    FNR == 1 { finish() }
    block == "" && /showModalBottomSheet *[<(]/ && !/^ *\/\// {
      file = FILENAME; start = FNR; sub(/.*showModalBottomSheet/, "showModalBottomSheet")
      head = $0; block = " "
    }
    block != "" {
      block = block $0
      opened = gsub(/\(/, "("); closed = gsub(/\)/, ")"); depth += opened - closed
      if (depth <= 0 && (opened || closed)) finish()
    }
    END { finish() }
  ' 2>/dev/null || true)
  UNSAFE_SHEETS=$(echo "$SHEETS" | sed -n 's/^UNSAFE //p')
  print_hits "showModalBottomSheet without isScrollControlled: true (cut off at 9/16 of the height, 220dp on a landscape phone):" \
    "$(echo "$SHEETS" | sed -n 's/^SHORT //p')" 1
  print_hits "Width-capped sheet with an inner SafeArea(top: false, bottom: false) (side insets counted twice; use useSafeArea: true):" \
    "$(echo "$SHEETS" | sed -n 's/^DOUBLE //p')" 1
  print_hits "Sheet maxHeight computed before opening (keeps the old height after rotating; move it inside the builder):" \
    "$(echo "$SHEETS" | sed -n 's/^FROZEN //p')" 1
  if [ -n "$UNSAFE_SHEETS" ]; then
    NO_SAFE_AREA=$(echo "$UNSAFE_SHEETS" | without_files_matching "SafeArea\\(")
    print_hits "showModalBottomSheet in files with no SafeArea (content runs under a side status strip):" "$NO_SAFE_AREA" 1
    print_hits "showModalBottomSheet without useSafeArea: true (check that the SafeArea in the same file covers it):" \
      "$(echo "$UNSAFE_SHEETS" | grep -vxF "${NO_SAFE_AREA:-/}" || true)" 0
  fi
  MODAL_COUNT=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(showDialog|showModalBottomSheet)\b" lib/ 2>/dev/null | wc -l | tr -d ' ' || true)
  echo "  [INFO] showDialog / showModalBottomSheet call sites to review for width caps & scrollability: ${MODAL_COUNT:-0}"
fi

echo ""
echo "[8/10] Image Cache Sizing During Resize (lib/)"
if [ -d "lib" ]; then
  UNQUANTIZED=$(find lib -name '*.dart' ! -path '*/build/*' ! -path '*/.dart_tool/*' -print0 | xargs -0 awk '
    /cache(Width|Height):/ { block = $0; left = 3; next }
    left > 0 {
      block = block " " $0
      left--
      if (left == 0 || /\),|,/) {
        if (block ~ /devicePixelRatio/ && block !~ /quantizedCacheExtent/) {
          print FILENAME ":" NR ": " block
        }
        left = 0
      }
    }
  ' 2>/dev/null || true)
  if [ -n "$UNQUANTIZED" ]; then
    print_hits "Unquantized cacheWidth/cacheHeight using devicePixelRatio (use quantizedCacheExtent):" "$UNQUANTIZED" 1
  else
    echo "  [OK] No unquantized cacheWidth/cacheHeight with devicePixelRatio detected"
  fi
fi

echo ""
echo "[9/10] Motion & Reduced-Motion Accessibility (lib/)"
if [ -d "lib" ]; then
  ANIM_LAYOUT=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "\b(AnimatedPositioned|AnimatedPadding|AnimatedContainer|AnimatedSwitcher)\b" lib/ 2>/dev/null | wc -l | tr -d ' ' || true)
  REDUCE_MOTION=$(grep -rnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "disableAnimationsOf|maybeDisableAnimationsOf|FoldableMotion|ResponsiveMotion" lib/ 2>/dev/null | wc -l | tr -d ' ' || true)
  if [ "${ANIM_LAYOUT:-0}" -gt 0 ] && [ "${REDUCE_MOTION:-0}" -eq 0 ]; then
    warn "Layout animations found ($ANIM_LAYOUT) without reduced-motion checks (disableAnimationsOf / FoldableMotion)"
  else
    echo "  [OK] Layout animations: ${ANIM_LAYOUT:-0}, reduced-motion helpers: ${REDUCE_MOTION:-0}"
  fi
fi

echo ""
echo "[10/10] Foldable Widget & Unit Tests (test/)"
if [ -d "test" ]; then
  TEST_DF=$(grep -rln --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "displayFeatures" test/ 2>/dev/null || true)
  TEST_BRIDGE=$(grep -rlnE --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "FoldBridgeScope|FoldGeometry" test/ 2>/dev/null || true)
  TEST_SIZE=$(grep -rln --include='*.dart' --exclude-dir=build --exclude-dir=.dart_tool "physicalSize" test/ 2>/dev/null || true)
  if [ -n "$TEST_DF" ]; then
    print_hits "Tests covering displayFeatures:" "$TEST_DF" 0
  else
    warn "No tests in test/ simulate tester.view.displayFeatures"
  fi
  if [ -n "$TEST_BRIDGE" ]; then
    print_hits "Tests covering FoldBridgeScope / FoldGeometry:" "$TEST_BRIDGE" 0
  else
    warn "No tests in test/ cover FoldBridgeScope / FoldGeometry"
  fi
  if [ -z "$TEST_SIZE" ]; then
    warn "No tests in test/ exercise tester.view.physicalSize"
  fi
else
  echo "  [SKIP] test/ directory not found"
fi

echo ""
echo "Audit complete. Warnings: $WARN_COUNT"
exit 0
