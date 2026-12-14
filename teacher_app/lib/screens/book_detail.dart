import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chapters_screen.dart';
import 'generate_screen.dart';
import 'job_screen.dart';
import 'review_screen.dart';

/// Ek kitab ki tafseel: chapters (T5), sawal banana aur jobs (T6).
class BookDetailScreen extends StatefulWidget {
  const BookDetailScreen({super.key, required this.bookId});
  final int bookId;

  @override
  State<BookDetailScreen> createState() => _BookDetailScreenState();
}

class _BookDetailScreenState extends State<BookDetailScreen> {
  late AppState _s;
  bool _started = false;
  Book? _book;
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

  Future<void> _load() async {
    setState(() {
      _error = null;
      if (_book == null) _loading = true;
    });
    try {
      final r = await _s.getCached('book:${widget.bookId}', 'books/${widget.bookId}/');
      if (!mounted) return;
      setState(() {
        _book = Book.fromJson(Map<String, dynamic>.from(r.data['book'] as Map));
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

  Future<void> _delete() async {
    final b = _book;
    if (b == null) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete this book?'),
        content: Text('"${b.title}" will be removed. Questions made from it stay in the question bank.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Yes, delete', style: TextStyle(color: AppColors.danger)),
          ),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      await _s.api.delete('books/${b.id}/');
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() => _busy = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
      }
    }
  }

  Future<void> _openChapters(Book b) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => ChaptersScreen(bookId: b.id, bookTitle: b.title, canEdit: b.canEdit ?? _s.isAdmin)));
    if (mounted) _load(); // chapters ginti dobara
  }

  Widget _row(IconData icon, String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        children: [
          Icon(icon, size: 20, color: AppColors.navy),
          const SizedBox(width: 12),
          Expanded(child: Text(label)),
          Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }

  Future<void> _openGenerate(Book b) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(
        builder: (_) => GenerateScreen(bookId: b.id, bookTitle: b.title, pageCount: b.pageCount)));
    if (mounted) _load(); // nayi job list mein aa jaye
  }

  Future<void> _openReview(Book b) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => ReviewScreen(bookId: b.id, title: 'Review: ${b.title}')));
    if (mounted) _load();
  }

  Future<void> _openJob(JobBrief j) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => JobScreen(jobId: j.id, bookTitle: j.bookTitle)));
    if (mounted) _load();
  }

  Widget _body(Book b) {
    final canEdit = b.canEdit ?? _s.isAdmin;
    final canDelete = b.canDelete ?? _s.isAdmin;
    return RefreshIndicator(
      onRefresh: _load,
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: [
              if (_offline) ...[const OfflineBanner(), const SizedBox(height: 12)],
              AppCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(b.title, style: Theme.of(context).textTheme.titleLarge),
                    const SizedBox(height: 4),
                    Text(b.subjectName, style: const TextStyle(color: AppColors.navyLight)),
                    Text(
                      switch (b.scope) { 'global' => 'Global library', 'personal' => 'My Books', _ => 'School book' },
                      style: const TextStyle(color: AppColors.muted, fontSize: 13),
                    ),
                    const Divider(height: 24),
                    _row(Icons.auto_stories_outlined, 'Pages', '${b.pageCount}'),
                    _row(Icons.bookmarks_outlined, 'Chapters', '${b.nChapters}'),
                    _row(Icons.quiz_outlined, 'Total questions', '${b.nQuestions}'),
                    _row(Icons.check_circle_outline, 'Approved', '${b.nApproved}'),
                    _row(Icons.rate_review_outlined, 'Pending review', '${b.nPending}'),
                    if (fmtDate(b.uploaded).isNotEmpty) _row(Icons.event_outlined, 'Upload', fmtDate(b.uploaded)),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              AppCard(
                onTap: () => _openChapters(b),
                child: Row(
                  children: [
                    const Icon(Icons.bookmarks_rounded, color: AppColors.navy),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('Chapters', style: TextStyle(fontWeight: FontWeight.w600)),
                          Text(
                            b.nChapters == 0
                                ? (canEdit ? 'None yet. Use auto-detect or add them yourself' : 'No chapters yet')
                                : '${b.nChapters} chapters${canEdit ? ' (view and edit)' : ''}',
                            style: const TextStyle(color: AppColors.muted, fontSize: 13),
                          ),
                        ],
                      ),
                    ),
                    const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
                  ],
                ),
              ),
              const SizedBox(height: 10),
              AppCard(
                onTap: () => _openGenerate(b),
                child: Row(
                  children: [
                    const Icon(Icons.auto_awesome_rounded, color: AppColors.orange),
                    const SizedBox(width: 12),
                    const Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Generate questions', style: TextStyle(fontWeight: FontWeight.w600)),
                          Text('AI-made MCQ, short and long questions', style: TextStyle(color: AppColors.muted, fontSize: 13)),
                        ],
                      ),
                    ),
                    const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
                  ],
                ),
              ),
              if (b.nQuestions > 0) ...[
                const SizedBox(height: 10),
                AppCard(
                  onTap: () => _openReview(b),
                  child: Row(
                    children: [
                      const Icon(Icons.rate_review_rounded, color: AppColors.navy),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text('Review', style: TextStyle(fontWeight: FontWeight.w600)),
                            Text(
                              b.nPending > 0 ? '${b.nPending} questions waiting for approval' : 'All questions are approved',
                              style: const TextStyle(color: AppColors.muted, fontSize: 13),
                            ),
                          ],
                        ),
                      ),
                      const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
                    ],
                  ),
                ),
              ],
              if (b.jobs.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text('Recent requests', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 10),
                for (final j in b.jobs)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: AppCard(
                      onTap: () => _openJob(j),
                      child: Row(
                        children: [
                          Expanded(child: Text('Request #${j.id}${j.status == 'running' || j.status == 'queued' ? '  (${j.percent}%)' : ''}')),
                          Text(jobStatusLabel(j.status), style: const TextStyle(color: AppColors.muted)),
                          const SizedBox(width: 4),
                          const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
                        ],
                      ),
                    ),
                  ),
              ],
              if (canDelete) ...[
                const SizedBox(height: 24),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _delete,
                  icon: const Icon(Icons.delete_outline),
                  label: const Text('Delete book'),
                  style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48), foregroundColor: AppColors.danger),
                ),
              ],
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final b = _book;
    Widget body;
    if (b != null) {
      body = _body(b);
    } else if (_loading) {
      body = ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: const [SkeletonBox(height: 220), SizedBox(height: 12), SkeletonBox(height: 64), SizedBox(height: 10), SkeletonBox(height: 64)],
      );
    } else {
      body = ErrorState(message: _error ?? 'Book not found.', onRetry: _load);
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Book')),
      body: body,
    );
  }
}
