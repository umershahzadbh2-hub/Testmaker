import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_edit.dart';
import 'paper_form.dart';
import 'question_view.dart';

/// Papers tab: apne papers (admin: school ke sab), search, naya paper (khud ya AI ke sawalon se).
class PapersTab extends StatefulWidget {
  const PapersTab({super.key});

  @override
  State<PapersTab> createState() => _PapersTabState();
}

class _PapersTabState extends State<PapersTab> {
  late AppState _s;
  bool _started = false;

  List<Subject> _subjects = [];
  int? _sid;
  String _q = '';
  final _search = TextEditingController();
  Timer? _debounce;
  final _scroll = ScrollController();

  final List<PaperInfo> _items = [];
  int _page = 1;
  int _pages = 1;
  int _total = 0;
  bool _loading = true;
  bool _loadingMore = false;
  bool _offline = false;
  String? _error;
  int _req = 0;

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
        if (_q.isNotEmpty) 'q': _q,
      };

  void _apply(Map<String, dynamic> r, {required bool replace}) {
    final list = ((r['papers'] as List?) ?? const []).map((e) => PaperInfo.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    if (replace) {
      _items
        ..clear()
        ..addAll(list);
    } else {
      final have = _items.map((p) => p.id).toSet();
      _items.addAll(list.where((p) => !have.contains(p.id)));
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
      final r = await _s.getCached('papers:${_sid ?? 0}:$_q', 'papers/', query: _query(1));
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
      final r = await _s.api.get('papers/', query: _query(_page + 1));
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

  Future<void> _open(PaperInfo p) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => PaperEditScreen(paperId: p.id)));
    if (mounted) _load();
  }

  Future<void> _new() async {
    final how = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.auto_awesome_rounded, color: AppColors.orange),
              title: const Text('From AI questions'),
              subtitle: const Text('A paper from approved questions after review'),
              onTap: () => Navigator.pop(ctx, 'job'),
            ),
            ListTile(
              leading: const Icon(Icons.edit_note_rounded, color: AppColors.navy),
              title: const Text('Build it yourself'),
              subtitle: const Text('Pick questions from the question bank'),
              onTap: () => Navigator.pop(ctx, 'self'),
            ),
          ],
        ),
      ),
    );
    if (!mounted || how == null) return;
    if (how == 'self') {
      if (_subjects.isEmpty) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(_s.isAdmin ? 'Create a subject from the Books tab first.' : 'The school admin has not created any subject yet.'),
        ));
        return;
      }
      await Navigator.of(context).push<void>(MaterialPageRoute(
          builder: (_) => PaperFormScreen(subjects: _subjects, defaultSubjectId: _sid)));
    } else {
      final job = await showModalBottomSheet<JobInfo>(
        context: context,
        isScrollControlled: true,
        showDragHandle: true,
        builder: (_) => const _JobPickSheet(),
      );
      if (!mounted || job == null) return;
      await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => PaperFormScreen(jobId: job.id, jobTitle: job.bookTitle)));
    }
    if (mounted) {
      _s.libraryChanged();
    }
  }

  Widget _subjectChip() {
    final name = _sid == null ? 'All' : _subjects.firstWhere((s) => s.id == _sid, orElse: () => Subject(id: 0, name: 'All')).name;
    return PopupMenuButton<int>(
      onSelected: (v) {
        setState(() => _sid = v == 0 ? null : v);
        _load();
      },
      itemBuilder: (_) => [
        const PopupMenuItem(value: 0, child: Text('All')),
        for (final s in _subjects) PopupMenuItem(value: s.id, child: Text(s.name)),
      ],
      child: Chip(
        backgroundColor: _sid != null ? const Color(0xFFFFE3C7) : Colors.white,
        side: BorderSide(color: _sid != null ? AppColors.orange : AppColors.line),
        label: Row(mainAxisSize: MainAxisSize.min, children: [Text('Subject: $name'), const Icon(Icons.arrow_drop_down, size: 20)]),
      ),
    );
  }

  Widget _card(PaperInfo p) {
    final meta = [
      if (p.subjectName.isNotEmpty) p.subjectName,
      if (p.className.isNotEmpty) p.className,
      if ((p.examDate ?? '').isNotEmpty) fmtDate(p.examDate) else fmtDate(p.created),
    ].join('  |  ');
    return AppCard(
      onTap: () => _open(p),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(color: AppColors.navy.withAlpha(28), borderRadius: BorderRadius.circular(12)),
            child: const Icon(Icons.description_rounded, color: AppColors.navy),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                smartText(p.title, style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 2),
                Text(meta, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                const SizedBox(height: 6),
                Wrap(spacing: 6, runSpacing: 4, children: [
                  pill('${p.nQuestions} questions'),
                  pill('${p.totalMarks} marks', color: AppColors.orange),
                  if (p.differs && p.targetMarks != null) pill('Target ${p.targetMarks}', color: AppColors.danger),
                  if (_s.isAdmin && p.owner.isNotEmpty) pill('@${p.owner}', color: AppColors.muted),
                ]),
              ],
            ),
          ),
          const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
        ],
      ),
    );
  }

  Widget _emptyBody() {
    if (_q.isNotEmpty || _sid != null) {
      return const EmptyState(icon: Icons.search_off_rounded, title: 'No papers found', message: 'Try changing the search or filter.');
    }
    return EmptyState(
      icon: Icons.description_outlined,
      title: 'No papers yet',
      message: 'Make a paper from approved questions.',
      action: FilledButton(onPressed: _new, child: const Text('New paper')),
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
                          : Text('Total $_total papers', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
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
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _new,
        backgroundColor: AppColors.orange,
        foregroundColor: Colors.white,
        icon: const Icon(Icons.add_rounded),
        label: const Text('New paper'),
      ),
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
                  textInputAction: TextInputAction.search,
                  decoration: InputDecoration(
                    hintText: 'Search papers',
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
              if (_subjects.length > 1)
                SizedBox(
                  height: 46,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    children: [Center(child: _subjectChip())],
                  ),
                ),
              if (_offline) const Padding(padding: EdgeInsets.fromLTRB(16, 8, 16, 0), child: OfflineBanner()),
              Expanded(child: _list()),
            ],
          ),
        ),
      ),
    );
  }
}

/// AI ki mukammal jobs (jin ke sawal bane) mein se ek chunna.
class _JobPickSheet extends StatefulWidget {
  const _JobPickSheet();

  @override
  State<_JobPickSheet> createState() => _JobPickSheetState();
}

class _JobPickSheetState extends State<_JobPickSheet> {
  bool _started = false;
  bool _loading = true;
  String? _error;
  List<JobInfo> _jobs = [];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      Future.microtask(_load);
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await AppScope.of(context).api.get('jobs/');
      final list = ((r['jobs'] as List?) ?? const []).map((e) => JobInfo.fromJson(Map<String, dynamic>.from(e as Map))).where((j) => j.canReview).toList();
      if (!mounted) return;
      setState(() {
        _jobs = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = errText(e);
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    Widget body;
    if (_loading) {
      body = const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator()));
    } else if (_error != null) {
      body = ErrorState(message: _error!, onRetry: _load);
    } else if (_jobs.isEmpty) {
      body = const EmptyState(
        icon: Icons.auto_awesome_outlined,
        title: 'No requests yet',
        message: 'Pick a book from the Books tab and generate questions first.',
      );
    } else {
      body = ListView(
        shrinkWrap: true,
        children: [
          for (final j in _jobs)
            ListTile(
              leading: const Icon(Icons.auto_awesome_rounded, color: AppColors.orange),
              title: Text(j.bookTitle, maxLines: 1, overflow: TextOverflow.ellipsis),
              subtitle: Text('${j.made} questions  |  ${jobStatusLabel(j.status)}'),
              onTap: () => Navigator.pop(context, j),
            ),
        ],
      );
    }
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.7),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Align(alignment: Alignment.centerLeft, child: Text('Make a paper from which request?', style: Theme.of(context).textTheme.titleMedium)),
            ),
            Flexible(child: body),
          ],
        ),
      ),
    );
  }
}
