import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_form.dart';
import 'paper_output.dart';
import 'paper_pick.dart';
import 'question_view.dart';

/// Paper dekhna aur theek karna: section wise sawal, upar/neeche, swap, hatao, naya sawal shamil karna,
/// tafseel badalna, paper hatana. Target number se farq ho to warning.
class PaperEditScreen extends StatefulWidget {
  const PaperEditScreen({super.key, required this.paperId});
  final int paperId;

  @override
  State<PaperEditScreen> createState() => _PaperEditScreenState();
}

class _PaperEditScreenState extends State<PaperEditScreen> {
  late AppState _s;
  late Api _api;
  bool _started = false;
  PaperInfo? _p;
  List<Subject> _subjects = [];
  bool _loading = true;
  bool _offline = false;
  bool _busy = false;
  bool _changed = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _api = _s.api;
      Future.microtask(_load);
    }
  }

  @override
  void dispose() {
    if (_changed) {
      final s = _s;
      Future.microtask(s.libraryChanged); // Home ke numbers aur Papers list naye hon
    }
    super.dispose();
  }

  String get _path => 'papers/${widget.paperId}/';

  Future<void> _load() async {
    setState(() {
      _error = null;
      if (_p == null) _loading = true;
    });
    try {
      final r = await _s.getCached('paper:${widget.paperId}', _path);
      if (!mounted) return;
      setState(() {
        _p = PaperInfo.fromJson(Map<String, dynamic>.from(r.data['paper'] as Map));
        _offline = r.offline;
        _loading = false;
      });
      _loadSubjects();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = errText(e);
        _loading = false;
      });
    }
  }

  Future<void> _loadSubjects() async {
    if (_subjects.isNotEmpty || _offline) return;
    try {
      final r = await _api.get('subjects/');
      if (!mounted) return;
      _subjects = ((r['subjects'] as List?) ?? const []).map((e) => Subject.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    } catch (_) {}
  }

  void _snack(String m) {
    if (mounted) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(content: Text(m)));
    }
  }

  /// Koi badlav: jawab mein taaza paper aata hai.
  Future<void> _act(Future<Map<String, dynamic>> Function() call, {String? done}) async {
    if (_busy) return;
    if (_offline) return _snack('You are offline. Changes need internet.');
    setState(() => _busy = true);
    try {
      final r = await call();
      if (!mounted) return;
      setState(() {
        _p = PaperInfo.fromJson(Map<String, dynamic>.from(r['paper'] as Map));
        _changed = true;
      });
      if (done != null) _snack(done);
    } catch (e) {
      _snack(errText(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _move(Question q, String dir) => _act(() => _api.post('${_path}questions/${q.id}/move/$dir/'));

  Future<void> _remove(Question q) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Remove question?'),
        content: const Text('The question will be removed from this paper only. It stays in the question bank.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, remove')),
        ],
      ),
    );
    if (ok == true) await _act(() => _api.post('${_path}questions/${q.id}/remove/'), done: 'Question removed from the paper.');
  }

  Future<void> _swap(Question q) async {
    final done = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => PaperPickScreen(paperId: widget.paperId, swap: q)));
    if (done == true) {
      await _reload('Question swapped.');
    }
  }

  Future<void> _add() async {
    if (_offline) return _snack('You are offline. Adding questions needs internet.');
    final changed = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => PaperPickScreen(paperId: widget.paperId)));
    if (changed == true) await _reload(null);
  }

  Future<void> _reload(String? msg) async {
    _changed = true;
    await _load();
    if (msg != null) _snack(msg);
  }

  Future<void> _editDetails() async {
    final p = _p;
    if (p == null) return;
    if (_offline) return _snack('You are offline. Changes need internet.');
    final ok = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => PaperFormScreen(subjects: _subjects, paper: p)));
    if (ok == true) await _reload('Paper saved.');
  }

  Future<void> _delete() async {
    final p = _p;
    if (p == null) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete paper?'),
        content: Text('"${p.title}" will be deleted permanently. Questions stay in the question bank.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, remove', style: TextStyle(color: AppColors.danger))),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      await _api.delete(_path);
      _changed = true;
      if (mounted) Navigator.of(context).pop();
    } catch (e) {
      _snack(errText(e));
      if (mounted) setState(() => _busy = false);
    }
  }

  void _showFull(Question q) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
          child: SingleChildScrollView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), child: QuestionView(q: q)),
        ),
      ),
    );
  }

  Widget _header(PaperInfo p) {
    final meta = [
      if (p.examName.isNotEmpty) p.examName,
      if (p.className.isNotEmpty) p.className,
      if ((p.examDate ?? '').isNotEmpty) fmtDate(p.examDate),
      '${p.durationMinutes} min',
    ].join('  |  ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              smartText(p.title, style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 4),
              Text(p.subjectName.isEmpty ? meta : '${p.subjectName}  |  $meta', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
              const SizedBox(height: 12),
              Row(
                children: [
                  _stat('${p.nQuestions}', 'Questions', AppColors.navy),
                  _stat(p.targetMarks == null ? '${p.totalMarks}' : '${p.totalMarks} / ${p.targetMarks}', 'Total marks', p.differs ? AppColors.orange : AppColors.ok),
                ],
              ),
            ],
          ),
        ),
        if (p.differs && p.targetMarks != null)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: const Color(0xFFFFF1E0), borderRadius: BorderRadius.circular(12), border: Border.all(color: AppColors.orange)),
              child: Row(
                children: [
                  const Icon(Icons.warning_amber_rounded, color: AppColors.orange),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text('The paper total is ${p.totalMarks} marks, but the target was ${p.targetMarks}. '
                        '${p.totalMarks < p.targetMarks! ? 'Add more questions.' : 'Remove or swap some questions.'}'),
                  ),
                ],
              ),
            ),
          ),
        const SizedBox(height: 10),
      ],
    );
  }

  Widget _stat(String value, String label, Color color) => Expanded(
        child: Column(
          children: [
            Text(value, style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: color)),
            Text(label, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
          ],
        ),
      );

  Widget _qCard(Question q, int number, int index, int count) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: AppCard(
        padding: const EdgeInsets.fromLTRB(14, 12, 6, 6),
        onTap: () => _showFull(q),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('$number.', style: const TextStyle(fontWeight: FontWeight.w800, color: AppColors.navy, fontSize: 16)),
                  const SizedBox(width: 8),
                  Expanded(child: QuestionView(q: q, compact: true)),
                ],
              ),
            ),
            OverflowBar(
              alignment: MainAxisAlignment.end,
              spacing: 0,
              children: [
                IconButton(tooltip: 'Up', onPressed: (_busy || index == 0) ? null : () => _move(q, 'up'), icon: const Icon(Icons.arrow_upward_rounded)),
                IconButton(tooltip: 'Down', onPressed: (_busy || index == count - 1) ? null : () => _move(q, 'down'), icon: const Icon(Icons.arrow_downward_rounded)),
                IconButton(tooltip: 'Swap', onPressed: _busy ? null : () => _swap(q), icon: const Icon(Icons.swap_horiz_rounded)),
                IconButton(tooltip: 'Remove', onPressed: _busy ? null : () => _remove(q), icon: const Icon(Icons.delete_outline_rounded, color: AppColors.danger)),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _body() {
    if (_loading) return const SkeletonList(count: 4);
    final p = _p;
    if (p == null) return ErrorState(message: _error ?? 'Paper not found.', onRetry: _load);
    return RefreshIndicator(
      onRefresh: _load,
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
            children: [
              if (_offline) const Padding(padding: EdgeInsets.only(bottom: 10), child: OfflineBanner()),
              if (_error != null && !_offline) Padding(padding: const EdgeInsets.only(bottom: 10), child: OfflineBanner(message: _error!)),
              _header(p),
              if (p.sections.isEmpty)
                SizedBox(
                  height: 280,
                  child: EmptyState(
                    icon: Icons.playlist_add_rounded,
                    title: 'No questions in this paper yet',
                    message: 'Add approved questions from the question bank.',
                    action: FilledButton(onPressed: _add, child: const Text('Add questions')),
                  ),
                ),
              for (final sec in p.sections) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(2, 6, 2, 8),
                  child: Row(
                    children: [
                      Expanded(child: Text(sec.label, style: Theme.of(context).textTheme.titleSmall)),
                      pill('${sec.questions.length} questions'),
                      const SizedBox(width: 6),
                      pill('${sec.marks} marks', color: AppColors.orange),
                    ],
                  ),
                ),
                for (var i = 0; i < sec.questions.length; i++) _qCard(sec.questions[i], i + 1, i, sec.questions.length),
              ],
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(_p?.title ?? 'Paper', maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          if (_p != null)
            IconButton(
              tooltip: 'Print / PDF',
              onPressed: (_p!.nQuestions == 0)
                  ? () => _snack('No questions in this paper yet. Add questions first.')
                  : () => showPaperOutputs(context, _p!),
              icon: const Icon(Icons.print_rounded),
            ),
          if (_p != null)
            PopupMenuButton<String>(
              onSelected: (v) {
                if (v == 'edit') _editDetails();
                if (v == 'delete') _delete();
              },
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'edit', child: Text('Edit details')),
                PopupMenuItem(value: 'delete', child: Text('Delete paper')),
              ],
            ),
        ],
      ),
      floatingActionButton: (_p == null || _p!.sections.isEmpty)
          ? null
          : FloatingActionButton.extended(
              onPressed: _busy ? null : _add,
              backgroundColor: AppColors.orange,
              foregroundColor: Colors.white,
              icon: const Icon(Icons.add_rounded),
              label: const Text('Add questions'),
            ),
      body: Stack(
        children: [
          _body(),
          if (_busy) const Positioned(top: 0, left: 0, right: 0, child: LinearProgressIndicator(minHeight: 4, color: AppColors.orange)),
        ],
      ),
    );
  }
}
