// Renders the real app in every fold posture on ONE simulator and saves a PNG
// per screen and posture. See references/visual_matrix_testing.md.
//
// Copy to tool/viewport_matrix_main.dart, fill in the three TODOs, then:
//   flutter run -t tool/viewport_matrix_main.dart -d <simulator id>
import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

// TODO(you): import your app.
import 'package:your_app/app.dart';

/// TODO(you): return the root widget, after the same setup `main()` does.
Future<Widget> _buildApp() async => const MyApp();

/// TODO(you): one entry per screen, dialog and sheet: name -> how to open it.
/// Each opens on the portrait phone and is then resized live, which is what a
/// rotation or an unfold does. Close dialogs at the start of the next entry.
final Map<String, Future<void> Function()> _screens =
    <String, Future<void> Function()>{
      'home': () async {},
      // 'settings': () async => router.go('/settings'),
    };

/// `--dart-define=MATRIX_TEXT_SCALE=1.6` and `--dart-define=MATRIX_KEYBOARD=true`
/// give the large-font and keyboard-open runs.
final double _textScale = double.parse(
  const String.fromEnvironment('MATRIX_TEXT_SCALE', defaultValue: '1'),
);
const bool _keyboard = bool.fromEnvironment('MATRIX_KEYBOARD');
const Duration _settle = Duration(milliseconds: 900);

typedef _Viewport = ({
  String name,
  Size size,
  EdgeInsets padding,
  List<ui.DisplayFeature> features,
});

ui.DisplayFeature _fold(double l, double t, double w, double h) =>
    ui.DisplayFeature(
      bounds: Rect.fromLTWH(l, t, w, h),
      type: ui.DisplayFeatureType.fold,
      state: ui.DisplayFeatureState.postureHalfOpened,
    );

_Viewport _v(
  String name,
  double width,
  double height, {
  EdgeInsets padding = EdgeInsets.zero,
  List<ui.DisplayFeature> features = const <ui.DisplayFeature>[],
}) => (
  name: name,
  size: Size(width, height),
  padding: padding,
  features: features,
);

final List<_Viewport> _viewports = <_Viewport>[
  _v('phone_portrait', 393, 852, padding: _insets(top: 59, bottom: 34)),
  _v(
    'phone_landscape',
    852,
    393,
    padding: _insets(left: 59, right: 59, bottom: 21),
  ),
  _v('flip_cover', 340, 420),
  _v('flip_tabletop', 412, 915, features: [_fold(0, 457, 412, 0)]),
  _v('duo_cover_portrait', 466, 678, padding: _insets(right: 85)),
  _v('duo_cover_landscape', 678, 466, padding: _insets(right: 85, bottom: 21)),
  _v('duo_inner_portrait', 669, 951, padding: _insets(right: 85)),
  _v(
    'duo_inner_landscape',
    951,
    669,
    padding: _insets(right: 85),
    features: [_fold(455, 0, 40, 669)],
  ),
  _v('book', 740, 840, features: [_fold(370, 0, 0, 840)]),
  _v('landscape_foldable', 880, 660, features: [_fold(440, 0, 0, 660)]),
  _v('trifold', 1080, 792),
  _v('split_small', 412, 400),
  _v('android_landscape', 640, 360),
  _v('tablet_landscape', 1280, 800),
];

EdgeInsets _insets({
  double left = 0,
  double top = 0,
  double right = 0,
  double bottom = 0,
}) => EdgeInsets.fromLTRB(left, top, right, bottom);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(_Matrix(app: await _buildApp()));
}

class _Matrix extends StatefulWidget {
  const _Matrix({required this.app});

  final Widget app;

  @override
  State<_Matrix> createState() => _MatrixState();
}

class _MatrixState extends State<_Matrix> {
  final GlobalKey _boundary = GlobalKey();
  _Viewport _viewport = _viewports.first;
  String _step = 'startup';
  final List<String> _errors = <String>[];

  @override
  void initState() {
    super.initState();
    final FlutterExceptionHandler? previous = FlutterError.onError;
    FlutterError.onError = (FlutterErrorDetails details) {
      _errors.add('$_step ${details.exceptionAsString().split('\n').first}');
      previous?.call(details);
    };
    _run();
  }

  Future<void> _run() async {
    final Directory dir = Directory('${Directory.systemTemp.path}/matrix');
    if (dir.existsSync()) dir.deleteSync(recursive: true);
    dir.createSync(recursive: true);
    // TODO(you): wait for your splash and first load if they take longer.
    await Future<void>.delayed(const Duration(seconds: 3));

    for (final MapEntry<String, Future<void> Function()> screen
        in _screens.entries) {
      for (final (int i, _Viewport viewport) in _viewports.indexed) {
        _step = '${screen.key}_${'$i'.padLeft(2, '0')}_${viewport.name}';
        // Flutter reports an overflow once per render object; this re-arms it.
        _boundary.currentContext!.findRenderObject()!.reassemble();
        setState(() => _viewport = viewport);
        if (i == 0) {
          await WidgetsBinding.instance.endOfFrame;
          await screen.value();
        }
        await Future<void>.delayed(_settle);
        await _capture('${dir.path}/$_step.png');
      }
    }
    File('${dir.path}/errors.txt').writeAsStringSync(_errors.join('\n'));
    debugPrint('MATRIX_DONE errors=${_errors.length} dir=${dir.path}');
  }

  Future<void> _capture(String path) async {
    await WidgetsBinding.instance.endOfFrame;
    final RenderRepaintBoundary boundary =
        _boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final ui.Image image = await boundary.toImage(pixelRatio: 2);
    final ByteData? png = await image.toByteData(
      format: ui.ImageByteFormat.png,
    );
    image.dispose();
    await File(path).writeAsBytes(png!.buffer.asUint8List());
  }

  MediaQueryData _mediaQuery(BuildContext context) {
    final EdgeInsets padding = _viewport.padding;
    final double keyboard = _keyboard ? _viewport.size.height * 0.42 : 0;
    return MediaQueryData.fromView(View.of(context)).copyWith(
      size: _viewport.size,
      viewPadding: padding,
      padding: padding.copyWith(bottom: math.max(0, padding.bottom - keyboard)),
      viewInsets: EdgeInsets.only(bottom: keyboard),
      systemGestureInsets: EdgeInsets.zero,
      displayFeatures: _viewport.features,
      textScaler: TextScaler.linear(_textScale),
    );
  }

  // The app keeps its place in the tree, so its state survives each resize just
  // as it does on a device.
  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.ltr,
    child: ColoredBox(
      color: const Color(0xFF808080),
      child: FittedBox(
        child: RepaintBoundary(
          key: _boundary,
          child: SizedBox.fromSize(
            size: _viewport.size,
            child: ClipRect(
              child: MediaQuery(data: _mediaQuery(context), child: widget.app),
            ),
          ),
        ),
      ),
    ),
  );
}
