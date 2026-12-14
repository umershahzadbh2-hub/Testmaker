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
        setState(() => _error = 'This file could not be opened from your phone. Choose it from another location.');
        return;
      }
      if (f.size > kMaxPdfBytes) {
        setState(() {
          _file = null;
          _error = 'This PDF is ${fmtBytes(f.size)}. Only PDFs up to ${kMaxPdfBytes ~/ (1024 * 1024)} MB can be uploaded.';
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
      setState(() => _error = 'There was a problem choosing the file. Please try again.');
    }
  }

  Future<void> _upload() async {
    final f = _file;
    if (_sid == null) {
      setState(() => _error = 'Choose a subject first.');
      return;
    }
    if (_title.text.trim().isEmpty) {
      setState(() => _error = 'Enter the book name.');
      return;
    }
    if (f == null || f.path == null) {
      setState(() => _error = 'Choose a PDF first.');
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
          TextButton(onPressed: _loadSubjects, child: const Text('Again')),
        ],
      );
    }
    if (_subjects.isEmpty) {
      return const Text('No subjects yet. First create a subject from "Subjects" in the Books tab.',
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
        appBar: AppBar(title: const Text('Upload book')),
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
                decoration: const InputDecoration(labelText: 'Book name', prefixIcon: Icon(Icons.title)),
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
                          Text(f == null ? 'Choose PDF' : f.name,
                              maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                          Text(f == null ? 'Up to 50 MB, no password' : fmtBytes(f.size),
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
                  _progress >= 1 ? 'Checking the PDF on the server...' : 'Uploading: ${(_progress * 100).round()}%',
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
                  child: const Text('Stop'),
                )
              else
                FilledButton(
                  onPressed: _upload,
                  child: Text(_error != null && f != null ? 'Try again' : 'Upload'),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
