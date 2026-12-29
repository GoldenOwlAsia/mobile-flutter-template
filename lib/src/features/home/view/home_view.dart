import 'package:material_ui/material_ui.dart';
import 'package:myapp/src/dialogs/toast_wrapper.dart';
import 'package:myapp/src/router/coordinator.dart';
import 'package:myapp/widgets/button/text_button.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/widgets/appbar/app_bar.dart';

class HomeView extends StatelessWidget {
  const HomeView({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: XAppBar(title: const Text('Welcome')),
      body: ResponsiveContentBody(
        builder: (_, _) => Column(
          mainAxisSize: MainAxisSize.min,
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            XTextButton(
              title: 'Show Toast',
              onPressed: () {
                XToast.show('Clicked');
              },
            ),
            const XTextButton(
              title: 'Show sample view',
              onPressed: AppCoordinator.showSampleScreen,
            ),
          ],
        ),
      ),
    );
  }
}
