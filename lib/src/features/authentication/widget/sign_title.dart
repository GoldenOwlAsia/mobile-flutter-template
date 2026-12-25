import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';

class SignTitle extends StatelessWidget {
  const SignTitle(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) {
    // Landscape phones and flip covers have no height to spare above the form.
    final double top = context.isCompactHeight
        ? context.safePadding.top + 16
        : 100;
    return Container(
      margin: EdgeInsets.fromLTRB(0, top, 32, 0),
      alignment: Alignment.topCenter,
      child: Text(
        text,
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.displaySmall,
      ),
    );
  }
}
