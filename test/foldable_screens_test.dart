import 'dart:ui' show DisplayFeature, DisplayFeatureState, DisplayFeatureType;

import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:hydrated_bloc/hydrated_bloc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mocktail/mocktail.dart';
import 'package:myapp/generated/injectable/injection.dart';
import 'package:myapp/src/app.dart';
import 'package:myapp/src/config/devices/app_info.dart';
import 'package:myapp/src/dialogs/alert_wrapper.dart';
import 'package:myapp/src/dialogs/toast_wrapper.dart';
import 'package:myapp/src/features/account/logic/account_bloc.dart';
import 'package:myapp/src/features/authentication/logic/forgot_bloc.dart';
import 'package:myapp/src/features/authentication/logic/signin_bloc.dart';
import 'package:myapp/src/features/authentication/logic/signup_bloc.dart';
import 'package:myapp/src/features/settings/logic/setting_bloc.dart';
import 'package:myapp/src/network/domain_manager.dart';
import 'package:myapp/src/router/coordinator.dart';
import 'package:myapp/src/router/extras/photo_view_extra.dart';
import 'package:myapp/src/router/route_name.dart';
import 'package:myapp/src/router/router.dart';
import 'package:myapp/src/services/user_defaults.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _MockDomainManager extends Mock implements DomainManager {}

class _MockStorage extends Mock implements Storage {}

typedef _Viewport = ({
  Size size,
  FakeViewPadding padding,
  List<DisplayFeature> features,
});

DisplayFeature _fold(double l, double t, double w, double h) => DisplayFeature(
  bounds: Rect.fromLTWH(l, t, w, h),
  type: DisplayFeatureType.fold,
  state: DisplayFeatureState.postureHalfOpened,
);

_Viewport _v(
  double width,
  double height, {
  FakeViewPadding padding = FakeViewPadding.zero,
  List<DisplayFeature> features = const [],
}) => (size: Size(width, height), padding: padding, features: features);

final Map<String, _Viewport> _viewports = {
  'phone': _v(393, 852, padding: const FakeViewPadding(top: 59, bottom: 34)),
  'phone landscape': _v(
    852,
    393,
    padding: const FakeViewPadding(left: 59, right: 59, bottom: 21),
  ),
  'small Android landscape': _v(640, 360),
  'flip cover': _v(340, 420),
  'flip tabletop': _v(412, 915, features: [_fold(0, 457, 412, 0)]),
  'Duo cover': _v(466, 678, padding: const FakeViewPadding(right: 85)),
  'Duo cover landscape': _v(
    678,
    466,
    padding: const FakeViewPadding(right: 85, bottom: 21),
  ),
  'Duo inner': _v(669, 951, padding: const FakeViewPadding(right: 85)),
  'Duo inner half-opened': _v(
    951,
    669,
    padding: const FakeViewPadding(right: 85),
    features: [_fold(455, 0, 40, 669)],
  ),
  'Fold book': _v(740, 840, features: [_fold(370, 0, 0, 840)]),
  'Fold rotated half-opened': _v(883, 852, features: [_fold(0, 426, 883, 0)]),
  'landscape foldable': _v(880, 660, features: [_fold(440, 0, 0, 660)]),
  'tri-fold': _v(1080, 792),
  'tablet landscape': _v(1280, 800),
  'iPad portrait': _v(1024, 1366),
};

final Map<String, VoidCallback> _screens = {
  'home': AppCoordinator.showHomeScreen,
  'account': AppCoordinator.showAccountScreen,
  'profile': () {
    AppCoordinator.showAccountScreen();
    AppCoordinator.showProfile();
  },
  'sign in': AppCoordinator.showSignInScreen,
  'sign up': AppCoordinator.showSignUpScreen,
  'forgot password': AppCoordinator.showForgotPasswordScreen,
  'sample list': AppCoordinator.showSampleScreen,
  'sample detail': () => AppCoordinator.showSampleDetails(id: '1'),
  'not found': () => AppCoordinator.rootRouter.router.go('/nope'),
  'photo viewer': () => AppCoordinator.context.pushNamed(
    AppRouteNames.photoView.routeName,
    extra: PhotoViewExtra(const []),
  ),
  'alert': () => XAlert.show(title: 'Logout', body: 'Are you sure? ' * 12),
  'force update': XAlert.showForceUpdate,
  'loading': XToast.showLoading,
};

void main() {
  setUp(() async {
    AppInfo.package = PackageInfo(
      appName: 'myapp',
      packageName: 'com.example.myapp',
      version: '1.0.0',
      buildNumber: '1',
    );
    final storage = _MockStorage();
    when(() => storage.read(any())).thenReturn(null);
    when(() => storage.write(any(), any<dynamic>())).thenAnswer((_) async {});
    HydratedBloc.storage = storage;
    SharedPreferences.setMockInitialValues({});
    final userDefaults = UserDefaults();
    await userDefaults.initialize();

    final domain = _MockDomainManager();
    final account = AccountBloc(domain);
    getIt
      ..registerSingleton(userDefaults)
      ..registerSingleton(account)
      ..registerSingleton(AppRouter())
      ..registerLazySingleton(SettingBloc.new)
      ..registerFactory(() => SigninBloc(domain, account))
      ..registerFactory(() => SignupBloc(domain, account))
      ..registerFactory(() => ForgotBloc(domain));
  });

  tearDown(() => getIt.reset());

  void setViewport(WidgetTester tester, _Viewport viewport) {
    tester.view
      ..devicePixelRatio = 1
      ..physicalSize = viewport.size
      ..padding = viewport.padding
      ..viewPadding = viewport.padding
      ..displayFeatures = viewport.features;
  }

  // Each screen is opened once and then resized live, as rotating or folding a
  // device does.
  for (final MapEntry(key: name, value: open) in _screens.entries) {
    testWidgets('$name survives every posture', (tester) async {
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      setViewport(tester, _viewports.values.first);
      await tester.pumpWidget(const MyApp());
      await tester.pump();
      open();
      await tester.pump(const Duration(milliseconds: 500));

      for (final double textScale in [1, 1.6]) {
        tester.platformDispatcher.textScaleFactorTestValue = textScale;
        for (final MapEntry(key: posture, value: viewport)
            in _viewports.entries) {
          setViewport(tester, viewport);
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 500));

          final String reason = '$name, $posture, text x$textScale';
          expect(tester.takeException(), isNull, reason: reason);
          for (final DisplayFeature fold in viewport.features) {
            if (fold.bounds.height < fold.bounds.width) continue;
            for (final Element text in find.byType(RichText).evaluate()) {
              final Rect rect = tester.getRect(find.byWidget(text.widget));
              expect(
                rect.left < fold.bounds.right && rect.right > fold.bounds.left,
                isFalse,
                reason: '$reason: "${text.widget}" crosses the hinge',
              );
            }
          }
        }
      }

      XToast.hideLoading();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    });
  }
}
