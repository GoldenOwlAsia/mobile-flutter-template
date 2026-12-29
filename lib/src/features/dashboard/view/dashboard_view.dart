import 'dart:ui';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/src/features/dashboard/logic/navigation_bar_item.dart';
import 'package:myapp/src/features/common/logic/lifecycle_mixin.dart';
import 'package:myapp/src/features/dashboard/widget/bottom_navigation_bar.dart';
import 'package:myapp/src/features/dashboard/widget/navigation_rail.dart';
import 'package:myapp/src/features/dashboard/logic/dashboard_bloc.dart';

class DashBoardScreen extends StatefulWidget {
  const DashBoardScreen({
    super.key,
    required this.currentItem,
    required this.body,
  });

  final XNavigationBarItems currentItem;
  final Widget body;

  @override
  State<DashBoardScreen> createState() => _DashBoardScreenState();
}

class _DashBoardScreenState extends State<DashBoardScreen> with LifecycleMixin {
  @override
  Widget build(BuildContext context) {
    final NavigationRailEdge? railEdge = context.navigationRailEdge;

    return BlocProvider(
      create: (context) => DashboardBloc(widget.currentItem),
      child: BlocBuilder<DashboardBloc, XNavigationBarItems>(
        builder: (context, state) {
          return PopScope(
            canPop: false,
            onPopInvokedWithResult: (didPop, _) async {
              context.read<DashboardBloc>().goHome();
            },
            child: Scaffold(
              body: XRailLayout(edge: railEdge, child: widget.body),
              bottomNavigationBar: railEdge != null
                  ? null
                  // The bar's colour spans the window; its items stay together
                  // on one side of the hinge.
                  : Material(
                      color:
                          NavigationBarTheme.of(context).backgroundColor ??
                          Theme.of(context).colorScheme.surfaceContainer,
                      child: FoldPaneConfiner(
                        duration: Duration.zero,
                        child: SafeArea(
                          top: false,
                          bottom: false,
                          child: Center(
                            heightFactor: 1,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(
                                maxWidth: FoldableBreakpoints.compactWidthMax,
                              ),
                              child: const XBottomNavigationBar(),
                            ),
                          ),
                        ),
                      ),
                    ),
            ),
          );
        },
      ),
    );
  }

  @override
  void onPause() {}

  @override
  void onResume() {}

  @override
  void didChangeViewFocus(ViewFocusEvent event) {}

  @override
  void handleCancelBackGesture() {}

  @override
  void handleCommitBackGesture() {}

  @override
  bool handleStartBackGesture(PredictiveBackEvent backEvent) => false;

  @override
  void handleUpdateBackGestureProgress(PredictiveBackEvent backEvent) {}

  @override
  void handleStatusBarTap() {}
}
