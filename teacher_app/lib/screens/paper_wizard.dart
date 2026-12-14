import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chapter_editor.dart' show PageStepper;
import 'job_screen.dart';

/// Naya paper, 3 aasan qadam: 1) Book  2) Chapters  3) Sawal aur marks.
/// Aakhir mein "Make paper" dabane par server sawal banata hai aur Request screen par
/// ek tap se paper ban jata hai (generate API + `make_paper`).
class PaperWizardScreen extends StatefulWidget {
  const PaperWizardScreen({super.key});

  @override
  State<PaperWizardScreen> createState() => _PaperWizardScreenState();
}

class _PaperWizardScreenState extends State<PaperWizardScreen> {
  late AppState _s;
  bool _started = false;

  int _step = 0; // 0 = Book, 1 = Chapters, 2 = Questions

  // Step 1: books
  List<Book> _books = [];
  bool _loadingBooks = true;
  String? _booksError;
  Book? _book;

  // Step 2: chapters
  List<ChapterDraft> _chapters = [];
  final Set<int> _chosen = {};
  bool _loadingChapters = false;
  String? _chaptersError;

  // Step 3: questions and marks (web form ke wahi default)
  int _nMcq = 10, _mMcq = 1;
  int _nShort = 5, _mShort = 3;
  int _nLong = 2, _mLong = 5;
  String _language = 'same';
  String _difficulty = 'mixed';
  List<Map<String, dynamic>> _presets = [];
  int? _jobsLeft; // null = had nahi
  bool _lastApplied = false;

  bool _busy = false;
  String? _error;

  static const _languages = {'same': 'Same as book', 'urdu': 'Urdu', 'english': 'English'};
  static const _difficulties = {'mixed': 'Mixed', 'easy': 'Easy', 'medium': 'Medium', 'hard': 'Hard'};
  static const _stepNames = ['Book', 'Chapters', 'Questions'];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_loadBooks);
      Future.microtask(_loadDefaults);
    }
  }

  // ---------- loading ----------

  Future<void> _loadBooks() async {
    setState(() {
      _loadingBooks = true;
      _booksError = null;
    });
    try {
      final all = <Book>[];
      var page = 1;
      var pages = 1;
      do {
        final r = await _s.api.get('books/', query: {'page': '$page'});
        all.addAll(((r['books'] as List?) ?? const []).map((e) => Book.fromJson(Map<String, dynamic>.from(e as Map))));
        pages = asInt(r['pages']) < 1 ? 1 : asInt(r['pages']);
        page++;
      } while (page <= pages && page <= 10);
      if (!mounted) return;
      final usable = all.where((b) => b.pageCount > 0).toList();
      setState(() {
        _books = usable;
        _loadingBooks = false;
        if (_book == null && usable.length == 1) _book = usable.first;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _booksError = errText(e);
        _loadingBooks = false;
      });
    }
  }

  /// Pichli dafa ki tadad/number/zaban/mushkil aur presets (Monthly Test waghera). Na milen to default.
  Future<void> _loadDefaults() async {
    try {
      final d = await _s.api.get('dashboard/');
      if (!mounted) return;
      setState(() {
        _jobsLeft = d['jobs_left'] == null ? null : asInt(d['jobs_left']);
        final ps = d['presets'];
        if (ps is List) _presets = [for (final e in ps) if (e is Map) Map<String, dynamic>.from(e)];
        final ls = d['last_settings'];
        if (ls is Map && !_lastApplied) _applyLast(Map<String, dynamic>.from(ls));
      });
    } catch (_) {}
  }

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
    if (lang is String && _languages.containsKey(lang)) _language = lang;
    final diff = m['difficulty'];
    if (diff is String && _difficulties.containsKey(diff)) _difficulty = diff;
  }

  Future<void> _loadChapters() async {
    final b = _book;
    if (b == null) return;
    setState(() {
      _loadingChapters = true;
      _chaptersError = null;
    });
    try {
      final r = await _s.api.get('books/${b.id}/chapters/');
      final list = ((r['chapters'] as List?) ?? const [])
          .map((e) => ChapterDraft.fromJson(Map<String, dynamic>.from(e as Map)))
          .where((c) => c.id != null)
          .toList();
      if (!mounted) return;
      setState(() {
        _chapters = list;
        _chosen.removeWhere((id) => !list.any((c) => c.id == id));
        _loadingChapters = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chaptersError = errText(e);
        _loadingChapters = false;
      });
    }
  }

  // ---------- helpers ----------

  int get _totalQ => _nMcq + _nShort + _nLong;
  int get _totalMarks => _nMcq * _mMcq + _nShort * _mShort + _nLong * _mLong;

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

  void _say(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  // ---------- navigation ----------

  void _pickBook(Book b) {
    setState(() {
      if (_book?.id != b.id) {
        _chosen.clear();
        _chapters = [];
      }
      _book = b;
      _error = null;
    });
    _goNext();
  }

  void _goNext() {
    if (_step == 0) {
      if (_book == null) return _say('Choose a book.');
      setState(() => _step = 1);
      _loadChapters();
    } else if (_step == 1) {
      if (_loadingChapters) return;
      if (_chaptersError != null) return _say('Could not load chapters. Tap Try again.');
      if (_chapters.isNotEmpty && _chosen.isEmpty) return _say('Choose at least one chapter.');
      setState(() {
        _step = 2;
        _error = null;
      });
    } else {
      _submit();
    }
  }

  void _goBack() {
    if (_busy) return;
    if (_step == 0) {
      Navigator.of(context).maybePop();
    } else {
      setState(() {
        _step -= 1;
        _error = null;
      });
    }
  }

  String? _validate() {
    if (_totalQ == 0) return 'Add at least one question.';
    if (_nMcq > 0 && _mMcq < 1) return 'Enter marks of 1 or more for MCQ.';
    if (_nShort > 0 && _mShort < 1) return 'Enter marks of 1 or more for short questions.';
    if (_nLong > 0 && _mLong < 1) return 'Enter marks of 1 or more for long questions.';
    return null;
  }

  Future<void> _submit() async {
    if (_busy) return; // double tap se do job na banen
    final b = _book;
    if (b == null) return;
    final err = _validate();
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final useChapters = _chapters.isNotEmpty;
    final body = <String, dynamic>{
      'n_mcq': _nMcq,
      'n_short': _nShort,
      'n_long': _nLong,
      if (_nMcq > 0) 'marks_mcq': _mMcq,
      if (_nShort > 0) 'marks_short': _mShort,
      if (_nLong > 0) 'marks_long': _mLong,
      'language': _language,
      'difficulty': _difficulty,
      'scope': useChapters ? 'selected' : 'whole',
      if (useChapters) 'chapters': _chosen.toList()..sort(),
      'make_paper': true,
    };
    try {
      final r = await _s.api.post('books/${b.id}/generate/', body: body, timeout: const Duration(seconds: 45));
      final job = Map<String, dynamic>.from(r['job'] as Map);
      _s.libraryChanged();
      if (!mounted) return;
      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => JobScreen(jobId: asInt(job['id']), bookTitle: b.title)),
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

  // ---------- UI pieces ----------

  Widget _header() {
    return Container(
      color: AppColors.card,
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
      child: Row(
        children: [
          for (var i = 0; i < _stepNames.length; i++) ...[
            if (i > 0)
              Expanded(
                child: Container(height: 2, margin: const EdgeInsets.symmetric(horizontal: 6), color: i <= _step ? AppColors.orange : AppColors.line),
              ),
            _stepDot(i),
          ],
        ],
      ),
    );
  }

  Widget _stepDot(int i) {
    final done = i < _step;
    final active = i == _step;
    final color = (done || active) ? AppColors.orange : AppColors.line;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        CircleAvatar(
          radius: 14,
          backgroundColor: color,
          child: done
              ? const Icon(Icons.check_rounded, size: 18, color: Colors.white)
              : Text('${i + 1}', style: TextStyle(color: active ? Colors.white : AppColors.muted, fontWeight: FontWeight.w700)),
        ),
        const SizedBox(height: 4),
        Text(_stepNames[i],
            style: TextStyle(fontSize: 12, fontWeight: active ? FontWeight.w700 : FontWeight.w500, color: active ? AppColors.text : AppColors.muted)),
      ],
    );
  }

  Widget _title(String t, String sub) => Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(t, style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 2),
            Text(sub, style: const TextStyle(color: AppColors.muted)),
          ],
        ),
      );

  // Step 1
  Widget _bookStep() {
    if (_loadingBooks) return const SkeletonList();
    if (_booksError != null) return ErrorState(message: _booksError!, onRetry: _loadBooks);
    if (_books.isEmpty) {
      return const EmptyState(
        icon: Icons.menu_book_outlined,
        title: 'No books yet',
        message: 'Upload a book from the Books tab first. Then you can make a paper from it.',
      );
    }
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _title('Choose a book', 'Which book is the paper from?'),
        for (final b in _books)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: AppCard(
              onTap: () => _pickBook(b),
              child: Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(color: AppColors.navy.withAlpha(28), borderRadius: BorderRadius.circular(12)),
                    child: const Icon(Icons.menu_book_rounded, color: AppColors.navy),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(b.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                        const SizedBox(height: 2),
                        Text('${b.subjectName}  |  ${b.pageCount} pages  |  ${b.nChapters} chapters',
                            maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                      ],
                    ),
                  ),
                  Icon(_book?.id == b.id ? Icons.check_circle_rounded : Icons.chevron_right_rounded,
                      color: _book?.id == b.id ? AppColors.ok : AppColors.muted),
                ],
              ),
            ),
          ),
      ],
    );
  }

  // Step 2
  Widget _chapterStep() {
    if (_loadingChapters) return const SkeletonList();
    if (_chaptersError != null) return ErrorState(message: _chaptersError!, onRetry: _loadChapters);
    final b = _book!;
    if (_chapters.isEmpty) {
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _title('Choose chapters', b.title),
          AppCard(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.info_outline, color: AppColors.navyLight),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'This book has no chapters yet, so questions will be made from the whole book (${b.pageCount} pages). '
                    'To pick chapters, add them from the book\'s Chapters screen first.',
                    style: const TextStyle(color: AppColors.muted),
                  ),
                ),
              ],
            ),
          ),
        ],
      );
    }
    final all = _chosen.length == _chapters.length;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _title('Choose chapters', b.title),
        Row(
          children: [
            Expanded(
              child: Text('${_chosen.length} of ${_chapters.length} selected', style: const TextStyle(color: AppColors.muted)),
            ),
            TextButton(
              onPressed: () => setState(() {
                if (all) {
                  _chosen.clear();
                } else {
                  _chosen
                    ..clear()
                    ..addAll(_chapters.map((c) => c.id!));
                }
              }),
              child: Text(all ? 'Clear all' : 'Select all'),
            ),
          ],
        ),
        for (final c in _chapters)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: AppCard(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              child: CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                activeColor: AppColors.orange,
                value: _chosen.contains(c.id),
                onChanged: (v) => setState(() {
                  if (v == true) {
                    _chosen.add(c.id!);
                  } else {
                    _chosen.remove(c.id);
                  }
                }),
                title: Text(c.title, maxLines: 2, overflow: TextOverflow.ellipsis),
                subtitle: Text('Pages ${c.start}-${c.end}  (${c.pages})', style: const TextStyle(fontSize: 12)),
              ),
            ),
          ),
      ],
    );
  }

  // Step 3
  Widget _typeCard(String label, IconData icon, int n, int m, ValueChanged<int> onN, ValueChanged<int> onM) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: AppColors.navy, size: 20),
                const SizedBox(width: 8),
                Expanded(child: Text(label, style: Theme.of(context).textTheme.titleSmall)),
                Text(n > 0 ? '$n x $m = ${n * m} marks' : 'Not included',
                    style: TextStyle(color: n > 0 ? AppColors.orange : AppColors.muted, fontWeight: FontWeight.w600, fontSize: 13)),
              ],
            ),
            const SizedBox(height: 12),
            LayoutBuilder(builder: (context, c) {
              final count = PageStepper(label: 'How many questions', value: n, min: 0, max: 999, onChanged: onN);
              final marks = PageStepper(label: 'Marks for each', value: m, min: 1, max: 100, onChanged: onM, enabled: n > 0);
              if (c.maxWidth < 330) return Column(children: [count, const SizedBox(height: 10), marks]);
              return Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [Expanded(child: count), const SizedBox(width: 12), Expanded(child: marks)],
              );
            }),
          ],
        ),
      ),
    );
  }

  Widget _pick(String label, String value, Map<String, String> items, ValueChanged<String> onChanged) {
    return DropdownButtonFormField<String>(
      value: items.containsKey(value) ? value : items.keys.first,
      decoration: InputDecoration(labelText: label),
      items: [for (final e in items.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      onChanged: _busy ? null : (v) => onChanged(v ?? value),
    );
  }

  Widget _questionStep() {
    final limitHit = _jobsLeft == 0;
    return ListView(
      padding: const EdgeInsets.all(16),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      children: [
        _title('Questions and marks', 'How many questions of each type, and the marks for each?'),
        if (limitHit) ...[
          const OfflineBanner(message: 'Today limit is reached. You can make papers again tomorrow.'),
          const SizedBox(height: 12),
        ],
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
        _typeCard('MCQ', Icons.radio_button_checked_rounded, _nMcq, _mMcq, (v) => setState(() => _nMcq = v), (v) => setState(() => _mMcq = v)),
        _typeCard('Short questions', Icons.short_text_rounded, _nShort, _mShort, (v) => setState(() => _nShort = v), (v) => setState(() => _mShort = v)),
        _typeCard('Long questions', Icons.notes_rounded, _nLong, _mLong, (v) => setState(() => _nLong = v), (v) => setState(() => _mLong = v)),
        AppCard(
          padding: EdgeInsets.zero,
          child: Theme(
            data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              title: Text('More options', style: Theme.of(context).textTheme.titleSmall),
              subtitle: Text('${_languages[_language]}  |  ${_difficulties[_difficulty]}', style: const TextStyle(fontSize: 12, color: AppColors.muted)),
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              children: [
                _pick('Question language', _language, _languages, (v) => setState(() => _language = v)),
                const SizedBox(height: 12),
                _pick('Difficulty', _difficulty, _difficulties, (v) => setState(() => _difficulty = v)),
              ],
            ),
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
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
        const SizedBox(height: 16),
      ],
    );
  }

  Widget _bottomBar() {
    final last = _step == 2;
    final canNext = switch (_step) {
      0 => _book != null,
      1 => !_loadingChapters && _chaptersError == null && (_chapters.isEmpty || _chosen.isNotEmpty),
      _ => _totalQ > 0 && _jobsLeft != 0,
    };
    return Material(
      elevation: 8,
      color: Colors.white,
      child: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              OutlinedButton(
                onPressed: _busy ? null : _goBack,
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(90, 50),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                ),
                child: Text(_step == 0 ? 'Cancel' : 'Back'),
              ),
              const SizedBox(width: 12),
              if (last)
                Expanded(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('$_totalQ questions', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                      Text('$_totalMarks marks', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                    ],
                  ),
                )
              else
                const Spacer(),
              const SizedBox(width: 12),
              Expanded(
                flex: 2,
                child: FilledButton.icon(
                  onPressed: (canNext && !_busy) ? _goNext : null,
                  icon: _busy
                      ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                      : Icon(last ? Icons.auto_awesome_rounded : Icons.arrow_forward_rounded),
                  label: Text(last ? (_busy ? 'Starting...' : 'Make paper') : 'Next'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final body = switch (_step) {
      0 => _bookStep(),
      1 => _chapterStep(),
      _ => _questionStep(),
    };
    return PopScope(
      canPop: _step == 0 && !_busy,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _goBack();
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('New paper')),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Column(
              children: [
                _header(),
                Expanded(child: body),
              ],
            ),
          ),
        ),
        bottomNavigationBar: _bottomBar(),
      ),
    );
  }
}
