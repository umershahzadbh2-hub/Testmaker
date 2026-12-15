import 'package:flutter/material.dart';

import '../format.dart';
import '../l10n.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'delete_account.dart';
import 'password_screen.dart';
import 'privacy_screen.dart';
import 'referral_screen.dart';
import 'downloads_screen.dart';
import 'help_screen.dart';
import 'school_edit.dart';
import 'school_logo.dart';
import 'settings_screen.dart';
import 'teachers_screen.dart';

/// Account tab: profile, school (logo), password, notifications, teachers (admin), privacy, delete, logout.
class AccountTab extends StatelessWidget {
  const AccountTab({super.key});

  void _go(BuildContext context, Widget page) =>
      Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => page));

  Future<void> _confirmLogout(BuildContext context) async {
    final state = AppScope.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tr('Logout')),
        content: Text(tr('Do you want to log out?')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('No'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(tr('Yes, log out'))),
        ],
      ),
    );
    if (ok == true) await state.logout();
  }

  Future<void> _editName(BuildContext context) async {
    final s = AppScope.of(context);
    final ctrl = TextEditingController(text: s.me?['name'] == s.username ? '' : s.name);
    final messenger = ScaffoldMessenger.of(context);
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Your name'),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          maxLength: 150,
          textCapitalization: TextCapitalization.words,
          decoration: const InputDecoration(labelText: 'Name'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, ctrl.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    ctrl.dispose();
    if (name == null) return;
    try {
      final r = await s.api.post('profile/', body: {'first_name': name});
      await s.applyMe(Map<String, dynamic>.from(r['me'] as Map));
      messenger.showSnackBar(const SnackBar(content: Text('Name saved.')));
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errText(e))));
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = AppScope.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (s.mustChangePassword) ...[
          AppCard(
            onTap: () => _go(context, const PasswordScreen()),
            child: Row(
              children: [
                const Icon(Icons.lock_reset_rounded, color: AppColors.orange),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(tr('Your school admin gave you a temporary password. Please change it now.'),
                      style: const TextStyle(height: 1.35)),
                ),
                const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
        AppCard(
          child: Row(
            children: [
              CircleAvatar(
                radius: 28,
                backgroundColor: AppColors.navy,
                child: Text(
                  (s.name.isEmpty ? '?' : String.fromCharCode(s.name.runes.first)).toUpperCase(),
                  style: const TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w700),
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(s.name, style: Theme.of(context).textTheme.titleMedium),
                    Text('@${s.username}', style: const TextStyle(color: AppColors.muted)),
                    const SizedBox(height: 6),
                    Chip(
                      label: Text(tr(s.roleLabel)),
                      visualDensity: VisualDensity.compact,
                      backgroundColor: const Color(0xFFFFE3C7),
                      side: BorderSide.none,
                    ),
                  ],
                ),
              ),
              IconButton(
                tooltip: tr('Edit name'),
                icon: const Icon(Icons.edit_outlined),
                onPressed: () => _editName(context),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        AppCard(
          onTap: s.isAdmin ? () => _go(context, const SchoolEditScreen()) : null,
          child: Row(
            children: [
              SchoolLogo(state: s, size: 48),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(tr('School'), style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                    Text(s.schoolName, style: Theme.of(context).textTheme.titleSmall),
                    if (((s.school['address'] as String?) ?? '').isNotEmpty)
                      Text(s.school['address'] as String, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                  ],
                ),
              ),
              if (s.isAdmin) const Icon(Icons.edit_outlined, color: AppColors.muted),
            ],
          ),
        ),
        if (s.isAdmin) ...[
          const SizedBox(height: 12),
          _Tile(icon: Icons.groups_rounded, label: tr('Teachers'), badge: 'Admin', onTap: () => _go(context, const TeachersScreen())),
          const SizedBox(height: 12),
          _Tile(icon: Icons.card_giftcard_rounded, label: 'Referral', badge: 'Admin', onTap: () => _go(context, const ReferralScreen())),
        ],
        const SizedBox(height: 12),
        _Tile(icon: Icons.lock_outline_rounded, label: tr('Change password'), onTap: () => _go(context, const PasswordScreen())),
        const SizedBox(height: 12),
        _Tile(icon: Icons.settings_rounded, label: tr('Settings', 'Settings'), onTap: () => _go(context, const SettingsScreen())),
        const SizedBox(height: 12),
        _Tile(icon: Icons.download_done_rounded, label: tr('Mere downloads', 'My downloads'), onTap: () => _go(context, const DownloadsScreen())),
        const SizedBox(height: 12),
        _Tile(icon: Icons.help_outline_rounded, label: tr('Madad aur FAQ', 'Help and FAQ'), onTap: () => _go(context, const HelpScreen())),
        const SizedBox(height: 12),
        _Tile(icon: Icons.privacy_tip_outlined, label: tr('Privacy policy'), onTap: () => _go(context, const PrivacyScreen())),
        const SizedBox(height: 12),
        _Tile(
          icon: Icons.delete_forever_outlined,
          label: tr('Delete account'),
          color: AppColors.danger,
          onTap: () => _go(context, const DeleteAccountScreen()),
        ),
        const SizedBox(height: 24),
        OutlinedButton.icon(
          onPressed: () => _confirmLogout(context),
          icon: const Icon(Icons.logout_rounded),
          label: Text(tr('Logout')),
          style: OutlinedButton.styleFrom(
            minimumSize: const Size.fromHeight(48),
            foregroundColor: AppColors.danger,
          ),
        ),
      ],
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.icon, required this.label, required this.onTap, this.badge, this.color});
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final String? badge;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      onTap: onTap,
      child: Row(
        children: [
          Icon(icon, color: color ?? AppColors.navy),
          const SizedBox(width: 12),
          Expanded(child: Text(label, style: TextStyle(color: color))),
          if (badge != null) Text(badge!, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
          const SizedBox(width: 4),
          const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
        ],
      ),
    );
  }
}
