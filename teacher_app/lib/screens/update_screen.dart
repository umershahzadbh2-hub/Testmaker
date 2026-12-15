import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../app_version.dart';
import '../l10n.dart';
import '../services/app_state.dart';
import '../theme.dart';

/// Purani app (server ke kam az kam build se kam) ko "update karein" screen: aage nahi jane deti.
class UpdateScreen extends StatefulWidget {
  const UpdateScreen({super.key});

  @override
  State<UpdateScreen> createState() => _UpdateScreenState();
}

class _UpdateScreenState extends State<UpdateScreen> {
  bool _checking = false;

  Future<void> _open(String url) async {
    var ok = false;
    try {
      final uri = Uri.tryParse(url);
      if (uri != null) ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {}
    if (!ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(tr('Could not open the link. Ask your school admin for the new version.',
              'Could not open the link. Ask your school admin for the new version.'))));
    }
  }

  Future<void> _recheck() async {
    setState(() => _checking = true);
    await AppScope.of(context).refreshInfo();
    if (mounted) setState(() => _checking = false);
  }

  @override
  Widget build(BuildContext context) {
    final info = AppScope.of(context).info;
    final msg = info.updateMessage.isNotEmpty
        ? info.updateMessage
        : tr('A new version of this app is available. The old version will no longer work.',
            'A new version of this app is available. This old version can no longer be used.');
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(28),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.system_update_rounded, size: 72, color: AppColors.orange),
                  const SizedBox(height: 16),
                  Text(tr('App update karein', 'Please update the app'),
                      textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleLarge),
                  const SizedBox(height: 10),
                  Text(msg, textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted, height: 1.4)),
                  const SizedBox(height: 8),
                  Text('${tr('Aap ka version', 'Your version')}: $kAppVersion (build $kAppBuild)',
                      style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                  const SizedBox(height: 24),
                  if (info.updateUrl.isNotEmpty)
                    FilledButton.icon(
                      onPressed: () => _open(info.updateUrl),
                      icon: const Icon(Icons.download_rounded),
                      label: Text(tr('Update karein', 'Update')),
                      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                    ),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _checking ? null : _recheck,
                    icon: _checking
                        ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.refresh_rounded),
                    label: Text(tr('Dobara check karein', 'Check again')),
                    style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
