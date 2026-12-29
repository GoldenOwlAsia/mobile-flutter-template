# Visual Matrix Testing

A clean analyzer and passing widget tests do not show that a screen looks right. Most real defects (a title across the crease, a gradient cut off beside the rail, a sheet under the status strip) only show in a picture. This renders the real app in every posture on one simulator and takes about a second per picture.

## Run it

1. Copy [../examples/viewport_matrix_main.dart](../examples/viewport_matrix_main.dart) to `tool/` in the target project and fill in its TODOs: the import, the app setup, and one entry per screen, dialog and sheet.
2. Run it on a simulator, never on someone's own device: installing a debug build can replace the app there and sign the user out.
   ```bash
   flutter run -t tool/viewport_matrix_main.dart -d <simulator id>
   ```
   It ends with `MATRIX_DONE errors=<n> dir=<path>`. On an iOS simulator that path opens directly on the Mac; on Android use `adb exec-out run-as <package> cat <file>`. `errors.txt` in the same folder lists each Flutter error with the screen and posture it happened on. `MissingPluginException ... fold_geometry` there means the iOS bridge is not registered in `AppDelegate`.
3. Make one contact sheet per screen and look at every one:
   ```bash
   python3 <skill dir>/scripts/viewport_sheet.py sheet <png dir> sheets/
   ```
4. Repeat with `--dart-define=MATRIX_TEXT_SCALE=1.6`, then with `--dart-define=MATRIX_KEYBOARD=true`.
   Later rounds need no rebuild of the native app: hot restart, or on an iOS simulator replace `Runner.app/Frameworks/App.framework/flutter_assets/kernel_blob.bin`, sign it again (`codesign -f -s -`), and reinstall. After a Flutter upgrade, `Flutter.framework` and the two `*_snapshot_data` files must come from the same SDK.
5. **Open sheets, dialogs and full-screen overlays by calling their `show...` functions**, not by tapping: a button below the visible area cannot be tapped, and the sheet then goes unchecked without any warning. Open each one in the portrait viewport and step through the others while it stays open. That is the same as rotating and folding under it.
6. **Search the pictures for colour seams.** In every viewport with a side strip or a separating hinge, compare the pixel columns 3 px left and right of the pane edge. A page where over 20% of the rows differ has a background, header or bottom bar that stops at the pane. The eye misses pale colours on a contact sheet.
7. Remove `tool/viewport_matrix_main.dart` when done, or leave it out of the commit, unless the team wants to keep it.

## Prove that portrait phones did not change

Run the same harness on the original code (`git worktree add ../before <base commit>`) and compare:

```bash
python3 <skill dir>/scripts/viewport_sheet.py diff before/ after/ | grep phone_portrait
```

`identical` is the goal. Explain every other line: clocks, animations and random content differ by a fraction of a percent, a layout change by much more. Without this check, "phones are unaffected" is a guess.

## What to look for

| In the picture | Usual cause |
|---|---|
| Title, button or card across the crease | The page is not in `FoldablePage`, or uses `spansHinge: true` without placing its own columns |
| Gradient or coloured bar stops short of the edge | Backdrop not in `SideBleed` / `SideBleedBox`, or a nested `Navigator` narrower than the window clips it (a `ShellRoute` framed by `FoldablePage`) |
| Strip in a slightly different colour from the page | `Scaffold` without the page's `backgroundColor`; the frame picked up the theme default |
| Overlay with no visible Close button on a landscape phone or flip cover | Close is under the scrolling content; pin it to the top corner in compact height |
| Backdrop ends below the content | `Stack` without `fit: StackFit.expand` |
| Content under the right-hand strip on the Duo cover | Sheet without `useSafeArea: true`, or a custom route without `FoldableOverlay` |
| Empty column | Two columns chosen while one has no data; fall back to `single` |
| Lines of text over 80 characters wide | No width cap |
| Yellow and black stripes in short windows | Fixed-height `Column`; see "Short windows" in [layout_migration_patterns.md](./layout_migration_patterns.md) |
| Stripes only at text scale 1.6, portrait phones included | Card, chip or chart row with a fixed `height`; use `minHeight`. Render the base commit at the same scale before calling it a regression |
| Overflow in `errors.txt`, clean picture | It lasts only while an `AnimatedSize` shrinks after the resize; judge it on a device |
| Right after opening, wrong after rotating | Layout, `maxHeight` or anchor taken from the size at open time |
| Sheet cut off in landscape, last rows unreachable | No `isScrollControlled: true`, or the body does not scroll |
| Sheet narrower than its cap, with empty sides | `SafeArea` inside a width-capped sheet; use `useSafeArea: true` |
| Full-screen overlay covers one half only, Close button missing in tabletop | `showGeneralDialog`; use a `PageRouteBuilder` |
| Page in one half, its sheet in the other | Page and dialogs choose different panes; see `anchorPoint` |
| Last list item under the home indicator beside a rail | Bottom clearance returns `0` in rail mode |

## Traps in the harness itself

- **`View.of(context)` reports the simulator**, not the simulated viewport. Code that reads it directly, like `FoldableOrientationPolicy`, is not exercised here; the widget tests cover that.
- **`localToGlobal` is scaled**, because the app sits in a `FittedBox`. Overlays that mix global coordinates with `MediaQuery` sizes look misplaced in the pictures only. Confirm on a full-size simulator before changing the code.
- **The iOS fold bridge still reports the simulator's own geometry.** Use a slab iPhone simulator so that nothing is added to the simulated hinge.
- **Local stub servers drop requests.** An app that opens many connections at startup overflows Python's default listen backlog of 5 and looks as if data were missing. Set `request_queue_size = 256`, and check that the original build behaves the same with that stub before blaming the change.
- **One simulator at a time.** Several first boots at once can stall the Mac for minutes. Boot one, wait, reuse it.
- **`Platform.environment` is empty on iOS**, so the app cannot read its simulator id there. Pass such values with `--dart-define` or from the stub server.
- **Pictures show rest states only.** Lost scroll offsets, reloaded maps and stale anchors appear only when the size changes while the screen is open: rotate and fold on a simulator for those.
- **Entrance animations** need a longer `_settle`, or pictures catch them half way.

## Finish on real postures

The matrix does not exercise the native bridge, a real resize, or the system's own insets.

- **Android foldable emulator**: the `device_state` / `user-rotation` commands in [android_platform_setup.md](./android_platform_setup.md) section 4 fold and rotate it from a script.
- **iPhone Duo simulator**: `simctl` has no command to rotate or fold. Rotate from a debug entry point with `SystemChrome.setPreferredOrientations([...])`, one orientation at a time; fold, unfold and Split View by hand. Capture with `xcrun simctl io <id> screenshot --display=<n> shot.png` (`1` outer, `3` inner on the image used here); without `--display` the wrong screen may be saved.
- Grant permissions first (`xcrun simctl privacy <id> grant all <bundle id>`), or a system alert covers the pictures. The notification prompt is not included and needs one tap after each fresh install.
- Print `MediaQuery` `size`, `padding` and `displayFeatures` on every change and keep the log beside the pictures: it tells a wrong layout from a posture that never arrived.
