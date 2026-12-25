import 'package:material_ui/material_ui.dart';
import 'package:bot_toast/bot_toast.dart';

import 'widget/loading_alert.dart';
import 'widget/status_toast.dart';

class XToast {
  static CancelFunc? loadingCancel;
  static bool get isShowLoading => loadingCancel != null;

  /// Toasts sit above the Navigator, where nothing keeps them off a hinge.
  /// Callers pass `align: null`: aligning has to happen inside the half screen.
  static Widget _besideHinge(Alignment alignment, Widget child) =>
      DisplayFeatureSubScreen(
        child: Align(alignment: alignment, child: child),
      );

  static void show(String? message) {
    BotToast.showText(
      text: message ?? '',
      align: null,
      wrapToastAnimation: (controller, cancel, child) => _besideHinge(
        const Alignment(0, 0.8),
        BotToast.defaultOption.text.wrapToastAnimation!(
          controller,
          cancel,
          child,
        ),
      ),
    );
  }

  static void showLoading() {
    if (isShowLoading == false) {
      loadingCancel = BotToast.showCustomLoading(
        align: null,
        toastBuilder: (_) =>
            _besideHinge(Alignment.center, const XLoadingAlert()),
        crossPage: true,
        ignoreContentClick: true,
      );
    }
  }

  static void hideLoading() {
    if (isShowLoading) {
      loadingCancel?.call();
      loadingCancel = null;
    }
  }

  static void success(String? message) {
    _showMessage(
      const Icon(Icons.check_circle, color: Color(0xFF00BC68), size: 20),
      message,
    );
  }

  static void error(String? message) {
    _showMessage(const Icon(Icons.error, color: Colors.red, size: 20), message);
  }

  static void _showMessage(Widget icon, String? message) {
    BotToast.showCustomText(
      align: null,
      toastBuilder: (_) => _besideHinge(
        const Alignment(0, -0.8),
        XStatusToast(message, icon: icon),
      ),
    );
  }
}
