import 'package:material_ui/material_ui.dart';
import 'package:myapp/src/router/route_name.dart';

enum XNavigationBarItems {
  home(
    label: 'Home',
    route: AppRouteNames.home,
    icon: Icons.home_outlined,
    selectedIcon: Icons.home,
  ),
  account(
    label: 'Account',
    route: AppRouteNames.account,
    icon: Icons.people_outline,
    selectedIcon: Icons.people,
  );

  const XNavigationBarItems({
    required this.label,
    required this.route,
    required this.icon,
    this.selectedIcon,
  });

  final String label;
  final AppRouteNames route;
  final IconData icon;
  final IconData? selectedIcon;

  static XNavigationBarItems fromLocation(String location) {
    for (final XNavigationBarItems item in XNavigationBarItems.values) {
      if (location == item.route.path ||
          location.startsWith('${item.route.path}/')) {
        return item;
      }
    }
    return XNavigationBarItems.home;
  }
}
