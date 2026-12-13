import 'package:flutter/material.dart';

import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// School admin signup (naya school + uska admin). Teachers ko admin khud banata hai (T13).
class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _school = TextEditingController();
  final _user = TextEditingController();
  final _pass = TextEditingController();
  final _pass2 = TextEditingController();
  bool _busy = false;
  bool _hide = true;
  String? _error;

  @override
  void dispose() {
    _school.dispose();
    _user.dispose();
    _pass.dispose();
    _pass2.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final state = AppScope.of(context);
    final nav = Navigator.of(context);
    if (_user.text.trim().isEmpty || _pass.text.isEmpty) {
      setState(() => _error = 'Username aur password likhein.');
      return;
    }
    if (_pass.text != _pass2.text) {
      setState(() => _error = 'Dono password ek jaise nahi hain.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await state.register(_user.text, _pass.text, _pass2.text, _school.text);
      nav.popUntil((r) => r.isFirst); // login ho gaya: shell khud khul jata hai
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Naya account')),
      body: SafeArea(
        child: CenteredForm(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('School admin ka account banayein. Teachers ko baad mein aap khud add karenge.',
                  style: TextStyle(color: AppColors.muted)),
              const SizedBox(height: 20),
              TextField(
                controller: _school,
                enabled: !_busy,
                textInputAction: TextInputAction.next,
                decoration: const InputDecoration(labelText: 'School ka naam', prefixIcon: Icon(Icons.apartment_outlined)),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _user,
                enabled: !_busy,
                autocorrect: false,
                textInputAction: TextInputAction.next,
                decoration: const InputDecoration(labelText: 'Username', prefixIcon: Icon(Icons.person_outline)),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _pass,
                enabled: !_busy,
                obscureText: _hide,
                textInputAction: TextInputAction.next,
                decoration: InputDecoration(
                  labelText: 'Password (kam az kam 8 huroof)',
                  prefixIcon: const Icon(Icons.lock_outline),
                  suffixIcon: IconButton(
                    icon: Icon(_hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                    onPressed: () => setState(() => _hide = !_hide),
                  ),
                ),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _pass2,
                enabled: !_busy,
                obscureText: _hide,
                onSubmitted: (_) => _submit(),
                decoration: const InputDecoration(labelText: 'Password dobara', prefixIcon: Icon(Icons.lock_outline)),
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(_error!, style: const TextStyle(color: AppColors.danger)),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: _busy
                    ? const SizedBox(
                        width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : const Text('Account banayein'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
