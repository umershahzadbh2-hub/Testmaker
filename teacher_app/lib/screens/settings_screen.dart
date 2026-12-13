import 'package:flutter/material.dart';

import '../app_version.dart';
import '../format.dart';
import '../l10n.dart';
import '../services/app_state.dart';
import '../services/downloads.dart';
import '../theme.dart';
import '../widgets.dart';
import 'downloads_screen.dart';
import 'help_screen.dart';
import 'notify_settings.dart';

/// Account > Settings: zaban, notifications, downloads, cache, madad aur app version.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  int? _cacheBytes;
  int? _dlBytes;

  @override
  void initState() {
    super.initState();
    _sizes();
  }

  Future<void> _sizes() async {
    final s = AppScope.of(context);
    final c = await s.cacheBytes();
    final d = await Downloads.totalBytes();
    if (mounted) {
      setState(() {
        _cacheBytes = c;
        _dlBytes = d;
      });
    }
  }

  void _go(Widget page) => Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => page)).then((_) => _sizes());

  Future<void> _setLang(String code) async {
    final s = AppScope.of(context);
    final nav = Navigator.of(context);
    await s.setLang(code);
    nav.popUntil((r) => r.isFirst); // Shell naye sire se banti hai, sab screens naye text mein
  }

  Future<void> _clearCache() async {
    final s = AppScope.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tr('Cache saaf karein?', 'Clear cache?')),
        content: Text(tr('Net band par dikhne wali purani lists hat jayengi. Login, downloads aur sawal/papers server par waise hi rehte hain.',
            'Saved offline lists will be removed. Your login, downloads, questions and papers are not affected.')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('Nahi', 'No'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(tr('Haan, saaf karein', 'Yes, clear'))),
        ],
      ),
    );
    if (ok != true) return;
    await s.clearCache();
    await _sizes();
    messenger.showSnackBar(SnackBar(content: Text(tr('Cache saaf ho gaya.', 'Cache cleared.'))));
  }

  Widget _tile(IconData icon, String label, {String? sub, VoidCallback? onTap, Color? color}) {
    return AppCard(
      onTap: onTap,
      child: Row(
        children: [
          Icon(icon, color: color ?? AppColors.navy),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label),
                if (sub != null) Text(sub, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
              ],
            ),
          ),
          if (onTap != null) const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final s = AppScope.of(context);
    final info = s.info;
    return Scaffold(
      appBar: AppBar(title: Text(tr('Settings', 'Settings'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(children: [
                  const Icon(Icons.language_rounded, color: AppColors.navy),
                  const SizedBox(width: 12),
                  Text(tr('Zaban', 'Language')),
                ]),
                const SizedBox(height: 12),
                SizedBox(
                  width: double.infinity,
                  child: SegmentedButton<String>(
                    showSelectedIcon: false,
                    segments: const [
                      ButtonSegment<String>(value: 'ur', label: Text('Roman Urdu')),
                      ButtonSegment<String>(value: 'en', label: Text('English')),
                    ],
                    selected: {s.lang},
                    onSelectionChanged: (v) => _setLang(v.first),
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  tr('Kitab/sawal ka Urdu text hamesha Nastaleeq mein rehta hai. Server ke kuch messages Roman Urdu mein hi aate hain.',
                      'Urdu text of books/questions always stays in Nastaleeq. Some server messages stay in Roman Urdu.'),
                  style: const TextStyle(color: AppColors.muted, fontSize: 12, height: 1.35),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          _tile(Icons.notifications_rounded, tr('Notifications aur battery help', 'Notifications and battery help'),
              onTap: () => _go(const NotifySettingsScreen())),
          const SizedBox(height: 12),
          _tile(Icons.download_done_rounded, tr('Mere downloads', 'My downloads'),
              sub: _dlBytes == null ? null : fmtBytes(_dlBytes!), onTap: () => _go(const DownloadsScreen())),
          const SizedBox(height: 12),
          _tile(Icons.cleaning_services_outlined, tr('Offline cache saaf karein', 'Clear offline cache'),
              sub: _cacheBytes == null ? null : fmtBytes(_cacheBytes!), onTap: _clearCache),
          const SizedBox(height: 12),
          _tile(Icons.help_outline_rounded, tr('Madad aur FAQ', 'Help and FAQ'), onTap: () => _go(const HelpScreen())),
          const SizedBox(height: 12),
          _tile(
            info.canUpdate ? Icons.system_update_rounded : Icons.info_outline_rounded,
            '${tr('App version', 'App version')}: $kAppVersion (build $kAppBuild)',
            sub: info.canUpdate ? tr('Naya version maujood hai.', 'A newer version is available.') : null,
            color: info.canUpdate ? AppColors.orange : null,
          ),
        ],
      ),
    );
  }
}
