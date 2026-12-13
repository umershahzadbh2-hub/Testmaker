import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../format.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'school_logo.dart';

const int _kMaxLogoBytes = 2 * 1024 * 1024;

/// School admin: school ka naam, pata, phone aur logo (PNG/JPG/WebP, 2 MB tak).
class SchoolEditScreen extends StatefulWidget {
  const SchoolEditScreen({super.key});

  @override
  State<SchoolEditScreen> createState() => _SchoolEditScreenState();
}

class _SchoolEditScreenState extends State<SchoolEditScreen> {
  late AppState _s;
  bool _started = false;
  final _name = TextEditingController();
  final _address = TextEditingController();
  final _phone = TextEditingController();
  PlatformFile? _logo; // naya chuna hua
  bool _clearLogo = false;
  bool _busy = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _name.text = _s.schoolName;
      _address.text = (_s.school['address'] as String?) ?? '';
      _phone.text = (_s.school['phone'] as String?) ?? '';
    }
  }

  @override
  void dispose() {
    _name.dispose();
    _address.dispose();
    _phone.dispose();
    super.dispose();
  }

  String? _mime(String name) {
    final n = name.toLowerCase();
    if (n.endsWith('.png')) return 'image/png';
    if (n.endsWith('.jpg') || n.endsWith('.jpeg')) return 'image/jpeg';
    if (n.endsWith('.webp')) return 'image/webp';
    return null;
  }

  Future<void> _pick() async {
    try {
      final res = await FilePicker.platform.pickFiles(type: FileType.image, withData: false);
      if (res == null || res.files.isEmpty) return;
      final f = res.files.single;
      if (f.path == null) {
        setState(() => _error = 'Yeh tasveer phone se nahi khul saki. Koi dusri jagah se chunein.');
        return;
      }
      if (_mime(f.name) == null) {
        setState(() => _error = 'Sirf PNG, JPG ya WebP logo chunein.');
        return;
      }
      if (f.size > _kMaxLogoBytes) {
        setState(() => _error = 'Logo ${fmtBytes(f.size)} ka hai. 2 MB se chhota logo chunein.');
        return;
      }
      setState(() {
        _logo = f;
        _clearLogo = false;
        _error = null;
      });
    } catch (_) {
      setState(() => _error = 'Tasveer chunne mein masla aaya. Dobara koshish karein.');
    }
  }

  Future<void> _save() async {
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _error = 'School ka naam likhna zaroori hai.');
      return;
    }
    final nav = Navigator.of(context);
    final messenger = ScaffoldMessenger.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final fields = {'name': name, 'address': _address.text.trim(), 'phone': _phone.text.trim()};
      final Map<String, dynamic> r;
      if (_logo != null) {
        r = await _s.api.upload('school/',
            fields: fields,
            fileField: 'logo',
            filePath: _logo!.path!,
            fileName: _logo!.name,
            contentType: _mime(_logo!.name) ?? 'image/png');
      } else {
        r = await _s.api.post('school/', body: {...fields, if (_clearLogo) 'clear_logo': true});
      }
      await _s.applyMe(Map<String, dynamic>.from(r['me'] as Map));
      messenger.showSnackBar(const SnackBar(content: Text('School ki maloomat save ho gayin.')));
      nav.pop();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _logoPreview() {
    if (_logo != null) {
      return ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: Image.file(File(_logo!.path!), width: 88, height: 88, fit: BoxFit.cover),
      );
    }
    if (_clearLogo) {
      return Container(
        width: 88,
        height: 88,
        decoration: BoxDecoration(color: const Color(0xFFE8EEF9), borderRadius: BorderRadius.circular(12)),
        child: const Icon(Icons.apartment_rounded, color: AppColors.navy, size: 40),
      );
    }
    return SchoolLogo(state: _s, size: 88);
  }

  @override
  Widget build(BuildContext context) {
    final hasLogo = _logo != null || (_s.logoUrl.isNotEmpty && !_clearLogo);
    return Scaffold(
      appBar: AppBar(title: const Text('School ki maloomat')),
      body: CenteredForm(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                _logoPreview(),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _pick,
                        icon: const Icon(Icons.image_outlined),
                        label: Text(hasLogo ? 'Logo badlein' : 'Logo chunein'),
                      ),
                      if (hasLogo)
                        TextButton(
                          onPressed: _busy
                              ? null
                              : () => setState(() {
                                    _logo = null;
                                    _clearLogo = true;
                                  }),
                          child: const Text('Logo hatayein'),
                        ),
                      const Text('PNG, JPG ya WebP, 2 MB tak. Paper ke upar chhapta hai.',
                          style: TextStyle(color: AppColors.muted, fontSize: 12)),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            TextField(
              controller: _name,
              enabled: !_busy,
              maxLength: 150,
              textCapitalization: TextCapitalization.words,
              decoration: const InputDecoration(labelText: 'School / Institute ka naam', prefixIcon: Icon(Icons.apartment_rounded)),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _address,
              enabled: !_busy,
              maxLength: 200,
              decoration: const InputDecoration(labelText: 'Pata', prefixIcon: Icon(Icons.place_outlined)),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _phone,
              enabled: !_busy,
              maxLength: 30,
              keyboardType: TextInputType.phone,
              decoration: const InputDecoration(labelText: 'Phone', prefixIcon: Icon(Icons.phone_outlined)),
            ),
            if (_error != null) ...[
              const SizedBox(height: 8),
              Text(_error!, style: const TextStyle(color: AppColors.danger)),
            ],
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : _save,
              child: _busy
                  ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                  : const Text('Save'),
            ),
          ],
        ),
      ),
    );
  }
}
