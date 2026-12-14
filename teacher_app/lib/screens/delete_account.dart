import 'package:flutter/material.dart';

import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// Account delete: password + apna username likh kar tasdeeq. Server batata hai kya mita (account ya poora school).
class DeleteAccountScreen extends StatefulWidget {
  const DeleteAccountScreen({super.key});

  @override
  State<DeleteAccountScreen> createState() => _DeleteAccountScreenState();
}

class _DeleteAccountScreenState extends State<DeleteAccountScreen> {
  final _pass = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _pass.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _delete() async {
    final s = AppScope.of(context);
    final nav = Navigator.of(context);
    if (_confirm.text.trim() != s.username) {
      setState(() => _error = 'To confirm, type your username "${s.username}" exactly.');
      return;
    }
    if (_pass.text.isEmpty) {
      setState(() => _error = 'Enter your password.');
      return;
    }
    final sure = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Final confirmation'),
        content: const Text('This cannot be undone. Do you really want to delete your account?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(foregroundColor: AppColors.danger),
            child: const Text('Yes, delete'),
          ),
        ],
      ),
    );
    if (sure != true) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await s.deleteAccount(_pass.text);
      nav.popUntil((r) => r.isFirst); // login screen nazar aaye
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = AppScope.of(context);
    final admin = s.isAdmin;
    return Scaffold(
      appBar: AppBar(title: const Text('Delete account')),
      body: CenteredForm(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AppCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Row(children: [
                    Icon(Icons.warning_amber_rounded, color: AppColors.danger),
                    SizedBox(width: 8),
                    Text('Please read carefully', style: TextStyle(fontWeight: FontWeight.w700)),
                  ]),
                  const SizedBox(height: 10),
                  Text(
                    admin
                        ? 'If you are the only admin of the school, the WHOLE school will be deleted forever: all teachers, books (PDFs), '
                            'questions, papers and logo. If the school has another admin, only your account is removed.'
                        : 'Your username, name, password and notification token will be erased and login will be disabled permanently. '
                            'The school books, questions and papers stay with the school.',
                    style: const TextStyle(height: 1.45),
                  ),
                  const SizedBox(height: 8),
                  const Text('If a question-generating job is running, finish or cancel it first.',
                      style: TextStyle(color: AppColors.muted, fontSize: 13)),
                ],
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _confirm,
              enabled: !_busy,
              autocorrect: false,
              decoration: InputDecoration(labelText: 'Confirm: type your username (${s.username})', prefixIcon: const Icon(Icons.person_outline)),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: _pass,
              enabled: !_busy,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Password', prefixIcon: Icon(Icons.lock_outline)),
            ),
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(_error!, style: const TextStyle(color: AppColors.danger)),
            ],
            const SizedBox(height: 20),
            FilledButton.icon(
              onPressed: _busy ? null : _delete,
              icon: _busy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                  : const Icon(Icons.delete_forever_rounded),
              label: const Text('Delete account'),
              style: FilledButton.styleFrom(backgroundColor: AppColors.danger, minimumSize: const Size.fromHeight(48)),
            ),
          ],
        ),
      ),
    );
  }
}
