import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chapter_editor.dart';

/// Kitab ke chapters: dekhna (sab), add/edit/delete aur auto-detect (sirf jis ko book badalne ki ijazat ho: can_edit).
class ChaptersScreen extends StatefulWidget {
  const ChaptersScreen({super.key, required this.bookId, required this.bookTitle, required this.canEdit});
  final bool canEdit; // server ka can_edit
  final int bookId;
  final String bookTitle;

  @override
  State<ChaptersScreen> createState() => _ChaptersScreenState();
}

class _ChaptersScreenState extends State<ChaptersScreen> {
  late AppState _s;
  bool _started = false;
  List<ChapterDraft> _items = [];
  int _pages = 0;
  bool _loading = true;
  bool _offline = false;
  bool _busy = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_load);
    }
  }

  void _apply(Map<String, dynamic> r) {
    _pages = asInt((r['book'] as Map)['page_count']);
    _items = (r['chapters'] as List).map((e) => ChapterDraft.fromJson(Map<String, dynamic>.from(e as Map))).toList();
  }

  Future<void> _load() async {
    setState(() {
      _error = null;
      if (_items.isEmpty) _loading = true;
    });
    try {
      final r = await _s.getCached('chapters:${widget.bookId}', 'books/${widget.bookId}/chapters/');
      if (!mounted) return;
      setState(() {
        _apply(r.data);
        _offline = r.offline;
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

  String get _base => 'books/${widget.bookId}/chapters/';

  Future<void> _openEditor({ChapterDraft? chapter}) async {
    await showChapterEditor(
      context,
      initial: chapter,
      totalPages: _pages,
      others: _items.where((c) => c.id != chapter?.id).toList(),
      onSubmit: (d) async {
        try {
          final r = chapter == null
              ? await _s.api.post(_base, body: d.toJson())
              : await _s.api.put('$_base${chapter.id}/', body: d.toJson());
          if (mounted) setState(() => _apply(r));
          _s.libraryChanged();
          return null;
        } catch (e) {
          return errText(e);
        }
      },
    );
  }

  Future<void> _delete(ChapterDraft c) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Delete "${c.title}"?'),
        content: const Text('Questions made from this chapter stay in the question bank, but their chapter will be cleared.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, delete', style: TextStyle(color: AppColors.danger))),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      final r = await _s.api.delete('$_base${c.id}/');
      if (mounted) setState(() => _apply(r));
      _s.libraryChanged();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<int?> _askFirstPage() {
    final c = TextEditingController(text: '1');
    return showDialog<int>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Auto-detect'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('On which PDF page does page 1 of the book appear? If the PDF starts with a cover or contents pages, enter the number after them. If you do not know, leave it as 1.'),
            const SizedBox(height: 12),
            TextField(
              controller: c,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'PDF page number'),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          TextButton(onPressed: () => Navigator.pop(ctx, int.tryParse(c.text.trim()) ?? 1), child: const Text('Find chapters')),
        ],
      ),
    );
  }

  Future<void> _detect() async {
    final first = await _askFirstPage();
    if (first == null || !mounted) return;
    setState(() => _busy = true);
    try {
      // fehrist AI se parhni pare to waqt lag sakta hai
      final r = await _s.api.post('${_base}detect/', body: {'first_page': first}, timeout: const Duration(seconds: 120));
      if (!mounted) return;
      final found = (r['chapters'] as List).map((e) => ChapterDraft.fromJson(Map<String, dynamic>.from(e as Map))).toList();
      final msg = (r['message'] as String?) ?? '';
      if (found.isEmpty) {
        await showDialog<void>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: const Text('No chapters found'),
            content: Text(msg.isEmpty ? 'Chapters could not be found automatically. Use "Add chapter" to write them yourself.' : msg),
            actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('OK'))],
          ),
        );
        return;
      }
      final saved = await Navigator.of(context).push<bool>(MaterialPageRoute(
        builder: (_) => DetectPreviewScreen(
          bookId: widget.bookId,
          totalPages: _pages,
          items: found,
          message: msg,
          existingCount: _items.length,
        ),
      ));
      if (saved == true) {
        _s.libraryChanged();
        await _load();
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Chapters saved.')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _body() {
    if (_loading && _items.isEmpty) return const SkeletonList();
    if (_error != null && _items.isEmpty) return ErrorState(message: _error!, onRetry: _load);
    final admin = widget.canEdit;
    return RefreshIndicator(
      onRefresh: _load,
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: _items.isEmpty
              ? ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  children: [
                    SizedBox(
                      height: 420,
                      child: EmptyState(
                        icon: Icons.bookmarks_outlined,
                        title: 'No chapters yet',
                        message: admin
                            ? 'Find chapters with auto-detect or add them yourself.'
                            : 'The school admin has not set chapters for this book yet.',
                        action: admin
                            ? FilledButton.icon(
                                onPressed: _busy ? null : _detect,
                                icon: const Icon(Icons.auto_fix_high_rounded),
                                label: const Text('Auto-detect'),
                              )
                            : null,
                      ),
                    ),
                  ],
                )
              : ListView.separated(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
                  itemCount: _items.length + (_offline ? 1 : 0),
                  separatorBuilder: (_, __) => const SizedBox(height: 10),
                  itemBuilder: (context, i) {
                    if (_offline) {
                      if (i == 0) return const OfflineBanner();
                      i -= 1;
                    }
                    final c = _items[i];
                    return AppCard(
                      onTap: admin && !_busy ? () => _openEditor(chapter: c) : null,
                      child: Row(
                        children: [
                          CircleAvatar(
                            radius: 18,
                            backgroundColor: const Color(0xFFE8EEFA),
                            child: Text('${i + 1}', style: const TextStyle(color: AppColors.navy, fontWeight: FontWeight.w700)),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(c.title, style: Theme.of(context).textTheme.titleSmall),
                                Text('Pages ${c.start}-${c.end}  (${c.pages} pages)',
                                    style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                              ],
                            ),
                          ),
                          if (admin)
                            PopupMenuButton<String>(
                              enabled: !_busy,
                              onSelected: (v) => v == 'edit' ? _openEditor(chapter: c) : _delete(c),
                              itemBuilder: (_) => const [
                                PopupMenuItem(value: 'edit', child: Text('Edit')),
                                PopupMenuItem(value: 'delete', child: Text('Delete')),
                              ],
                            ),
                        ],
                      ),
                    );
                  },
                ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final admin = widget.canEdit;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Chapters'),
        actions: [
          if (admin && _items.isNotEmpty)
            IconButton(tooltip: 'Auto-detect', onPressed: _busy ? null : _detect, icon: const Icon(Icons.auto_fix_high_rounded)),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(28),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: Align(
              alignment: Alignment.centerLeft,
              child: Text(
                _pages > 0 ? '${widget.bookTitle}  |  $_pages pages' : widget.bookTitle,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Colors.white70, fontSize: 13),
              ),
            ),
          ),
        ),
      ),
      floatingActionButton: admin && !_loading && _error == null
          ? FloatingActionButton.extended(
              onPressed: _busy ? null : () => _openEditor(),
              backgroundColor: AppColors.orange,
              foregroundColor: Colors.white,
              icon: const Icon(Icons.add),
              label: const Text('Add chapter'),
            )
          : null,
      body: Stack(
        children: [
          _body(),
          if (_busy) const Positioned(top: 0, left: 0, right: 0, child: LinearProgressIndicator(minHeight: 3, color: AppColors.orange)),
        ],
      ),
    );
  }
}

/// Auto-detect ka preview: abhi kuch save nahi hua. Teacher dekh kar theek kare, phir "Sab save karein".
class DetectPreviewScreen extends StatefulWidget {
  const DetectPreviewScreen({
    super.key,
    required this.bookId,
    required this.totalPages,
    required this.items,
    required this.message,
    required this.existingCount,
  });
  final int bookId;
  final int totalPages;
  final List<ChapterDraft> items;
  final String message;
  final int existingCount;

  @override
  State<DetectPreviewScreen> createState() => _DetectPreviewScreenState();
}

class _DetectPreviewScreenState extends State<DetectPreviewScreen> {
  late List<ChapterDraft> _items = List.of(widget.items);
  bool _busy = false;
  String? _error;

  void _sort() => _items.sort((a, b) => a.start != b.start ? a.start.compareTo(b.start) : a.end.compareTo(b.end));

  /// Preview ki list mein chapters aapas mein takrate hon to pehli galti ka message.
  String? _clash() {
    for (var i = 0; i + 1 < _items.length; i++) {
      final a = _items[i], b = _items[i + 1];
      if (b.start <= a.end) return '"${a.title}" (pages ${a.start}-${a.end}) and "${b.title}" (pages ${b.start}-${b.end}) overlap.';
    }
    return null;
  }

  Future<void> _edit(ChapterDraft c) async {
    await showChapterEditor(
      context,
      initial: c,
      totalPages: widget.totalPages,
      others: _items.where((x) => !identical(x, c)).toList(),
      onSubmit: (d) async {
        setState(() {
          c.title = d.title;
          c.start = d.start;
          c.end = d.end;
          _sort();
          _error = null;
        });
        return null;
      },
    );
  }

  Future<void> _save() async {
    final clash = _clash();
    if (clash != null) {
      setState(() => _error = clash);
      return;
    }
    if (_items.isEmpty) {
      setState(() => _error = 'At least one chapter is required.');
      return;
    }
    if (widget.existingCount > 0) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Replace the old chapters?'),
          content: Text('The existing ${widget.existingCount} chapters will be removed and replaced by these. '
              'Questions linked to the old chapters stay, but their chapter will be cleared.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
            TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, replace')),
          ],
        ),
      );
      if (ok != true) return;
    }
    if (!mounted) return;
    final s = AppScope.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await s.api.post('books/${widget.bookId}/chapters/replace/', body: {'chapters': _items.map((c) => c.toJson()).toList()});
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = errText(e);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final clash = _clash();
    return PopScope(
      canPop: !_busy,
      child: Scaffold(
        appBar: AppBar(title: const Text('Chapters found')),
        body: Column(
          children: [
            Expanded(
              child: Align(
                alignment: Alignment.topCenter,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 720),
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      if (widget.message.isNotEmpty)
                        AppCard(
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Icon(Icons.info_outline, size: 20, color: AppColors.navyLight),
                              const SizedBox(width: 10),
                              Expanded(child: Text(widget.message)),
                            ],
                          ),
                        ),
                      const SizedBox(height: 4),
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 8),
                        child: Text('Nothing is saved yet. Review them, edit if needed, then tap "Save all".',
                            style: TextStyle(color: AppColors.muted)),
                      ),
                      for (final c in _items)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: AppCard(
                            onTap: _busy ? null : () => _edit(c),
                            child: Row(
                              children: [
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(c.title, style: Theme.of(context).textTheme.titleSmall),
                                      Text('Pages ${c.start}-${c.end}  (${c.pages} pages)',
                                          style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                                    ],
                                  ),
                                ),
                                IconButton(
                                  icon: const Icon(Icons.edit_outlined),
                                  onPressed: _busy ? null : () => _edit(c),
                                ),
                                IconButton(
                                  icon: const Icon(Icons.close, color: AppColors.danger),
                                  onPressed: _busy ? null : () => setState(() => _items.remove(c)),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (clash != null || _error != null)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(_error ?? clash!, style: const TextStyle(color: AppColors.danger)),
                      ),
                    FilledButton(
                      onPressed: _busy ? null : _save,
                      child: _busy
                          ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                          : Text('Save all (${_items.length})'),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
