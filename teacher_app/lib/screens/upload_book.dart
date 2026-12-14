import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import 'scan_pages.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// Server ki default had (MAX_UPLOAD_PDF_MB). Server isay dobara check karta hai.
const int kMaxPdfBytes = 50 * 1024 * 1024;

/// Kitab ki PDF upload (admin: school book, teacher: apni book): subject, naam, PDF, progress, dobara koshish.
class UploadBookScreen extends StatefulWidget {
  const UploadBookScreen({super.key, this.scan = false});
  final bool scan; // true: PDF ki jagah camera se scan

  @override
  State<UploadBookScreen> createState() => _UploadBookScreenState();
}

class _UploadBookScreenState extends State<UploadBookScreen> {
  late AppState _s;
  bool _started = false;
  final _title = TextEditingController();
  final _class = TextEditingController();
  final _board = TextEditingController();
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
    _class.dispose();
    _board.dispose();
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
    if (widget.scan) return _createScan();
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
        fields: {
          'subject': '$_sid',
          'title': _title.text.trim(),
          'class_name': _class.text.trim(),
          'board': _board.text.trim(),
        },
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

  /// Server par draft scan book banao, phir pages wali screen.
  Future<void> _createScan() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final r = await _s.api.post('books/scan/', body: {
        'subject': _sid,
        'title': _title.text.trim(),
        'class_name': _class.text.trim(),
        'board': _board.text.trim(),
      });
      final book = r['book'] as Map;
      if (!mounted) return;
      await Navigator.of(context).pushReplacement<bool, bool>(MaterialPageRoute(
          builder: (_) => ScanPagesScreen(bookId: asInt(book['id']), title: (book['title'] as String?) ?? '')));
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = errText(e);
        });
      }
    }
  }

  Future<void> _newSubject() async {
    var typed = '';
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('New subject'),
        content: TextField(
          autofocus: true,
          onChanged: (v) => typed = v,
          decoration: const InputDecoration(labelText: 'Subject name'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          TextButton(onPressed: () => Navigator.pop(ctx, typed.trim()), child: const Text('Add')),
        ],
      ),
    );
    if (name == null || name.isEmpty) return;
    try {
      final r = await _s.api.post('subjects/', body: {'name': name});
      final added = Subject.fromJson(Map<String, dynamic>.from(r['subject'] as Map));
      _s.libraryChanged();
      if (!mounted) return;
      setState(() {
        _subjects = [..._subjects, added];
        _sid = added.id;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = errText(e));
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
        ActionChip(
          avatar: const Icon(Icons.add, size: 18),
          label: const Text('New subject'),
          onPressed: _busy ? null : _newSubject,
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
        appBar: AppBar(title: Text(widget.scan ? 'Scan a book' : 'Upload book')),
        body: CenteredForm(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                _s.isAdmin ? 'Everyone in your school will see this book.' : 'Only you and your school admin will see this book.',
                style: const TextStyle(color: AppColors.muted),
              ),
              const SizedBox(height: 14),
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
              const SizedBox(height: 12),
              TextField(
                controller: _class,
                enabled: !_busy,
                maxLength: 50,
                decoration: const InputDecoration(labelText: 'Class (optional)', counterText: ''),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _board,
                enabled: !_busy,
                maxLength: 80,
                decoration: const InputDecoration(labelText: 'Board (optional)', counterText: ''),
              ),
              const SizedBox(height: 18),
              if (!widget.scan) AppCard(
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
              if (_busy && !widget.scan) ...[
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
              if (_busy && !widget.scan)
                OutlinedButton(
                  onPressed: () => _cancel?.cancel(),
                  style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50)),
                  child: const Text('Stop'),
                )
              else
                FilledButton(
                  onPressed: _busy ? null : _upload,
                  child: Text(widget.scan ? 'Continue to scan' : (_error != null && f != null ? 'Try again' : 'Upload')),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
