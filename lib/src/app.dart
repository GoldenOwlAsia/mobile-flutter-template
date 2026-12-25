import 'package:bot_toast/bot_toast.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:myapp/core/foldable/foldable_core.dart';
import 'package:myapp/src/config/localization/localization_utils.dart';
import 'package:myapp/src/features/account/logic/account_bloc.dart';
import 'package:myapp/src/features/settings/logic/setting_bloc.dart';
import 'package:myapp/src/router/router.dart';
import 'package:myapp/src/theme/screen.dart';
import 'package:myapp/src/theme/themes.dart';

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MultiBlocProvider(
      providers: [
        BlocProvider(create: (_) => GetIt.I<SettingBloc>()),
        BlocProvider(create: (_) => GetIt.I<AccountBloc>()),
      ],
      child: BlocBuilder<SettingBloc, SettingState>(
        builder: (context, state) {
          return MaterialApp.router(
            localizationsDelegates: S.localizationsDelegates,
            supportedLocales: S.supportedLocales,
            onGenerateTitle: (context) => S.of(context).common_appTitle,
            builder: (BuildContext context, Widget? child) {
              AppScreens.init(context);
              return FoldableRoot(child: BotToastInit()(context, child));
            },
            theme: AppTheme.light(),
            darkTheme: AppTheme.dark(),
            themeMode: state.themeMode,
            routerConfig: GetIt.I<AppRouter>().router,
          );
        },
      ),
    );
  }
}
