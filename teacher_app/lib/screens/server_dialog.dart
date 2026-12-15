import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../l10n.dart';
import '../services/server_config.dart';
import '../theme.dart';

/// Server ka link badalne ki chhoti screen. Login screen par school icon ko lamba dabane se khulti hai.
/// True lautati hai agar link badla gaya (taake login screen taaza ho jaye).
Future<bool> showServerDialog(BuildContext context) async {
  final changed = await showDialog<bool>(context: context, builder: (_) => const _ServerDialog());
  return changed == true;
}

class _ServerDialog extends StatefulWidget {
  const _ServerDialog();

  @override
  State<_ServerDialog> createState() => _ServerDialogState();
}

class _ServerDialogState extends State<_ServerDialog> {
  late final TextEditingController _ctl = TextEditingController(text: ServerConfig.base);
  String? _msg;
  Color _msgColor = AppColors.muted;
  bool _busy = false;

  @override
  void dispose() {
    _ctl.dispose();
    super.dispose();
  }

  void _say(String text, Color color) => setState(() {
        _msg = text;
        _msgColor = color;
      });

  String? _checked() {
    final n = ServerConfig.normalize(_ctl.text);
    if (n == null) {
      _say(tr('Link sahi nahi. Aisa likhein: https://test.aapka-domain.com', 'Invalid link. Write it like: https://test.your-domain.com'),
          AppColors.danger);
    }
    return n;
  }

  Future<void> _test() async {
    final n = _checked();
    if (n == null) return;
    setState(() {
      _busy = true;
      _msg = null;
    });
    try {
      final res = await http.get(Uri.parse('$n/api/teacher/app-info/')).timeout(const Duration(seconds: 12));
      final data = jsonDecode(utf8.decode(res.bodyBytes, allowMalformed: true));
      if (res.statusCode == 200 && data is Map && data['ok'] == true) {
        _say(tr('Server jawab de raha hai.', 'Server is responding.'), AppColors.ok);
      } else {
        _say(tr('The link opened, but it does not look like a Test Maker server (${res.statusCode}).',
            'Link opened, but it does not look like a Test Maker server (${res.statusCode}).'), AppColors.danger);
      }
    } on TimeoutException {
      _say(tr('Server ne jawab nahi diya. Shayad band hai.', 'The server did not answer. It may be off.'), AppColors.danger);
    } catch (_) {
      _say(tr('Server tak pahunch nahi paye. Link aur net check karein.', 'Could not reach the server. Check the link and your internet.'),
          AppColors.danger);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save() async {
    final n = _checked();
    if (n == null) return;
    await ServerConfig.save(n);
    if (mounted) Navigator.of(context).pop(true);
  }

  Future<void> _reset() async {
    await ServerConfig.reset();
    if (mounted) Navigator.of(context).pop(true);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(tr('Server ka link', 'Server link')),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              tr('Enter the new server link here. There is no need to build the APK again.',
                  'Enter the new server link here. No need to rebuild the APK.'),
              style: const TextStyle(color: AppColors.muted, fontSize: 13),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _ctl,
              enabled: !_busy,
              autocorrect: false,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(labelText: 'https://test.example.com'),
            ),
            if (_msg != null) ...[
              const SizedBox(height: 10),
              Text(_msg!, style: TextStyle(color: _msgColor, fontSize: 13)),
            ],
            if (_busy) const Padding(padding: EdgeInsets.only(top: 10), child: LinearProgressIndicator()),
          ],
        ),
      ),
      actions: [
        if (ServerConfig.hasOverride)
          TextButton(onPressed: _busy ? null : _reset, child: Text(tr('Default', 'Default'))),
        TextButton(onPressed: _busy ? null : _test, child: Text(tr('Test', 'Test'))),
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(false), child: Text(tr('Cancel', 'Cancel'))),
        FilledButton(onPressed: _busy ? null : _save, child: Text(tr('Save', 'Save'))),
      ],
    );
  }
}
