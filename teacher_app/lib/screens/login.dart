import 'dart:async';

import 'package:flutter/material.dart';

import '../l10n.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../services/server_config.dart';
import '../theme.dart';
import '../widgets.dart';
import 'register.dart';
import 'server_dialog.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _user = TextEditingController();
  final _pass = TextEditingController();
  bool _busy = false;
  bool _hide = true;
  String? _error;

  @override
  void dispose() {
    _user.dispose();
    _pass.dispose();
    super.dispose();
  }

  /// Server ka link badlo (school icon ko lamba dabane se, ya link na ho to neeche ke button se).
  Future<void> _openServer() async {
    final state = AppScope.of(context);
    final changed = await showServerDialog(context);
    if (!changed || !mounted) return;
    setState(() => _error = null);
    unawaited(state.refreshInfo());
  }

  Future<void> _submit() async {
    final state = AppScope.of(context);
    if (_user.text.trim().isEmpty || _pass.text.isEmpty) {
      setState(() => _error = 'Username aur password likhein.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await state.login(_user.text, _pass.text);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final notice = AppScope.of(context).notice;
    return Scaffold(
      body: SafeArea(
        child: CenteredForm(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              GestureDetector(
                onLongPress: _busy ? null : _openServer,
                child: const Icon(Icons.school_rounded, size: 64, color: AppColors.navy),
              ),
              const SizedBox(height: 12),
              const Text('Teacher App',
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 26, fontWeight: FontWeight.w700, color: AppColors.navy)),
              const SizedBox(height: 4),
              Text(tr('Apne school account se login karein'),
                  textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted)),
              const SizedBox(height: 28),
              if (notice != null) _Banner(text: notice, color: AppColors.orange),
              TextField(
                controller: _user,
                enabled: !_busy,
                autocorrect: false,
                textInputAction: TextInputAction.next,
                autofillHints: const [AutofillHints.username],
                decoration: const InputDecoration(labelText: 'Username', prefixIcon: Icon(Icons.person_outline)),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _pass,
                enabled: !_busy,
                obscureText: _hide,
                onSubmitted: (_) => _submit(),
                autofillHints: const [AutofillHints.password],
                decoration: InputDecoration(
                  labelText: 'Password',
                  prefixIcon: const Icon(Icons.lock_outline),
                  suffixIcon: IconButton(
                    icon: Icon(_hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                    onPressed: () => setState(() => _hide = !_hide),
                  ),
                ),
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                _Banner(text: _error!, color: AppColors.danger),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: _busy
                    ? const SizedBox(
                        width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : Text(tr('Login')),
              ),
              const SizedBox(height: 8),
              TextButton(
                onPressed: _busy
                    ? null
                    : () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const RegisterScreen())),
                child: Text(tr('Naya school account banayein')),
              ),
              TextButton(
                onPressed: _busy ? null : () => AppScope.of(context).setLang(Lang.isEn ? 'ur' : 'en'),
                child: Text(Lang.isEn ? 'Roman Urdu' : 'English'),
              ),
              if (!ServerConfig.isConfigured)
                TextButton(
                  onPressed: _busy ? null : _openServer,
                  child: Text(tr('Server ka link set karein', 'Set server link')),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner({required this.text, required this.color});
  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 4),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: color),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline, size: 20, color: color),
          const SizedBox(width: 10),
          Expanded(child: Text(text, style: const TextStyle(color: AppColors.text))),
        ],
      ),
    );
  }
}
