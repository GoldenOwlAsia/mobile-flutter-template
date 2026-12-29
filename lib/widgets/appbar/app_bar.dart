import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';

/// [AppBar] whose colour reaches the window edges instead of stopping at a
/// notch, a status strip or a hinge. Use it for bars with a solid colour.
class XAppBar extends AppBar {
  XAppBar({super.key, super.title, super.leading})
    : super(flexibleSpace: const _Bleed());
}

class _Bleed extends StatelessWidget {
  const _Bleed();

  @override
  Widget build(BuildContext context) {
    return SizedBox.expand(
      child: SideBleed(
        child: ColoredBox(
          color:
              AppBarTheme.of(context).backgroundColor ??
              Theme.of(context).colorScheme.surface,
        ),
      ),
    );
  }
}
