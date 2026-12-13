import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'question_view.dart';

/// Paper ke liye sawal chunna. swap != null ho to usi qisam ke sawal se badalna (ek tap par pop(true));
/// warna add: sawal ek ek karke lagte rehte hain, wapas jane par pop(true) agar kuch laga.
class PaperPickScreen extends StatefulWidget {
  const PaperPickScreen({super.key, required this.paperId, this.swap});
  final int paperId;
  final Question? swap;

  @override
  State<PaperPickScreen> createState() => _PaperPickScreenState();
}

class _PaperPickScreenState extends State<PaperPickScreen> {
  late AppState _s;
  bool _started = false;
  final List<Question> _items = [];
  List<Map<String, dynamic>> _chapters = [];
  String _type = '';
  String _chapter = ''; // '' | 'none' | id
  String _q = '';
  final _search = TextEditingController();
  Timer? _debounce;
  final _scroll = ScrollController();
  int _page = 1;
  int _pages = 1;
  int _total = 0;
  bool _loading = true;
  bool _loadingMore = false;
  bool _changed = false;
  int? _busyId;
  String? _error;
  int _req = 0;

  bool get _isSwap => widget.swap != null;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.hasClients && _scroll.position.extentAfter < 400) _loadMore();
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_load);
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Map<String, String> _query(int page) => {
        'page': '$page',
        if (_isSwap) 'swap': '${widget.swap!.id}' else if (_type.isNotEmpty) 'type': _type,
        if (_chapter.isNotEmpty) 'chapter': _chapter,
        if (_q.isNotEmpty) 'q': _q,
      };

  void _apply(Map<String, dynamic> r, {required bool replace}) {
    final list = ((r['questions'] as List?) ?? const []).map((e) => Question.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    if (replace) {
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
    _chapters = ((r['chapters'] as List?) ?? const []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
  }

  Future<void> _load() async {
    if (!mounted) return;
    final req = ++_req;
    setState(() {
      _error = null;
      _loading = true;
    });
    try {
      final r = await _s.api.get('papers/${widget.paperId}/candidates/', query: _query(1));
      if (!mounted || req != _req) return;
      setState(() {
        _apply(r, replace: true);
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
    if (_loadingMore || _loading || _page >= _pages) return;
    final req = _req;
    setState(() => _loadingMore = true);
    try {
      final r = await _s.api.get('papers/${widget.paperId}/candidates/', query: _query(_page + 1));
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

  Future<void> _choose(Question q) async {
    if (_busyId != null) return;
    setState(() => _busyId = q.id);
    try {
      if (_isSwap) {
        await _s.api.post('papers/${widget.paperId}/questions/${widget.swap!.id}/swap/', body: {'new_id': q.id});
        if (mounted) Navigator.of(context).pop(true);
        return;
      }
      await _s.api.post('papers/${widget.paperId}/add/', body: {'question_id': q.id});
      if (!mounted) return;
      setState(() {
        _changed = true;
        _items.removeWhere((x) => x.id == q.id);
        if (_total > 0) _total -= 1;
      });
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(const SnackBar(content: Text('Sawal paper mein shamil ho gaya.')));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _busyId = null);
    }
  }

  Widget _filters() {
    return SizedBox(
      height: 46,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        children: [
          if (!_isSwap)
            for (final f in const [['', 'Sab'], ['MCQ', 'MCQ'], ['SHORT', 'Short'], ['LONG', 'Long']])
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: Center(
                  child: ChoiceChip(
                    label: Text(f[1]),
                    selected: _type == f[0],
                    selectedColor: const Color(0xFFFFE3C7),
                    onSelected: (_) {
                      setState(() => _type = f[0]);
                      _load();
                    },
                  ),
                ),
              ),
          if (_chapters.isNotEmpty)
            Center(
              child: PopupMenuButton<String>(
                onSelected: (v) {
                  setState(() => _chapter = v);
                  _load();
                },
                itemBuilder: (_) => [
                  const PopupMenuItem(value: '', child: Text('Sab chapters')),
                  const PopupMenuItem(value: 'none', child: Text('Bina chapter')),
                  for (final c in _chapters) PopupMenuItem(value: '${c['id']}', child: Text('${c['title']}')),
                ],
                child: Chip(
                  backgroundColor: _chapter.isNotEmpty ? const Color(0xFFFFE3C7) : Colors.white,
                  side: BorderSide(color: _chapter.isNotEmpty ? AppColors.orange : AppColors.line),
                  label: const Row(mainAxisSize: MainAxisSize.min, children: [Text('Chapter'), Icon(Icons.arrow_drop_down, size: 20)]),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _card(Question q) {
    final busy = _busyId == q.id;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          QuestionView(q: q),
          const SizedBox(height: 10),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton.icon(
              onPressed: _busyId != null ? null : () => _choose(q),
              icon: busy
                  ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                  : Icon(_isSwap ? Icons.swap_horiz_rounded : Icons.add_rounded),
              label: Text(_isSwap ? 'Isse badlein' : 'Paper mein lagayein'),
            ),
          ),
        ],
      ),
    );
  }

  Widget _body() {
    if (_loading && _items.isEmpty) return const SkeletonList(count: 4);
    if (_error != null && _items.isEmpty) return ErrorState(message: _error!, onRetry: _load);
    if (_items.isEmpty) {
      return EmptyState(
        icon: Icons.search_off_rounded,
        title: 'Koi sawal nahi mila',
        message: _isSwap
            ? 'Is qisam ka koi aur approved sawal maujood nahi. Pehle review mein sawal approve karein.'
            : 'Sirf approved sawal (isi subject ke, jo paper mein pehle se nahi) yahan aate hain.',
      );
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
        itemCount: _items.length + 1,
        separatorBuilder: (_, __) => const SizedBox(height: 10),
        itemBuilder: (context, i) {
          if (i == _items.length) {
            return Padding(
              padding: const EdgeInsets.all(12),
              child: Center(
                child: _loadingMore
                    ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2.5))
                    : Text('$_total sawal', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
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
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.of(context).pop(_changed);
      },
      child: Scaffold(
        appBar: AppBar(title: Text(_isSwap ? 'Sawal badlein' : 'Sawal shamil karein')),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                  child: TextField(
                    controller: _search,
                    onChanged: (v) {
                      setState(() {});
                      _onSearch(v);
                    },
                    decoration: InputDecoration(
                      hintText: 'Sawal dhoondhein',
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
                  ),
                ),
                _filters(),
                Expanded(child: _body()),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
