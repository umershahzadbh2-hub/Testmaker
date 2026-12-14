import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_form.dart';

/// Review: sawal dekho, theek karo, naya banwao, approve karo. Bina approve sawal paper mein nahi aate.
/// Job ke sawal (jobId) ya kitab ke apne sawal (bookId). Swipe: right = approve, left = hatao (undo ke sath).
class ReviewScreen extends StatefulWidget {
  const ReviewScreen({super.key, this.jobId, this.bookId, this.title = 'Review'})
      : assert(jobId != null || bookId != null);
  final int? jobId;
  final int? bookId;
  final String title;

  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen> {
  late AppState _s;
  late Api _api;
  bool _started = false;

  final List<Question> _items = [];
  final Set<int> _sel = {};
  final Set<int> _regen = {};
  final ScrollController _scroll = ScrollController();

  String _status = 'pending'; // pending | approved
  String _type = ''; // '' | MCQ | SHORT | LONG
  int _page = 1;
  int _pages = 1;
  int _nPending = 0;
  int _nApproved = 0;
  int _approvedMarks = 0;
  int? _target;
  bool _loading = true;
  bool _loadingMore = false;
  bool _bulkBusy = false;
  bool _selectMode = false;
  bool _changed = false;
  String? _error;
  String? _moreError;
  int _gen = 0; // purani (filter badalne se pehle ki) load ka jawab na apnayein

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.hasClients && _scroll.position.extentAfter < 500) _loadMore();
    });
  }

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
    _scroll.dispose();
    if (_changed) {
      final s = _s;
      Future.microtask(s.libraryChanged); // Home/Books ke numbers naye hon
    }
    super.dispose();
  }

  Map<String, String> _query(int page) => {
        if (widget.jobId != null) 'job': '${widget.jobId}' else 'book': '${widget.bookId}',
        'status': _status,
        if (_type.isNotEmpty) 'type': _type,
        'page': '$page',
      };

  void _readCounts(Map<String, dynamic> r) {
    _nPending = asInt(r['n_pending']);
    _nApproved = asInt(r['n_approved']);
    _approvedMarks = asInt(r['approved_marks']);
    _target = r['target_marks'] == null ? null : asInt(r['target_marks']);
    _pages = asInt(r['pages']) < 1 ? 1 : asInt(r['pages']);
  }

  List<Question> _parse(Map<String, dynamic> r) =>
      ((r['questions'] as List?) ?? const []).map((e) => Question.fromJson(Map<String, dynamic>.from(e as Map))).toList();

  Future<void> _load({bool keepList = false}) async {
    final gen = ++_gen;
    setState(() {
      _error = null;
      _moreError = null;
      if (!keepList || _items.isEmpty) _loading = true;
    });
    try {
      final r = await _api.get('review/', query: _query(1));
      if (!mounted || gen != _gen) return;
      setState(() {
        _items
          ..clear()
          ..addAll(_parse(r));
        _sel.clear();
        _page = 1;
        _readCounts(r);
        _loading = false;
      });
    } catch (e) {
      if (!mounted || gen != _gen) return;
      setState(() {
        _error = errText(e);
        _loading = false;
      });
    }
  }

  Future<void> _loadMore() async {
    if (_loadingMore || _loading || _page >= _pages) return;
    final gen = _gen;
    setState(() {
      _loadingMore = true;
      _moreError = null;
    });
    try {
      final r = await _api.get('review/', query: _query(_page + 1));
      if (!mounted || gen != _gen) return;
      final have = _items.map((q) => q.id).toSet();
      setState(() {
        _items.addAll(_parse(r).where((q) => !have.contains(q.id)));
        _page += 1;
        _readCounts(r);
        _loadingMore = false;
      });
    } catch (e) {
      if (!mounted || gen != _gen) return;
      setState(() {
        _moreError = errText(e);
        _loadingMore = false;
      });
    }
  }

  void _snack(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg)));
  }

  void _setFilter({String? status, String? type}) {
    if ((status == null || status == _status) && (type == null || type == _type)) return;
    setState(() {
      if (status != null) _status = status;
      if (type != null) _type = type;
    });
    _load();
  }

  // ------------------------------------------------------------ approve
  Future<void> _approve(Question q, {int? at, bool removed = false}) async {
    final idx = at ?? _items.indexWhere((x) => x.id == q.id);
    HapticFeedback.lightImpact();
    setState(() {
      if (!removed && idx >= 0) _items.removeAt(idx);
      if (!q.approved) {
        _nPending = (_nPending - 1).clamp(0, 1 << 30);
        _nApproved += 1;
        _approvedMarks += q.marks;
      }
    });
    try {
      await _api.post('questions/${q.id}/approve/');
      _changed = true;
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _items.insert(idx < 0 ? 0 : idx.clamp(0, _items.length), q);
        _nPending += 1;
        _nApproved = (_nApproved - 1).clamp(0, 1 << 30);
        _approvedMarks -= q.marks;
      });
      _snack('Could not approve: ${errText(e)}');
    }
  }

  // ------------------------------------------------------------ delete (undo ke sath)
  void _deleteWithUndo(Question q, {int? at, bool removed = false}) {
    final idx = at ?? _items.indexWhere((x) => x.id == q.id);
    setState(() {
      if (!removed && idx >= 0) _items.removeAt(idx);
      _sel.remove(q.id);
      if (q.approved) {
        _nApproved = (_nApproved - 1).clamp(0, 1 << 30);
        _approvedMarks -= q.marks;
      } else {
        _nPending = (_nPending - 1).clamp(0, 1 << 30);
      }
    });
    final api = _api;
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger
        .showSnackBar(SnackBar(
          content: const Text('Question removed.'),
          duration: const Duration(seconds: 5),
          action: SnackBarAction(label: 'Undo', onPressed: () {}),
        ))
        .closed
        .then((reason) async {
      if (reason == SnackBarClosedReason.action) {
        if (!mounted) return;
        setState(() {
          _items.insert(idx < 0 ? 0 : idx.clamp(0, _items.length), q);
          if (q.approved) {
            _nApproved += 1;
            _approvedMarks += q.marks;
          } else {
            _nPending += 1;
          }
        });
        return;
      }
      try {
        await api.delete('questions/${q.id}/'); // asli delete ab hota hai
        _changed = true;
      } catch (e) {
        if (!mounted) return;
        setState(() {
          _items.insert(idx < 0 ? 0 : idx.clamp(0, _items.length), q);
          if (q.approved) {
            _nApproved += 1;
            _approvedMarks += q.marks;
          } else {
            _nPending += 1;
          }
        });
        _snack('Could not remove question: ${errText(e)}');
      }
    });
  }

  // ------------------------------------------------------------ regenerate
  Future<void> _regenerate(Question q) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Make a new question?'),
        content: const Text('The AI will write a new question in place of this one (same type and marks). The new question must be approved again.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, make a new one')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _regen.add(q.id));
    try {
      final r = await _api.post('questions/${q.id}/regenerate/', timeout: const Duration(seconds: 120));
      _changed = true;
      if (!mounted) return;
      final fresh = Question.fromJson(Map<String, dynamic>.from(r['question'] as Map));
      setState(() {
        _regen.remove(q.id);
        final i = _items.indexWhere((x) => x.id == q.id);
        if (q.approved && !fresh.approved) {
          _nApproved = (_nApproved - 1).clamp(0, 1 << 30);
          _approvedMarks -= q.marks;
          _nPending += 1;
        }
        if (i >= 0) {
          if (_status == 'approved') {
            _items.removeAt(i); // ab pending hai, is list mein nahi
          } else {
            _items[i] = fresh;
          }
        }
      });
      _snack('New question made. It still needs approval.');
    } catch (e) {
      if (!mounted) return;
      setState(() => _regen.remove(q.id));
      _snack(errText(e));
    }
  }

  // ------------------------------------------------------------ bulk
  void _stopSelecting() => setState(() {
        _selectMode = false;
        _sel.clear();
      });

  void _toggle(Question q) => setState(() => _sel.contains(q.id) ? _sel.remove(q.id) : _sel.add(q.id));

  /// Sab sawal (sirf pehle 20 nahi): baqi pages pehle load hote hain, phir sab chune jate hain.
  Future<void> _selectAll() async {
    if (_bulkBusy) return;
    final gen = _gen;
    setState(() => _bulkBusy = true);
    while (mounted && gen == _gen && _page < _pages) {
      while (_loadingMore && mounted) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
      if (_page >= _pages) break;
      final before = _page;
      await _loadMore();
      if (_page == before) break; // net ya server ka masla: jitne load hue utne hi chunein
    }
    if (!mounted) return;
    setState(() {
      _bulkBusy = false;
      final ids = _items.where((q) => q.canEdit && !_regen.contains(q.id)).map((q) => q.id).toSet();
      if (_sel.containsAll(ids)) {
        _sel.clear();
      } else {
        _sel.addAll(ids);
      }
    });
    if (_page < _pages) {
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Not all questions could be loaded. Check your internet and try again.')));
    }
  }

  Future<void> _rejectSelected() async {
    final picks = _items.where((q) => _sel.contains(q.id) && q.canEdit).toList();
    if (picks.isEmpty) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Reject ${picks.length} questions?'),
        content: const Text('They will be deleted. This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, reject')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    setState(() => _bulkBusy = true);
    var failed = 0;
    for (final q in picks) {
      if (!mounted) return;
      try {
        await _api.delete('questions/${q.id}/');
        _changed = true;
      } catch (_) {
        failed++;
      }
    }
    if (!mounted) return;
    setState(() {
      _bulkBusy = false;
      _selectMode = false;
    });
    await _load(keepList: true);
    if (failed > 0) _snack('$failed questions could not be rejected. Please try again.');
  }

  Future<void> _approveSelected() async {
    final picks = _items.where((q) => _sel.contains(q.id) && !q.approved && q.canEdit).toList();
    if (picks.isEmpty) {
      _snack('Selected questions are already approved.');
      return;
    }
    setState(() => _bulkBusy = true);
    var failed = 0;
    for (final q in picks) {
      if (!mounted) return;
      try {
        await _api.post('questions/${q.id}/approve/');
        _changed = true;
        if (!mounted) return;
        setState(() {
          _items.removeWhere((x) => x.id == q.id);
          _nPending = (_nPending - 1).clamp(0, 1 << 30);
          _nApproved += 1;
          _approvedMarks += q.marks;
        });
      } catch (_) {
        failed++;
      }
    }
    if (!mounted) return;
    setState(() {
      _bulkBusy = false;
      _selectMode = false;
      _sel.clear();
    });
    await _load(keepList: true);
    if (failed > 0) _snack('$failed questions could not be approved. Please try again.');
  }

  Future<void> _approveAll() async {
    if (_nPending == 0) {
      _snack('No questions left to review.');
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.warning_amber_rounded, color: AppColors.orange, size: 36),
        title: Text('Approve $_nPending questions?'),
        content: const Text('Do not approve without checking. AI questions can contain mistakes, and once approved they can be used in papers.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Let me check first')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, approve all')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _bulkBusy = true);
    try {
      final r = await _api.post('review/bulk/', body: {
        if (widget.jobId != null) 'job': widget.jobId else 'book': widget.bookId,
        'action': 'approve_all',
        'confirm': true,
      });
      _changed = true;
      _snack('${asInt(r['changed'])} questions approved.');
      if (mounted) await _load();
    } catch (e) {
      _snack(errText(e));
    } finally {
      if (mounted) setState(() => _bulkBusy = false);
    }
  }

  // ------------------------------------------------------------ UI
  Widget _text(String t, {TextStyle? style}) =>
      looksUrdu(t) ? UrduText(t, style: style) : Text(t, style: style);

  Widget _pill(String label, {Color color = AppColors.navy}) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
        decoration: BoxDecoration(color: color.withAlpha(28), borderRadius: BorderRadius.circular(8)),
        child: Text(label, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
      );

  Widget _option(Question q, String k) {
    final v = q.options[k] ?? '';
    if (v.isEmpty) return const SizedBox.shrink();
    final right = q.correct == k;
    return Container(
      margin: const EdgeInsets.only(top: 6),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: right ? const Color(0xFFE6F6EE) : Colors.transparent,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: right ? AppColors.ok : AppColors.line),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('$k.  ', style: TextStyle(fontWeight: FontWeight.w700, color: right ? AppColors.ok : AppColors.muted)),
          Expanded(child: _text(v)),
          if (right) const Icon(Icons.check_circle_rounded, size: 18, color: AppColors.ok),
        ],
      ),
    );
  }

  Widget _card(Question q) {
    final selected = _sel.contains(q.id);
    final busy = _regen.contains(q.id);
    final meta = [
      if (q.chapterTitle.isNotEmpty) q.chapterTitle,
      if (q.sourcePages.isNotEmpty) 'Pages ${q.sourcePages}',
    ].join('  |  ');
    final card = AnimatedContainer(
      duration: const Duration(milliseconds: 150),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(kRadius),
        border: Border.all(color: selected ? AppColors.orange : Colors.transparent, width: 2),
      ),
      child: AppCard(
        onTap: (_selectMode || _sel.isNotEmpty) && q.canEdit && !_bulkBusy ? () => _toggle(q) : null,
        child: Stack(
          children: [
            Opacity(
              opacity: busy ? 0.35 : 1,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      if ((_selectMode || _sel.isNotEmpty) && q.canEdit)
                        Icon(selected ? Icons.check_box_rounded : Icons.check_box_outline_blank_rounded,
                            color: selected ? AppColors.orange : AppColors.muted),
                      _pill(qtypeLabel(q.qtype)),
                      _pill('${q.marks} marks', color: AppColors.orange),
                      _pill(levelLabel(q.difficulty), color: AppColors.muted),
                      if (q.approved) _pill('Approved', color: AppColors.ok),
                      if (!q.canEdit) _pill('View only (@${q.owner})', color: AppColors.muted),
                    ],
                  ),
                  if (meta.isNotEmpty) ...[
                    const SizedBox(height: 6),
                    Text(meta, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                  ],
                  const SizedBox(height: 10),
                  _text(q.text, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: AppColors.text)),
                  if (q.isMcq) for (final k in const ['A', 'B', 'C', 'D']) _option(q, k),
                  if (q.answerNote.isNotEmpty) ...[
                    const SizedBox(height: 10),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(color: AppColors.bg, borderRadius: BorderRadius.circular(10)),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(q.isMcq ? 'Explanation' : 'Answer / key points', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                          const SizedBox(height: 4),
                          _text(q.answerNote, style: const TextStyle(fontSize: 14)),
                        ],
                      ),
                    ),
                  ],
                  if (q.canEdit && !_selectMode && _sel.isEmpty) ...[
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 4,
                      runSpacing: 0,
                      children: [
                        if (!q.approved)
                          TextButton.icon(
                            onPressed: busy ? null : () => _approve(q),
                            icon: const Icon(Icons.check_circle_outline, size: 18),
                            label: const Text('Approve'),
                            style: TextButton.styleFrom(foregroundColor: AppColors.ok),
                          ),
                        TextButton.icon(
                          onPressed: busy ? null : () => _regenerate(q),
                          icon: const Icon(Icons.auto_awesome_outlined, size: 18),
                          label: const Text('Make new'),
                        ),
                        TextButton.icon(
                          onPressed: busy ? null : () => _deleteWithUndo(q),
                          icon: const Icon(Icons.delete_outline, size: 18),
                          label: const Text('Remove'),
                          style: TextButton.styleFrom(foregroundColor: AppColors.danger),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
            if (busy)
              const Positioned.fill(
                child: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      CircularProgressIndicator(color: AppColors.orange),
                      SizedBox(height: 10),
                      Text('Making a new question...', style: TextStyle(fontWeight: FontWeight.w600)),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    );

    Widget child = GestureDetector(
      onLongPress: q.canEdit && !busy && !_bulkBusy ? () => setState(() => _sel.add(q.id)) : null,
      child: card,
    );
    final canSwipe = q.canEdit && !busy && !_selectMode && _sel.isEmpty && !_bulkBusy;
    if (!canSwipe) return child;
    return Dismissible(
      key: ValueKey('q${q.id}'),
      direction: q.approved ? DismissDirection.endToStart : DismissDirection.horizontal,
      background: _swipeBg(Icons.check_rounded, 'Approve', AppColors.ok, Alignment.centerLeft),
      secondaryBackground: _swipeBg(Icons.delete_outline, 'Remove', AppColors.danger, Alignment.centerRight),
      onDismissed: (dir) {
        final i = _items.indexWhere((x) => x.id == q.id);
        setState(() {
          if (i >= 0) _items.removeAt(i);
        });
        if (dir == DismissDirection.startToEnd) {
          _approve(q, at: i, removed: true);
        } else {
          _deleteWithUndo(q, at: i, removed: true);
        }
      },
      child: child,
    );
  }

  Widget _swipeBg(IconData icon, String label, Color color, Alignment align) => Container(
        alignment: align,
        padding: const EdgeInsets.symmetric(horizontal: 22),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(kRadius)),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, color: Colors.white),
            const SizedBox(width: 8),
            Text(label, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
          ],
        ),
      );

  Future<void> _makePaper() async {
    if (_nApproved < 1) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Approve at least one question first before making a paper.')));
      return;
    }
    await Navigator.of(context).push<void>(MaterialPageRoute(
      builder: (_) => PaperFormScreen(
        jobId: widget.jobId,
        jobTitle: widget.title.replaceFirst('Review: ', ''),
        nApproved: _nApproved,
        approvedMarks: _approvedMarks,
        targetMarks: _target,
      ),
    ));
    _changed = true;
  }

  Widget _header() {
    final marks = _target == null ? '$_approvedMarks' : '$_approvedMarks / $_target';
    final off = _target != null && _approvedMarks != _target;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AppCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('$_nApproved of ${_nApproved + _nPending} questions approved',
                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              LinearProgressIndicator(
                value: (_nApproved + _nPending) == 0 ? 0 : _nApproved / (_nApproved + _nPending),
                minHeight: 10,
                borderRadius: BorderRadius.circular(8),
                color: AppColors.ok,
                backgroundColor: AppColors.line,
              ),
              const SizedBox(height: 8),
              Text('Approved marks: $marks${_target == null ? '' : ' (target)'}',
                  style: TextStyle(fontSize: 13, color: off ? AppColors.orange : AppColors.muted)),
            ],
          ),
        ),
        if (widget.jobId != null && _nPending == 0 && _nApproved > 0) ...[
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: _makePaper,
            icon: const Icon(Icons.description_rounded),
            label: const Text('Make paper', style: TextStyle(fontSize: 18)),
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
          ),
        ],
        const SizedBox(height: 10),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: [
            for (final f in const [['pending', 'Pending review'], ['approved', 'Approved']])
              ChoiceChip(
                label: Text(f[1]),
                selected: _status == f[0],
                selectedColor: const Color(0xFFFFE3C7),
                onSelected: (_) => _setFilter(status: f[0]),
              ),
          ],
        ),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: [
            for (final f in const [['', 'All'], ['MCQ', 'MCQ'], ['SHORT', 'Short'], ['LONG', 'Long']])
              FilterChip(
                label: Text(f[1]),
                selected: _type == f[0],
                selectedColor: const Color(0xFFDCE6F7),
                onSelected: (_) => _setFilter(type: f[0]),
              ),
          ],
        ),
        if (_status == 'pending' && _items.isNotEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 8),
            child: Text('Swipe right: approve   |   Swipe left: remove   |   Long press: select many',
                style: TextStyle(color: AppColors.muted, fontSize: 12)),
          ),
        const SizedBox(height: 10),
      ],
    );
  }

  Widget _empty() {
    if (_status == 'pending') {
      return EmptyState(
        icon: Icons.task_alt_rounded,
        title: _nApproved > 0 ? 'All questions reviewed' : 'No questions to review',
        message: _type.isEmpty ? null : 'No questions of this type left.',
        action: _nApproved > 0
            ? OutlinedButton(onPressed: () => _setFilter(status: 'approved'), child: const Text('View approved questions'))
            : null,
      );
    }
    return const EmptyState(icon: Icons.inbox_outlined, title: 'No approved questions yet', message: 'Approve questions from the pending list.');
  }

  Widget _list() {
    return RefreshIndicator(
      onRefresh: () => _load(keepList: true),
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView.builder(
            controller: _scroll,
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            itemCount: _items.length + 2,
            itemBuilder: (context, i) {
              if (i == 0) return _header();
              if (i == _items.length + 1) {
                if (_items.isEmpty) return SizedBox(height: 320, child: _empty());
                if (_loadingMore) {
                  return const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator(strokeWidth: 3)));
                }
                if (_moreError != null) {
                  return Padding(
                    padding: const EdgeInsets.all(8),
                    child: Column(children: [
                      Text(_moreError!, textAlign: TextAlign.center, style: const TextStyle(color: AppColors.danger)),
                      TextButton(onPressed: _loadMore, child: const Text('Try again')),
                    ]),
                  );
                }
                return SizedBox(height: _page < _pages ? 60 : 40);
              }
              final q = _items[i - 1];
              return Padding(padding: const EdgeInsets.only(bottom: 12), child: _card(q));
            },
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    Widget body;
    if (_loading) {
      body = const SkeletonList(count: 4);
    } else if (_error != null && _items.isEmpty) {
      body = ErrorState(message: _error!, onRetry: _load);
    } else {
      body = Stack(children: [
        _list(),
        if (_bulkBusy) const Positioned(top: 0, left: 0, right: 0, child: LinearProgressIndicator(minHeight: 4, color: AppColors.orange)),
      ]);
    }
    final selecting = _selectMode || _sel.isNotEmpty;
    return PopScope(
      canPop: !selecting,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && selecting) _stopSelecting();
      },
      child: Scaffold(
        appBar: selecting
            ? AppBar(
                leading: IconButton(icon: const Icon(Icons.close), onPressed: _bulkBusy ? null : _stopSelecting),
                title: Text('${_sel.length} selected'),
                actions: [
                  IconButton(tooltip: 'Select all', icon: const Icon(Icons.select_all), onPressed: _bulkBusy ? null : _selectAll),
                ],
              )
            : AppBar(
                title: Text(widget.title),
                actions: [
                  IconButton(
                    tooltip: 'Select multiple',
                    icon: const Icon(Icons.checklist_rounded),
                    onPressed: _items.isEmpty || _bulkBusy ? null : () => setState(() => _selectMode = true),
                  ),
                  PopupMenuButton<String>(
                    onSelected: (v) {
                      if (v == 'all') _approveAll();
                      if (v == 'paper') _makePaper();
                    },
                    itemBuilder: (_) => [
                      const PopupMenuItem(value: 'all', child: Text('Approve all remaining')),
                      if (widget.jobId != null) const PopupMenuItem(value: 'paper', child: Text('Make paper')),
                    ],
                  ),
                ],
              ),
        body: body,
        bottomNavigationBar: !selecting
            ? null
            : SafeArea(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(children: [
                    Expanded(
                      child: OutlinedButton.icon(
                        onPressed: _bulkBusy || _sel.isEmpty ? null : _rejectSelected,
                        icon: const Icon(Icons.delete_outline),
                        label: const Text('Reject'),
                        style: OutlinedButton.styleFrom(foregroundColor: AppColors.danger),
                      ),
                    ),
                    if (_status == 'pending') ...[
                      const SizedBox(width: 12),
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: _bulkBusy || _sel.isEmpty ? null : _approveSelected,
                          icon: const Icon(Icons.check_rounded),
                          label: const Text('Approve'),
                        ),
                      ),
                    ],
                  ]),
                ),
              ),
      ),
    );
  }
}
