import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../l10n.dart';
import '../services/app_state.dart';
import '../services/push.dart';
import '../theme.dart';
import '../widgets.dart';
import 'account_tab.dart';
import 'bank_tab.dart';
import 'books_tab.dart';
import 'home.dart';
import 'notify_settings.dart';
import 'papers_tab.dart';

/// 5 tabs: Home, Books, Sawal, Papers, Account.
class Shell extends StatefulWidget {
  const Shell({super.key});

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _index = 0;

  List<String> get _titles => [tr('Home'), tr('Books'), tr('Questions'), tr('Papers'), tr('Account')];

  @override
  void initState() {
    super.initState();
    // Pehli dafa notification ki ijazat aur notification se aayi hui screen kholna
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        PushService.instance.onShellReady(context);
        AppScope.of(context).refreshInfo(); // kam az kam version ka dobara check
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final mustChange = AppScope.of(context).mustChangePassword; // aarzi password: Account par nishan
    final tabs = <Widget>[
      HomeTab(onGoTab: (i) => setState(() => _index = i)),
      const BooksTab(),
      const BankTab(),
      const PapersTab(),
      const AccountTab(),
    ];
    return Scaffold(
      appBar: AppBar(title: Text(_titles[_index])),
      body: IndexedStack(index: _index, children: tabs),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) {
          if (i != _index) HapticFeedback.selectionClick();
          setState(() => _index = i);
        },
        destinations: [
          NavigationDestination(icon: const Icon(Icons.dashboard_outlined), selectedIcon: const Icon(Icons.dashboard_rounded), label: tr('Home')),
          NavigationDestination(icon: const Icon(Icons.menu_book_outlined), selectedIcon: const Icon(Icons.menu_book_rounded), label: tr('Books')),
          NavigationDestination(icon: const Icon(Icons.quiz_outlined), selectedIcon: const Icon(Icons.quiz_rounded), label: tr('Questions')),
          NavigationDestination(icon: const Icon(Icons.description_outlined), selectedIcon: const Icon(Icons.description_rounded), label: tr('Papers')),
          NavigationDestination(
            icon: Badge(isLabelVisible: mustChange, child: const Icon(Icons.person_outline)),
            selectedIcon: Badge(isLabelVisible: mustChange, child: const Icon(Icons.person_rounded)),
            label: tr('Account'),
          ),
        ],
      ),
    );
  }
}

class Feature {
  const Feature(this.label, {this.adminOnly = false});
  final String label;
  final bool adminOnly;
}

/// Abhi nahi bani tabs ka placeholder (aglay phases mein asli screens aayengi).
class ComingSoon extends StatelessWidget {
  const ComingSoon({super.key, required this.icon, required this.title, required this.features});
  final IconData icon;
  final String title;
  final List<Feature> features;

  @override
  Widget build(BuildContext context) {
    return EmptyState(
      icon: icon,
      title: '$title: coming soon',
      message: 'This part will be built in a later phase.',
      action: Wrap(
        alignment: WrapAlignment.center,
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final f in features)
            Chip(
              label: Text(f.adminOnly ? '${f.label} (admin)' : f.label),
              backgroundColor: Colors.white,
              side: const BorderSide(color: AppColors.line),
            ),
        ],
      ),
    );
  }
}
