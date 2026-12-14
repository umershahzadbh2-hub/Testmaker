import 'package:flutter/material.dart';

import '../services/api.dart';
import '../services/app_state.dart';
import '../widgets.dart';

/// Password badalna. Kamyabi par is phone ko naya token milta hai; doosre phones dobara login karenge.
class PasswordScreen extends StatefulWidget {
  const PasswordScreen({super.key});

  @override
  State<PasswordScreen> createState() => _PasswordScreenState();
}

class _PasswordScreenState extends State<PasswordScreen> {
  final _old = TextEditingController();
  final _new = TextEditingController();
  final _new2 = TextEditingController();
  bool _hide = true;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _old.dispose();
    _new.dispose();
    _new2.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final s = AppScope.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    String? problem;
    if (_old.text.isEmpty) {
      problem = 'Enter your current password.';
    } else if (_new.text.length < 8) {
      problem = 'The new password must be at least 8 characters.';
    } else if (_new.text != _new2.text) {
      problem = 'Enter the same new password in both fields.';
    }
    if (problem != null) {
      setState(() => _error = problem);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await s.changePassword(_old.text, _new.text, _new2.text);
      messenger.showSnackBar(const SnackBar(content: Text('Password changed. You will need to log in again on other phones.')));
      nav.pop();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  InputDecoration _dec(String label) => InputDecoration(
        labelText: label,
        prefixIcon: const Icon(Icons.lock_outline),
        suffixIcon: IconButton(
          icon: Icon(_hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
          onPressed: () => setState(() => _hide = !_hide),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Change password')),
      body: CenteredForm(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(controller: _old, enabled: !_busy, obscureText: _hide, decoration: _dec('Current password')),
            const SizedBox(height: 14),
            TextField(controller: _new, enabled: !_busy, obscureText: _hide, decoration: _dec('New password')),
            const SizedBox(height: 14),
            TextField(
              controller: _new2,
              enabled: !_busy,
              obscureText: _hide,
              onSubmitted: (_) => _save(),
              decoration: _dec('Repeat new password'),
            ),
            const SizedBox(height: 8),
            const Text('At least 8 characters; numbers-only or common passwords (like 12345678) are not accepted.',
                style: TextStyle(fontSize: 12, color: Color(0xFF6B7690))),
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(_error!, style: const TextStyle(color: Color(0xFFD64545))),
            ],
            const SizedBox(height: 20),
            FilledButton(
              onPressed: _busy ? null : _save,
              child: _busy
                  ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                  : const Text('Change password'),
            ),
          ],
        ),
      ),
    );
  }
}
