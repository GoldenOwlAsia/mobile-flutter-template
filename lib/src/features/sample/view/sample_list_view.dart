import 'package:material_ui/material_ui.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/generated/assets/assets.gen.dart';
import 'package:myapp/src/router/coordinator.dart';
import 'package:myapp/widgets/appbar/app_bar.dart';

class SampleItemListView extends StatelessWidget {
  const SampleItemListView({super.key});

  @override
  Widget build(BuildContext context) {
    final double gutter = FoldableBreakpoints.centeredInsetOf(
      context.windowWidth,
      cap: FoldableBreakpoints.maxListWidth,
      minInset: 0,
    );
    return Scaffold(
      appBar: XAppBar(title: const Text('Sample Items')),
      body: ListView.builder(
        padding: EdgeInsets.fromLTRB(
          gutter,
          0,
          gutter,
          context.safePadding.bottom,
        ),
        restorationId: 'sampleItemListView',
        itemBuilder: (BuildContext context, int index) {
          return ListTile(
            title: Text('SampleItem $index'),
            leading: CircleAvatar(
              foregroundImage: AssetImage(Assets.images.images.logo.path),
            ),
            onTap: () => AppCoordinator.showSampleDetails(id: '$index'),
          );
        },
      ),
    );
  }
}
