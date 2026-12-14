import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chapter_editor.dart' show PageStepper;
import 'job_screen.dart';

/// "Generate questions": tadad + number, kitab ka hissa, zaban, mushkil. Kul sawal/number saath saath dikhta hai.
class GenerateScreen extends StatefulWidget {
  const GenerateScreen({super.key, required this.bookId, required this.bookTitle, required this.pageCount});
  final int bookId;
  final String bookTitle;
  final int pageCount;

  @override
  State<GenerateScreen> createState() => _GenerateScreenState();
}

class _GenerateScreenState extends State<GenerateScreen> {
  late AppState _s;
  bool _started = false;

  // Web form ke wahi default
  int _nMcq = 10, _mMcq = 1;
  int _nShort = 5, _mShort = 3;
  int _nLong = 2, _mLong = 5;
  String _scope = 'whole';
  String _language = 'same';
  String _difficulty = 'mixed';
  late int _pFrom = 1;
  late int _pTo = widget.pageCount < 1 ? 1 : widget.pageCount;
  final Set<int> _chosen = {};

  List<ChapterDraft> _chapters = [];
  bool _loading = true;
  String? _loadError;
  int? _jobsLeft; // null = had nahi
  bool _busy = false;
  String? _error;

  static const _scopes = [
    ['whole', 'Whole book'],
    ['first_half', 'First half'],
    ['second_half', 'Second half'],
    ['selected', 'Choose chapters'],
    ['pages', 'Page range'],
  ];
  static const _languages = [
    ['same', 'Same as book'],
    ['urdu', 'Urdu'],
    ['english', 'English'],
  ];
  static const _difficulties = [
    ['mixed', 'Mixed'],
    ['easy', 'Easy'],
    ['medium', 'Medium'],
    ['hard', 'Hard'],
  ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_load);
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _loadError = null;
    });
    try {
      final r = await _s.api.get('books/${widget.bookId}/chapters/');
      final list = ((r['chapters'] as List?) ?? const [])
          .map((e) => ChapterDraft.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList();
      int? left;
      Map<String, dynamic>? last;
      List<Map<String, dynamic>> presets = const [];
      try {
        final d = await _s.api.get('dashboard/'); // baqi had ke liye; na mile to server khud rok dega
        left = d['jobs_left'] == null ? null : asInt(d['jobs_left']);
        final ls = d['last_settings']; // pichli dafa ki tadad/number/zaban/mushkil
        if (ls is Map) last = Map<String, dynamic>.from(ls);
        final ps = d['presets']; // Monthly Test / Mid Term / Final Exam (server se; purane server par nahi hote)
        if (ps is List) presets = [for (final e in ps) if (e is Map) Map<String, dynamic>.from(e)];
      } catch (_) {}
      if (!mounted) return;
      setState(() {
        _chapters = list;
        _jobsLeft = left;
        _presets = presets;
        if (last != null && !_lastApplied) _applyLast(last);
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loadError = errText(e);
        _loading = false;
      });
    }
  }

  List<Map<String, dynamic>> _presets = [];

  /// Preset (Monthly Test waghera) ki 6 values lagao.
  void _applyPreset(Map<String, dynamic> p) {
    int g(String k, int cur, int min) {
      final v = p[k];
      return (v is num && v.toInt() >= min) ? v.toInt() : cur;
    }

    setState(() {
      _nMcq = g('n_mcq', _nMcq, 0);
      _mMcq = g('marks_mcq', _mMcq, 1);
      _nShort = g('n_short', _nShort, 0);
      _mShort = g('marks_short', _mShort, 1);
      _nLong = g('n_long', _nLong, 0);
      _mLong = g('marks_long', _mLong, 1);
    });
  }

  bool _presetOn(Map<String, dynamic> p) =>
      asInt(p['n_mcq']) == _nMcq &&
      asInt(p['marks_mcq']) == _mMcq &&
      asInt(p['n_short']) == _nShort &&
      asInt(p['marks_short']) == _mShort &&
      asInt(p['n_long']) == _nLong &&
      asInt(p['marks_long']) == _mLong;

  bool _lastApplied = false; // dobara load par teacher ki likhi hui values na badlein

  /// Server ki bheji hui pichli settings lagao (sirf theek values; baqi default rehte hain).
  void _applyLast(Map<String, dynamic> m) {
    _lastApplied = true;
    int? n(String k, int min) {
      final v = m[k];
      return (v is num && v.toInt() >= min) ? v.toInt() : null;
    }

    _nMcq = n('n_mcq', 0) ?? _nMcq;
    _mMcq = n('marks_mcq', 1) ?? _mMcq;
    _nShort = n('n_short', 0) ?? _nShort;
    _mShort = n('marks_short', 1) ?? _mShort;
    _nLong = n('n_long', 0) ?? _nLong;
    _mLong = n('marks_long', 1) ?? _mLong;
    final lang = m['language'];
    if (lang is String && _languages.any((e) => e[0] == lang)) _language = lang;
    final diff = m['difficulty'];
    if (diff is String && _difficulties.any((e) => e[0] == diff)) _difficulty = diff;
  }

  int get _totalQ => _nMcq + _nShort + _nLong;
  int get _totalMarks => _nMcq * _mMcq + _nShort * _mShort + _nLong * _mLong;

  /// Phone par hi aam galtiyan pakar lo (server phir bhi jaanchta hai).
  String? _validate() {
    if (_totalQ == 0) return 'Keep at least one question type at 1 or more.';
    if (_nMcq > 0 && _mMcq < 1) return 'Enter marks of 1 or more for MCQ.';
    if (_nShort > 0 && _mShort < 1) return 'Enter marks of 1 or more for short questions.';
    if (_nLong > 0 && _mLong < 1) return 'Enter marks of 1 or more for long questions.';
    if (_scope == 'selected' && _chosen.isEmpty) return 'Choose at least one chapter.';
    if (_scope == 'pages') {
      if (_pFrom < 1 || _pTo < 1) return 'Page number must be 1 or more.';
      if (_pFrom > _pTo) return 'The start page cannot be greater than the end page.';
      if (widget.pageCount > 0 && _pTo > widget.pageCount) return 'The book has only ${widget.pageCount} pages.';
    }
    return null;
  }

  Future<void> _submit() async {
    if (_busy) return; // double tap se do job na banen
    final err = _validate();
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'n_mcq': _nMcq,
      'n_short': _nShort,
      'n_long': _nLong,
      if (_nMcq > 0) 'marks_mcq': _mMcq,
      if (_nShort > 0) 'marks_short': _mShort,
      if (_nLong > 0) 'marks_long': _mLong,
      'language': _language,
      'difficulty': _difficulty,
      'scope': _scope,
      if (_scope == 'selected') 'chapters': _chosen.toList()..sort(),
      if (_scope == 'pages') 'page_from': _pFrom,
      if (_scope == 'pages') 'page_to': _pTo,
    };
    try {
      final r = await _s.api.post('books/${widget.bookId}/generate/', body: body, timeout: const Duration(seconds: 45));
      final job = Map<String, dynamic>.from(r['job'] as Map);
      _s.libraryChanged();
      if (!mounted) return;
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => JobScreen(jobId: asInt(job['id']), bookTitle: widget.bookTitle)),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = e.message;
        if (e.code == 'daily_limit') _jobsLeft = 0;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = errText(e);
      });
    }
  }

  Widget _section(String title, Widget child) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: Theme.of(context).textTheme.titleSmall),
              const SizedBox(height: 12),
              child,
            ],
          ),
        ),
      );

  Widget _typeRow(String label, int n, int m, ValueChanged<int> onN, ValueChanged<int> onM) {
    return LayoutBuilder(builder: (context, c) {
      final narrow = c.maxWidth < 330;
      final count = PageStepper(label: 'Number of $label', value: n, min: 0, max: 999, onChanged: onN);
      final marks = PageStepper(label: 'Marks for each', value: m, min: 1, max: 100, onChanged: onM, enabled: n > 0);
      return Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: narrow
            ? Column(children: [count, const SizedBox(height: 10), marks])
            : Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [Expanded(child: count), const SizedBox(width: 12), Expanded(child: marks)],
              ),
      );
    });
  }

  Widget _chips(List<List<String>> items, String value, ValueChanged<String> onPick) {
    return Wrap(
      spacing: 8,
      runSpacing: 4,
      children: [
        for (final i in items)
          ChoiceChip(
            label: Text(i[1]),
            selected: value == i[0],
            selectedColor: const Color(0xFFFFE3C7),
            onSelected: _busy ? null : (_) => onPick(i[0]),
          ),
      ],
    );
  }

  Widget _scopeBody() {
    if (_scope == 'selected') {
      if (_chapters.isEmpty) {
        return const Text('This book has no chapters yet. Create chapters in the Chapters screen first, or choose "Whole book".',
            style: TextStyle(color: AppColors.muted));
      }
      return Column(
        children: [
          for (final c in _chapters)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              controlAffinity: ListTileControlAffinity.leading,
              value: _chosen.contains(c.id),
              onChanged: _busy
                  ? null
                  : (v) => setState(() {
                        if (v == true) {
                          _chosen.add(c.id!);
                        } else {
                          _chosen.remove(c.id);
                        }
                      }),
              title: Text(c.title, maxLines: 2, overflow: TextOverflow.ellipsis),
              subtitle: Text('Pages ${c.start}-${c.end}  (${c.pages})', style: const TextStyle(fontSize: 12)),
            ),
        ],
      );
    }
    if (_scope == 'pages') {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(child: PageStepper(label: 'From page', value: _pFrom, min: 1, max: widget.pageCount < 1 ? 1 : widget.pageCount, onChanged: (v) => setState(() => _pFrom = v))),
          const SizedBox(width: 12),
          Expanded(child: PageStepper(label: 'To page', value: _pTo, min: 1, max: widget.pageCount < 1 ? 1 : widget.pageCount, onChanged: (v) => setState(() => _pTo = v))),
        ],
      );
    }
    final txt = _scope == 'whole'
        ? 'Questions will be made from the whole book (${widget.pageCount} pages).'
        : _scope == 'first_half'
            ? 'Questions will be made from the first half of the book.'
            : 'Questions will be made from the second half of the book.';
    return Text(txt, style: const TextStyle(color: AppColors.muted));
  }

  Widget _form() {
    final limitHit = _jobsLeft == 0;
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 720),
        child: ListView(
          padding: const EdgeInsets.all(16),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            if (limitHit) ...[
              const OfflineBanner(message: 'Today limit is reached. You can generate questions again tomorrow.'),
              const SizedBox(height: 12),
            ] else if (_jobsLeft != null) ...[
              Text('Requests left today: $_jobsLeft', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
              const SizedBox(height: 8),
            ],
            _section(
              'How many questions?',
              Column(children: [
                if (_presets.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      children: [
                        for (final p in _presets)
                          ChoiceChip(
                            label: Text('${p['name']} (${asInt(p['total_marks'])} marks)'),
                            selected: _presetOn(p),
                            selectedColor: const Color(0xFFFFE3C7),
                            onSelected: _busy ? null : (_) => _applyPreset(p),
                          ),
                      ],
                    ),
                  ),
                _typeRow('MCQ', _nMcq, _mMcq, (v) => setState(() => _nMcq = v), (v) => setState(() => _mMcq = v)),
                _typeRow('Short', _nShort, _mShort, (v) => setState(() => _nShort = v), (v) => setState(() => _mShort = v)),
                _typeRow('Long', _nLong, _mLong, (v) => setState(() => _nLong = v), (v) => setState(() => _mLong = v)),
              ]),
            ),
            _section('Part of the book', Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              _chips(_scopes, _scope, (v) => setState(() => _scope = v)),
              const SizedBox(height: 10),
              _scopeBody(),
            ])),
            _section('Language', _chips(_languages, _language, (v) => setState(() => _language = v))),
            _section('Difficulty', _chips(_difficulties, _difficulty, (v) => setState(() => _difficulty = v))),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFDECEC),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: AppColors.danger),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Icon(Icons.error_outline, size: 20, color: AppColors.danger),
                      const SizedBox(width: 10),
                      Expanded(child: Text(_error!, style: const TextStyle(color: AppColors.text))),
                    ],
                  ),
                ),
              ),
            const SizedBox(height: 70),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    Widget body;
    if (_loading) {
      body = ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: const [SkeletonBox(height: 220), SizedBox(height: 12), SkeletonBox(height: 120), SizedBox(height: 12), SkeletonBox(height: 70)],
      );
    } else if (_loadError != null) {
      body = ErrorState(message: _loadError!, onRetry: _load);
    } else {
      body = _form();
    }
    final ready = !_loading && _loadError == null;
    return Scaffold(
      appBar: AppBar(title: const Text('Generate questions')),
      body: body,
      bottomNavigationBar: !ready
          ? null
          : Material(
              elevation: 8,
              color: Colors.white,
              child: SafeArea(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Total $_totalQ questions', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                            Text('Total $_totalMarks marks', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                          ],
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        flex: 2,
                        child: FilledButton.icon(
                          onPressed: (_busy || _jobsLeft == 0) ? null : _submit,
                          icon: _busy
                              ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                              : const Icon(Icons.auto_awesome_rounded),
                          label: Text(_busy ? 'Starting...' : 'Generate questions'),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
    );
  }
}
