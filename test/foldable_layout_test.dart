import 'dart:ui' show DisplayFeature, DisplayFeatureState, DisplayFeatureType;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/src/config/devices/app_info.dart';
import 'package:myapp/src/features/dashboard/logic/navigation_bar_item.dart';
import 'package:myapp/src/features/dashboard/view/dashboard_view.dart';
import 'package:myapp/src/features/dashboard/widget/bottom_navigation_bar.dart';
import 'package:myapp/src/features/dashboard/widget/navigation_rail.dart';
import 'package:myapp/src/features/photo_view/photo_view_page.dart';
import 'package:myapp/widgets/common/foldable_page_body.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:photo_view/photo_view_gallery.dart';

Widget _testApp(Widget child) {
  return Directionality(textDirection: TextDirection.ltr, child: child);
}

void main() {
  setUpAll(() {
    AppInfo.package = PackageInfo(
      appName: 'myapp',
      packageName: 'com.example.myapp',
      version: '1.0.0',
      buildNumber: '1',
    );
  });

  testWidgets('flat fold crease stays full-width', (WidgetTester tester) async {
    const Key childKey = Key('flat_fold_child');
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(700, 840);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(349, 0, 2, 840),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureFlat,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(const FoldPaneConfiner(child: SizedBox.expand(key: childKey))),
    );
    await tester.pumpAndSettle();

    final Rect rect = tester.getRect(find.byKey(childKey));
    expect(rect.left, 0);
    expect(rect.width, 700);
  });

  testWidgets('book posture confines content to the larger pane', (
    WidgetTester tester,
  ) async {
    const Key childKey = Key('book_child');
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(690, 829);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(345, 0, 0, 829),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureHalfOpened,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(const FoldPaneConfiner(child: SizedBox.expand(key: childKey))),
    );
    await tester.pumpAndSettle();

    final Rect rect = tester.getRect(find.byKey(childKey));
    // An even split goes left, the half where Flutter opens dialogs in LTR.
    expect(rect.left, 0);
    expect(rect.width, 345);
  });

  testWidgets('flat physical hinge (Surface Duo) is treated as separating', (
    WidgetTester tester,
  ) async {
    const Key childKey = Key('flat_hinge_child');
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(700, 840);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(340, 0, 20, 840),
        type: DisplayFeatureType.hinge,
        state: DisplayFeatureState.postureFlat,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(const FoldPaneConfiner(child: SizedBox.expand(key: childKey))),
    );
    await tester.pumpAndSettle();

    final Rect rect = tester.getRect(find.byKey(childKey));
    expect(rect.left, 0);
    expect(rect.width, 340);
  });

  testWidgets('clamshell tabletop exposes separatingHorizontalFeature', (
    WidgetTester tester,
  ) async {
    DisplayFeature? horizontal;
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(412, 915);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(0, 457, 412, 0),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureHalfOpened,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(
        Builder(
          builder: (BuildContext context) {
            horizontal = context.separatingHorizontalFeature;
            return const SizedBox.expand();
          },
        ),
      ),
    );

    expect(horizontal, isNotNull);
    expect(horizontal!.bounds.top, 457);
  });

  testWidgets('iPhone Duo bridge selects rail in landscape, bar in portrait', (
    WidgetTester tester,
  ) async {
    const FoldGeometry duo = FoldGeometry(
      hingeStatus: HingeStatus.fullyOpen,
      verticalBarEdge: NavigationRailEdge.right,
      regions: <FoldRegion>[
        FoldRegion(
          isDivision: false,
          isActive: true,
          rect: Rect.fromLTWH(866, 0, 85, 92),
        ),
      ],
    );
    NavigationRailEdge? edge;

    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(951, 669);
    tester.view.padding = const FakeViewPadding(right: 85);
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(
        FoldBridgeScope(
          source: const StaticFoldGeometrySource(duo),
          child: Builder(
            builder: (BuildContext context) {
              edge = context.navigationRailEdge;
              return const SizedBox.expand();
            },
          ),
        ),
      ),
    );
    expect(edge, NavigationRailEdge.right);

    tester.view.physicalSize = const Size(669, 951);
    await tester.pump();
    expect(edge, isNull);
  });

  testWidgets('a framed page keeps app bar and body on one side of the hinge', (
    WidgetTester tester,
  ) async {
    const Key childKey = Key('page_body_child');
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(690, 829);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(345, 0, 0, 829),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureHalfOpened,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: FoldablePage(
          child: Scaffold(
            appBar: AppBar(),
            body: const XFoldablePageBody(
              child: SizedBox(key: childKey, height: 100),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(tester.getRect(find.byType(AppBar)).right, 345);
    expect(tester.getRect(find.byKey(childKey)).right, 345);
  });

  testWidgets('single-pane body caps width and centers on unfolded width', (
    WidgetTester tester,
  ) async {
    const Key childKey = Key('unfolded_page_body_child');
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(840, 700);
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: XFoldablePageBody(child: SizedBox(key: childKey, height: 100)),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final Rect rect = tester.getRect(find.byKey(childKey));
    expect(rect.width, FoldableBreakpoints.maxReadingWidth);
    expect(rect.center.dx, closeTo(420, 0.5));
  });

  testWidgets('live fold and unfold preserves descendant State', (
    WidgetTester tester,
  ) async {
    final GlobalKey<_CounterLeafState> leafKey = GlobalKey<_CounterLeafState>();
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(690, 829);
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      _testApp(FoldPaneConfiner(child: _CounterLeaf(key: leafKey))),
    );
    final _CounterLeafState initialState = leafKey.currentState!;
    initialState.increment();
    await tester.pump();

    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(345, 0, 0, 829),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureHalfOpened,
      ),
    ];
    await tester.pumpAndSettle();

    expect(identical(leafKey.currentState, initialState), isTrue);
    expect(find.text('1'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'FoldablePage picks larger usable pane when opposite side has padding',
    (WidgetTester tester) async {
      const Key childKey = Key('safe_area_order_child');
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(669, 951);
      tester.view.padding = const FakeViewPadding(right: 85);
      tester.view.displayFeatures = const <DisplayFeature>[
        DisplayFeature(
          bounds: Rect.fromLTWH(324, 0, 20, 951),
          type: DisplayFeatureType.hinge,
          state: DisplayFeatureState.postureHalfOpened,
        ),
      ];
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        const MaterialApp(
          home: FoldablePage(child: SizedBox.expand(key: childKey)),
        ),
      );
      await tester.pumpAndSettle();

      // Left pane usable = 324; right pane usable = (669 - 344) - 85 = 240.
      final Rect rect = tester.getRect(find.byKey(childKey));
      expect(rect.left, greaterThanOrEqualTo(0));
      expect(rect.right, lessThanOrEqualTo(324));
    },
  );

  testWidgets(
    'DashBoardScreen in book posture confines bottom bar without squashing body',
    (WidgetTester tester) async {
      const Key bodyKey = Key('dashboard_book_body');
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(690, 829);
      tester.view.displayFeatures = const <DisplayFeature>[
        DisplayFeature(
          bounds: Rect.fromLTWH(345, 0, 0, 829),
          type: DisplayFeatureType.fold,
          state: DisplayFeatureState.postureHalfOpened,
        ),
      ];
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        const MaterialApp(
          home: DashBoardScreen(
            currentItem: XNavigationBarItems.home,
            body: SizedBox.expand(key: bodyKey),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final Rect navRect = tester.getRect(find.byType(XBottomNavigationBar));
      final Rect bodyRect = tester.getRect(find.byKey(bodyKey));
      expect(navRect.right, lessThanOrEqualTo(345));
      expect(bodyRect.height, greaterThan(500));
    },
  );

  testWidgets(
    'DashBoardScreen preserves body state across rail/bar switch and puts the rail in the status strip',
    (WidgetTester tester) async {
      final GlobalKey<_CounterLeafState> leafKey =
          GlobalKey<_CounterLeafState>();
      EdgeInsets? bodyPadding;

      const FoldGeometry duo = FoldGeometry(
        hingeStatus: HingeStatus.fullyOpen,
        verticalBarEdge: NavigationRailEdge.right,
        regions: <FoldRegion>[
          FoldRegion(
            isDivision: false,
            isActive: true,
            rect: Rect.fromLTWH(866, 0, 85, 92),
          ),
        ],
      );

      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(669, 951);
      tester.view.padding = const FakeViewPadding(right: 85);
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          home: FoldBridgeScope(
            source: const StaticFoldGeometrySource(duo),
            child: DashBoardScreen(
              currentItem: XNavigationBarItems.home,
              body: Builder(
                builder: (BuildContext context) {
                  bodyPadding = MediaQuery.paddingOf(context);
                  return _CounterLeaf(key: leafKey);
                },
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byType(XBottomNavigationBar), findsOneWidget);
      expect(find.byType(XNavigationRail), findsNothing);
      final _CounterLeafState initialState = leafKey.currentState!;
      initialState.increment();
      await tester.pump();

      tester.view.physicalSize = const Size(951, 669);
      await tester.pumpAndSettle();

      expect(find.byType(XNavigationRail), findsOneWidget);
      expect(find.byType(XBottomNavigationBar), findsNothing);
      expect(identical(leafKey.currentState, initialState), isTrue);
      expect(find.text('1'), findsOneWidget);
      expect(bodyPadding?.right, 85);
      expect(tester.getSize(find.byType(XNavigationRail)).width, 85);
    },
  );

  testWidgets(
    'DashBoardScreen body does not see insets its Scaffold consumed',
    (WidgetTester tester) async {
      MediaQueryData? body;
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(393, 852);
      tester.view.padding = const FakeViewPadding(top: 59, bottom: 34);
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          home: DashBoardScreen(
            currentItem: XNavigationBarItems.home,
            body: Builder(
              builder: (BuildContext context) {
                body = MediaQuery.of(context);
                return const SizedBox.expand();
              },
            ),
          ),
        ),
      );
      expect(body?.padding.bottom, 0);

      tester.view.viewInsets = const FakeViewPadding(bottom: 300);
      await tester.pump();
      expect(body?.viewInsets.bottom, 0);
    },
  );

  testWidgets('rail stays clear of the Android button bar and of a crease', (
    WidgetTester tester,
  ) async {
    tester.view.devicePixelRatio = 1.0;
    tester.view.physicalSize = const Size(883, 852);
    tester.view.padding = const FakeViewPadding(right: 48);
    tester.view.displayFeatures = const <DisplayFeature>[
      DisplayFeature(
        bounds: Rect.fromLTWH(0, 426, 883, 0),
        type: DisplayFeatureType.fold,
        state: DisplayFeatureState.postureHalfOpened,
      ),
    ];
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      const MaterialApp(
        home: DashBoardScreen(
          currentItem: XNavigationBarItems.home,
          body: SizedBox.expand(),
        ),
      ),
    );
    final Rect rail = tester.getRect(find.byType(XNavigationRail));
    expect(rail.right, 883 - 48);
    expect(rail.top, 426);
  });

  testWidgets(
    'PhotoViewPage in tabletop posture stops above horizontal hinge despite top SafeArea',
    (WidgetTester tester) async {
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(412, 915);
      tester.view.padding = const FakeViewPadding(top: 40);
      tester.view.displayFeatures = const <DisplayFeature>[
        DisplayFeature(
          bounds: Rect.fromLTWH(0, 457, 412, 0),
          type: DisplayFeatureType.fold,
          state: DisplayFeatureState.postureHalfOpened,
        ),
      ];
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        const MaterialApp(home: PhotoViewPage(galleryItems: <String>[])),
      );
      await tester.pumpAndSettle();

      final Rect galleryRect = tester.getRect(find.byType(PhotoViewGallery));
      expect(galleryRect.bottom, lessThanOrEqualTo(457));
    },
  );
}

class _CounterLeaf extends StatefulWidget {
  const _CounterLeaf({super.key});

  @override
  State<_CounterLeaf> createState() => _CounterLeafState();
}

class _CounterLeafState extends State<_CounterLeaf> {
  int _count = 0;

  void increment() => setState(() => _count++);

  @override
  Widget build(BuildContext context) => Text('$_count');
}
