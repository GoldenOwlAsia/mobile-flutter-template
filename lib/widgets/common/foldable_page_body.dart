import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';

/// Top-aligned scrolling body for forms and settings: full width on phones,
/// a centred column capped at [maxWidth] on anything wider.
///
/// Hinges and side insets are already handled by the route's [FoldablePage].
class XFoldablePageBody extends StatelessWidget {
  const XFoldablePageBody({
    super.key,
    required this.child,
    this.maxWidth = FoldableBreakpoints.maxReadingWidth,
    this.padding = EdgeInsets.zero,
  });

  final Widget child;
  final double maxWidth;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      padding: EdgeInsets.only(bottom: MediaQuery.paddingOf(context).bottom),
      child: Align(
        alignment: Alignment.topCenter,
        child: SizedBox(
          width: maxWidth,
          child: Padding(padding: padding, child: child),
        ),
      ),
    );
  }
}
