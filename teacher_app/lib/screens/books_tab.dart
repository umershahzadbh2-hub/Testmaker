import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'book_detail.dart';
import 'scan_drafts.dart';
import 'subjects_sheet.dart';
import 'upload_book.dart';

/// Books tab: Global / School / My Books, subject aur class filter, search, PDF upload.
class BooksTab extends StatefulWidget {
  const BooksTab({super.key});

  @override
  State<BooksTab> createState() => _BooksTabState();
}

class _BooksTabState extends State<BooksTab> {
  late AppState _s;
  bool _started = false;

  String _scope = 'school';
  bool _tabChosen = false; // user ne khud tab chuna?
  List<String> _subjects = [];
  List<String> _classes = [];
  String? _subject;
  String? _class;
  String _q = '';
  final _search = TextEditingController();
  Timer? _debounce;
  final _scroll = ScrollController();

  List<Book> _books = [];
  int _page = 1;
  int _pages = 1;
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
      _s.libraryTick.addListener(_loadBooks);
      _scroll.addListener(_onScroll);
      Future.microtask(_loadBooks);
    }
  }

  @override
  void dispose() {
    _s.libraryTick.removeListener(_loadBooks);
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Map<String, String> _query(int page) {
    final q = <String, String>{'page': '$page', 'scope': _scope};
    if (_subject != null) q['subject_name'] = _subject!;
    if (_class != null) q['class'] = _class!;
    if (_q.isNotEmpty) q['q'] = _q;
    return q;
  }

  void _apply(Map<String, dynamic> d, {required bool replace}) {
    final list = (d['books'] as List).map((e) => Book.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    _books = replace ? list : [..._books, ...list];
    _page = asInt(d['page']);
    _pages = asInt(d['pages']);
    final f = (d['filters'] as Map?) ?? const {};
    _subjects = [for (final e in (f['subjects'] as List?) ?? const []) '$e'];
    _classes = [for (final e in (f['classes'] as List?) ?? const []) '$e'];
  }

  /// Pehli dafa: jis tab mein kitab ho wahi kholo (web jaisa: school, global, meri).
  String? _betterTab(Map<String, dynamic> d) {
    final counts = d['tab_counts'];
    if (_tabChosen || counts is! Map || asInt(counts[_scope]) > 0) return null;
    for (final s in const ['school', 'global', 'personal']) {
      if (asInt(counts[s]) > 0) return s;
    }
    return null;
  }

  Future<void> _loadBooks() async {
    final req = ++_req;
    setState(() {
      _error = null;
      if (_books.isEmpty) _loading = true;
    });
    try {
      final r = await _s.getCached('books:$_scope:${_subject ?? ''}:${_class ?? ''}:$_q', 'books/', query: _query(1));
      if (!mounted || req != _req) return;
      final other = _betterTab(r.data);
      if (other != null) {
        _scope = other;
        return _loadBooks();
      }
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

  void _onScroll() {
    if (_scroll.hasClients && _scroll.position.pixels > _scroll.position.maxScrollExtent - 300) _loadMore();
  }

  Future<void> _loadMore() async {
    if (_loadingMore || _loading || _offline || _page >= _pages) return;
    final req = _req;
    setState(() => _loadingMore = true);
    try {
      final r = await _s.api.get('books/', query: _query(_page + 1));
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
      _loadBooks();
    });
  }

  void _pickTab(String scope) {
    _tabChosen = true;
    if (_scope == scope) return;
    setState(() {
      _scope = scope;
      _subject = null;
      _class = null;
      _books = [];
      _offline = false;
    });
    _loadBooks();
  }

  void _pickSubject(String? name) {
    if (_subject == name) return;
    setState(() => _subject = name);
    _loadBooks();
  }

  void _pickClass(String name) {
    final next = name.isEmpty ? null : name;
    if (_class == next) return;
    setState(() => _class = next);
    _loadBooks();
  }

  Future<void> _openUpload() async {
    final ok = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => const UploadBookScreen()));
    if (ok == true) {
      _s.libraryChanged();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Book uploaded.')));
    }
  }

  Future<void> _addBook() async {
    final choice = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
                leading: const Icon(Icons.picture_as_pdf_rounded),
                title: const Text('Upload PDF'),
                onTap: () => Navigator.pop(ctx, 'pdf')),
            ListTile(
                leading: const Icon(Icons.document_scanner_rounded),
                title: const Text('Scan with camera'),
                onTap: () => Navigator.pop(ctx, 'scan')),
            ListTile(
                leading: const Icon(Icons.pending_actions_rounded),
                title: const Text('Unfinished scans'),
                onTap: () => Navigator.pop(ctx, 'drafts')),
          ],
        ),
      ),
    );
    if (!mounted || choice == null) return;
    if (choice == 'pdf') return _openUpload();
    await Navigator.of(context).push<void>(MaterialPageRoute(
        builder: (_) => choice == 'scan' ? const UploadBookScreen(scan: true) : const ScanDraftsScreen()));
    _s.libraryChanged();
  }

  Future<void> _openBook(Book b) async {
    final deleted = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => BookDetailScreen(bookId: b.id)));
    if (deleted == true) _s.libraryChanged();
  }

  void _manageSubjects() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const SubjectsSheet(),
    );
  }

  Widget _emptyBody() {
    if (_q.isNotEmpty || _subject != null || _class != null) {
      return const EmptyState(icon: Icons.search_off_rounded, title: 'No books found', message: 'Try changing the search or filters.');
    }
    final canUpload = _scope == 'personal' || (_scope == 'school' && _s.isAdmin);
    final message = switch (_scope) {
      'global' => 'No books in the global library yet.',
      'school' => _s.isAdmin ? 'Upload a book PDF for your school.' : 'Books will appear here once the school admin uploads them.',
      _ => 'Upload your own book PDF.',
    };
    return EmptyState(
      icon: Icons.menu_book_outlined,
      title: 'No books yet',
      message: message,
      action: canUpload ? FilledButton(onPressed: _openUpload, child: const Text('Upload book')) : null,
    );
  }

  Widget _list() {
    if (_loading && _books.isEmpty) return const SkeletonList();
    if (_error != null && _books.isEmpty) return ErrorState(message: _error!, onRetry: _loadBooks);
    return RefreshIndicator(
      onRefresh: _loadBooks,
      child: _books.isEmpty
          ? ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              children: [SizedBox(height: 380, child: _emptyBody())],
            )
          : ListView.separated(
              controller: _scroll,
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
              itemCount: _books.length + (_loadingMore ? 1 : 0),
              separatorBuilder: (_, __) => const SizedBox(height: 10),
              itemBuilder: (context, i) {
                if (i >= _books.length) {
                  return const Padding(
                    padding: EdgeInsets.all(16),
                    child: Center(child: SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2.5))),
                  );
                }
                return _BookCard(book: _books[i], onTap: () => _openBook(_books[i]));
              },
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final admin = AppScope.of(context).isAdmin;
    return Scaffold(
      backgroundColor: Colors.transparent,
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _addBook,
        backgroundColor: AppColors.orange,
        foregroundColor: Colors.white,
        icon: const Icon(Icons.upload_file_rounded),
        label: const Text('Add book'),
      ),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                child: SizedBox(
                  width: double.infinity,
                  child: SegmentedButton<String>(
                    showSelectedIcon: false,
                    segments: [
                      const ButtonSegment(value: 'global', label: Text('Global')),
                      const ButtonSegment(value: 'school', label: Text('School')),
                      ButtonSegment(value: 'personal', label: Text(admin ? 'My & Teachers' : 'My Books')),
                    ],
                    selected: {_scope},
                    onSelectionChanged: (v) => _pickTab(v.first),
                  ),
                ),
              ),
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
                    hintText: 'Search books',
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
              SizedBox(
                height: 48,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  children: [
                    if (_classes.isNotEmpty || _class != null)
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: PopupMenuButton<String>(
                          onSelected: _pickClass,
                          itemBuilder: (_) => [
                            const PopupMenuItem(value: '', child: Text('All classes')),
                            for (final c in _classes) PopupMenuItem(value: c, child: Text('Class $c')),
                          ],
                          child: Chip(
                            avatar: const Icon(Icons.arrow_drop_down, size: 18),
                            label: Text(_class == null ? 'Class' : 'Class $_class'),
                          ),
                        ),
                      ),
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(label: const Text('All'), selected: _subject == null, onSelected: (_) => _pickSubject(null)),
                    ),
                    for (final sub in _subjects)
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: ChoiceChip(
                          label: Text(sub),
                          selected: _subject == sub,
                          onSelected: (_) => _pickSubject(sub),
                        ),
                      ),
                    if (admin)
                      ActionChip(
                        avatar: const Icon(Icons.tune, size: 18),
                        label: const Text('Subjects'),
                        onPressed: _manageSubjects,
                      ),
                  ],
                ),
              ),
              if (_offline)
                const Padding(
                  padding: EdgeInsets.fromLTRB(16, 4, 16, 4),
                  child: OfflineBanner(),
                ),
              Expanded(child: _list()),
            ],
          ),
        ),
      ),
    );
  }
}

class _BookCard extends StatelessWidget {
  const _BookCard({required this.book, required this.onTap});
  final Book book;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      onTap: onTap,
      child: Row(
        children: [
          Container(
            width: 46,
            height: 56,
            decoration: BoxDecoration(color: const Color(0xFFE8EEFA), borderRadius: BorderRadius.circular(10)),
            child: Icon(book.source == 'scan' ? Icons.document_scanner_rounded : Icons.picture_as_pdf_rounded,
                color: AppColors.navy),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(book.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 4),
                Text(book.className.isEmpty ? book.subjectName : '${book.subjectName} · Class ${book.className}',
                    style: const TextStyle(color: AppColors.navyLight, fontSize: 13)),
                const SizedBox(height: 4),
                Wrap(
                  spacing: 12,
                  children: [
                    Text('${book.pageCount} pages', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                    Text('${book.nQuestions} questions', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                  ],
                ),
              ],
            ),
          ),
          const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
        ],
      ),
    );
  }
}
