import 'dart:math' as math;
import 'dart:ui' show DisplayFeature;

import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/src/features/dashboard/logic/dashboard_bloc.dart';
import 'package:myapp/src/features/dashboard/logic/navigation_bar_item.dart';

/// Lays [child] out across the whole window with the navigation rail over
/// [edge], if any, and reports the rail to [child] as a side inset.
///
/// Must be built below the dashboard's `Scaffold`, which has already taken the
/// keyboard and the bottom bar out of `MediaQuery`.
class XRailLayout extends StatelessWidget {
  const XRailLayout({super.key, required this.edge, required this.child});

  final NavigationRailEdge? edge;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final EdgeInsets padding = context.safePadding;
    final bool onLeft = edge == NavigationRailEdge.left;
    final double sideInset = onLeft ? padding.left : padding.right;
    // The iPhone Duo status strip has room for the rail itself. Any other side
    // inset is a notch or the Android button bar, so the rail goes beside it.
    final bool inStatusStrip = context.foldGeometry?.verticalBarEdge != null;
    final double railWidth = inStatusStrip
        ? math.max(FoldableBreakpoints.navigationRailWidth, sideInset)
        : FoldableBreakpoints.navigationRailWidth;
    final double outerInset = inStatusStrip ? 0 : sideInset;
    final double reserved = outerInset + railWidth;

    return Stack(
      children: [
        Positioned.fill(
          child: Builder(
            builder: (context) {
              final MediaQueryData mq = MediaQuery.of(context);
              EdgeInsets reserve(EdgeInsets e) => switch (edge) {
                NavigationRailEdge.left => e.copyWith(left: reserved),
                NavigationRailEdge.right => e.copyWith(right: reserved),
                null => e,
              };
              return MediaQuery(
                data: mq.copyWith(
                  padding: reserve(mq.padding),
                  viewPadding: reserve(mq.viewPadding),
                ),
                child: child,
              );
            },
          ),
        ),
        if (edge != null)
          Positioned(
            top: 0,
            bottom: 0,
            left: onLeft ? 0 : null,
            right: onLeft ? null : 0,
            width: reserved,
            child: Material(
              color:
                  NavigationRailTheme.of(context).backgroundColor ??
                  Theme.of(context).colorScheme.surface,
              child: Padding(
                padding: _clearOf(context, onLeft, outerInset, railWidth),
                child: MediaQuery.removePadding(
                  context: context,
                  removeLeft: true,
                  removeTop: true,
                  removeRight: true,
                  removeBottom: true,
                  child: const XNavigationRail(),
                ),
              ),
            ),
          ),
      ],
    );
  }

  /// Keeps the destinations off the notch, the camera and a horizontal crease.
  static EdgeInsets _clearOf(
    BuildContext context,
    bool onLeft,
    double outerInset,
    double railWidth,
  ) {
    final Size window = context.windowSize;
    final EdgeInsets padding = context.safePadding;
    final DisplayFeature? crease = context.separatingHorizontalFeature;
    double top = crease?.bounds.bottom ?? padding.top;
    double bottom = padding.bottom;
    final double left = onLeft ? 0 : window.width - outerInset - railWidth;
    for (final FoldRegion region
        in context.foldGeometry?.regions ?? const <FoldRegion>[]) {
      final Rect rect = region.rect;
      if (region.isDivision || !region.isUsable) continue;
      if (rect.right <= left || rect.left >= left + railWidth) continue;
      if (rect.center.dy < window.height / 2) {
        top = math.max(top, rect.bottom);
      } else {
        bottom = math.max(bottom, window.height - rect.top);
      }
    }
    return EdgeInsets.fromLTRB(
      onLeft ? outerInset : 0,
      top,
      onLeft ? 0 : outerInset,
      bottom,
    );
  }
}

/// Vertical sibling of `XBottomNavigationBar` for landscape windows and the
/// iPhone Duo status strip.
class XNavigationRail extends StatelessWidget {
  const XNavigationRail({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<DashboardBloc, XNavigationBarItems>(
      builder: (context, state) {
        // Same label scale limit as Flutter's own NavigationBar: the rail has a
        // fixed width.
        return MediaQuery.withClampedTextScaling(
          maxScaleFactor: 1.3,
          child: NavigationRail(
            selectedIndex: state.index,
            minWidth: FoldableBreakpoints.navigationRailWidth,
            groupAlignment: context.navigationRailAlignment.y,
            labelType: NavigationRailLabelType.all,
            scrollable: true,
            onDestinationSelected: context
                .read<DashboardBloc>()
                .onDestinationSelected,
            destinations: XNavigationBarItems.values
                .map(
                  (e) => NavigationRailDestination(
                    // Shrinks long labels rather than breaking them mid-word.
                    label: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(e.label),
                    ),
                    icon: Icon(e.icon),
                    selectedIcon: Icon(e.selectedIcon ?? e.icon),
                  ),
                )
                .toList(),
          ),
        );
      },
    );
  }
}
