import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'book_detail.dart';
import 'subjects_sheet.dart';
import 'upload_book.dart';

/// Books tab: subject chips, search, kitabon ki list (page by page), admin ke liye upload.
class BooksTab extends StatefulWidget {
  const BooksTab({super.key});

  @override
  State<BooksTab> createState() => _BooksTabState();
}

class _BooksTabState extends State<BooksTab> {
  late AppState _s;
  bool _started = false;

  List<Subject> _subjects = [];
  int? _sid;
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
      _s.libraryTick.addListener(_reload);
      _scroll.addListener(_onScroll);
      Future.microtask(_reload);
    }
  }

  @override
  void dispose() {
    _s.libraryTick.removeListener(_reload);
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _reload() async {
    await Future.wait([_loadSubjects(), _loadBooks()]);
  }

  Future<void> _loadSubjects() async {
    try {
      final r = await _s.getCached('subjects', 'subjects/');
      if (!mounted) return;
      setState(() {
        _subjects = (r.data['subjects'] as List).map((e) => Subject.fromJson(Map<String, dynamic>.from(e as Map))).toList();
        if (_sid != null && !_subjects.any((x) => x.id == _sid)) _sid = null;
      });
    } catch (_) {
      // galti books ki list dikhayegi
    }
  }

  Map<String, String> _query(int page) {
    final q = <String, String>{'page': '$page'};
    if (_sid != null) q['subject'] = '$_sid';
    if (_q.isNotEmpty) q['q'] = _q;
    return q;
  }

  void _apply(Map<String, dynamic> d, {required bool replace}) {
    final list = (d['books'] as List).map((e) => Book.fromJson(Map<String, dynamic>.from(e as Map))).toList();
    _books = replace ? list : [..._books, ...list];
    _page = asInt(d['page']);
    _pages = asInt(d['pages']);
  }

  Future<void> _loadBooks() async {
    final req = ++_req;
    setState(() {
      _error = null;
      if (_books.isEmpty) _loading = true;
    });
    try {
      final r = await _s.getCached('books:${_sid ?? 0}:$_q', 'books/', query: _query(1));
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

  void _pickSubject(int? id) {
    if (_sid == id) return;
    setState(() => _sid = id);
    _loadBooks();
  }

  Future<void> _openUpload() async {
    final ok = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => const UploadBookScreen()));
    if (ok == true) {
      _s.libraryChanged();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Kitab upload ho gayi.')));
    }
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
    final admin = _s.isAdmin;
    if (_subjects.isEmpty) {
      return EmptyState(
        icon: Icons.folder_open_rounded,
        title: 'Abhi koi subject nahi',
        message: admin ? 'Pehle ek subject banayein, phir kitab upload karein.' : 'School admin ne abhi koi subject nahi banaya.',
        action: admin ? FilledButton(onPressed: _manageSubjects, child: const Text('Subject banayein')) : null,
      );
    }
    if (_q.isNotEmpty || _sid != null) {
      return const EmptyState(icon: Icons.search_off_rounded, title: 'Koi kitab nahi mili', message: 'Search ya subject badal kar dekhein.');
    }
    return EmptyState(
      icon: Icons.menu_book_outlined,
      title: 'Abhi koi kitab nahi',
      message: admin ? 'Phone se kitab ki PDF upload karein.' : 'School admin jab kitab upload karega to yahan nazar aayegi.',
      action: admin ? FilledButton(onPressed: _openUpload, child: const Text('Kitab upload karein')) : null,
    );
  }

  Widget _list() {
    if (_loading && _books.isEmpty) return const SkeletonList();
    if (_error != null && _books.isEmpty) return ErrorState(message: _error!, onRetry: _reload);
    return RefreshIndicator(
      onRefresh: _reload,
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
      floatingActionButton: admin
          ? FloatingActionButton.extended(
              onPressed: _openUpload,
              backgroundColor: AppColors.orange,
              foregroundColor: Colors.white,
              icon: const Icon(Icons.upload_file_rounded),
              label: const Text('Kitab upload'),
            )
          : null,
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
                    hintText: 'Kitab dhoondhein',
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
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(label: const Text('Sab'), selected: _sid == null, onSelected: (_) => _pickSubject(null)),
                    ),
                    for (final sub in _subjects)
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: ChoiceChip(
                          label: Text(sub.name),
                          selected: _sid == sub.id,
                          onSelected: (_) => _pickSubject(sub.id),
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
            child: const Icon(Icons.picture_as_pdf_rounded, color: AppColors.navy),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(book.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 4),
                Text(book.subjectName, style: const TextStyle(color: AppColors.navyLight, fontSize: 13)),
                const SizedBox(height: 4),
                Wrap(
                  spacing: 12,
                  children: [
                    Text('${book.pageCount} pages', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                    Text('${book.nQuestions} sawal', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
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
