import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'question_detail.dart';
import 'past_paper.dart';
import 'question_view.dart';

/// Sawal tab: school ka shared question bank (dhoondhna, filter).
class BankTab extends StatefulWidget {
  const BankTab({super.key});

  @override
  State<BankTab> createState() => _BankTabState();
}

class _BankTabState extends State<BankTab> {
  late AppState _s;
  bool _started = false;

  List<Subject> _subjects = [];
  int? _sid;
  String _type = '';
  String _level = '';
  String _approved = ''; // '' | '1' | '0'
  bool _mine = false;
  String _q = '';
  final _search = TextEditingController();
  Timer? _debounce;
  final _scroll = ScrollController();

  final List<Question> _items = [];
  int _page = 1;
  int _pages = 1;
  int _total = 0;
  bool _loading = true;
  bool _loadingMore = false;
  bool _offline = false;
  String? _error;
  int _req = 0;
  bool _selectMode = false;
  bool _bulkBusy = false;
  final _sel = <int>{};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _s.libraryTick.addListener(_load);
      _scroll.addListener(() {
        if (_scroll.hasClients && _scroll.position.extentAfter < 400) _loadMore();
      });
      Future.microtask(_load);
    }
  }

  @override
  void dispose() {
    _s.libraryTick.removeListener(_load);
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Map<String, String> _query(int page) => {
        'page': '$page',
        if (_sid != null) 'subject': '$_sid',
        if (_type.isNotEmpty) 'type': _type,
        if (_level.isNotEmpty) 'level': _level,
        if (_approved.isNotEmpty) 'approved': _approved,
        if (_mine) 'mine': '1',
        if (_q.isNotEmpty) 'q': _q,
      };

  void _apply(Map<String, dynamic> r, {required bool replace}) {
    final list = ((r['questions'] as List?) ?? const []).map((e) => Question.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    if (replace) {
      _sel.retainAll(list.map((q) => q.id).toSet());
      _items
        ..clear()
        ..addAll(list);
    } else {
      final have = _items.map((q) => q.id).toSet();
      _items.addAll(list.where((q) => !have.contains(q.id)));
    }
    _page = asInt(r['page']);
    _pages = asInt(r['pages']) < 1 ? 1 : asInt(r['pages']);
    _total = asInt(r['total']);
    final subs = r['subjects'] as List?;
    if (subs != null) {
      _subjects = subs.map((e) => Subject.fromJson(Map<String, dynamic>.from(e as Map))).toList();
      if (_sid != null && !_subjects.any((x) => x.id == _sid)) _sid = null;
    }
  }

  Future<void> _load() async {
    if (!mounted) return;
    final req = ++_req;
    setState(() {
      _error = null;
      if (_items.isEmpty) _loading = true;
    });
    try {
      final key = 'bank:${_sid ?? 0}:$_type:$_level:$_approved:${_mine ? 1 : 0}:$_q';
      final r = await _s.getCached(key, 'questions/', query: _query(1));
      if (!mounted || req != _req) return;
      setState(() {
        _apply(r.data, replace: true);
        _offline = r.offline;
        _loading = false;
      });
    } catch (e) {
      if (!mounted || req != _req) return;
      setState(() {
        _error = errText(e);
        _loading = false;
      });
    }
  }

  Future<void> _loadMore() async {
    if (_loadingMore || _loading || _offline || _page >= _pages) return;
    final req = _req;
    setState(() => _loadingMore = true);
    try {
      final r = await _s.api.get('questions/', query: _query(_page + 1));
      if (!mounted || req != _req) return;
      setState(() => _apply(r, replace: false));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _loadingMore = false);
    }
  }

  void _onSearch(String v) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), () {
      final t = v.trim();
      if (t == _q) return;
      _q = t;
      _load();
    });
  }

  void _filter(VoidCallback change) {
    setState(change);
    _load();
  }

  Future<void> _openDetail(Question q) async {
    final changed = await Navigator.of(context).push<bool>(MaterialPageRoute(
        builder: (_) => QuestionDetailScreen(question: q, subjects: _subjects)));
    if (changed == true) {
      _s.libraryChanged(); // Home ke numbers + yeh list
    }
  }

  void _stopSelecting() => setState(() {
        _selectMode = false;
        _sel.clear();
      });

  void _toggle(Question q) {
    if (!q.canEdit || _bulkBusy) return;
    setState(() {
      _selectMode = true;
      _sel.contains(q.id) ? _sel.remove(q.id) : _sel.add(q.id);
    });
  }

  /// Sab sawal (sirf pehle 20 nahi): baqi pages pehle load hote hain, phir sab chune jate hain.
  Future<void> _selectAll() async {
    if (_bulkBusy) return;
    final req = _req;
    setState(() => _bulkBusy = true);
    while (mounted && req == _req && _page < _pages && !_offline) {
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
      final ids = _items.where((q) => q.canEdit).map((q) => q.id).toSet();
      _sel.containsAll(ids) ? _sel.clear() : _sel.addAll(ids);
    });
    if (_page < _pages) {
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Not all questions could be loaded. Check your internet and try again.')));
    }
  }

  Future<void> _bulk({required bool reject}) async {
    final picks = _items.where((q) => _sel.contains(q.id) && q.canEdit && (reject || !q.approved)).toList();
    final messenger = ScaffoldMessenger.of(context);
    if (picks.isEmpty) {
      messenger.showSnackBar(const SnackBar(content: Text('Selected questions are already approved.')));
      return;
    }
    if (reject) {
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
    }
    setState(() => _bulkBusy = true);
    var failed = 0;
    for (final q in picks) {
      try {
        if (reject) {
          await _s.api.delete('questions/${q.id}/');
        } else {
          await _s.api.post('questions/${q.id}/approve/');
        }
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
    messenger.showSnackBar(SnackBar(
        content: Text('${picks.length - failed} ${reject ? 'rejected' : 'approved'}${failed > 0 ? ', $failed failed' : ''}.')));
    _s.libraryChanged(); // list aur Home ke numbers naye hon
  }

  Widget _selectBar() {
    if (!_selectMode) {
      return Align(
        alignment: Alignment.centerRight,
        child: TextButton.icon(
          onPressed: _items.any((q) => q.canEdit) && !_offline ? () => setState(() => _selectMode = true) : null,
          icon: const Icon(Icons.checklist_rounded),
          label: const Text('Select multiple'),
        ),
      );
    }
    return Row(
      children: [
        IconButton(icon: const Icon(Icons.close), onPressed: _bulkBusy ? null : _stopSelecting),
        Expanded(child: Text('${_sel.length} selected', style: const TextStyle(fontWeight: FontWeight.w700))),
        TextButton(onPressed: _bulkBusy ? null : _selectAll, child: Text(_bulkBusy ? 'Loading...' : 'Select all ($_total)')),
        const SizedBox(width: 8),
      ],
    );
  }

  Widget _actionBar() => SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: _bulkBusy
              ? const LinearProgressIndicator()
              : Row(children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: _sel.isEmpty ? null : () => _bulk(reject: true),
                      icon: const Icon(Icons.delete_outline),
                      label: const Text('Reject'),
                      style: OutlinedButton.styleFrom(foregroundColor: AppColors.danger),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: _sel.isEmpty ? null : () => _bulk(reject: false),
                      icon: const Icon(Icons.check_rounded),
                      label: const Text('Approve'),
                    ),
                  ),
                ]),
        ),
      );

  Widget _menuChip(String label, String shown, List<List<String>> options, String current, ValueChanged<String> onPick) {
    final active = current.isNotEmpty;
    return PopupMenuButton<String>(
      onSelected: onPick,
      itemBuilder: (_) => [for (final o in options) PopupMenuItem(value: o[0], child: Text(o[1]))],
      child: Chip(
        backgroundColor: active ? const Color(0xFFFFE3C7) : Colors.white,
        side: BorderSide(color: active ? AppColors.orange : AppColors.line),
        label: Row(
          mainAxisSize: MainAxisSize.min,
          children: [Text('$label: $shown'), const Icon(Icons.arrow_drop_down, size: 20)],
        ),
      ),
    );
  }

  String _name(List<List<String>> opts, String v) => opts.firstWhere((o) => o[0] == v, orElse: () => ['', 'All'])[1];

  Widget _filters() {
    const types = [['', 'All'], ['MCQ', 'MCQ'], ['SHORT', 'Short'], ['LONG', 'Long']];
    const levels = [['', 'All'], ['E', 'Easy'], ['M', 'Medium'], ['H', 'Hard']];
    const states = [['', 'All'], ['1', 'Approved'], ['0', 'Pending review']];
    final subs = [['', 'All'], for (final s in _subjects) ['${s.id}', s.name]];
    final sShown = _sid == null ? 'All' : _name(subs, '$_sid');
    return SizedBox(
      height: 46,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        children: [
          for (final w in [
            _menuChip('Type', _name(types, _type), types, _type, (v) => _filter(() => _type = v)),
            _menuChip('Difficulty', _name(levels, _level), levels, _level, (v) => _filter(() => _level = v)),
            _menuChip('Status', _name(states, _approved), states, _approved, (v) => _filter(() => _approved = v)),
            _menuChip('Subject', sShown, subs, _sid == null ? '' : '$_sid', (v) => _filter(() => _sid = v.isEmpty ? null : int.tryParse(v))),
            FilterChip(
              label: const Text('My questions'),
              selected: _mine,
              selectedColor: const Color(0xFFFFE3C7),
              onSelected: (v) => _filter(() => _mine = v),
            ),
          ])
            Padding(padding: const EdgeInsets.only(right: 8), child: Center(child: w)),
        ],
      ),
    );
  }

  Widget _card(Question q) {
    final card = AppCard(
      onTap: _selectMode ? () => _toggle(q) : () => _openDetail(q),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          QuestionView(q: q, compact: true),
          const SizedBox(height: 8),
          Row(
            children: [
              if (_selectMode && q.canEdit)
                Icon(_sel.contains(q.id) ? Icons.check_box_rounded : Icons.check_box_outline_blank_rounded,
                    color: _sel.contains(q.id) ? AppColors.orange : AppColors.muted)
              else
                Icon(q.canEdit ? Icons.edit_note_rounded : Icons.visibility_outlined, size: 16, color: AppColors.muted),
              const SizedBox(width: 6),
              Expanded(child: Text(q.canEdit ? 'Your question' : '@${q.owner} (view only)', style: const TextStyle(color: AppColors.muted, fontSize: 12))),
              const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
            ],
          ),
        ],
      ),
    );
    return GestureDetector(onLongPress: _offline ? null : () => _toggle(q), child: card);
  }

  Widget _emptyBody() {
    final filtered = _q.isNotEmpty || _sid != null || _type.isNotEmpty || _level.isNotEmpty || _approved.isNotEmpty || _mine;
    if (filtered) {
      return const EmptyState(icon: Icons.search_off_rounded, title: 'No questions found', message: 'Try changing the search or filter.');
    }
    return EmptyState(
      icon: Icons.quiz_outlined,
      title: 'The question bank is empty',
      message: 'Make a paper from the Papers tab and the AI questions will appear here.',
    );
  }

  Widget _list() {
    if (_loading && _items.isEmpty) return const SkeletonList();
    if (_error != null && _items.isEmpty) return ErrorState(message: _error!, onRetry: _load);
    return RefreshIndicator(
      onRefresh: _load,
      child: _items.isEmpty
          ? ListView(physics: const AlwaysScrollableScrollPhysics(), children: [SizedBox(height: 380, child: _emptyBody())])
          : ListView.separated(
              controller: _scroll,
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
              itemCount: _items.length + 1,
              separatorBuilder: (_, __) => const SizedBox(height: 10),
              itemBuilder: (context, i) {
                if (i == _items.length) {
                  return Padding(
                    padding: const EdgeInsets.all(12),
                    child: Center(
                      child: _loadingMore
                          ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2.5))
                          : Text('Total $_total questions', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                    ),
                  );
                }
                return _card(_items[i]);
              },
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.transparent,
      bottomNavigationBar: _selectMode ? _actionBar() : null,
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                child: Row(children: [
                  Expanded(child: TextField(
                  controller: _search,
                  onChanged: (v) {
                    setState(() {});
                    _onSearch(v);
                  },
                  textInputAction: TextInputAction.search,
                  decoration: InputDecoration(
                    hintText: 'Search questions',
                    prefixIcon: const Icon(Icons.search),
                    suffixIcon: _search.text.isEmpty
                        ? null
                        : IconButton(
                            icon: const Icon(Icons.close),
                            onPressed: () {
                              _search.clear();
                              _onSearch('');
                              setState(() {});
                            },
                          ),
                  ),
                )),
                  IconButton(
                    tooltip: 'Questions from a past paper',
                    icon: const Icon(Icons.document_scanner_outlined),
                    onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PastPaperScreen())),
                  ),
                ]),
              ),
              _filters(),
              if (_offline)
                const Padding(padding: EdgeInsets.fromLTRB(16, 8, 16, 0), child: OfflineBanner()),
              _selectBar(),
              Expanded(child: _list()),
            ],
          ),
        ),
      ),
    );
  }
}
