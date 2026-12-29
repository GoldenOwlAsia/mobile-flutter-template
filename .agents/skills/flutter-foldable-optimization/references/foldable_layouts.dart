import 'dart:math' as math;
import 'dart:ui' show DisplayFeature;

import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';

import 'foldable_core.dart';

/// Centres [child] in a column of at most [maxWidth].
///
/// Up to that width the parent's constraints pass through untouched, so phones
/// lay out exactly as if this widget were not there. A render object rather
/// than a `LayoutBuilder`, which throws under `IntrinsicHeight` and
/// `SliverFillRemaining(hasScrollBody: false)` because they measure intrinsics.
class CenteredPane extends SingleChildRenderObjectWidget {
  const CenteredPane({
    super.key,
    required Widget super.child,
    this.maxWidth = FoldableBreakpoints.maxListWidth,
  });

  final double maxWidth;

  @override
  RenderCenteredPane createRenderObject(BuildContext context) =>
      RenderCenteredPane(maxWidth);

  @override
  void updateRenderObject(
    BuildContext context,
    RenderCenteredPane renderObject,
  ) => renderObject.maxWidth = maxWidth;
}

class RenderCenteredPane extends RenderShiftedBox {
  RenderCenteredPane(this._maxWidth) : super(null);

  double _maxWidth;
  set maxWidth(double value) {
    if (_maxWidth == value) return;
    _maxWidth = value;
    markNeedsLayout();
  }

  double _insetFor(double width) =>
      width.isFinite ? math.max(0, (width - _maxWidth) / 2) : 0;

  BoxConstraints _inner(BoxConstraints outer) => outer.deflate(
    EdgeInsets.symmetric(horizontal: _insetFor(outer.maxWidth)),
  );

  Size _outer(BoxConstraints outer, Size inner) => outer.constrain(
    Size(inner.width + 2 * _insetFor(outer.maxWidth), inner.height),
  );

  @override
  double computeMinIntrinsicHeight(double width) =>
      super.computeMinIntrinsicHeight(width - 2 * _insetFor(width));

  @override
  double computeMaxIntrinsicHeight(double width) =>
      super.computeMaxIntrinsicHeight(width - 2 * _insetFor(width));

  @override
  Size computeDryLayout(BoxConstraints constraints) => _outer(
    constraints,
    child?.getDryLayout(_inner(constraints)) ?? Size.zero,
  );

  @override
  void performLayout() {
    final RenderBox? child = this.child;
    if (child == null) {
      size = constraints.smallest;
      return;
    }
    child.layout(_inner(constraints), parentUsesSize: true);
    size = _outer(constraints, child.size);
    (child.parentData! as BoxParentData).offset = Offset(
      _insetFor(constraints.maxWidth),
      0,
    );
  }
}

/// Centres [sliver] to [cap] while its scroll view stays edge to edge. At or
/// below `cap + 2 * base` the inset is [base], so phones keep their padding.
class SliverCenteredInset extends StatelessWidget {
  const SliverCenteredInset({
    super.key,
    required this.sliver,
    this.base = 0,
    this.cap = FoldableBreakpoints.maxListWidth,
  });

  final Widget sliver;
  final double base;
  final double cap;

  @override
  Widget build(BuildContext context) => SliverLayoutBuilder(
    builder: (BuildContext context, SliverConstraints constraints) =>
        SliverPadding(
          padding: EdgeInsets.symmetric(
            horizontal: FoldableBreakpoints.centeredInsetOf(
              constraints.crossAxisExtent,
              cap: cap,
              minInset: base,
            ),
          ),
          sliver: sliver,
        ),
  );
}

/// One column on phones and portrait tablets; the same sections in two columns
/// on landscape windows with 720dp of usable width, and on either side of a
/// separating vertical hinge.
///
/// A section keeps its State (loaded data, animations, text) across a rotation
/// or fold when [single] holds the same widget instance as [start] or [end]:
///
/// ```dart
/// final Widget summary = SummaryCard(...);
/// final Widget history = HistoryList(...);
/// TwoColumnBody(
///   single: <Widget>[summary, const SizedBox(height: 24), history],
///   start: <Widget>[summary],
///   end: <Widget>[history],
/// )
/// ```
///
/// On a `FoldablePage(spansHinge: true)` it must start at the page's left edge,
/// or be centred in it when there is no hinge, for the gap to meet the hinge.
/// Put page padding inside the sections, not around this widget.
class TwoColumnBody extends StatefulWidget {
  const TwoColumnBody({
    super.key,
    required this.single,
    required this.start,
    required this.end,
  });

  final List<Widget> single;
  final List<Widget> start;
  final List<Widget> end;

  static bool splits(BuildContext context) =>
      context.isTwoColumn || context.separatingVerticalFeature != null;

  /// Width cap for a page built around this body; none beside a hinge, where
  /// the columns must reach both edges.
  static double capOf(
    BuildContext context, {
    double single = FoldableBreakpoints.maxContentWidth,
  }) => context.separatingVerticalFeature != null
      ? double.infinity
      : context.isTwoColumn
      ? FoldableBreakpoints.largeWidthMin
      : single;

  @override
  State<TwoColumnBody> createState() => _TwoColumnBodyState();
}

class _TwoColumnBodyState extends State<TwoColumnBody> {
  final List<GlobalKey> _keys = <GlobalKey>[];

  @override
  Widget build(BuildContext context) {
    final bool twoColumns = TwoColumnBody.splits(context);
    final List<Widget> sections = <Widget>[...widget.start, ...widget.end];
    while (_keys.length < sections.length) {
      _keys.add(GlobalKey());
    }
    final List<Widget> keyed = <Widget>[
      for (int i = 0; i < sections.length; i++)
        KeyedSubtree(key: _keys[i], child: sections[i]),
    ];

    Widget reuse(Widget child) {
      final int i = sections.indexWhere((Widget w) => identical(w, child));
      if (i < 0) return child;
      // Const spacers repeat; each key may appear only once.
      sections.removeAt(i);
      return keyed.removeAt(i);
    }

    return AdaptiveLayoutTransition(
      layoutKey: twoColumns,
      child: twoColumns
          ? TwoColumnRow(
              start: _column(keyed.sublist(0, widget.start.length)),
              end: _column(keyed.sublist(widget.start.length)),
            )
          : _column(<Widget>[for (final Widget w in widget.single) reuse(w)]),
    );
  }

  static Widget _column(List<Widget> children) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: children,
  );
}

double _startPaneWidth(BuildContext context, DisplayFeature hinge) =>
    Directionality.of(context) == TextDirection.ltr
    ? hinge.bounds.left
    : MediaQuery.sizeOf(context).width - hinge.bounds.right;

/// [start] and [end] in equal halves, or against a separating vertical hinge.
class TwoColumnRow extends StatelessWidget {
  const TwoColumnRow({super.key, required this.start, required this.end});

  final Widget start;
  final Widget end;

  @override
  Widget build(BuildContext context) {
    final DisplayFeature? hinge = context.separatingVerticalFeature;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (hinge == null)
          Expanded(child: start)
        else ...<Widget>[
          SizedBox(width: _startPaneWidth(context, hinge), child: start),
          SizedBox(width: hinge.bounds.width),
        ],
        Expanded(child: end),
      ],
    );
  }
}

/// Keeps a centred title and trailing actions off the crease on a page that
/// spans the hinge: the header takes the start pane, otherwise the full width.
class HingeHeader extends StatelessWidget {
  const HingeHeader({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final DisplayFeature? hinge = context.separatingVerticalFeature;
    return Padding(
      padding: EdgeInsetsDirectional.only(
        end: hinge == null
            ? 0
            : MediaQuery.sizeOf(context).width -
                  _startPaneWidth(context, hinge),
      ),
      child: child,
    );
  }
}

/// A scroll view whose [leading] card moves to its own column, beside the
/// [slivers], when the window splits. Both parts keep their State.
class LeadingSplitScrollView extends StatefulWidget {
  const LeadingSplitScrollView({
    super.key,
    required this.leading,
    required this.slivers,
  });

  final Widget leading;
  final List<Widget> slivers;

  @override
  State<LeadingSplitScrollView> createState() => _LeadingSplitScrollViewState();
}

class _LeadingSplitScrollViewState extends State<LeadingSplitScrollView> {
  final GlobalKey _list = GlobalKey();
  final GlobalKey _leading = GlobalKey();

  @override
  Widget build(BuildContext context) {
    final bool split = TwoColumnBody.splits(context);
    final Widget leading = KeyedSubtree(key: _leading, child: widget.leading);
    final Widget list = CustomScrollView(
      key: _list,
      physics: const AlwaysScrollableScrollPhysics(),
      slivers: <Widget>[
        if (!split) SliverToBoxAdapter(child: leading),
        ...widget.slivers,
      ],
    );
    return split
        ? TwoColumnRow(
            start: SingleChildScrollView(child: leading),
            end: list,
          )
        : list;
  }
}

/// In tabletop posture shows [visual] above the crease and [controls] below it;
/// everywhere else, or when either part would be too short, shows [fallback].
///
/// Pass subtrees that hold State (players, forms) with a `GlobalKey` in both
/// [fallback] and [visual]/[controls]. Use it only when there is a visual to
/// show: an empty upper half with everything squeezed below is worse than the
/// normal layout.
class CreaseSplit extends StatefulWidget {
  const CreaseSplit({
    super.key,
    required this.visual,
    required this.controls,
    required this.fallback,
    this.minVisualHeight = 160,
    this.minControlsHeight = 120,
  });

  final Widget visual;
  final Widget controls;
  final Widget fallback;
  final double minVisualHeight;
  final double minControlsHeight;

  @override
  State<CreaseSplit> createState() => _CreaseSplitState();
}

class _CreaseSplitState extends State<CreaseSplit> {
  final GlobalKey _anchor = GlobalKey();
  double _top = 0;

  // The crease is in window coordinates; an app bar shifts this box down.
  void _measure() {
    final RenderObject? box = _anchor.currentContext?.findRenderObject();
    if (box is! RenderBox || !box.attached || !box.hasSize) return;
    final double top = box.localToGlobal(Offset.zero).dy;
    if ((top - _top).abs() > 0.5) setState(() => _top = top);
  }

  @override
  Widget build(BuildContext context) {
    final DisplayFeature? crease = context.separatingHorizontalFeature;
    if (crease == null) return widget.fallback;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _measure();
    });
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final double gap = crease.bounds.height;
        final double visual = math.min(
          crease.bounds.top - _top,
          constraints.maxHeight - gap - widget.minControlsHeight,
        );
        if (visual < widget.minVisualHeight) return widget.fallback;
        return KeyedSubtree(
          key: _anchor,
          child: Column(
            children: <Widget>[
              SizedBox(height: visual, child: widget.visual),
              SizedBox(height: gap),
              Expanded(child: widget.controls),
            ],
          ),
        );
      },
    );
  }
}
