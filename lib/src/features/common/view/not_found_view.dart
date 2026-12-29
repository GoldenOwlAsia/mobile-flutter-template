import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';

class NotFoundView extends StatelessWidget {
  const NotFoundView({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        elevation: 0,
        backgroundColor: Colors.transparent,
        foregroundColor: theme.colorScheme.onSurfaceVariant,
      ),
      body: ResponsiveContentBody(
        builder: (_, _) =>
            Text('Page not found', style: theme.textTheme.titleLarge),
      ),
    );
  }
}
