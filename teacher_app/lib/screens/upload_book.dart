import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// Server ki default had (MAX_UPLOAD_PDF_MB). Server isay dobara check karta hai.
const int kMaxPdfBytes = 50 * 1024 * 1024;

/// Kitab ki PDF upload (sirf school admin): subject, naam, PDF, progress, dobara koshish.
class UploadBookScreen extends StatefulWidget {
  const UploadBookScreen({super.key});

  @override
  State<UploadBookScreen> createState() => _UploadBookScreenState();
}

class _UploadBookScreenState extends State<UploadBookScreen> {
  late AppState _s;
  bool _started = false;
  final _title = TextEditingController();
  List<Subject> _subjects = [];
  bool _loadingSubjects = true;
  String? _subjectsError;
  int? _sid;
  PlatformFile? _file;
  bool _busy = false;
  double _progress = 0;
  String? _error;
  CancelToken? _cancel;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_loadSubjects);
    }
  }

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _loadSubjects() async {
    setState(() {
      _loadingSubjects = true;
      _subjectsError = null;
    });
    try {
      final r = await _s.getCached('subjects', 'subjects/');
      if (!mounted) return;
      setState(() {
        _subjects = (r.data['subjects'] as List).map((e) => Subject.fromJson(Map<String, dynamic>.from(e as Map))).toList();
        if (_subjects.length == 1) _sid = _subjects.first.id;
        _loadingSubjects = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _subjectsError = errText(e);
        _loadingSubjects = false;
      });
    }
  }

  Future<void> _pick() async {
    try {
      final res = await FilePicker.platform.pickFiles(type: FileType.custom, allowedExtensions: ['pdf'], withData: false);
      if (res == null || res.files.isEmpty) return;
      final f = res.files.single;
      if (f.path == null) {
        setState(() => _error = 'Yeh file phone se nahi khul saki. Koi dusri jagah se chunein.');
        return;
      }
      if (f.size > kMaxPdfBytes) {
        setState(() {
          _file = null;
          _error = 'Yeh PDF ${fmtBytes(f.size)} ki hai. Sirf ${kMaxPdfBytes ~/ (1024 * 1024)} MB tak ki PDF upload ho sakti hai.';
        });
        return;
      }
      setState(() {
        _file = f;
        _error = null;
        if (_title.text.trim().isEmpty) {
          _title.text = f.name.replaceAll(RegExp(r'\.pdf$', caseSensitive: false), '');
        }
      });
    } catch (_) {
      setState(() => _error = 'File chunne mein masla aaya. Dobara koshish karein.');
    }
  }

  Future<void> _upload() async {
    final f = _file;
    if (_sid == null) {
      setState(() => _error = 'Pehle subject chunein.');
      return;
    }
    if (_title.text.trim().isEmpty) {
      setState(() => _error = 'Kitab ka naam likhein.');
      return;
    }
    if (f == null || f.path == null) {
      setState(() => _error = 'Pehle PDF chunein.');
      return;
    }
    final cancel = CancelToken();
    setState(() {
      _busy = true;
      _progress = 0;
      _error = null;
      _cancel = cancel;
    });
    try {
      await _s.api.upload(
        'books/',
        fields: {'subject': '$_sid', 'title': _title.text.trim()},
        fileField: 'file',
        filePath: f.path!,
        fileName: f.name,
        cancel: cancel,
        onProgress: (sent, total) {
          if (mounted) setState(() => _progress = total == 0 ? 0 : sent / total);
        },
      );
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() => _error = (e is ApiException && e.isCancelled) ? null : errText(e));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _subjectPicker() {
    if (_loadingSubjects) return const SkeletonBox(height: 40);
    if (_subjectsError != null) {
      return Row(
        children: [
          Expanded(child: Text(_subjectsError!, style: const TextStyle(color: AppColors.danger))),
          TextButton(onPressed: _loadSubjects, child: const Text('Dobara')),
        ],
      );
    }
    if (_subjects.isEmpty) {
      return const Text('Abhi koi subject nahi. Pehle Books tab mein "Subjects" se subject banayein.',
          style: TextStyle(color: AppColors.muted));
    }
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final sub in _subjects)
          ChoiceChip(
            label: Text(sub.name),
            selected: _sid == sub.id,
            onSelected: _busy ? null : (_) => setState(() => _sid = sub.id),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final f = _file;
    return PopScope(
      canPop: !_busy,
      child: Scaffold(
        appBar: AppBar(title: const Text('Kitab upload')),
        body: CenteredForm(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('Subject', style: Theme.of(context).textTheme.titleSmall),
              const SizedBox(height: 8),
              _subjectPicker(),
              const SizedBox(height: 18),
              TextField(
                controller: _title,
                enabled: !_busy,
                textInputAction: TextInputAction.done,
                decoration: const InputDecoration(labelText: 'Kitab ka naam', prefixIcon: Icon(Icons.title)),
              ),
              const SizedBox(height: 18),
              AppCard(
                onTap: _busy ? null : _pick,
                child: Row(
                  children: [
                    const Icon(Icons.picture_as_pdf_rounded, color: AppColors.navy, size: 32),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(f == null ? 'PDF chunein' : f.name,
                              maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                          Text(f == null ? 'Zyada se zyada 50 MB, password ke baghair' : fmtBytes(f.size),
                              style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                        ],
                      ),
                    ),
                    const Icon(Icons.folder_open_rounded, color: AppColors.muted),
                  ],
                ),
              ),
              if (_busy) ...[
                const SizedBox(height: 20),
                LinearProgressIndicator(
                  value: _progress >= 1 ? null : _progress,
                  minHeight: 10,
                  borderRadius: BorderRadius.circular(8),
                  color: AppColors.orange,
                  backgroundColor: AppColors.line,
                ),
                const SizedBox(height: 6),
                Text(
                  _progress >= 1 ? 'Server par PDF check ho rahi hai...' : 'Upload ho raha hai: ${(_progress * 100).round()}%',
                  style: const TextStyle(color: AppColors.muted),
                ),
              ],
              if (_error != null) ...[
                const SizedBox(height: 14),
                Text(_error!, style: const TextStyle(color: AppColors.danger)),
              ],
              const SizedBox(height: 22),
              if (_busy)
                OutlinedButton(
                  onPressed: () => _cancel?.cancel(),
                  style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50)),
                  child: const Text('Rok dein'),
                )
              else
                FilledButton(
                  onPressed: _upload,
                  child: Text(_error != null && f != null ? 'Dobara koshish karein' : 'Upload karein'),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
