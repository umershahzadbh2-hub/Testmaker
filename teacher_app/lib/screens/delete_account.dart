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
      setState(() => _error = 'Tasdeeq ke liye apna username "${s.username}" bilkul waisa likhein.');
      return;
    }
    if (_pass.text.isEmpty) {
      setState(() => _error = 'Apna password likhein.');
      return;
    }
    final sure = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Akhri tasdeeq'),
        content: const Text('Yeh kaam wapas nahi ho sakta. Kya aap waqai account delete karna chahte hain?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Nahi')),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(foregroundColor: AppColors.danger),
            child: const Text('Haan, delete karein'),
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
      appBar: AppBar(title: const Text('Account delete')),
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
                    Text('Dhyan se parhein', style: TextStyle(fontWeight: FontWeight.w700)),
                  ]),
                  const SizedBox(height: 10),
                  Text(
                    admin
                        ? 'Agar aap school ke akele admin hain to POORA school hamesha ke liye mit jayega: sab teachers, kitabein (PDF), '
                            'sawal, papers aur logo. Agar school mein doosra admin bhi hai to sirf aap ka account saaf hoga.'
                        : 'Aap ka username, naam, password aur notification token saaf ho jayega aur login hamesha ke liye band. '
                            'School ki kitabein, sawal aur papers school ke paas rehte hain.',
                    style: const TextStyle(height: 1.45),
                  ),
                  const SizedBox(height: 8),
                  const Text('Chal raha sawal-banane ka kaam ho to pehle usay khatam ya cancel karein.',
                      style: TextStyle(color: AppColors.muted, fontSize: 13)),
                ],
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _confirm,
              enabled: !_busy,
              autocorrect: false,
              decoration: InputDecoration(labelText: 'Tasdeeq: apna username likhein (${s.username})', prefixIcon: const Icon(Icons.person_outline)),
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
              label: const Text('Account delete karein'),
              style: FilledButton.styleFrom(backgroundColor: AppColors.danger, minimumSize: const Size.fromHeight(48)),
            ),
          ],
        ),
      ),
    );
  }
}
