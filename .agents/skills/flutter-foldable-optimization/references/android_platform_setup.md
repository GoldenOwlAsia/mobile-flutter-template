# Android Foldable Platform Setup

Flutter's Android embedding automatically surfaces Jetpack WindowManager `FoldingFeature`s in `MediaQuery.displayFeaturesOf(context)`. No custom Kotlin `EventChannel` is required—configure `AndroidManifest.xml` so Android does not letterbox, lock orientation, or restart the `Activity` when folding/unfolding.

## 1. `AndroidManifest.xml` Checklist

In `android/app/src/main/AndroidManifest.xml`:

1. Enable resizing on **both** `<application>` and the main `<activity>`:
   ```xml
   android:resizeableActivity="true"
   ```
2. Include all window/fold configuration flags on the main `<activity>` so folding, unfolding, or entering multi-window does not destroy Flutter state:
   ```xml
   android:configChanges="orientation|keyboardHidden|keyboard|screenSize|smallestScreenSize|locale|layoutDirection|fontScale|screenLayout|density|uiMode"
   ```
3. Set soft keyboard resizing on the main `<activity>`:
   ```xml
   android:windowSoftInputMode="adjustResize"
   ```
4. **Remove** `android:screenOrientation="portrait"` (leave unspecified or `"unspecified"`) and any restrictive `android:maxAspectRatio` / `android:minAspectRatio` so Android 12L+ large-screen / foldable compatibility mode does not pillarbox the app.

## 2. Android 16 / 17 (API 36 / 37) Large-Screen Mandate

On Android 16/17 (API 36/37), the OS **ignores** orientation, resizability, and aspect-ratio locks on displays with `smallestWidth >= 600dp` (and Google Play requires targeting API 37). Therefore:
- Enable edge-to-edge in Dart at startup:
  ```dart
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
  ```
- Read insets dynamically via `MediaQuery.paddingOf(context)` / `SafeArea` on every edge—never hardcode status bar or cutout heights, as cover and inner displays differ.
- Drive orientation dynamically via `FoldableOrientationPolicy.applyForView(View.of(context))` from `foldable_core.dart`:
  - Slab phones / folded cover screens (`shortestSide < 600dp`): 3-way rotation (`portraitUp`, `landscapeLeft`, `landscapeRight`).
  - Unfolded foldables / tablets (`shortestSide >= 600dp`): 4-way rotation (includes `portraitDown`).

## 3. Landscape Foldables and Tri-Folds

From Android's [trifold and landscape foldable guide](https://developer.android.com/develop/adaptive-apps/guides/foldables/trifolds-and-landscape-foldables):
- **`ROTATION_0` is not always portrait.** A landscape foldable (Pixel Fold) opens in landscape at rotation 0, and its cover screen can differ from its inner one. Decide layout and camera preview from the window size, never from the display rotation.
- **The camera sensor may not match a portrait device.** Give the preview the size of its own box. If the app draws its own preview, test it on an unfolded landscape foldable.
- **Tri-folds do not report `HALF_OPENED` or tabletop.** Nothing splits on the hinge there; they are wide windows that change size at once. There is no two-crease case to handle.

## 4. Emulator & Verification Matrix

Test across **API 36 and API 37** using Android Studio emulators:
- **Resizable (Experimental)**: drag continuously between phone, foldable, tablet, and desktop (`>= 1200dp` / DeX).
- **7.6" Fold-in with outer display**: folded cover screen, flat inner screen, and **half-opened book posture**.
- **6.7" Horizontal Fold-in (Flip)**: open portrait and **half-opened tabletop/flex posture**.
- **Landscape foldable** (`Pixel Fold` / `Pixel 10 Pro Fold` AVD): cover, open in both rotations, and half-opened.
- **Tablet / Desktop mode**: `1280 × 800`, `1366 × 1024`, `1440 × 900` (`context.isLargeScreen == true`).

Posture controls:
- **Android Studio UI**: **Extended Controls (`...`) → Virtual Sensors → Hinge Angle** or the toolbar posture selector (`Folded`, `Half-opened`, `Flat`).

From the command line (checked on an Android 17 `Pixel 10 Pro Fold` image):

```bash
emulator -avd <name> -read-only -no-snapshot &          # leaves the AVD's own data untouched
adb shell cmd device_state print-states                 # ids differ per device
adb shell cmd device_state state 1                      # here 0 closed, 1 half-opened, 2 opened; `state reset` ends it
adb shell cmd window user-rotation lock 1               # 0 portrait, 1 landscape; `free` ends it
adb shell input keyevent KEYCODE_WAKEUP; adb shell wm dismiss-keyguard   # closing locks the screen
adb shell dumpsys SurfaceFlinger --display-id           # inner and cover display ids
adb exec-out screencap -p -d <display id> > shot.png    # without -d a warning is mixed into the PNG
```

- `settings put system user_rotation` and `adb emu fold` / `unfold` had no visible effect on that image.
- Run this order with a page, then again with a sheet open: opened, half-opened, half-opened and rotated, closed, reopened. The last picture must match the first.
- For a moment after closing, the window still reports the inner fold with the cover's size. Judge the settled layout, not the first frame.
- **"App isn't responding" right after installing** is usually `dex2oat` using the whole emulator. Read `adb shell dumpsys dropbox --print data_app_anr`: total CPU near 100% and a main thread in state `R` mean overload, not a hang. Wait until `/proc/loadavg` drops below 3 and repeat.

Target **Google Play Adaptive App Quality Tier 2** (no letterboxing, no compat mode, state preserved across fold/unfold/resize, keyboard/stylus/mouse friendly).
