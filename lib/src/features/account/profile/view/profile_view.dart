import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:myapp/src/features/account/logic/account_bloc.dart';
import 'package:myapp/src/router/coordinator.dart';
import 'package:myapp/widgets/card/card.dart';
import 'package:myapp/widgets/card/card_section.dart';
import 'package:myapp/widgets/common/foldable_page_body.dart';

class ProfileView extends StatelessWidget {
  const ProfileView({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        elevation: 0,
        backgroundColor: Colors.transparent,
        foregroundColor: theme.colorScheme.onSurface,
      ),
      body: XFoldablePageBody(
        padding: const EdgeInsets.all(8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            XCardSection(
              children: [
                XCardSectionButton(title: 'User Profile', onTap: () {}),
                XCardSectionButton(title: 'Change password', onTap: () {}),
                XCardSectionButton(title: 'Address', onTap: () {}),
              ],
            ),
            const SizedBox(height: 46),
            InkWell(
              onTap: () async {
                final result = await context.read<AccountBloc>().onLogOut(
                  context,
                );
                if (result == true && context.mounted) {
                  AppCoordinator.pop();
                }
              },
              child: XCard(
                child: Text(
                  'Logout',
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
            ),
            const SizedBox(height: 16),
            InkWell(
              onTap: () async {
                final result = await context
                    .read<AccountBloc>()
                    .onRemoveAccount(context);
                if (result == true && context.mounted) {
                  AppCoordinator.pop();
                }
              },
              child: XCard(
                child: Text(
                  'Remove Account',
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
