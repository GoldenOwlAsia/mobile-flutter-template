import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/widgets/appbar/app_bar.dart';

class SampleItemDetailsView extends StatelessWidget {
  const SampleItemDetailsView({required this.id, super.key});
  final String id;
  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: XAppBar(title: const Text('Item Details')),
      body: ResponsiveContentBody(
        builder: (_, _) => const Text('More Information Here'),
      ),
    );
  }
}
