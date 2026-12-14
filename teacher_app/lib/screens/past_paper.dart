import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// Purane paper (PDF ya photo) se sawal nikalna: AI sawal parhta hai, sawal bank mein "review baqi" jate hain,
/// aur (school admin) paper ke pattern se tayyar settings (preset) ban sakti hai.
class PastPaperScreen extends StatefulWidget {
  const PastPaperScreen({super.key});

  @override
  State<PastPaperScreen> createState() => _PastPaperScreenState();
}

class _PastPaperScreenState extends State<PastPaperScreen> {
  static const _maxBytes = 8 * 1024 * 1024;
  late AppState _s;
  bool _started = false;
  List<Subject> _subjects = [];
  bool _loadingSubjects = true;
  int? _sid;
  PlatformFile? _file;
  bool _makePreset = false;
  bool _busy = false;
  double _progress = 0;
  String? _error;
  Map<String, dynamic>? _result;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_loadSubjects);
    }
  }

  Future<void> _loadSubjects() async {
    try {
      final r = await _s.getCached('subjects', 'subjects/');
      if (!mounted) return;
      setState(() {
        _subjects = (r.data['subjects'] as List).map((e) => Subject.fromJson(Map<String, dynamic>.from(e as Map))).toList();
        if (_subjects.length == 1) _sid = _subjects.first.id;
        _loadingSubjects = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _loadingSubjects = false;
          _error = errText(e);
        });
      }
    }
  }

  Future<void> _pick() async {
    try {
      final res = await FilePicker.platform
          .pickFiles(type: FileType.custom, allowedExtensions: ['pdf', 'jpg', 'jpeg', 'png', 'webp'], withData: false);
      if (res == null || res.files.isEmpty) return;
      final f = res.files.single;
      if (f.path == null) {
        setState(() => _error = 'This file could not be opened from your phone. Choose it from another location.');
        return;
      }
      if (f.size > _maxBytes) {
        setState(() {
          _file = null;
          _error = 'This file is ${fmtBytes(f.size)}. Choose a file up to ${_maxBytes ~/ (1024 * 1024)} MB.';
        });
        return;
      }
      setState(() {
        _file = f;
        _error = null;
        _result = null;
      });
    } catch (_) {
      setState(() => _error = 'There was a problem choosing the file. Please try again.');
    }
  }

  String _mime(String name) {
    final n = name.toLowerCase();
    if (n.endsWith('.png')) return 'image/png';
    if (n.endsWith('.webp')) return 'image/webp';
    if (n.endsWith('.jpg') || n.endsWith('.jpeg')) return 'image/jpeg';
    return 'application/pdf';
  }

  Future<void> _run() async {
    final f = _file;
    if (_sid == null) {
      setState(() => _error = 'Choose a subject first.');
      return;
    }
    if (f == null || f.path == null) {
      setState(() => _error = 'Choose the past paper file first.');
      return;
    }
    setState(() {
      _busy = true;
      _progress = 0;
      _error = null;
      _result = null;
    });
    try {
      final r = await _s.api.upload(
        'past-paper/',
        fields: {
          'subject': '$_sid',
          'dry_run': '0',
          'skip_duplicates': '1',
          if (_s.isAdmin && _makePreset) 'make_preset': '1',
        },
        fileField: 'file',
        filePath: f.path!,
        fileName: f.name,
        contentType: _mime(f.name),
        onProgress: (sent, total) {
          if (mounted) setState(() => _progress = total == 0 ? 0 : sent / total);
        },
      );
      if (!mounted) return;
      setState(() => _result = r);
      _s.libraryChanged(); // sawalon ka bank dobara load ho
    } catch (e) {
      if (mounted) setState(() => _error = errText(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _row(String label, String value) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          children: [
            Expanded(child: Text(label, style: const TextStyle(color: AppColors.muted))),
            Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
          ],
        ),
      );

  Widget _resultCard(Map<String, dynamic> r) {
    final pattern = Map<String, dynamic>.from((r['pattern'] as Map?) ?? {});
    final sections = ((pattern['sections'] as List?) ?? []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    final presetName = (r['preset_name'] as String?) ?? '';
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(children: [
            Icon(Icons.check_circle, color: AppColors.ok),
            SizedBox(width: 8),
            Text('Paper read', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          ]),
          const SizedBox(height: 8),
          _row('Questions found', '${asInt(r['total'])}'),
          _row('Added to your bank', '${asInt(r['imported'])}'),
          if (asInt(r['duplicates']) > 0) _row('Already in your bank (skipped)', '${asInt(r['duplicates'])}'),
          if (sections.isNotEmpty) ...[
            const Divider(height: 24),
            const Text('Paper pattern', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 4),
            for (final s in sections)
              _row(
                '${(s['name'] as String?)?.isNotEmpty == true ? s['name'] : s['type']} (${s['type']})',
                asInt(s['attempt']) > 0
                    ? 'attempt ${s['attempt']} of ${s['count']}'
                    : '${s['count']} questions',
              ),
          ],
          if (presetName.isNotEmpty) ...[
            const Divider(height: 24),
            Text('Preset "$presetName" saved. Use it from Quick settings when you make a paper.',
                style: const TextStyle(color: AppColors.ok)),
          ],
          const SizedBox(height: 12),
          const Text(
            'The new questions are waiting for your review (not approved yet). Check them in the Questions tab and approve the good ones.',
            style: TextStyle(color: AppColors.muted),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final f = _file;
    return Scaffold(
      appBar: AppBar(title: const Text('Questions from a past paper')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Text(
              'Upload an old paper (PDF or photo). The app reads the questions, saves them in your bank for review, '
              'and learns the paper pattern.',
              style: TextStyle(color: AppColors.muted),
            ),
            const SizedBox(height: 16),
            if (_loadingSubjects)
              const LinearProgressIndicator()
            else
              DropdownButtonFormField<int>(
                value: _sid,
                decoration: const InputDecoration(labelText: 'Subject'),
                items: [for (final s in _subjects) DropdownMenuItem(value: s.id, child: Text(s.name))],
                onChanged: _busy ? null : (v) => setState(() => _sid = v),
              ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _busy ? null : _pick,
              icon: const Icon(Icons.attach_file),
              label: Text(f == null ? 'Choose PDF or photo' : '${f.name} (${fmtBytes(f.size)})', overflow: TextOverflow.ellipsis),
              style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            ),
            if (_s.isAdmin)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: _makePreset,
                onChanged: _busy ? null : (v) => setState(() => _makePreset = v ?? false),
                title: const Text('Also save the paper pattern as a preset'),
                controlAffinity: ListTileControlAffinity.leading,
              ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _busy ? null : _run,
              icon: const Icon(Icons.auto_awesome),
              label: const Text('Read paper'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            ),
            if (_busy) ...[
              const SizedBox(height: 12),
              LinearProgressIndicator(value: _progress > 0 && _progress < 1 ? _progress : null),
              const SizedBox(height: 6),
              Text(_progress < 1 ? 'Uploading...' : 'Reading the paper. This can take a minute.',
                  style: const TextStyle(color: AppColors.muted)),
            ],
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(_error!, style: const TextStyle(color: AppColors.danger)),
            ],
            if (_result != null) ...[
              const SizedBox(height: 16),
              _resultCard(_result!),
            ],
          ],
        ),
      ),
    );
  }
}
